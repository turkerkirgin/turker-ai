"""Find out what this computer can run: processor, memory, graphics cards, disk."""

import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import psutil

GIB = 1024 ** 3
MIB = 1024 ** 2
INTEGRATED = re.compile(
    r"intel.*(iris|uhd|hd graphics)|intel(\(r\))?( arc\(tm\))? graphics|arc\(tm\) 1\d0[vt]"
    r"|radeon(\(tm\))? (\d{3}m )?graphics|radeon(\(tm\))? \d{3}m\b|vega \d+ graphics", re.I)
VIRTUAL = re.compile(r"virtual|remote|basic display|basic render|parsec|citrix|vmware|displaylink|idd", re.I)
CACHE_SECONDS = 30


@dataclass(frozen=True)
class Gpu:
    name: str
    vendor: str
    memory: int            # bytes of video memory (shared memory for integrated chips)
    free: int | None = None
    driver: str = ""
    integrated: bool = False


@dataclass(frozen=True)
class Hardware:
    system: str
    arch: str
    cpu: str
    cores: int
    threads: int
    ram: int
    ram_free: int
    disk_free: int
    gpus: tuple[Gpu, ...] = field(default=())

    @property
    def platform_key(self) -> str:
        return f"{self.system}-{self.arch}"

    @property
    def unified(self) -> bool:
        return self.system == "macos" and self.arch == "arm64"

    @property
    def best_gpu(self) -> Gpu | None:
        dedicated = [gpu for gpu in self.gpus if not gpu.integrated]
        return max(dedicated, key=lambda gpu: gpu.memory, default=None)

    def as_dict(self) -> dict:
        best = self.best_gpu
        return {**asdict(self), "unified": self.unified, "best_gpu": asdict(best) if best else None}


def _run(command: list[str], timeout: float = 6) -> str:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def parse_nvidia_smi(text: str) -> list[Gpu]:
    gpus = []
    for line in text.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 4 or not parts[1].isdigit():
            continue
        free = int(parts[2]) * MIB if parts[2].isdigit() else None
        gpus.append(Gpu(parts[0], "nvidia", int(parts[1]) * MIB, free, parts[3]))
    return gpus


def _nvidia_gpus() -> list[Gpu]:
    return parse_nvidia_smi(_run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version",
                                  "--format=csv,noheader,nounits"]))


def _vendor(name: str) -> str:
    lowered = name.lower()
    for vendor, marks in {"nvidia": ("nvidia", "geforce", "quadro"), "amd": ("amd", "radeon"),
                          "intel": ("intel",)}.items():
        if any(mark in lowered for mark in marks):
            return vendor
    return "other"


def _registry_gpus() -> list[Gpu]:
    """Read display adapters from the registry: unlike WMI it reports more than 4 GB correctly."""
    import winreg
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    found = {}
    for index in range(32):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{base}\{index:04d}") as key:
                name = winreg.QueryValueEx(key, "DriverDesc")[0]
                memory = _registry_memory(winreg, key)
        except OSError:
            continue
        if not VIRTUAL.search(name):
            found[name] = Gpu(name, _vendor(name), memory, integrated=bool(INTEGRATED.search(name)))
    return list(found.values())


def _registry_memory(winreg, key) -> int:
    for value_name in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
        try:
            value = winreg.QueryValueEx(key, value_name)[0]
        except OSError:
            continue
        return int.from_bytes(value, "little") if isinstance(value, bytes) else int(value)
    return 0


def _linux_gpus() -> list[Gpu]:
    gpus = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        total = card / "device" / "mem_info_vram_total"
        if not total.exists():
            continue
        try:
            memory = int(total.read_text())
            used = int((card / "device" / "mem_info_vram_used").read_text())
        except (OSError, ValueError):
            continue
        gpus.append(Gpu("AMD Radeon", "amd", memory, memory - used, integrated=memory < 2 * GIB))
    return gpus


def _mac_gpus(ram: int, cpu: str) -> list[Gpu]:
    # macOS lets the GPU use roughly 70% of unified memory by default
    return [Gpu(f"{cpu} GPU", "apple", int(ram * 0.7))]


def _gpus(system: str, arch: str, ram: int, cpu: str) -> tuple[Gpu, ...]:
    if system == "macos":
        return tuple(_mac_gpus(ram, cpu)) if arch == "arm64" else ()
    nvidia = _nvidia_gpus()
    others = _registry_gpus() if system == "windows" else _linux_gpus()
    return tuple(nvidia + [gpu for gpu in others if not (nvidia and gpu.vendor == "nvidia")])


def _cpu_name(system: str) -> str:
    if system == "windows":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return " ".join(winreg.QueryValueEx(key, "ProcessorNameString")[0].split())
        except OSError:
            return platform.processor()
    if system == "macos":
        return _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or "Apple"
    try:
        match = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
    except OSError:
        match = None
    return match[1].strip() if match else platform.machine()


def _existing_parent(path: Path) -> Path:
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def disk_free(path: Path) -> int:
    try:
        return shutil.disk_usage(_existing_parent(path)).free
    except OSError:
        return 0   # for example a drive that is unplugged


_cache: dict[str, tuple[float, Hardware]] = {}
_refreshing = threading.Lock()


def scan(models_dir: Path, refresh: bool = False) -> Hardware:
    cached = _cache.get(str(models_dir))
    if cached and not refresh:
        if time.monotonic() - cached[0] > CACHE_SECONDS and not _refreshing.locked():
            threading.Thread(target=_refresh, args=(models_dir,), daemon=True).start()
        return cached[1]
    return _scan_now(models_dir)


def _refresh(models_dir: Path) -> None:
    """Asking the graphics driver may take seconds, so answers never wait for it."""
    if _refreshing.acquire(blocking=False):
        try:
            _scan_now(models_dir)
        finally:
            _refreshing.release()


def _scan_now(models_dir: Path) -> Hardware:
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    memory = psutil.virtual_memory()
    cpu = _cpu_name(system)
    result = Hardware(
        system=system, arch=arch, cpu=cpu,
        cores=psutil.cpu_count(logical=False) or os.cpu_count() or 1, threads=os.cpu_count() or 1,
        ram=memory.total, ram_free=memory.available, disk_free=disk_free(models_dir),
        gpus=_gpus(system, arch, memory.total, cpu))
    _cache[str(models_dir)] = (time.monotonic(), result)
    return result
