"""Extract text from uploaded files.

Parsing runs in a separate process with a time limit: a broken or hostile file can then
neither freeze nor crash the app.
"""

import io
import multiprocessing
import re
import zipfile
from pathlib import Path

from .errors import AppError

MAX_FILE = 100 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
MAX_CHARS = 4_000_000
MAX_ROWS = 20_000
TIME_LIMIT = 90
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
OFFICE_TYPES = {".docx", ".pptx", ".xlsx"}
BINARY_START = (b"MZ", b"\x7fELF", b"PK\x03\x04", b"%PDF", b"\x89PNG", b"\xff\xd8\xff", b"GGUF")


def kind_of(name: str) -> str:
    suffix = Path(name).suffix.lower()
    if suffix in IMAGE_TYPES:
        return "image"
    if suffix == ".pdf":
        return "pdf"
    return "office" if suffix in OFFICE_TYPES else "text"


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise AppError("file_encrypted")
    pages, total = [], 0
    for number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"[{number}]\n{text}")
            total += len(text)
        if total > MAX_CHARS:
            break
    if not pages:
        raise AppError("file_scanned")  # only pictures of pages, no text layer
    return "\n\n".join(pages)


def _open_office(data: bytes) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(io.BytesIO(data))
    if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
        raise AppError("file_too_big")
    return archive


def _xml_text(xml: bytes, paragraph: str, text: str, breaks: tuple[str, ...] = ()) -> str:
    from defusedxml.ElementTree import fromstring
    lines = []
    for block in fromstring(xml).iter():
        if not block.tag.endswith("}" + paragraph):
            continue
        parts = []
        for node in block.iter():
            name = node.tag.rsplit("}", 1)[-1]
            if name == text:
                parts.append(node.text or "")
            elif name in breaks:
                parts.append("\t" if name == "tab" else "\n")
        lines.append("".join(parts))
    return "\n".join(lines)


def _docx(data: bytes) -> str:
    with _open_office(data) as archive:
        return _xml_text(archive.read("word/document.xml"), "p", "t", ("tab", "br"))


def _pptx(data: bytes) -> str:
    with _open_office(data) as archive:
        slides = [name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)]
        slides.sort(key=lambda name: int(re.search(r"\d+", name)[0]))
        return "\n\n".join(f"[{number}]\n" + _xml_text(archive.read(name), "p", "t")
                           for number, name in enumerate(slides, 1))


def _xlsx(data: bytes) -> str:
    from openpyxl import load_workbook
    _open_office(data).close()
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    lines, rows = [], 0
    for sheet in book.worksheets:
        lines.append(f"# {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if value is None else str(value) for value in row]
            if any(cells):
                lines.append(" | ".join(cells).rstrip(" |"))
                rows += 1
            if rows >= MAX_ROWS:
                lines.append("…")
                return "\n".join(lines)
    return "\n".join(lines)


def _plain(data: bytes) -> str:
    if data.startswith(BINARY_START):
        raise AppError("file_type")
    for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1254"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if text.count("\x00") or sum(ch < " " and ch not in "\n\r\t\f\x1b" for ch in text[:4000]) > 20:
            raise AppError("file_type")
        return text
    raise AppError("file_type")


def extract_text(name: str, data: bytes) -> str:
    """Text of a file. Raises AppError with a readable reason."""
    readers = {".pdf": _pdf, ".docx": _docx, ".pptx": _pptx, ".xlsx": _xlsx}
    reader = readers.get(Path(name).suffix.lower(), _plain)
    try:
        text = reader(data)
    except AppError:
        raise
    except Exception as error:
        raise AppError("file_broken") from error
    text = text.replace("\r\n", "\n").replace("\x00", "").strip()
    if not text:
        raise AppError("file_empty")
    return text[:MAX_CHARS]


def _child(name: str, path: str, pipe) -> None:
    try:
        pipe.send(("ok", extract_text(name, Path(path).read_bytes())))
    except AppError as error:
        pipe.send(("error", error.code))
    except BaseException:
        pipe.send(("error", "file_broken"))
    finally:
        pipe.close()


def extract_isolated(name: str, path: Path) -> str:
    """extract_text in a child process that is killed when it takes too long."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    worker = context.Process(target=_child, args=(name, str(path), sender), daemon=True)
    worker.start()
    sender.close()
    try:
        if not receiver.poll(TIME_LIMIT):
            raise AppError("file_timeout")
        state, value = receiver.recv()
    except EOFError as error:
        raise AppError("file_broken") from error
    finally:
        if worker.is_alive():
            worker.join(1)
            worker.kill()
        receiver.close()
    if state == "error":
        raise AppError(value)
    return value


def split_text(text: str, size: int = 1400, overlap: int = 200) -> list[str]:
    """Overlapping passages that end at a paragraph, sentence or word boundary when possible."""
    chunks, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            window = text[start + size // 2:end]
            for mark in ("\n\n", "\n", ". ", " "):
                position = window.rfind(mark)
                if position >= 0:
                    end = start + size // 2 + position + len(mark)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
