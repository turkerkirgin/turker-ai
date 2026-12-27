"""Reading files and searching in them."""

import io
import zipfile

import pytest
from openpyxl import Workbook
from PIL import Image

from turkerai import documents
from turkerai.errors import AppError
from turkerai.knowledge import Knowledge


def office(**parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name.replace("__", "/") + ".xml", text)
    return buffer.getvalue()


def docx(*paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    return office(word__document=f'<w:document xmlns:w="w">{body}</w:document>')


def pdf(text):
    stream = f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode()
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, item)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)


def test_word_powerpoint_excel_and_pdf_are_read():
    slide = '<a:x xmlns:a="a"><a:p><a:t>Slayt {}</a:t></a:p></a:x>'
    sheet, buffer = Workbook(), io.BytesIO()
    sheet.active.append(["Ürün", 12])
    sheet.save(buffer)
    assert documents.extract_text("a.docx", docx("Bir", "İki")) == "Bir\nİki"
    deck = office(ppt__slides__slide10=slide.format(10), ppt__slides__slide2=slide.format(2))
    assert documents.extract_text("a.pptx", deck) == "[1]\nSlayt 2\n\n[2]\nSlayt 10"
    assert "Ürün | 12" in documents.extract_text("a.xlsx", buffer.getvalue())
    assert "Merhaba" in documents.extract_text("a.pdf", pdf("Merhaba"))


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1254"])
def test_turkish_text_is_read_in_every_common_encoding(encoding):
    assert documents.extract_text("a.txt", "Çiğ köfte, ılık şalgam".encode(encoding)) == "Çiğ köfte, ılık şalgam"


@pytest.mark.parametrize(("name", "data", "code"), [
    ("a.exe", b"MZ\x00", "file_type"), ("a.bin", bytes(range(32)) * 20, "file_type"), ("a.txt", b"  ", "file_empty"),
    ("a.docx", b"bozuk", "file_broken"), ("a.pdf", b"%PDF-1.4 bozuk", "file_broken"), ("a.pdf", pdf(""), "file_scanned")])
def test_unreadable_files_have_a_reason(name, data, code):
    with pytest.raises(AppError) as error:
        documents.extract_text(name, data)
    assert error.value.code == code


def test_xml_that_defines_entities_is_refused():
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><w:document xmlns:w="w"><w:p><w:t>&a;</w:t></w:p></w:document>'
    with pytest.raises(AppError):
        documents.extract_text("a.docx", office(word__document=bomb))


def test_huge_archives_are_refused(monkeypatch):
    monkeypatch.setattr(documents, "MAX_UNPACKED", 100)
    with pytest.raises(AppError) as error:
        documents.extract_text("a.docx", docx("x" * 500))
    assert error.value.code == "file_too_big"


def test_separate_process_returns_text_errors_and_stops_in_time(tmp_path, monkeypatch):
    file = tmp_path / "ğ.txt"
    file.write_text("merhaba", encoding="utf-8")
    assert documents.extract_isolated("ğ.txt", file) == "merhaba"
    with pytest.raises(AppError):
        documents.extract_isolated("a.docx", file)
    monkeypatch.setattr(documents, "TIME_LIMIT", 0)
    with pytest.raises(AppError) as error:
        documents.extract_isolated("ğ.txt", file)
    assert error.value.code == "file_timeout"


def test_passages_cover_the_whole_text():
    text = "".join(f"Cümle {number}. " for number in range(1000))
    parts = documents.split_text(text)
    assert all(len(part) <= 1400 for part in parts)
    assert all(any(f"Cümle {number}." in part for part in parts) for number in range(1000))


class Vectors:
    async def embeddings(self, _model, texts):
        return [[1.0, 0.0] if "yağ" in text or "bakım" in text else [0.0, 1.0] for text in texts]


@pytest.fixture
def read_here(monkeypatch):
    monkeypatch.setattr(documents, "extract_isolated", lambda name, path: documents.extract_text(name, path.read_bytes()))


async def test_word_search_finds_turkish_suffixes(db, paths, read_here):
    knowledge = Knowledge(db, paths, None, lambda: None)
    file = await knowledge.add("a.txt", "Faturanın son ödeme tarihi 5 Ocak.".encode(), None)
    await knowledge.add("b.txt", "Bahçede güller açtı.".encode(), None)
    hits = await knowledge.search("FATURA ne zaman?", document_ids=[file["id"]])
    assert [hit["name"] for hit in hits] == ["a.txt"]
    assert await knowledge.search("fatura", project_id="yok") == []


async def test_meaning_search_finds_other_words(db, paths, read_here):
    knowledge = Knowledge(db, paths, Vectors(), lambda: "model")
    ids = [(await knowledge.add(name, text.encode(), None))["id"] for name, text in
           (("a.txt", "Motor yağı 500 saatte değişir."), ("b.txt", "Koltuk rengi siyahtır."))]
    await knowledge._indexing
    hits = await knowledge.search("bakım aralığı", document_ids=ids)
    assert hits[0]["name"] == "a.txt"
    await knowledge.close()


async def test_failed_vectors_leave_word_search_working(db, paths, read_here):
    knowledge = Knowledge(db, paths, None, lambda: "model")
    file = await knowledge.add("a.txt", "Motor yağı".encode(), None)
    await knowledge._indexing
    db.run("UPDATE chunks SET embedding=?", (b"\0" * 8,))
    assert len(await knowledge.search("motor", document_ids=[file["id"]])) == 1


async def test_photos_lose_their_metadata_and_are_shrunk(db, paths):
    picture, buffer = Image.new("RGB", (4000, 2000)), io.BytesIO()
    details = Image.Exif()
    details[0x010F] = "GizliKamera"
    picture.save(buffer, "JPEG", exif=details)
    knowledge = Knowledge(db, paths, None, lambda: None)
    row = knowledge.get((await knowledge.add("foto.jpg", buffer.getvalue(), None))["id"])
    with Image.open(knowledge.path_of(row)) as saved:
        assert saved.size == (1600, 800) and not saved.getexif()
    knowledge.remove(row["id"])
    assert not knowledge.path_of(row).exists()


async def test_bad_files_leave_nothing_behind(db, paths, read_here):
    knowledge = Knowledge(db, paths, None, lambda: None)
    for name, data, project in (("a.png", b"degil", None), ("a.exe", b"MZ", None), ("a.png", b"x", "proje")):
        with pytest.raises(AppError):
            await knowledge.add(name, data, project)
    assert list(paths.uploads.iterdir()) == []
