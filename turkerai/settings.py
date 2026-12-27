"""User settings with defaults and validation."""

import json
import secrets
from pathlib import Path

from .db import Database, dumps
from .errors import AppError

DEFAULTS = {
    "language": "",            # "" = follow the browser
    "theme": "system",         # system | light | dark
    "default_model": "",
    "context_size": 0,         # 0 = automatic
    "idle_minutes": 15,        # unload the model after this long; 0 = never
    "backend": "auto",         # auto | cuda13 | cuda12 | vulkan | metal | cpu
    "models_dir": "",
    "hf_token": "",
    "offline": False,
    "search_provider": "auto",  # auto | brave | tavily | searxng
    "search_key": "",
    "search_url": "",
    "about_me": "",
    "answer_style": "",
    "memory_enabled": True,
    "api_enabled": False,
    "api_key": "",
    "onboarded": False,
}
HIDDEN = ("hf_token", "search_key")   # never sent to the interface
CHOICES = {
    "language": {"", "tr", "en"},
    "theme": {"system", "light", "dark"},
    "backend": {"auto", "cuda13", "cuda12", "vulkan", "metal", "cpu"},
    "search_provider": {"auto", "brave", "tavily", "searxng"},
}
RANGES = {"context_size": (0, 1_048_576), "idle_minutes": (0, 1440)}
MAX_TEXT = 8000


class Settings:
    def __init__(self, db: Database):
        self._db = db

    def get(self, key: str):
        row = self._db.one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else DEFAULTS[key]

    def set(self, key: str, value) -> None:
        self._validate(key, value)
        self._db.run("INSERT INTO settings (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, dumps(value)))

    def update(self, changes: dict) -> None:
        for key, value in changes.items():
            self._validate(key, value)
        for key, value in changes.items():
            self.set(key, value)
        if changes.get("api_enabled") and not self.get("api_key"):
            self.set("api_key", new_api_key())

    def public(self) -> dict:
        """Settings for the interface; for hidden keys only whether they are set."""
        values = {key: self.get(key) for key in DEFAULTS}
        return {**values, **{key: bool(values[key]) for key in HIDDEN}}

    @staticmethod
    def _validate(key: str, value) -> None:
        if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
            raise AppError("bad_setting", key=key)
        if key in CHOICES and value not in CHOICES[key]:
            raise AppError("bad_setting", key=key)
        if key in RANGES and not RANGES[key][0] <= value <= RANGES[key][1]:
            raise AppError("bad_setting", key=key)
        if isinstance(value, str) and len(value) > MAX_TEXT:
            raise AppError("bad_setting", key=key)
        if key == "models_dir" and value and not _writable_dir(Path(value)):
            raise AppError("folder_not_writable", path=value)


def _writable_dir(path: Path) -> bool:
    if not path.is_absolute():
        return False
    probe = path / f".turkerai-{secrets.token_hex(4)}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.touch()
        probe.unlink()
    except OSError:
        return False
    return True


def new_api_key() -> str:
    return "tai-" + secrets.token_urlsafe(24)
