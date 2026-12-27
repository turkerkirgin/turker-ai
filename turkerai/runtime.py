"""Run llama-server as a private child process: start, watch, unload when idle."""

import asyncio
import logging
import os
import re
import secrets
import socket
import time
from pathlib import Path

import httpx

from . import compat, proc
from .engines import Engines
from .errors import AppError
from .hardware import GIB, Hardware

log = logging.getLogger(__name__)
START_TIMEOUT = 600          # a 40 GB model on a slow disk really takes minutes
MIN_CONTEXT = 4096
OUT_OF_MEMORY = re.compile(r"out of memory|failed to allocate|unable to allocate|ErrorOutOfDeviceMemory|bad alloc", re.I)
UNSUPPORTED = re.compile(r"unknown model architecture|unsupported model|unknown pre-tokenizer", re.I)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def tail(path: Path, lines: int = 40) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


class Server:
    """One llama-server process. A new one is started for every model."""

    def __init__(self, name: str, logs: Path):
        self.name = name
        self.log_path = logs / f"engine-{name}.log"
        self.key: tuple | None = None
        self.context = 0
        self.last_used = time.monotonic()
        self._process = None
        self._base_url = ""
        self._api_key = ""

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def endpoint(self) -> dict:
        return {"base_url": f"{self._base_url}/v1", "api_key": self._api_key}

    async def start(self, key: tuple, binary: Path, arguments: list[str], context: int) -> None:
        await self.stop()
        port, self._api_key = _free_port(), secrets.token_urlsafe(24)
        self._base_url = f"http://127.0.0.1:{port}"
        command = [str(binary), "--host", "127.0.0.1", "--port", str(port), "--no-ui", "--offline",
                   "-c", str(context), *arguments]
        # The key goes through the environment because other programs can read command lines
        env = {**os.environ, "LLAMA_API_KEY": self._api_key}
        with open(self.log_path, "wb") as output:
            self._process = proc.spawn(command, cwd=binary.parent, env=env, output=output)
        try:
            await self._wait_ready()
        except BaseException:
            await self.stop()
            raise
        self.key, self.context, self.last_used = key, context, time.monotonic()

    async def _wait_ready(self) -> None:
        deadline = time.monotonic() + START_TIMEOUT
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            while time.monotonic() < deadline:
                if not self.running:
                    raise self._failure()
                try:
                    if (await client.get(f"{self._base_url}/health")).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.2)
        raise AppError("engine_timeout", 503)

    def _failure(self) -> AppError:
        text = tail(self.log_path, 200)
        if OUT_OF_MEMORY.search(text):
            return AppError("out_of_memory", 503)
        if UNSUPPORTED.search(text):
            return AppError("model_unsupported", 503)
        return AppError("engine_failed", 503)

    async def stop(self) -> None:
        process, self._process, self.key = self._process, None, None
        await asyncio.to_thread(proc.stop, process)

    def touch(self) -> None:
        self.last_used = time.monotonic()


class Runtime:
    """Owns the chat and embedding servers. `gpu` is held by whatever is using the graphics card."""

    EMBED_IDLE = 180

    def __init__(self, engines: Engines, logs: Path, scan, setting):
        self._engines = engines
        self._scan = scan
        self._setting = setting
        self.gpu = asyncio.Lock()
        self.chat = Server("chat", logs)
        self.embed = Server("embed", logs)
        self._embed_lock = asyncio.Lock()
        self._loading: str | None = None
        self._janitor: asyncio.Task | None = None

    def begin(self) -> None:
        self._janitor = asyncio.create_task(self._watch_idle())

    def _engine(self) -> dict:
        engine = self._engines.current("llama")
        if not engine:
            raise AppError("engine_installing" if self._engines.installing("llama") else "engine_missing", 409)
        return engine

    def status(self) -> dict:
        key = self.chat.key if self.chat.running else None
        return {"model": key[0] if key else None, "context": self.chat.context if key else 0,
                "loading": self._loading, "busy": self.gpu.locked()}

    def is_loaded(self, model: dict) -> bool:
        return self.chat.running and self.chat.key == self._key(model)

    def context_for(self, model: dict) -> int:
        chosen, limit = self._setting("context_size"), model["meta"].get("context") or 0
        if chosen:
            return min(chosen, limit) if limit else chosen
        vision = Path(model["mmproj"]).stat().st_size if model["mmproj"] and Path(model["mmproj"]).exists() else 0
        return min(compat.best_context(model["size"], model["meta"], self._scan(), vision), 32768)

    def _key(self, model: dict) -> tuple:
        engine = self._engines.current("llama")
        return (model["id"], self.context_for(model), engine["variant"] if engine else None)

    async def load(self, model: dict) -> dict:
        """Make `model` the running chat model. Call while holding `gpu`."""
        if self.is_loaded(model):
            self.chat.touch()
            return self.chat.endpoint
        engine = self._engine()
        if not Path(model["path"]).exists():
            raise AppError("model_file_missing", 409, name=model["name"])
        key, context = self._key(model), self.context_for(model)
        self._loading = model["id"]
        try:
            await self._start_chat(key, engine, model, context)
        finally:
            self._loading = None
        return self.chat.endpoint

    async def _start_chat(self, key: tuple, engine: dict, model: dict, context: int) -> None:
        arguments = self._chat_arguments(engine, model, self._scan())
        try:
            await self.chat.start(key, engine["binary"], arguments, context)
        except AppError as error:
            if error.code != "out_of_memory" or context <= MIN_CONTEXT:
                raise
            log.warning("not enough memory for context %s, retrying with %s", context, MIN_CONTEXT)
            await self.chat.start(key, engine["binary"], arguments, MIN_CONTEXT)

    @staticmethod
    def _chat_arguments(engine: dict, model: dict, hardware: Hardware) -> list[str]:
        # Prompt cache in RAM speeds up switching between chats; keep it modest on small machines
        cache = 2048 if hardware.ram >= 30 * GIB else 512
        arguments = ["-m", model["path"], "-np", "1", "--cache-ram", str(cache)]
        if model["mmproj"] and Path(model["mmproj"]).exists():
            arguments += ["--mmproj", model["mmproj"]]
        if engine["variant"] == "cpu":
            arguments += ["-ngl", "0"]
        elif engine["device"]:
            arguments += ["--device", engine["device"]]
        gpu = hardware.best_gpu
        if gpu and gpu.memory <= 10 * GIB:
            arguments += ["--fit-target", "512"]  # the default 1 GB margin wastes small cards
        return arguments

    async def unload(self) -> None:
        async with self.gpu:
            await self.chat.stop()

    async def embeddings(self, path: Path, texts: list[str]) -> list[list[float]]:
        """Vectors for `texts`. Runs on the CPU so that it never competes with the chat model."""
        async with self._embed_lock:
            if not (self.embed.running and self.embed.key == (str(path),)):
                arguments = ["-m", str(path), "--embeddings", "-b", "2048", "-ub", "2048", "-np", "4",
                             "-ngl", "0", "--device", "none"]
                await self.embed.start((str(path),), self._engine()["binary"], arguments, 8192)
            endpoint = self.embed.endpoint
            async with httpx.AsyncClient(timeout=300, trust_env=False) as client:
                response = await client.post(f"{endpoint['base_url']}/embeddings", json={"input": texts},
                                             headers={"Authorization": f"Bearer {endpoint['api_key']}"})
            response.raise_for_status()
            self.embed.touch()
            return [item["embedding"] for item in response.json()["data"]]

    async def _watch_idle(self) -> None:
        while True:
            await asyncio.sleep(20)
            limit = self._setting("idle_minutes") * 60
            if limit and self.chat.running and not self.gpu.locked() \
                    and time.monotonic() - self.chat.last_used > limit:
                await self.unload()
            if self.embed.running and not self._embed_lock.locked() \
                    and time.monotonic() - self.embed.last_used > self.EMBED_IDLE:
                async with self._embed_lock:
                    await self.embed.stop()

    async def close(self) -> None:
        if self._janitor:
            self._janitor.cancel()
        await self.chat.stop()
        await self.embed.stop()
