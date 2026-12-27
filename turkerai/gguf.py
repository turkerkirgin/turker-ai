"""Read the header of GGUF model files, from disk or from the first bytes of a download."""

import struct
from pathlib import Path

MAGIC = b"GGUF"
HEADER_BYTES = 512 * 1024
_SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_STRING, _ARRAY = 8, 9


class _Truncated(Exception):
    pass


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, size: int) -> bytes:
        end = self.offset + size
        if size < 0 or end > len(self.data):
            raise _Truncated
        chunk = self.data[self.offset:end]
        self.offset = end
        return chunk

    def scalar(self, code: str):
        return struct.unpack("<" + code, self.take(struct.calcsize("<" + code)))[0]

    def string(self) -> str:
        return self.take(self.scalar("Q")).decode("utf-8", "replace")

    def value(self, kind: int):
        if kind == _STRING:
            return self.string()
        if kind == _ARRAY:
            item, count = self.scalar("I"), self.scalar("Q")
            if count > len(self.data):
                raise _Truncated
            return [self.value(item) for _ in range(count)]
        if kind not in _SCALARS:
            raise _Truncated
        return self.scalar(_SCALARS[kind])


def parse_header(data: bytes) -> dict:
    """Metadata found in `data`. A cut-off header gives the keys read so far.

    Model dimensions come before the tokenizer's long word lists, so the first few hundred
    kilobytes are enough.
    """
    if data[:4] != MAGIC:
        raise ValueError("not a GGUF file")
    reader = _Reader(data)
    reader.take(8)
    found = {}
    try:
        reader.scalar("Q")
        for _ in range(reader.scalar("Q")):
            key = reader.string()
            found[key] = reader.value(reader.scalar("I"))
    except _Truncated:
        pass
    return found


def read_file(path: Path) -> dict:
    with open(path, "rb") as file:
        return parse_header(file.read(HEADER_BYTES))


def _max(value) -> int:
    if isinstance(value, list):
        return max((int(item) for item in value), default=0)
    return int(value or 0)


def summarize(meta: dict) -> dict:
    """The few numbers that the memory estimate and the interface need."""
    arch = meta.get("general.architecture", "")

    def field(name, default=0):
        return meta.get(f"{arch}.{name}", default)

    heads = _max(field("attention.head_count")) or 1
    embedding = _max(field("embedding_length"))
    key_length = _max(field("attention.key_length")) or embedding // heads
    layers = _max(field("block_count"))
    pattern = field("attention.sliding_window_pattern", None)
    window = _max(field("attention.sliding_window"))
    return {
        "arch": arch,
        "layers": layers,
        "context": _max(field("context_length")),
        "kv_heads": _max(field("attention.head_count_kv")) or heads,
        "key_length": key_length,
        "value_length": _max(field("attention.value_length")) or key_length,
        "window": window,
        "window_layers": _window_layers(pattern, window, layers),
        "full_interval": _max(field("full_attention_interval")),
        "experts": _max(field("expert_count")),
        "size_label": str(meta.get("general.size_label", "")),
    }


def _window_layers(pattern, window: int, layers: int) -> int:
    if not window:
        return 0
    if isinstance(pattern, list):
        return sum(1 for item in pattern if item)
    return layers // 2
