"""Stored documents and search in them.

Word search (SQLite FTS5) always works. When the optional embedding model is installed,
passages also get vectors, and both rankings are merged, so "maintenance interval" finds
"oil must be changed every 500 hours".
"""

import array
import asyncio
import json
import logging
import math
import re
from pathlib import Path

from . import documents
from .db import Database, new_id, now
from .errors import AppError, NotFound
from .paths import Paths
from .textutil import fold, safe_filename, words

log = logging.getLogger(__name__)
EMBED_BATCH = 16
DAY = 86400
RRF_K = 60                 # standard constant of reciprocal rank fusion
MIN_SIMILARITY = 0.35
PICTURE_FORMATS = ("PNG", "JPEG", "WEBP", "GIF", "BMP")   # others may start outside programs such as Ghostscript


def pack(vector: list[float]) -> bytes:
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return array.array("f", (value / norm for value in vector)).tobytes()


def dot(left: array.array, right: array.array) -> float:
    return sum(map(float.__mul__, left, right))


class Knowledge:
    def __init__(self, db: Database, paths: Paths, runtime, embed_model):
        self._db = db
        self._uploads = paths.uploads
        self._runtime = runtime
        self._embed_model = embed_model   # () -> Path | None
        self._indexing: asyncio.Task | None = None

    def _public(self, row: dict) -> dict:
        return {key: row[key] for key in ("id", "project_id", "name", "kind", "size", "status", "error", "created")}

    def get(self, document_id: str) -> dict:
        row = self.find(document_id)
        if not row:
            raise NotFound("document")
        return row

    def find(self, document_id: str) -> dict | None:
        return self._db.one("SELECT * FROM documents WHERE id=?", (document_id,))

    def for_project(self, project_id: str) -> list[dict]:
        rows = self._db.all("SELECT * FROM documents WHERE project_id=? ORDER BY created", (project_id,))
        return [self._public(row) for row in rows]

    async def add(self, name: str, data: bytes, project_id: str | None) -> dict:
        name = safe_filename(name)
        kind = documents.kind_of(name)
        if len(data) > documents.MAX_FILE:
            raise AppError("file_too_big")
        if kind == "image" and project_id:
            raise AppError("file_type")
        document_id = new_id()
        path = self._uploads / f"{document_id}{Path(name).suffix.lower()}"
        await asyncio.to_thread(path.write_bytes, data)
        try:
            text = "" if kind == "image" else await asyncio.to_thread(documents.extract_isolated, name, path)
            if kind == "image":
                await asyncio.to_thread(_normalize_image, path)
        except AppError:
            path.unlink(missing_ok=True)
            raise
        row = self._db.insert("documents", {
            "id": document_id, "project_id": project_id, "name": name, "kind": kind, "file": path.name,
            "size": len(data), "text": text, "status": "ready", "error": None, "created": now()})
        if text:
            await asyncio.to_thread(self._store_chunks, document_id, text)
            self.index_soon()
        return self._public(row)

    def _store_chunks(self, document_id: str, text: str) -> None:
        for order, chunk in enumerate(documents.split_text(text)):
            cursor = self._db.run("INSERT INTO chunks (document_id, ord, text) VALUES (?, ?, ?)",
                                  (document_id, order, chunk))
            self._db.run("INSERT INTO chunks_fts (rowid, body) VALUES (?, ?)", (cursor.lastrowid, fold(chunk)))

    def path_of(self, row: dict) -> Path:
        return self._uploads / row["file"]

    def remove(self, document_id: str) -> None:
        row = self.get(document_id)
        self._db.run("DELETE FROM documents WHERE id=?", (document_id,))
        self.path_of(row).unlink(missing_ok=True)

    def discard(self, document_id: str) -> None:
        """Remove a file that was attached to a chat; project files stay."""
        row = self.find(document_id)
        if row and not row["project_id"]:
            self.remove(document_id)

    def discard_unsent(self, sent: set[str]) -> None:
        """Files that were added to the message box a day ago but never sent."""
        for row in self._db.all("SELECT id FROM documents WHERE project_id IS NULL AND created < ?", (now() - DAY,)):
            if row["id"] not in sent:
                self.remove(row["id"])

    # ---- vectors -------------------------------------------------------------------------

    def index_soon(self) -> None:
        if self._embed_model() and (self._indexing is None or self._indexing.done()):
            self._indexing = asyncio.create_task(self._index())

    async def _index(self) -> None:
        """Compute missing vectors in the background; word search works meanwhile."""
        try:
            while model := self._embed_model():
                rows = self._db.all("SELECT id, text FROM chunks WHERE embedding IS NULL ORDER BY id LIMIT ?",
                                    (EMBED_BATCH,))
                if not rows:
                    return
                vectors = await self._runtime.embeddings(model, [f"title: none | text: {r['text']}" for r in rows])
                self._db.run_many([("UPDATE chunks SET embedding=? WHERE id=?", (pack(vector), row["id"]))
                                   for row, vector in zip(rows, vectors, strict=True)])
        except Exception:
            log.exception("indexing stopped; word search still works")

    async def close(self) -> None:
        if self._indexing and not self._indexing.done():
            self._indexing.cancel()
            await asyncio.gather(self._indexing, return_exceptions=True)

    # ---- search --------------------------------------------------------------------------

    async def search(self, query: str, *, project_id: str | None = None,
                     document_ids: list[str] | None = None, limit: int = 6) -> list[dict]:
        ids = document_ids or [row["id"] for row in self.for_project(project_id or "")]
        if not ids or not query.strip():
            return []
        rankings = [await asyncio.to_thread(self._word_ranking, query, ids),
                    await self._vector_ranking(query, ids)]
        scores: dict[int, float] = {}
        for ranking in rankings:
            for position, chunk_id in enumerate(ranking):
                scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (RRF_K + position)
        best = sorted(scores, key=scores.get, reverse=True)[:limit]
        return [self._hit(chunk_id) for chunk_id in best]

    def _hit(self, chunk_id: int) -> dict:
        return self._db.one("SELECT c.id, c.text, c.ord, d.id AS document_id, d.name FROM chunks c "
                            "JOIN documents d ON d.id = c.document_id WHERE c.id=?", (chunk_id,))

    def _word_ranking(self, query: str, ids: list[str]) -> list[int]:
        terms = list(dict.fromkeys(term for term in words(query) if len(term) > 2))[:24]
        if not terms:
            return []
        # Prefix match on the word stem, because Turkish adds suffixes: "fatura" finds "faturanın"
        match = " OR ".join(f'"{term[:max(4, len(term) - 3)]}"*' if len(term) > 4 else f'"{term}"*' for term in terms)
        rows = self._db.all(
            "SELECT f.rowid AS id FROM chunks_fts f JOIN chunks c ON c.id = f.rowid "
            "WHERE chunks_fts MATCH ? AND c.document_id IN (SELECT value FROM json_each(?)) "
            "ORDER BY bm25(chunks_fts) LIMIT 30", (match, json.dumps(ids)))
        return [row["id"] for row in rows]

    async def _vector_ranking(self, query: str, ids: list[str]) -> list[int]:
        model = self._embed_model()
        rows = self._db.all("SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL "
                            "AND document_id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)) if model else []
        if not rows:
            return []
        try:
            vector = (await self._runtime.embeddings(model, [f"task: search result | query: {query[:2000]}"]))[0]
        except Exception:
            log.exception("vector search failed; using word search")
            return []
        return await asyncio.to_thread(_nearest, array.array("f", pack(vector)), rows)


def _nearest(target: array.array, rows: list[dict]) -> list[int]:
    scored = [(dot(target, array.array("f", row["embedding"])), row["id"]) for row in rows
              if len(row["embedding"]) == len(target) * 4]
    return [chunk_id for score, chunk_id in sorted(scored, reverse=True)[:30] if score >= MIN_SIMILARITY]


def _normalize_image(path: Path) -> None:
    """Shrink large photos, apply the camera rotation, and drop metadata such as GPS position."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(path, formats=PICTURE_FORMATS) as source:
            picture = ImageOps.exif_transpose(source)
            picture.thumbnail((1600, 1600))
            has_alpha = picture.mode in ("RGBA", "LA", "P")
            converted = picture.convert("RGBA" if has_alpha else "RGB")
        converted.save(path, format="PNG" if re.search("png|gif|webp|bmp", path.suffix) else "JPEG", quality=90)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise AppError("file_broken") from error
