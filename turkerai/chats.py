"""Chats as message trees: editing or regenerating adds a branch and keeps the old one."""

import json

from .db import Database, dumps, new_id, now
from .errors import AppError, NotFound
from .textutil import fold, shorten

FIELDS = ("title", "pinned", "project_id", "model", "assistant_id")


class Chats:
    def __init__(self, db: Database):
        self._db = db

    def restore(self) -> None:
        """Answers that were being written when the app closed."""
        self._db.run("UPDATE messages SET status='stopped' WHERE status='writing'")

    def all(self, query: str = "") -> list[dict]:
        rows = self._db.all("SELECT * FROM chats ORDER BY pinned DESC, updated DESC LIMIT 1000")
        chats = [self._view(row) for row in rows]
        if not query.strip():
            return chats
        needle = fold(query.strip())
        pattern = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        hits = {row["chat_id"]: row["content"] for row in self._db.all(
            "SELECT chat_id, content FROM messages WHERE search LIKE ? ESCAPE '\\' ORDER BY created", (pattern,))}
        return [{**chat, "snippet": _snippet(hits.get(chat["id"], ""), needle)} for chat in chats
                if chat["id"] in hits or needle in fold(chat["title"])]

    def _view(self, row: dict) -> dict:
        return {**row, "pinned": bool(row["pinned"])}

    def get(self, chat_id: str) -> dict:
        row = self._db.one("SELECT * FROM chats WHERE id=?", (chat_id,))
        if not row:
            raise NotFound("chat")
        return self._view(row)

    def create(self, model: str | None = None, project_id: str | None = None, assistant_id: str | None = None) -> dict:
        stamp = now()
        row = self._db.insert("chats", {
            "id": new_id(), "title": "", "model": model, "project_id": project_id, "assistant_id": assistant_id,
            "pinned": 0, "leaf_id": None, "created": stamp, "updated": stamp})
        return self._view(row)

    def update(self, chat_id: str, changes: dict) -> dict:
        self.get(chat_id)
        allowed = {key: value for key, value in changes.items() if key in FIELDS}
        if "pinned" in allowed:
            allowed["pinned"] = int(allowed["pinned"])
        self._db.update("chats", chat_id, allowed)
        return self.get(chat_id)

    def remove(self, chat_id: str) -> None:
        self.get(chat_id)
        self._db.run("DELETE FROM chats WHERE id=?", (chat_id,))

    def attached_files(self, chat_id: str) -> set[str]:
        rows = self._db.all("SELECT meta FROM messages WHERE chat_id=? AND role='user'", (chat_id,))
        return {item["id"] for row in rows for item in json.loads(row["meta"]).get("files", [])}

    def all_attached_files(self) -> set[str]:
        return set().union(*(self.attached_files(row["id"]) for row in self._db.all("SELECT id FROM chats")))

    # ---- messages ------------------------------------------------------------------------

    def message(self, message_id: str) -> dict:
        row = self._db.one("SELECT * FROM messages WHERE id=?", (message_id,))
        if not row:
            raise NotFound("message")
        return _message(row)

    def add_message(self, chat_id: str, parent_id: str | None, role: str, content: str = "",
                    meta: dict | None = None, status: str = "done") -> dict:
        if parent_id and self.message(parent_id)["chat_id"] != chat_id:
            raise NotFound("message")
        row = {"id": new_id(), "chat_id": chat_id, "parent_id": parent_id, "role": role, "content": content,
               "reasoning": "", "meta": dumps(meta or {}), "status": status, "search": fold(content), "created": now()}
        self._db.insert("messages", row)
        self._db.update("chats", chat_id, {"leaf_id": row["id"], "updated": row["created"]})
        return _message(row)

    def save_answer(self, message_id: str, content: str, reasoning: str, meta: dict, status: str) -> None:
        self._db.update("messages", message_id, {
            "content": content, "reasoning": reasoning, "meta": dumps(meta), "status": status, "search": fold(content)})

    def path(self, chat_id: str) -> list[dict]:
        """Messages from the start to the selected branch end, each with its alternatives."""
        chat = self.get(chat_id)
        rows = [_message(row) for row in
                self._db.all("SELECT * FROM messages WHERE chat_id=? ORDER BY created, rowid", (chat_id,))]
        by_id = {row["id"]: row for row in rows}
        children: dict[str | None, list[str]] = {}
        for row in rows:
            children.setdefault(row["parent_id"], []).append(row["id"])
        path, current = [], by_id.get(chat["leaf_id"]) or (rows[-1] if rows else None)
        while current:
            path.append({**current, "siblings": children[current["parent_id"]]})
            current = by_id.get(current["parent_id"])
        return path[::-1]

    def select_branch(self, chat_id: str, message_id: str) -> None:
        """Show the branch that contains `message_id`, down to its newest end."""
        if self.message(message_id)["chat_id"] != chat_id:
            raise NotFound("message")
        while child := self._db.one(
                "SELECT id FROM messages WHERE parent_id=? ORDER BY created DESC, rowid DESC LIMIT 1", (message_id,)):
            message_id = child["id"]
        self._db.update("chats", chat_id, {"leaf_id": message_id})

    def export(self, chat_id: str, form: str) -> tuple[str, str]:
        """(file name, text) as Markdown or JSON."""
        chat, path = self.get(chat_id), self.path(chat_id)
        title = chat["title"] or "chat"
        if form == "json":
            messages = [{key: item[key] for key in ("role", "content", "reasoning", "created")} for item in path]
            return f"{title}.json", json.dumps({"title": title, "messages": messages}, ensure_ascii=False, indent=2)
        if form != "md":
            raise AppError("bad_request")
        names = {"user": "👤", "assistant": "🤖"}
        blocks = [f"## {names[item['role']]}\n\n{item['content']}" for item in path]
        return f"{title}.md", f"# {title}\n\n" + "\n\n".join(blocks) + "\n"


def _message(row: dict) -> dict:
    meta = row["meta"] if isinstance(row["meta"], dict) else json.loads(row["meta"])
    return {key: value for key, value in {**row, "meta": meta}.items() if key != "search"}


def _snippet(content: str, needle: str) -> str:
    position = max(0, fold(content).find(needle) - 30)
    return shorten(content[position:position + 140], 110)
