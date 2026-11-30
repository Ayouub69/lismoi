"""Extraction du texte des sources acceptees : PDF, images, Word, texte, pages web."""

from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import dataclass
from pathlib import Path

import httpx

from .textprep import make_title, normalize_text

log = logging.getLogger("lismoi.extract")

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
PDF_LIKE_EXTENSIONS = {".pdf", ".epub", ".xps", ".mobi", ".fb2", ".cbz"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".rtf"}
HTML_EXTENSIONS = {".html", ".htm"}
WORD_EXTENSIONS = {".docx"}

SUPPORTED_EXTENSIONS = (
    IMAGE_EXTENSIONS | PDF_LIKE_EXTENSIONS | TEXT_EXTENSIONS | HTML_EXTENSIONS | WORD_EXTENSIONS
)

# Une page avec moins de caracteres que ce seuil est consideree comme scannee (image sans texte).
SCANNED_PAGE_CHARS = 25
OCR_PAGES_PER_BATCH = 8


class ExtractionError(Exception):
    """Erreur lisible par l'utilisateur."""


@dataclass
class Extracted:
    text: str
    title: str
    method: str


def _read_text_file(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _pdf_pages_text(path: Path) -> tuple[list[str], int]:
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        pages = [page.get_text("text") for page in doc]
    return pages, len(pages)


def _pdf_subset(path: Path, page_numbers: list[int]) -> bytes:
    """Extrait les pages demandees (indices 0-based) dans un nouveau PDF (octets)."""
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        sub = pymupdf.open()
        for number in page_numbers:
            sub.insert_pdf(doc, from_page=number, to_page=number)
        data = sub.tobytes(garbage=3, deflate=True)
        sub.close()
    return data


def _scanned_batches(flags: list[bool], per_batch: int) -> list[list[int]]:
    """Regroupe les pages scannees consecutives par lots de taille bornee."""
    batches: list[list[int]] = []
    current: list[int] = []
    for index, scanned in enumerate(flags):
        if scanned and (not current or index == current[-1] + 1) and len(current) < per_batch:
            current.append(index)
            continue
        if current:
            batches.append(current)
            current = []
        if scanned:
            current.append(index)
    if current:
        batches.append(current)
    return batches


def _prepare_image(path: Path, max_side: int = 1800) -> tuple[bytes, str]:
    """Convertit l'image en JPEG raisonnable (HEIC inclus) pour l'OCR."""
    from PIL import Image, ImageOps

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except Exception:  # pragma: no cover - dependance optionnelle
        pass

    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue(), "image/jpeg"


def _docx_text(path: Path) -> str:
    import docx

    document = docx.Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text)
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(". ".join(cells) + ".")
    return "\n\n".join(parts)


def _html_text(html: str, url: str | None = None) -> tuple[str, str | None]:
    import trafilatura

    text = trafilatura.extract(
        html,
        url=url,
        output_format="txt",
        include_comments=False,
        include_tables=True,
        favor_recall=True,
    )
    title = None
    try:
        meta = trafilatura.extract_metadata(html, default_url=url)
        if meta is not None:
            title = meta.title
    except Exception:  # pragma: no cover
        title = None
    return text or "", title


async def _fetch_url(url: str) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) LisMoi/1.0",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5",
    }
    async with httpx.AsyncClient(follow_redirects=True, timeout=30, headers=headers) as client:
        response = await client.get(url)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "pdf" in content_type:
            raise ExtractionError("Ce lien pointe vers un PDF : partagez plutot le fichier PDF lui-meme.")
        return response.text


async def extract_from_file(path: Path, original_name: str, llm) -> Extracted:
    ext = Path(original_name).suffix.lower() or path.suffix.lower()
    title = make_title(Path(original_name).stem)

    if ext in PDF_LIKE_EXTENSIONS:
        pages, count = await asyncio.to_thread(_pdf_pages_text, path)
        flags = [len(page.strip()) < SCANNED_PAGE_CHARS for page in pages]
        scanned_count = sum(flags)
        if ext != ".pdf" or scanned_count == 0:
            return Extracted(normalize_text("\n\n".join(pages)), title, "pdf-texte")
        if llm is None or not llm.available:
            if scanned_count == count:
                raise ExtractionError(
                    "Ce PDF semble scanne (pas de texte) et aucune cle Anthropic n'est configuree pour l'OCR."
                )
            log.warning("%s : %d page(s) sans texte ignoree(s) (OCR indisponible)", original_name, scanned_count)
            return Extracted(normalize_text("\n\n".join(pages)), title, "pdf-texte")
        # Pages scannees lues par Claude, pages avec texte lues localement, dans l'ordre du document.
        batches = _scanned_batches(flags, OCR_PAGES_PER_BATCH)
        ocr_results: dict[int, str] = {}
        for index, batch in enumerate(batches, start=1):
            log.info("OCR PDF %s : lot %d/%d (pages %d-%d)", original_name, index, len(batches), batch[0] + 1, batch[-1] + 1)
            data = await asyncio.to_thread(_pdf_subset, path, batch)
            ocr_results[batch[0]] = await llm.ocr_pdf(data)
        parts: list[str] = []
        for number, page in enumerate(pages):
            if flags[number]:
                if number in ocr_results:
                    parts.append(ocr_results[number])
            else:
                parts.append(page)
        method = "pdf-ocr" if scanned_count == count else "pdf-mixte"
        return Extracted(normalize_text("\n\n".join(parts)), title, method)

    if ext in IMAGE_EXTENSIONS:
        if llm is None or not llm.available:
            raise ExtractionError("Lire une image demande une cle Anthropic (OCR) : ajoutez ANTHROPIC_API_KEY.")
        data, media_type = await asyncio.to_thread(_prepare_image, path)
        text = await llm.ocr_image(data, media_type)
        return Extracted(normalize_text(text), title, "image-ocr")

    if ext in WORD_EXTENSIONS:
        text = await asyncio.to_thread(_docx_text, path)
        return Extracted(normalize_text(text), title, "docx")

    if ext in HTML_EXTENSIONS:
        html = await asyncio.to_thread(_read_text_file, path)
        text, page_title = _html_text(html)
        return Extracted(normalize_text(text), make_title(page_title) if page_title else title, "html")

    if ext in TEXT_EXTENSIONS or ext == "":
        text = await asyncio.to_thread(_read_text_file, path)
        return Extracted(normalize_text(text), title, "texte")

    raise ExtractionError(f"Format non pris en charge : {ext or 'inconnu'}.")


async def extract_from_url(url: str) -> Extracted:
    try:
        html = await _fetch_url(url)
    except httpx.HTTPError as exc:
        raise ExtractionError(f"Impossible de charger la page : {exc}") from exc
    text, page_title = _html_text(html, url)
    if not text.strip():
        raise ExtractionError("Aucun texte lisible trouve sur cette page.")
    return Extracted(normalize_text(text), make_title(page_title) if page_title else make_title(url), "url")


def extract_from_text(text: str, title: str | None = None) -> Extracted:
    cleaned = normalize_text(text)
    first_line = cleaned.split("\n", 1)[0] if cleaned else ""
    return Extracted(cleaned, make_title(title) if title else make_title(first_line[:70], "Texte"), "texte")
