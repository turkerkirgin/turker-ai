"""Create and connect all parts of the app."""

import json
import re
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from . import hardware, proc
from .chats import Chats
from .db import Database
from .downloads import Downloads
from .engines import Engines
from .errors import AppError
from .huggingface import HuggingFace, file_url
from .images import Images
from .knowledge import Knowledge
from .library import Library
from .paths import BUNDLED_DATA_DIR, Paths
from .runtime import Runtime
from .settings import Settings
from .stores import Assistants, Connections, Memories, Projects

SEES_IMAGES = re.compile(  # connections do not say what a model can do, so guess from its name
    r"vl\b|vl-|vision|gemma-?[34]|llama-?4|pixtral|llava|minicpm-v|omni|gpt-4|gpt-5|claude|gemini"
    r"|qwen3\.[5-9]|qwen4", re.I)


@cache
def extras() -> dict:
    """Pinned files of the picture and embedding models."""
    return json.loads((BUNDLED_DATA_DIR / "extras.json").read_text(encoding="utf-8"))


class Services:
    def __init__(self, paths: Paths):
        self.paths = paths.create()
        self.db = Database(paths.database)
        self.settings = Settings(self.db)
        self.chats = Chats(self.db)
        self.projects = Projects(self.db)
        self.assistants = Assistants(self.db)
        self.memories = Memories(self.db)
        self.connections = Connections(self.db)
        self.library = Library(self.db)
        self.downloads = Downloads(self.db, lambda: self.settings.get("hf_token"))
        self.hub = HuggingFace(lambda: self.settings.get("hf_token"))
        self.engines = Engines(paths, self.downloads, self.scan, lambda: self.settings.get("backend"))
        self.runtime = Runtime(self.engines, paths.logs, self.scan, self.settings.get)
        self.knowledge = Knowledge(self.db, paths, self.runtime, self.embedding_model)
        self.images = Images(self.db, paths, self.engines, self.runtime, self.scan, extras()["image"])
        self.downloads.on_complete("model", self.library.register_download)
        self.downloads.on_complete("embedding", self._embedding_ready)

    def begin(self) -> None:
        self.downloads.restore()
        self.chats.restore()
        self.images.restore()
        self.knowledge.discard_unsent(self.chats.all_attached_files())
        proc.stop_leftovers(self.paths.engines)
        self.runtime.begin()
        self.knowledge.index_soon()

    async def close(self) -> None:
        await self.images.close()
        await self.knowledge.close()
        await self.downloads.close()
        await self.runtime.close()
        await self.hub.close()
        self.db.close()

    @property
    def models_dir(self) -> Path:
        chosen = self.settings.get("models_dir")
        return Path(chosen) if chosen else self.paths.models

    def scan(self, refresh: bool = False) -> hardware.Hardware:
        return hardware.scan(self.models_dir, refresh)

    # ---- embedding model -----------------------------------------------------------------

    def _embedding_path(self) -> Path:
        return self.paths.models / "embedding" / Path(extras()["embedding"]["path"]).name

    def embedding_model(self) -> Path | None:
        path = self._embedding_path()
        return path if path.exists() and self.engines.current("llama") else None

    def embedding_files(self) -> list[dict]:
        pin = extras()["embedding"]
        return [{"url": file_url(pin["repo"], pin["revision"], pin["path"]), "size": pin["size"],
                 "sha256": pin["sha256"], "path": str(self._embedding_path())}]

    async def _embedding_ready(self, _payload: dict) -> None:
        self.knowledge.index_soon()

    # ---- chats and their files -----------------------------------------------------------

    def remove_chats(self, chat_ids: list[str]) -> None:
        """Delete chats together with the files that were attached to them."""
        for chat_id in chat_ids:
            files = self.chats.attached_files(chat_id)
            self.chats.remove(chat_id)
            for file_id in files:
                self.knowledge.discard(file_id)

    def check_reachable(self, base_url: str) -> None:
        """Offline mode still allows servers on this computer, such as Ollama."""
        if self.settings.get("offline") and urlsplit(base_url).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise AppError("offline")

    # ---- which model answers -------------------------------------------------------------

    def resolve_model(self, wanted: str | None) -> dict:
        """Find the model behind an id: a library id, or "<connection id>:<model name>"."""
        for model_id in (wanted, self.settings.get("default_model")):
            target = self._target(model_id) if model_id else None
            if target:
                return target
        for model in self.library.all():
            if not model["missing"]:
                return self._local_target(model)
        raise AppError("no_model", 409)

    def _target(self, model_id: str) -> dict | None:
        connection_id, _, name = model_id.partition(":")
        connection = self.connections.find(connection_id) if name else None
        if connection:
            self.check_reachable(connection["base_url"])
            return {"id": model_id, "local": False, "name": name, "label": f"{name} · {connection['name']}",
                    "vision": bool(SEES_IMAGES.search(name)), "tools": True, "model": None,
                    "endpoint": {"base_url": connection["base_url"], "api_key": connection["api_key"]}}
        model = next((item for item in self.library.all() if item["id"] == model_id), None)
        return self._local_target(model) if model else None

    @staticmethod
    def _local_target(model: dict) -> dict:
        return {"id": model["id"], "local": True, "name": model["name"], "label": model["name"],
                "vision": model["vision"], "tools": True, "model": model, "endpoint": None}
