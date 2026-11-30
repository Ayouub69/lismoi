import asyncio
from pathlib import Path

import pymupdf
import pytest

from app.extract import ExtractionError, extract_from_file, extract_from_text


def make_pdf(path: Path, pages: list[str]) -> None:
    doc = pymupdf.open()
    for content in pages:
        page = doc.new_page()
        page.insert_text((72, 72), content, fontsize=12)
    doc.save(str(path))
    doc.close()


def test_pdf_with_text_layer(tmp_path):
    pdf = tmp_path / "rapport.pdf"
    make_pdf(pdf, ["Premiere page du rapport annuel.", "Seconde page avec des chiffres : 42."])
    result = asyncio.run(extract_from_file(pdf, "rapport.pdf", llm=None))
    assert result.method == "pdf-texte"
    assert "Premiere page" in result.text and "42" in result.text
    assert result.title == "rapport"


def test_scanned_pdf_without_llm_raises(tmp_path):
    pdf = tmp_path / "scan.pdf"
    make_pdf(pdf, ["", ""])
    with pytest.raises(ExtractionError):
        asyncio.run(extract_from_file(pdf, "scan.pdf", llm=None))


def test_scanned_pdf_uses_llm_batches(tmp_path):
    pdf = tmp_path / "scan.pdf"
    make_pdf(pdf, [""] * 10)

    class FakeLLM:
        available = True
        calls = 0

        async def ocr_pdf(self, data: bytes) -> str:
            self.calls += 1
            assert data.startswith(b"%PDF")
            return f"Texte du lot {self.calls}."

    llm = FakeLLM()
    result = asyncio.run(extract_from_file(pdf, "scan.pdf", llm=llm))
    assert llm.calls == 2
    assert result.method == "pdf-ocr"
    assert "lot 1" in result.text and "lot 2" in result.text


def test_image_requires_llm(tmp_path):
    from PIL import Image

    img = tmp_path / "capture.png"
    Image.new("RGB", (50, 50), "white").save(img)
    with pytest.raises(ExtractionError):
        asyncio.run(extract_from_file(img, "capture.png", llm=None))


def test_plain_text_and_docx(tmp_path):
    txt = tmp_path / "notes.txt"
    txt.write_text("Bonjour\nmonde.", encoding="utf-8")
    result = asyncio.run(extract_from_file(txt, "notes.txt", llm=None))
    assert result.text == "Bonjour monde."

    import docx

    document = docx.Document()
    document.add_paragraph("Paragraphe Word.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Montant"
    table.rows[0].cells[1].text = "100 euros"
    word = tmp_path / "lettre.docx"
    document.save(str(word))
    result = asyncio.run(extract_from_file(word, "lettre.docx", llm=None))
    assert "Paragraphe Word." in result.text and "Montant. 100 euros." in result.text


def test_extract_from_text_builds_title():
    result = extract_from_text("Ordre du jour\n\nPoint un.")
    assert result.title == "Ordre du jour"
    assert result.text == "Ordre du jour\n\nPoint un."


def test_mixed_pdf_ocr_only_scanned_pages(tmp_path):
    pdf = tmp_path / "mixte.pdf"
    make_pdf(pdf, ["Page avec du texte lisible ici.", "", "", "Derniere page avec texte."])

    class FakeLLM:
        available = True
        received: list[int] = []

        async def ocr_pdf(self, data: bytes) -> str:
            import pymupdf

            with pymupdf.open(stream=data, filetype="pdf") as doc:
                self.received.append(doc.page_count)
            return "Texte OCR des pages scannees."

    llm = FakeLLM()
    result = asyncio.run(extract_from_file(pdf, "mixte.pdf", llm=llm))
    assert llm.received == [2]
    assert result.method == "pdf-mixte"
    assert result.text.index("Page avec du texte") < result.text.index("Texte OCR") < result.text.index("Derniere page")


def test_scanned_batches_grouping():
    from app.extract import _scanned_batches

    assert _scanned_batches([False, True, True, False, True], 8) == [[1, 2], [4]]
    assert _scanned_batches([True] * 10, 4) == [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9]]
    assert _scanned_batches([False, False], 8) == []
