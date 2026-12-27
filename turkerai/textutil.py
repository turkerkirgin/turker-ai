"""Text helpers shared by search, titles and document indexing."""

import re
import unicodedata

_TURKISH_I = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


def fold(text: str) -> str:
    """Case- and accent-insensitive form that also merges the Turkish I/ı/İ/i letters.

    Default lowercase rules map "I" to "i" and "İ" to "i̇", so "ISPARTA", "ısparta" and
    "Isparta" would not match each other without this.
    """
    lowered = text.translate(_TURKISH_I).lower()
    decomposed = unicodedata.normalize("NFKD", lowered)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def shorten(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def safe_filename(name: str, fallback: str = "file") -> str:
    """File name without path parts or characters that Windows rejects."""
    base = re.split(r"[\\/]", name)[-1]
    cleaned = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base).strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", cleaned):
        cleaned = "_" + cleaned
    return cleaned[:150] or fallback


def is_looping(text: str, max_period: int = 160, repeats: int = 6) -> bool:
    """True when the text ends in the same passage repeated over and over.

    Small quantized models sometimes never stop; this cuts them off. Short periods need
    more repeats so that table rules ("-----") and code indentation are not caught.
    """
    tail = text[-max_period * repeats:]
    for period in range(1, max_period + 1):
        needed = max(repeats, 120 // period + 1)
        size = period * needed
        if size > len(tail):
            continue
        unit = tail[-period:]
        if len(set(unit)) > 3 and tail[-size:] == unit * needed:
            return True
    return False
