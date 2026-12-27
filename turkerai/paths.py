"""Where the app keeps its files."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
BUNDLED_DATA_DIR = PACKAGE_DIR / "data"


def default_data_dir() -> Path:
    """Per-user data folder. TURKERAI_HOME overrides it (portable installs, tests)."""
    override = os.environ.get("TURKERAI_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "TurkerAI"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TurkerAI"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "turkerai"


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "turkerai.db"

    @property
    def models(self) -> Path:
        return self.root / "models"

    @property
    def engines(self) -> Path:
        return self.root / "engines"

    @property
    def images(self) -> Path:
        return self.root / "images"

    @property
    def uploads(self) -> Path:
        return self.root / "uploads"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def downloads(self) -> Path:
        return self.root / "downloads"

    @property
    def instance_file(self) -> Path:
        return self.root / "instance.json"

    def create(self) -> "Paths":
        for folder in (self.root, self.models, self.engines, self.images,
                       self.uploads, self.logs, self.downloads):
            folder.mkdir(parents=True, exist_ok=True)
        if sys.platform != "win32":
            self.root.chmod(0o700)   # chats and keys are nobody else's business
        return self
