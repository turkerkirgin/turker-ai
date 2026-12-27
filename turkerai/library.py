"""Models on this computer, the curated catalog, and recommendations."""

import json
from functools import cache
from pathlib import Path

from . import compat, gguf
from .db import Database, dumps, new_id, now
from .errors import AppError, NotFound
from .hardware import Hardware
from .huggingface import NOT_CHAT, QUANT, file_url
from .paths import BUNDLED_DATA_DIR
from .textutil import safe_filename

COMFORTABLE_SPEED = 20   # words appear faster than most people read
USABLE_SPEED = 8         # about reading speed; fine when nothing better fits
CAPABLE_RANK = 30        # below this a model is only good for simple questions
MAX_IMPORT = 200


@cache
def load_catalog() -> dict:
    return json.loads((BUNDLED_DATA_DIR / "catalog.json").read_text(encoding="utf-8"))


def with_fit(model: dict, hardware: Hardware) -> dict:
    """Add a fit estimate to every file and mark the one to download."""
    vision = (model.get("vision") or {}).get("size", 0)
    info = model.get("info") or {}
    files = [{**file, "fit": compat.estimate(file["size"], info, hardware, vision_size=vision)}
             for file in model["files"]]
    best = compat.choose_file(model["files"], info, hardware, vision)
    return {**model, "files": files, "best": best["name"] if best else None}


def catalog_with_fit(hardware: Hardware) -> list[dict]:
    models = [with_fit(model, hardware) for model in load_catalog()["models"]]
    picks = recommend(models)
    return [{**model, "pick": picks.get(model["id"])} for model in models]


def recommend(models: list[dict]) -> dict[str, str]:
    """Up to three suggestions: the best everyday model, a lighter one, the strongest that still runs."""
    usable = []
    for model in models:
        fit = next((file["fit"] for file in model["files"] if file["name"] == model["best"]), None)
        if fit and "code" not in model["tags"]:
            usable.append((model["rank"], fit["speed"], model["id"]))
    if not usable:
        return {}
    usable.sort(reverse=True)
    quick = [item for item in usable if item[1] >= COMFORTABLE_SPEED and item[0] >= CAPABLE_RANK]
    quick = quick or [item for item in usable if item[1] >= USABLE_SPEED]
    best = quick[0] if quick else max(usable, key=lambda item: item[1])
    picks = {best[2]: "best"}
    lighter = [item for item in usable if item[0] < best[0] and item[1] > best[1] * 1.4]
    if lighter:
        picks[lighter[0][2]] = "fast"
    if usable[0][0] > best[0] and usable[0][1] >= 3:
        picks[usable[0][2]] = "strong"
    return picks


def download_plan(model: dict, file_name: str, models_dir: Path) -> dict:
    """Files to fetch for one quantization, plus what the library needs afterwards."""
    file = next((item for item in model["files"] if item["name"] == file_name), None)
    if not file:
        raise NotFound("file")
    folder = models_dir / _folder_name(model["repo"])
    parts = [_entry(model, part, folder) for part in file["parts"]]
    vision = [_entry(model, model["vision"], folder)] if model.get("vision") else []
    name = model.get("name") or model["repo"].split("/")[-1].removesuffix("-GGUF")
    return {"title": f"{name} · {file['quant']}", "files": parts + vision,
            "payload": {"name": name, "repo": model["repo"], "quant": file["quant"], "path": parts[0]["path"],
                        "mmproj": vision[0]["path"] if vision else None}}


def _folder_name(repo: str) -> str:
    return safe_filename(repo.replace("/", "--"))


def _is_model(file: Path) -> bool:
    return not NOT_CHAT.search(file.name) and ("-of-" not in file.name or "-00001-of-" in file.name)


def _vision_part(file: Path) -> Path | None:
    """The vision file next to a model, when it certainly belongs to this model."""
    parts = sorted(file.parent.glob("*mmproj*.gguf"))
    if sum(1 for other in file.parent.glob("*.gguf") if _is_model(other)) == 1:
        return parts[0] if parts else None
    for part in parts:
        name = QUANT.sub("", part.stem.lower().replace("mmproj", "")).strip("-_. ")
        if len(name) > 2 and file.stem.lower().startswith(name):
            return part
    return None


def _entry(model: dict, part: dict, folder: Path) -> dict:
    return {"url": file_url(model["repo"], model["revision"], part["path"]), "size": part["size"],
            "sha256": part.get("sha256"), "path": str(folder / safe_filename(part["path"]))}


class Library:
    def __init__(self, db: Database):
        self._db = db

    def all(self) -> list[dict]:
        return [self._view(row) for row in self._db.all("SELECT * FROM models ORDER BY created DESC")]

    def get(self, model_id: str) -> dict:
        row = self._db.one("SELECT * FROM models WHERE id=?", (model_id,))
        if not row:
            raise NotFound("model")
        return self._view(row)

    def _view(self, row: dict) -> dict:
        return {**row, "meta": json.loads(row["meta"]), "managed": bool(row["managed"]),
                "vision": bool(row["mmproj"]), "missing": not Path(row["path"]).exists()}

    async def register_download(self, payload: dict) -> None:
        self.register(name=payload["name"], path=Path(payload["path"]), repo=payload["repo"],
                      quant=payload["quant"], managed=True,
                      mmproj=Path(payload["mmproj"]) if payload["mmproj"] else None,
                      size=sum(file["size"] for file in payload["files"] if file["path"] != payload["mmproj"]))

    def register(self, *, name: str, path: Path, size: int, repo: str | None = None, quant: str = "",
                 mmproj: Path | None = None, managed: bool = False) -> dict:
        try:
            info = gguf.summarize(gguf.read_file(path))
        except (OSError, ValueError) as error:
            raise AppError("not_a_model", path=path.name) from error
        existing = self._db.one("SELECT id FROM models WHERE path=?", (str(path),))
        if existing:
            return self.get(existing["id"])
        row = self._db.insert("models", {
            "id": new_id(), "name": name, "repo": repo, "quant": quant, "path": str(path),
            "mmproj": str(mmproj) if mmproj else None, "size": size, "meta": dumps(info),
            "managed": int(managed), "speed": None, "created": now()})
        return self.get(row["id"])

    def import_path(self, text: str) -> list[dict]:
        """Use GGUF files that are already on the disk, without copying them."""
        path = Path(text.strip().strip('"')).expanduser()
        if not path.is_absolute() or not path.exists():
            raise AppError("path_not_found", path=text)
        files = [path] if path.is_file() else sorted(path.rglob("*.gguf"))[:MAX_IMPORT]
        added = []
        for file in files:
            if not _is_model(file):
                continue
            shards = sorted(file.parent.glob(file.name.replace("-00001-of-", "-*-of-"))) or [file]
            vision = _vision_part(file)
            quant = QUANT.search(file.name)
            added.append(self.register(name=file.stem, path=file, mmproj=vision,
                                       quant=quant[0].upper() if quant else "",
                                       size=sum(shard.stat().st_size for shard in shards)))
        if not added:
            raise AppError("no_models_found", path=text)
        return added

    def rename(self, model_id: str, name: str) -> dict:
        self.get(model_id)
        self._db.update("models", model_id, {"name": name})
        return self.get(model_id)

    def record_speed(self, model_id: str, speed: float) -> None:
        self._db.update("models", model_id, {"speed": round(speed, 1)})

    def remove(self, model_id: str) -> None:
        """Delete our own downloads from disk; imported files are only forgotten."""
        model = self.get(model_id)
        if model["managed"]:
            self._delete_files(model)
        self._db.run("DELETE FROM models WHERE id=?", (model_id,))

    def _delete_files(self, model: dict) -> None:
        first = Path(model["path"])
        if first.parent.name != _folder_name(model["repo"] or ""):   # only folders that we made ourselves
            return
        shards = list(first.parent.glob(first.name.replace("-00001-of-", "-*-of-"))) or [first]
        others = self._db.one("SELECT count(*) AS n FROM models WHERE mmproj=? AND id<>?",
                              (model["mmproj"], model["id"]))
        if model["mmproj"] and not others["n"]:
            shards.append(Path(model["mmproj"]))
        try:
            for shard in shards:
                shard.unlink(missing_ok=True)
            if first.parent.exists() and not any(first.parent.iterdir()):
                first.parent.rmdir()
        except OSError as error:
            raise AppError("file_in_use") from error
