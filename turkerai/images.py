"""Create pictures with stable-diffusion.cpp, one at a time."""

import asyncio
import logging
import random
import re
import subprocess
import time
from pathlib import Path

from . import proc
from .db import Database, new_id, now
from .errors import AppError, NotFound
from .hardware import GIB
from .huggingface import file_url
from .paths import Paths

log = logging.getLogger(__name__)
SIZES = {"square": (1024, 1024), "wide": (1216, 832), "tall": (832, 1216), "small": (768, 768)}
STEPS = 8
ERASE = re.compile(rb"[\r\n]")
PROGRESS = re.compile(r"\|\s*(\d+)/(\d+)\s*-")
MIN_RAM = 11 * GIB

# Z-Image Turbo (Apache 2.0): picture model, its text reader, and the decoder
MODEL = {
    "name": "Z-Image Turbo", "license": "apache-2.0",
    "files": {
        "diffusion": {"repo": "unsloth/Z-Image-Turbo-GGUF", "path": "z-image-turbo-Q4_K_M.gguf"},
        "text": {"repo": "unsloth/Qwen3-4B-Instruct-2507-GGUF", "path": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"},
        "vae": {"repo": "Comfy-Org/z_image_turbo", "path": "split_files/vae/ae.safetensors"},
    },
}


class Images:
    def __init__(self, db: Database, paths: Paths, engines, runtime, scan, pins: dict):
        self._db = db
        self._folder = paths.images
        self._model_dir = paths.models / "image"
        self._logs = paths.logs
        self._engines = engines
        self._runtime = runtime
        self._scan = scan
        self._pins = pins            # {role: {revision, size, sha256}} from data/extras.json
        self._live: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def restore(self) -> None:
        self._db.run("UPDATE images SET status='error', error='interrupted' WHERE status IN ('queued','running')")

    # ---- setup ---------------------------------------------------------------------------

    def _file(self, role: str) -> Path:
        return self._model_dir / Path(MODEL["files"][role]["path"]).name

    @property
    def ready(self) -> bool:
        return bool(self._engines.current("sd")) and all(self._file(role).exists() for role in MODEL["files"])

    def status(self) -> dict:
        engine = self._engines.status("sd")
        return {"ready": self.ready, "engine": engine, "enough_memory": self._scan().ram >= MIN_RAM,
                "model": MODEL["name"], "license": MODEL["license"],
                "size": sum(pin["size"] for pin in self._pins.values()) + engine["size"]}

    def download_files(self) -> list[dict]:
        files = []
        for role, source in MODEL["files"].items():
            pin = self._pins[role]
            files.append({"url": file_url(source["repo"], pin["revision"], source["path"]),
                          "size": pin["size"], "sha256": pin["sha256"], "path": str(self._file(role))})
        return files

    def remove_model(self) -> None:
        for role in MODEL["files"]:
            self._file(role).unlink(missing_ok=True)

    # ---- jobs ----------------------------------------------------------------------------

    def all(self) -> list[dict]:
        return [self._view(row) for row in self._db.all("SELECT * FROM images ORDER BY created DESC LIMIT 300")]

    def get(self, image_id: str) -> dict:
        row = self._db.one("SELECT * FROM images WHERE id=?", (image_id,))
        if not row:
            raise NotFound("image")
        return self._view(row)

    def _view(self, row: dict) -> dict:
        return {**row, "progress": self._live.get(row["id"], {}).get("progress", 0)}

    def create(self, prompt: str, size: str = "square", seed: int | None = None) -> dict:
        if not self.ready:
            raise AppError("image_not_ready", 409)
        if not prompt.strip() or size not in SIZES:
            raise AppError("bad_request")
        width, height = SIZES[size]
        row = self._db.insert("images", {
            "id": new_id(), "prompt": prompt.strip()[:3000], "width": width, "height": height,
            "seed": random.randrange(2 ** 31) if seed is None else seed, "status": "queued",
            "file": None, "error": None, "seconds": None, "created": now()})
        self._tasks[row["id"]] = asyncio.create_task(self._work(row))
        return self._view(row)

    async def cancel(self, image_id: str) -> None:
        task = self._tasks.get(image_id)
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def remove(self, image_id: str) -> None:
        row = self.get(image_id)
        await self.cancel(image_id)
        self._db.run("DELETE FROM images WHERE id=?", (image_id,))
        if row["file"]:
            (self._folder / row["file"]).unlink(missing_ok=True)

    async def _work(self, row: dict) -> None:
        try:
            async with self._runtime.gpu:
                await self._runtime.chat.stop()  # both models together do not fit on most cards
                self._db.update("images", row["id"], {"status": "running"})
                started = time.monotonic()
                file = await self._generate(row)
                self._db.update("images", row["id"], {
                    "status": "done", "file": file, "seconds": round(time.monotonic() - started, 1)})
        except asyncio.CancelledError:
            self._db.update("images", row["id"], {"status": "error", "error": "cancelled"})
            raise
        except AppError as error:
            self._db.update("images", row["id"], {"status": "error", "error": error.code})
        except Exception:
            log.exception("image %s", row["id"])
            self._db.update("images", row["id"], {"status": "error", "error": "unexpected"})
        finally:
            self._live.pop(row["id"], None)
            self._tasks.pop(row["id"], None)

    def _command(self, row: dict, engine: dict) -> list[str]:
        # sd-cli cannot open paths with letters such as "ü" on Windows. Bare file names with the
        # model folder as working directory avoid that; the result is moved afterwards.
        command = [str(engine["binary"]), "--diffusion-model", self._file("diffusion").name,
                   "--llm", self._file("text").name, "--vae", self._file("vae").name,
                   "-p", row["prompt"], "--cfg-scale", "1.0", "--steps", str(STEPS),
                   "-W", str(row["width"]), "-H", str(row["height"]), "--seed", str(row["seed"]),
                   "--diffusion-fa", "--vae-tiling", "-o", f"{row['id']}.png"]
        gpu = self._scan().best_gpu
        if engine["variant"] != "cpu" and gpu and gpu.memory < 14 * GIB:
            command.append("--offload-to-cpu")
        return command

    async def _generate(self, row: dict) -> str:
        engine = self._engines.current("sd")
        output = self._model_dir / f"{row['id']}.png"
        process = proc.spawn(self._command(row, engine), cwd=self._model_dir, output=subprocess.PIPE)
        try:
            text = await asyncio.to_thread(self._follow, process, row["id"])
        finally:
            await asyncio.to_thread(proc.stop, process)
        if process.returncode != 0 or not output.exists():
            output.unlink(missing_ok=True)
            (self._logs / "engine-image.log").write_text(text.replace(row["prompt"], "[…]"), encoding="utf-8")
            raise AppError("out_of_memory" if "out of memory" in text.lower() else "image_failed")
        output.replace(self._folder / output.name)
        return output.name

    def _follow(self, process: subprocess.Popen, image_id: str) -> str:
        """Read the program's output and turn its progress bars into one percentage."""
        lines, buffer = [], b""
        while block := process.stdout.read1(4096):
            *complete, buffer = ERASE.split(buffer + block)
            for raw in complete:
                line = raw.decode("utf-8", "replace").strip()
                match = PROGRESS.search(line)
                if match and int(match[2]) == STEPS:
                    self._live[image_id] = {"progress": round(0.1 + 0.75 * int(match[1]) / STEPS, 2)}
                elif line and not match:
                    lines = [*lines, line][-120:]
        process.wait()
        return "\n".join(lines)

    async def close(self) -> None:
        for image_id in list(self._tasks):
            await self.cancel(image_id)
