"""Small collections: projects, assistants, memories, external connections."""

import json
from urllib.parse import urlsplit

from .db import Database, dumps, new_id, now
from .errors import AppError, NotFound

MAX_MEMORIES = 200


class Store:
    table = ""
    json_fields: tuple[str, ...] = ()

    def __init__(self, db: Database):
        self._db = db

    def _view(self, row: dict) -> dict:
        return {**row, **{name: json.loads(row[name]) for name in self.json_fields}}

    def _pack(self, values: dict) -> dict:
        return {key: dumps(value) if key in self.json_fields else value for key, value in values.items()}

    def all(self) -> list[dict]:
        return [self._view(row) for row in self._db.all(f"SELECT * FROM {self.table} ORDER BY created")]

    def find(self, item_id: str | None) -> dict | None:
        row = self._db.one(f"SELECT * FROM {self.table} WHERE id=?", (item_id,)) if item_id else None
        return self._view(row) if row else None

    def get(self, item_id: str) -> dict:
        found = self.find(item_id)
        if not found:
            raise NotFound(self.table)
        return found

    def create(self, values: dict) -> dict:
        row = self._db.insert(self.table, {"id": new_id(), **self._pack(values), "created": now()})
        return self.get(row["id"])

    def update(self, item_id: str, values: dict) -> dict:
        self.get(item_id)
        self._db.update(self.table, item_id, self._pack(values))
        return self.get(item_id)

    def remove(self, item_id: str) -> None:
        self.get(item_id)
        self._db.run(f"DELETE FROM {self.table} WHERE id=?", (item_id,))


class Projects(Store):
    table = "projects"


class Assistants(Store):
    table = "assistants"
    json_fields = ("starters",)


class Memories(Store):
    table = "memories"

    def texts(self) -> list[str]:
        return [item["text"] for item in self.all()][-MAX_MEMORIES:]

    def add(self, text: str) -> None:
        if text not in self.texts():
            self.create({"text": text})


class Connections(Store):
    """OpenAI-compatible servers such as Ollama, LM Studio, EVREN or a company server."""
    table = "connections"
    json_fields = ("models",)

    def public(self) -> list[dict]:
        return [{**item, "api_key": bool(item["api_key"])} for item in self.all()]


def clean_base_url(url: str) -> str:
    """Accept what people paste: with or without /v1, or the full chat address."""
    cleaned = url.strip().rstrip("/").removesuffix("/chat/completions").removesuffix("/models")
    parts = urlsplit(cleaned)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AppError("bad_url")
    return cleaned if parts.path.strip("/") else f"{cleaned}/v1"
