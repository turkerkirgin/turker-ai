"""SQLite storage: one connection, one lock, numbered migrations."""

import json
import shutil
import sqlite3
import threading
import time
import uuid
from pathlib import Path

MIGRATIONS = [
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE projects (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, instructions TEXT NOT NULL DEFAULT '',
        created REAL NOT NULL);
    CREATE TABLE assistants (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, icon TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '', instructions TEXT NOT NULL DEFAULT '',
        model TEXT, temperature REAL, starters TEXT NOT NULL DEFAULT '[]',
        created REAL NOT NULL);
    CREATE TABLE chats (
        id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', model TEXT,
        project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
        assistant_id TEXT REFERENCES assistants(id) ON DELETE SET NULL,
        pinned INTEGER NOT NULL DEFAULT 0, leaf_id TEXT,
        created REAL NOT NULL, updated REAL NOT NULL);
    CREATE INDEX chats_updated ON chats(updated DESC);
    CREATE TABLE messages (
        id TEXT PRIMARY KEY,
        chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
        parent_id TEXT REFERENCES messages(id) ON DELETE CASCADE,
        role TEXT NOT NULL, content TEXT NOT NULL DEFAULT '',
        reasoning TEXT NOT NULL DEFAULT '', meta TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'done', search TEXT NOT NULL DEFAULT '',
        created REAL NOT NULL);
    CREATE INDEX messages_chat ON messages(chat_id, created);
    CREATE INDEX messages_parent ON messages(parent_id);
    CREATE TABLE documents (
        id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
        name TEXT NOT NULL, kind TEXT NOT NULL, file TEXT NOT NULL, size INTEGER NOT NULL,
        text TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'ready',
        error TEXT, created REAL NOT NULL);
    CREATE INDEX documents_project ON documents(project_id);
    CREATE TABLE chunks (
        id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        ord INTEGER NOT NULL, text TEXT NOT NULL, embedding BLOB);
    CREATE INDEX chunks_document ON chunks(document_id, ord);
    CREATE VIRTUAL TABLE chunks_fts USING fts5(body, tokenize='unicode61');
    CREATE TRIGGER chunks_fts_delete AFTER DELETE ON chunks BEGIN
        DELETE FROM chunks_fts WHERE rowid = old.id; END;
    CREATE TABLE memories (id TEXT PRIMARY KEY, text TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE models (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, repo TEXT, quant TEXT,
        path TEXT NOT NULL, mmproj TEXT, size INTEGER NOT NULL, meta TEXT NOT NULL DEFAULT '{}',
        managed INTEGER NOT NULL DEFAULT 1, speed REAL, created REAL NOT NULL);
    CREATE TABLE downloads (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, files TEXT NOT NULL,
        payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL, error TEXT,
        created REAL NOT NULL);
    CREATE TABLE connections (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, base_url TEXT NOT NULL,
        api_key TEXT NOT NULL DEFAULT '', models TEXT NOT NULL DEFAULT '[]', created REAL NOT NULL);
    CREATE TABLE images (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
        seed INTEGER NOT NULL, status TEXT NOT NULL, file TEXT, error TEXT, seconds REAL,
        created REAL NOT NULL);
    """,
]


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._con = sqlite3.connect(path, check_same_thread=False, timeout=15)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA foreign_keys=ON")
        self._con.execute("PRAGMA synchronous=NORMAL")
        self._migrate()

    def _migrate(self) -> None:
        version = self._con.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(
                f"{self.path} was created by a newer Türker AI (schema {version}). Please update the app.")
        if 0 < version < len(MIGRATIONS):
            self._con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            shutil.copy2(self.path, self.path.with_suffix(f".v{version}.bak"))
        for number, script in enumerate(MIGRATIONS[version:], version + 1):
            self._con.executescript(f"BEGIN;{script};PRAGMA user_version={number};COMMIT;")

    def run(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock, self._con:
            return self._con.execute(sql, params)

    def run_many(self, statements: list[tuple[str, tuple]]) -> None:
        """Run several statements in one transaction."""
        with self._lock, self._con:
            for sql, params in statements:
                self._con.execute(sql, params)

    def all(self, sql: str, params: tuple | dict = ()) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._con.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple | dict = ()) -> dict | None:
        with self._lock:
            row = self._con.execute(sql, params).fetchone()
        return dict(row) if row else None

    def insert(self, table: str, row: dict) -> dict:
        names = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        self.run(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values()))
        return row

    def update(self, table: str, row_id: str, changes: dict) -> None:
        """Column names come from code, never from a request."""
        if not changes:
            return
        assignments = ", ".join(f"{name} = ?" for name in changes)
        self.run(f"UPDATE {table} SET {assignments} WHERE id = ?", (*changes.values(), row_id))

    def close(self) -> None:
        with self._lock:
            self._con.close()


def now() -> float:
    return time.time()


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)
