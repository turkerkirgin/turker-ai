"""Install the inference engines (llama.cpp, stable-diffusion.cpp).

Versions and SHA-256 sums are pinned in data/engines.json, so every user runs the build
that this release was tested with. If a build does not start on this computer, the next
one is tried: CUDA, then Vulkan, then plain CPU.
"""

import asyncio
import json
import logging
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from functools import cache
from pathlib import Path

from .downloads import ACTIVE, Downloads
from .errors import AppError
from .hardware import INTEGRATED, Hardware
from .paths import BUNDLED_DATA_DIR, Paths

log = logging.getLogger(__name__)
BINARIES = {"llama": "llama-server", "sd": "sd-cli"}
PROBES = {"llama": "--list-devices", "sd": "--help"}
CUDA13_CARDS = re.compile(r"rtx|gtx 16|\bA\d{3,4}\b|\bL\d{1,2}S?\b", re.I)
CUDA12_DRIVER, CUDA13_DRIVER = 528, 580


@cache
def manifest() -> dict:
    return json.loads((BUNDLED_DATA_DIR / "engines.json").read_text(encoding="utf-8"))


def variant_order(kind: str, hardware: Hardware, preferred: str = "auto") -> list[str]:
    """Builds to try on this computer, best first."""
    available = manifest()[kind]["builds"].get(hardware.platform_key, {})
    if preferred in available:
        return [preferred]
    order = []
    nvidia = [gpu for gpu in hardware.gpus if gpu.vendor == "nvidia"]
    if nvidia:
        driver = int(re.match(r"\d*", nvidia[0].driver)[0] or 0)
        if driver >= CUDA13_DRIVER and all(CUDA13_CARDS.search(gpu.name) for gpu in nvidia):
            order.append("cuda13")
        # CUDA 12 builds have no kernels for the RTX 50 series
        if driver >= CUDA12_DRIVER and not any(re.search(r"rtx.*50[5-9]0", gpu.name, re.I) for gpu in nvidia):
            order.append("cuda12")
    order.append("metal")
    if hardware.gpus:
        order.append("vulkan")
    order.append("cpu")
    return [variant for variant in order if variant in available]


def pick_device(probe_output: str) -> str | None:
    """Vulkan lists the integrated chip as well; name the real card when both are present."""
    devices = re.findall(r"^\s*(Vulkan\d+): (.+?) \((\d+) MiB", probe_output, re.M)
    dedicated = [device for device in devices if not INTEGRATED.search(device[1])]
    if len(devices) < 2 or not dedicated:
        return None
    return max(dedicated, key=lambda device: int(device[2]))[0]


def extract(archive: Path, target: Path) -> None:
    root = target.resolve()
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            for name in bundle.namelist():
                if root not in (root / name).resolve().parents and (root / name).resolve() != root:
                    raise AppError("bad_archive")
            bundle.extractall(root)
    else:
        with tarfile.open(archive) as bundle:
            bundle.extractall(root, filter="data")


class Engines:
    def __init__(self, paths: Paths, downloads: Downloads, scan, preferred):
        self._root = paths.engines
        self._cache = paths.downloads
        self._downloads = downloads
        self._scan = scan
        self._preferred = preferred
        self._state_file = paths.engines / "state.json"
        downloads.on_complete("engine", self._finish)

    # state.json remembers which builds work here: {"llama/b1/cuda12": {"ok": true, "device": null}}
    def _state(self) -> dict:
        try:
            return json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _remember(self, key: str, value: dict) -> None:
        self._state_file.write_text(json.dumps({**self._state(), key: value}, indent=1), encoding="utf-8")

    def _key(self, kind: str, variant: str) -> str:
        return f"{kind}/{manifest()[kind]['version']}/{variant}"

    def _folder(self, kind: str, variant: str) -> Path:
        return self._root / f"{kind}-{manifest()[kind]['version']}-{variant}"

    def _binary(self, folder: Path, kind: str) -> Path | None:
        name = BINARIES[kind] + (".exe" if sys.platform == "win32" else "")
        return next(iter(folder.rglob(name)), None) if folder.exists() else None

    def _candidates(self, kind: str) -> list[str]:
        state = self._state()
        order = variant_order(kind, self._scan(), self._preferred())
        return [v for v in order if state.get(self._key(kind, v), {}).get("ok", True)]

    def current(self, kind: str) -> dict | None:
        """The installed build to use: {variant, binary, device}."""
        state = self._state()
        for variant in self._candidates(kind):
            known = state.get(self._key(kind, variant), {})
            binary = self._binary(self._folder(kind, variant), kind)
            if known.get("ok") and binary:
                return {"variant": variant, "binary": binary, "device": known.get("device"),
                        "version": manifest()[kind]["version"]}
        return None

    def status(self, kind: str) -> dict:
        current = self.current(kind)
        candidates = self._candidates(kind)
        wanted = candidates[0] if candidates else None
        size = sum(file["size"] for file in self._build(kind, wanted)) if wanted else 0
        return {"installed": bool(current), "variant": current["variant"] if current else None,
                "version": manifest()[kind]["version"], "wanted": wanted, "size": size,
                "supported": bool(candidates)}

    def _build(self, kind: str, variant: str) -> list[dict]:
        return manifest()[kind]["builds"][self._scan().platform_key][variant]

    def install(self, kind: str) -> dict | None:
        """Queue the best build. Returns None when it is already installed."""
        candidates = self._candidates(kind)
        if not candidates:
            raise AppError("engine_unsupported")
        variant = candidates[0]
        current = self.current(kind)
        if current and current["variant"] == variant:
            return None
        files = [{"url": item["url"], "size": item["size"], "sha256": item["sha256"],
                  "path": str(self._cache / item["name"])} for item in self._build(kind, variant)]
        return self._downloads.add("engine", f"{kind} · {variant}", files, {"kind": kind, "variant": variant})

    def installing(self, kind: str) -> bool:
        return any(job["kind"] == "engine" and job["payload"].get("kind") == kind and job["status"] in ACTIVE
                   for job in self._downloads.all())

    def retry_all(self) -> None:
        """Forget which builds failed, for example after a driver update."""
        kept = {key: value for key, value in self._state().items() if value.get("ok")}
        self._state_file.write_text(json.dumps(kept, indent=1), encoding="utf-8")

    async def _finish(self, payload: dict) -> None:
        kind, variant = payload["kind"], payload["variant"]
        result = await asyncio.to_thread(self._unpack_and_probe, kind, variant, payload["files"])
        self._remember(self._key(kind, variant), result)
        if not result["ok"]:
            log.warning("%s %s does not work here: %s", kind, variant, result["reason"])
            self.install(kind)

    def _unpack_and_probe(self, kind: str, variant: str, files: list[dict]) -> dict:
        folder = self._folder(kind, variant)
        fresh = folder.with_name(folder.name + ".new")
        shutil.rmtree(fresh, ignore_errors=True)
        fresh.mkdir(parents=True)
        for file in files:
            extract(Path(file["path"]), fresh)
        binary = self._binary(fresh, kind)
        if not binary:
            raise AppError("bad_archive")
        self._join_libraries(fresh, binary)
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)
        result = self._probe(kind, variant, self._binary(folder, kind))
        for file in files:
            Path(file["path"]).unlink(missing_ok=True)
        if not result["ok"]:
            shutil.rmtree(folder, ignore_errors=True)
        return result

    @staticmethod
    def _join_libraries(folder: Path, binary: Path) -> None:
        """The CUDA runtime comes in a second archive; put it next to the program."""
        if sys.platform != "win32":
            binary.chmod(0o755)
        for library in [p for p in folder.rglob("*") if p.is_file() and re.search(r"\.(dll|so[\d.]*)$", p.name)]:
            if library.parent != binary.parent and not (binary.parent / library.name).exists():
                library.rename(binary.parent / library.name)

    @staticmethod
    def _probe(kind: str, variant: str, binary: Path) -> dict:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            done = subprocess.run([str(binary), PROBES[kind]], capture_output=True, timeout=60,
                                  cwd=binary.parent, creationflags=flags, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"ok": False, "reason": repr(error)}
        output = (done.stdout + done.stderr).decode("utf-8", "replace")
        if done.returncode != 0:
            return {"ok": False, "reason": f"exit code {done.returncode}"}
        if kind == "llama" and variant != "cpu" and not re.search(r"^\s*\w+\d*: .+MiB", output, re.M):
            return {"ok": False, "reason": "no graphics card found by this build"}
        return {"ok": True, "device": pick_device(output)}
