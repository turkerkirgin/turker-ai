"""Download queue: resumes after a break, checks SHA-256, survives restarts."""

import asyncio
import hashlib
import json
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .db import Database, dumps, new_id, now
from .errors import AppError, NotFound
from .hardware import GIB, disk_free

log = logging.getLogger(__name__)
CHUNK = 1024 * 1024
PARALLEL = 2
RETRIES = 6
DISK_MARGIN = 1 * GIB
ACTIVE = ("queued", "running", "verifying")
Handler = Callable[[dict], Awaitable[None]]


class _Fatal(Exception):
    """An error that another attempt will not fix."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def file_sha256(path: Path, stop: threading.Event | None = None) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(CHUNK * 4):
            digest.update(block)
            if stop and stop.is_set():
                break
    return digest.hexdigest()


class Downloads:
    """Each job is a list of files: {url, path, size, sha256}."""

    def __init__(self, db: Database, token: Callable[[], str], client: httpx.AsyncClient | None = None):
        self._db = db
        self._token = token
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(30, read=60), follow_redirects=True)
        self._handlers: dict[str, Handler] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._progress: dict[str, dict] = {}
        self._slots = asyncio.Semaphore(PARALLEL)
        self._targets: dict[str, asyncio.Lock] = {}   # two models may share one vision file
        self._finishing: set[str] = set()

    def on_complete(self, kind: str, handler: Handler) -> None:
        self._handlers[kind] = handler

    def restore(self) -> None:
        """After a restart, unfinished jobs wait as paused; the user decides when to go on."""
        self._db.run("UPDATE downloads SET status='paused' WHERE status IN ('queued','running','verifying')")

    def add(self, kind: str, title: str, files: list[dict], payload: dict | None = None) -> dict:
        for job in self.all():
            if job["status"] != "done" and job["paths"] == [file["path"] for file in files]:
                return self.resume(job["id"]) if job["status"] not in ACTIVE else job
        self._check_disk(files)
        row = self._db.insert("downloads", {
            "id": new_id(), "kind": kind, "title": title, "files": dumps(files),
            "payload": dumps(payload or {}), "status": "queued", "error": None, "created": now()})
        self._start(row["id"])
        return self.view(row["id"])

    def _check_disk(self, files: list[dict]) -> None:
        missing = sum(max(0, file["size"] - _present(Path(file["path"]))) for file in files)
        free = disk_free(Path(files[0]["path"]))
        if missing + DISK_MARGIN > free:
            raise AppError("disk_full", needed=f"{missing / 1e9:.1f}", free=f"{free / 1e9:.1f}")

    def _start(self, job_id: str) -> None:
        self._tasks[job_id] = asyncio.create_task(self._work(job_id))

    def _row(self, job_id: str) -> dict:
        row = self._db.one("SELECT * FROM downloads WHERE id=?", (job_id,))
        if not row:
            raise NotFound("download")
        return row

    def view(self, job_id: str) -> dict:
        return self._view(self._row(job_id))

    def _view(self, row: dict) -> dict:
        files = json.loads(row["files"])
        total = sum(file["size"] for file in files)
        live = self._progress.get(row["id"], {})
        done = total if row["status"] == "done" else sum(
            min(file["size"], _present(Path(file["path"]))) for file in files)
        return {"id": row["id"], "kind": row["kind"], "title": row["title"], "status": row["status"],
                "error": row["error"], "total": total, "done": done, "speed": live.get("speed", 0),
                "created": row["created"], "payload": json.loads(row["payload"]),
                "paths": [file["path"] for file in files]}

    def all(self) -> list[dict]:
        return [self._view(row) for row in self._db.all("SELECT * FROM downloads ORDER BY created DESC LIMIT 50")]

    async def pause(self, job_id: str) -> dict:
        await self._cancel_task(job_id)
        if self._row(job_id)["status"] in ACTIVE:
            self._set(job_id, "paused")
        return self.view(job_id)

    def resume(self, job_id: str) -> dict:
        row = self._row(job_id)
        if row["status"] in ("paused", "error"):
            self._check_disk(json.loads(row["files"]))
            self._set(job_id, "queued")
            self._start(job_id)
        return self.view(job_id)

    async def remove(self, job_id: str) -> None:
        """Forget the job and delete what was only half downloaded."""
        await self._cancel_task(job_id)
        row = self._row(job_id)
        if row["status"] != "done":
            for file in json.loads(row["files"]):
                self._delete_unless_used(job_id, Path(file["path"]))
        self._db.run("DELETE FROM downloads WHERE id=?", (job_id,))

    def _delete_unless_used(self, job_id: str, target: Path) -> None:
        others = [job for job in self.all() if job["id"] != job_id and str(target) in job["paths"]]
        if any(job["status"] in ACTIVE for job in others):
            return
        _part(target).unlink(missing_ok=True)
        used = self._db.one("SELECT 1 FROM models WHERE path=? OR mmproj=?", (str(target), str(target)))
        if not used and not others:
            target.unlink(missing_ok=True)

    async def _cancel_task(self, job_id: str) -> None:
        task = self._tasks.pop(job_id, None)
        if task and not task.done():
            if job_id not in self._finishing:   # unpacking an engine cannot stop halfway; let it end
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._progress.pop(job_id, None)

    def _set(self, job_id: str, status: str, error: str | None = None) -> None:
        self._db.update("downloads", job_id, {"status": status, "error": error})

    async def _work(self, job_id: str) -> None:
        async with self._slots:
            row = self._row(job_id)
            files = json.loads(row["files"])
            try:
                self._set(job_id, "running")
                for file in files:
                    await self._fetch_with_retries(job_id, file)
                self._set(job_id, "verifying")
                handler = self._handlers.get(row["kind"])
                if handler:
                    self._finishing.add(job_id)
                    await handler({**json.loads(row["payload"]), "files": files, "title": row["title"]})
                self._set(job_id, "done")
            except _Fatal as error:
                self._set(job_id, "error", error.code)
            except AppError as error:
                self._set(job_id, "error", error.code)
            except OSError as error:
                log.exception("download %s", job_id)
                self._set(job_id, "error", "disk_full_now" if error.errno == 28 else "file_error")
            except Exception:
                log.exception("download %s", job_id)
                self._set(job_id, "error", "unexpected")
            finally:
                self._finishing.discard(job_id)
                self._progress.pop(job_id, None)

    async def _fetch_with_retries(self, job_id: str, file: dict) -> None:
        async with self._targets.setdefault(file["path"], asyncio.Lock()):
            target = Path(file["path"])
            if target.exists() and target.stat().st_size == file["size"] and await self._matches(job_id, target, file):
                return
            await self._fetch_new(job_id, file, target)

    async def _matches(self, job_id: str, path: Path, file: dict) -> bool:
        """Compare the SHA-256. Hashing takes minutes for large files, so it can be interrupted."""
        if not file.get("sha256"):
            return True
        self._set(job_id, "verifying")
        stop = threading.Event()
        work = asyncio.create_task(asyncio.to_thread(file_sha256, path, stop))
        try:
            found = await asyncio.shield(work)
        except asyncio.CancelledError:
            stop.set()
            await asyncio.wait([work])   # the file is open until then
            raise
        self._set(job_id, "running")
        return found == file["sha256"]

    async def _fetch_new(self, job_id: str, file: dict, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        failures, last_size = 0, _present(target)
        while True:
            try:
                await self._fetch(job_id, file)
                break
            except (httpx.HTTPError, ConnectionError) as error:
                size = _present(target)
                failures = 1 if size > last_size else failures + 1  # progress resets the count
                last_size = size
                log.warning("download %s interrupted: %r", target.name, error)
                if failures >= RETRIES:
                    raise _Fatal("network") from error
                await asyncio.sleep(min(30, 2 ** failures))
        await self._verify(job_id, file)

    async def _fetch(self, job_id: str, file: dict) -> None:
        part = _part(Path(file["path"]))
        start = part.stat().st_size if part.exists() else 0
        if start > file["size"]:
            part.unlink()
            start = 0
        if start == file["size"]:
            return
        headers = {"Range": f"bytes={start}-"} if start else {}
        if self._token() and urlsplit(file["url"]).hostname == "huggingface.co":
            headers["Authorization"] = f"Bearer {self._token()}"
        async with self._client.stream("GET", file["url"], headers=headers) as response:
            _raise_for_status(response)
            resumed = response.status_code == 206
            if "text/html" in response.headers.get("content-type", ""):
                raise _Fatal("not_a_file")  # login page of a hotel or office network
            await self._save(job_id, response, part, start if resumed else 0, file["size"])
        if part.stat().st_size != file["size"]:
            raise httpx.ReadError("connection closed early")

    async def _save(self, job_id: str, response: httpx.Response, part: Path, start: int, size: int) -> None:
        written, mark, mark_time = start, start, time.monotonic()
        with open(part, "ab" if start else "wb") as output:
            async for block in response.aiter_bytes():
                output.write(block)
                written += len(block)
                if written > size:
                    raise _Fatal("size_mismatch")
                elapsed = time.monotonic() - mark_time
                if elapsed >= 1:
                    output.flush()
                    self._progress[job_id] = {"speed": (written - mark) / elapsed}
                    mark, mark_time = written, time.monotonic()

    async def _verify(self, job_id: str, file: dict) -> None:
        target = Path(file["path"])
        part = _part(target)
        if not await self._matches(job_id, part, file):
            part.unlink(missing_ok=True)
            raise _Fatal("checksum")
        part.replace(target)

    async def close(self) -> None:
        for job_id in list(self._tasks):
            await self._cancel_task(job_id)
        await self._client.aclose()


def _raise_for_status(response: httpx.Response) -> None:
    codes = {401: "gated", 403: "gated", 404: "file_gone", 416: "size_mismatch"}
    if response.status_code in codes:
        raise _Fatal(codes[response.status_code])
    response.raise_for_status()  # 429 and 5xx are retried


def _part(path: Path) -> Path:
    return path.with_name(path.name + ".part")


def _present(path: Path) -> int:
    for candidate in (path, _part(path)):
        try:
            return candidate.stat().st_size
        except OSError:
            continue
    return 0
