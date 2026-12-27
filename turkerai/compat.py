"""Will this model run here, and how fast? Estimates, refined by real measurements.

Memory = weights + conversation cache (KV) + vision part + working buffers.
Speed  = how quickly memory can be read, because every word reads all active weights once.
"""

import re

from .hardware import GIB, MIB, Hardware

BUFFER = 700 * MIB               # compute buffers of the engine
GPU_RESERVE = 500 * MIB          # what the desktop itself usually holds
SYSTEM_RESERVE = 3 * GIB         # memory the operating system and browser need
DEFAULT_CONTEXT = 8192
CONTEXT_STEPS = (4096, 8192, 16384, 32768, 65536)
MOE_ACTIVE_SHARE = 0.18          # part of a mixture-of-experts model read per word
CPU_BANDWIDTH = 28               # GB/s that laptops and desktops reach in practice
APPLE_BANDWIDTH = {"ultra": 700, "max": 380, "pro": 200}
GPU_BANDWIDTH = (                # GB/s, from the vendors' specifications
    (r"5090", 1792), (r"5080.*laptop", 896), (r"5080", 960), (r"5070 ti", 896), (r"5070", 672),
    (r"5060", 448), (r"4090.*laptop", 576), (r"4090", 1008), (r"4080.*laptop", 432), (r"4080", 736),
    (r"4070 ti super", 672), (r"4070.*laptop", 256), (r"4070", 504), (r"4060 ti", 288), (r"4060.*laptop", 256),
    (r"4060", 272), (r"4050", 192), (r"3090", 936), (r"3080", 760), (r"3070", 448), (r"3060 ti", 448),
    (r"3060", 360), (r"3050", 224), (r"2080", 448), (r"2070", 448), (r"2060", 336), (r"1660", 192),
    (r"1080", 320), (r"1070", 256), (r"1060", 192), (r"1050", 112), (r"9070", 640), (r"7900", 800),
    (r"7800", 624), (r"7700", 432), (r"7600", 288), (r"6900|6800", 512), (r"6700", 384), (r"6600", 224),
    (r"b580", 456), (r"a770", 560), (r"a750", 512),
)
LEVELS = ("great", "good", "slow", "no")


def kv_bytes(info: dict, context: int) -> int:
    """Size of the conversation cache at 16-bit precision."""
    layers = info.get("layers") or 0
    if not layers:
        return int(context * 0.12 * MIB)  # unknown shape: typical 8B model
    per_token = 2 * info["kv_heads"] * (info["key_length"] + info["value_length"])
    if info.get("full_interval"):
        return per_token * context * max(1, layers // info["full_interval"])
    windowed = min(info.get("window_layers", 0), layers)
    window = min(context, (info.get("window") or 0) + 512)
    return per_token * (context * (layers - windowed) + window * windowed)


def gpu_budget(hardware: Hardware) -> int:
    gpu = hardware.best_gpu
    return max(0, gpu.memory - GPU_RESERVE) if gpu else 0


def ram_budget(hardware: Hardware) -> int:
    return max(0, hardware.ram - SYSTEM_RESERVE)


def _gpu_bandwidth(hardware: Hardware) -> float:
    gpu = hardware.best_gpu
    if gpu.vendor == "apple":
        lowered = gpu.name.lower()
        return next((speed for mark, speed in APPLE_BANDWIDTH.items() if mark in lowered), 110)
    for pattern, speed in GPU_BANDWIDTH:
        if re.search(pattern, gpu.name, re.I):
            return speed
    return 200 if gpu.memory < 12 * GIB else 400


def _speed(size: int, share_on_gpu: float, info: dict, hardware: Hardware) -> float:
    active = size * (MOE_ACTIVE_SHARE if (info.get("experts") or 0) > 1 else 1)
    seconds = 0.004
    if share_on_gpu > 0:
        seconds += active * share_on_gpu / (_gpu_bandwidth(hardware) * 1e9 * 0.8)
    if share_on_gpu < 1:
        seconds += active * (1 - share_on_gpu) / (CPU_BANDWIDTH * 1e9 * 0.8)
    return 1 / seconds


def _level(share: float, speed: float) -> str:
    if share >= 1 and speed >= 15:
        return "great"
    return "good" if speed >= 8 else "slow"


def estimate(size: int, info: dict, hardware: Hardware, context: int = DEFAULT_CONTEXT,
             vision_size: int = 0) -> dict:
    """Fit and speed of a model file of `size` bytes."""
    if info.get("context"):
        context = min(context, info["context"])
    extra = kv_bytes(info, context) + BUFFER + vision_size
    needed = size + extra
    video, memory = gpu_budget(hardware), ram_budget(hardware)
    total = memory if hardware.unified else video + memory
    base = {"needed": needed, "context": context}
    if needed > total:
        return {**base, "level": "no", "place": "none", "gpu_share": 0.0, "speed": 0}
    share = min(1.0, max(0.0, (video - extra) / size)) if video else 0.0
    speed = _speed(size, share, info, hardware)
    place = "gpu" if share >= 1 else "split" if share > 0.05 else "cpu"
    return {**base, "level": _level(share, speed), "place": place,
            "gpu_share": round(share, 2), "speed": round(speed, 1)}


def best_context(size: int, info: dict, hardware: Hardware, vision_size: int = 0) -> int:
    """Largest context that does not push the model to a slower placement."""
    first = estimate(size, info, hardware, CONTEXT_STEPS[0], vision_size)
    best = CONTEXT_STEPS[0]
    for step in CONTEXT_STEPS[1:]:
        result = estimate(size, info, hardware, step, vision_size)
        same_share = result["gpu_share"] >= first["gpu_share"] - 0.08
        if result["level"] == "no" or not same_share or step > (info.get("context") or step):
            break
        best = step
    return min(best, info.get("context") or best)


def choose_file(files: list[dict], info: dict, hardware: Hardware, vision_size: int = 0) -> dict | None:
    """Best quantization for this computer: quality first among the ones that run well."""
    order = {level: rank for rank, level in enumerate(LEVELS)}
    ranked = []
    for file in files:
        fit = estimate(file["size"], info, hardware, vision_size=vision_size)
        if fit["level"] != "no":
            ranked.append((order[fit["level"]], quality_rank(file["quant"]), file["size"], file))
    return min(ranked, key=lambda item: item[:3])[3] if ranked else None


# Order of preference: Q4_K_M is the usual balance point; above Q6 the gain is hardly visible.
_QUALITY = ("Q5_K_M", "Q4_K_M", "Q4_K_XL", "MXFP4", "Q6_K", "Q4_K_S", "Q5_K_S", "Q4_0", "Q8_0", "IQ4_XS",
            "Q3_K_XL", "Q3_K_M", "IQ3_XXS", "Q3_K_S", "Q2_K_XL", "Q2_K", "IQ2_M")


def quality_rank(quant: str) -> int:
    plain = quant.upper().removeprefix("UD-")
    return _QUALITY.index(plain) if plain in _QUALITY else len(_QUALITY)
