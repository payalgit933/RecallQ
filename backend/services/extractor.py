"""
Text extraction for RecallQ.

Supports PDF (with OCR for scanned pages), DOCX, TXT/Markdown and images.
Every extractor returns the same dictionary:

    {"success", "text", "pages", "word_count", "char_count", "error",
     "engine", "ocr_extracted", "ocr_pages"}
"""

import io
import logging
import os
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Dict

from services.ocr import ocr_image

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
TEXT_EXTENSIONS = {".txt", ".md", ".text"}

# Control characters, zero-width characters and U+FFFD (unreadable glyphs
# reported by OCR engines).
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\ufeff\ufffd]")

# pypdf logs harmless repair warnings ("incorrect startxref pointer").
logging.getLogger("pypdf").setLevel(logging.ERROR)
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_SPACES = re.compile(r"[ \t\u00a0]+")
_MANY_NEWLINES = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Normalise extracted text without changing its meaning."""

    if not text:
        return ""

    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS.sub("", text)
    # Re-join words split across lines by hyphenation: "eligi-\nbility".
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _MANY_NEWLINES.sub("\n\n", text)
    return text.strip()


def _result(success, text="", pages=None, error=None, **extra) -> Dict[str, Any]:
    result = {
        "success": success,
        "text": text,
        "pages": pages,
        "error": error,
        "engine": None,
        "ocr_extracted": False,
        "ocr_pages": 0,
    }
    result.update(extra)
    return result


# ----------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------

def _ocr_pdf_page_images(page) -> Dict[str, Any]:
    """OCR the embedded images of one PDF page (scanned documents)."""

    from PIL import Image

    texts = []
    engine = None

    for embedded in getattr(page, "images", []) or []:
        try:
            with Image.open(io.BytesIO(embedded.data)) as picture:
                picture.load()
                if min(picture.size) < 40:
                    continue  # icons, bullets, decorations
                result = ocr_image(picture)
                if result["text"]:
                    texts.append(result["text"])
                    engine = result["engine"]
        except Exception as error:
            logger.info("Skipping unreadable PDF image: %s", error)

    return {"text": "\n".join(texts), "engine": engine}


def extract_text_from_pdf(file_path: Path) -> Dict[str, Any]:
    try:
        from pypdf import PdfReader
    except ImportError:
        return _result(False, pages=0, error="pypdf library is not installed.")

    try:
        reader = PdfReader(str(file_path))

        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise ValueError("password required")
            except Exception:
                return _result(
                    False,
                    pages=0,
                    error="PDF is password protected and cannot be processed.",
                )

        max_ocr_pages = int(os.getenv("OCR_MAX_PDF_PAGES", "30"))
        page_texts = []
        ocr_pages = 0
        ocr_attempts = 0  # caps the work even when OCR finds nothing
        engine = None

        for page in reader.pages:
            try:
                page_text = (page.extract_text() or "").strip()
            except Exception:
                page_text = ""

            if not page_text and ocr_attempts < max_ocr_pages:
                ocr_attempts += 1
                ocr = _ocr_pdf_page_images(page)
                if ocr["text"]:
                    page_text = ocr["text"]
                    ocr_pages += 1
                    engine = ocr["engine"]

            if page_text:
                page_texts.append(page_text)

        full_text = "\n\n".join(page_texts).strip()
        page_count = len(reader.pages)

        if not full_text:
            return _result(
                False,
                pages=page_count,
                error=(
                    "No readable text was found in this PDF. It may be empty "
                    "or contain only images that OCR could not read."
                ),
            )

        return _result(
            True,
            text=full_text,
            pages=page_count,
            engine=engine,
            ocr_extracted=ocr_pages > 0,
            ocr_pages=ocr_pages,
        )

    except Exception as error:
        return _result(False, pages=0, error=f"Could not read this PDF: {error}")


# ----------------------------------------------------------------------
# DOCX
# ----------------------------------------------------------------------

def _docx_page_count(file_path: Path):
    """Page count Word stored in docProps/app.xml, when present."""

    try:
        with zipfile.ZipFile(file_path) as archive:
            xml = archive.read("docProps/app.xml").decode("utf-8", "ignore")
        match = re.search(r"<Pages>(\d+)</Pages>", xml)
        return int(match.group(1)) if match else None
    except Exception:
        return None


def extract_text_from_docx(file_path: Path) -> Dict[str, Any]:
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        return _result(False, error="python-docx library is not installed.")

    try:
        document = docx.Document(str(file_path))
        parts = []

        # Walk the body in document order so tables stay next to their text.
        for block in document.element.body.iterchildren():
            tag = block.tag.rsplit("}", 1)[-1]

            if tag == "p":
                text = Paragraph(block, document).text.strip()
                if text:
                    parts.append(text)

            elif tag == "tbl":
                for row in Table(block, document).rows:
                    cells = []
                    for cell in row.cells:
                        value = cell.text.strip()
                        if value and (not cells or cells[-1] != value):
                            cells.append(value)  # merged cells repeat
                    if cells:
                        parts.append(" | ".join(cells))

        for section in document.sections:
            for container in (section.header, section.footer):
                for paragraph in container.paragraphs:
                    text = paragraph.text.strip()
                    if text and text not in parts:
                        parts.append(text)

        full_text = "\n\n".join(parts).strip()

        if not full_text:
            return _result(
                False, error="Word document is empty or contains no readable text."
            )

        return _result(True, text=full_text, pages=_docx_page_count(file_path))

    except Exception as error:
        return _result(False, error=f"Could not read this Word document: {error}")


# ----------------------------------------------------------------------
# TXT / Markdown
# ----------------------------------------------------------------------

def extract_text_from_txt(file_path: Path) -> Dict[str, Any]:
    try:
        raw = Path(file_path).read_bytes()
    except Exception as error:
        return _result(False, pages=1, error=f"Could not read text file: {error}")

    if not raw.strip():
        return _result(False, pages=1, error="Text file is empty.")

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    else:
        # latin-1 never fails, so it must be last.
        encodings = ["utf-8-sig", "cp1252", "latin-1"]

    decoded = None
    for encoding in encodings:
        try:
            decoded = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        decoded = raw.decode("utf-8", errors="replace")

    if not decoded.strip():
        return _result(False, pages=1, error="Text file contains only whitespace.")

    return _result(True, text=decoded, pages=1)


# ----------------------------------------------------------------------
# Images
# ----------------------------------------------------------------------

def extract_text_from_image(file_path: Path) -> Dict[str, Any]:
    try:
        from PIL import Image
    except ImportError:
        return _result(False, pages=1, error="Pillow is not installed.")

    try:
        with Image.open(str(file_path)) as picture:
            picture.load()
            ocr = ocr_image(picture)
    except Exception as error:
        return _result(False, pages=1, error=f"Could not open this image: {error}")

    if not ocr["text"]:
        return _result(False, pages=1, error=ocr["error"])

    return _result(
        True,
        text=ocr["text"],
        pages=1,
        engine=ocr["engine"],
        ocr_extracted=True,
        ocr_pages=1,
    )


# ----------------------------------------------------------------------
# Dispatcher
# ----------------------------------------------------------------------

def extract_document_text(file_path: Path, extension: str) -> Dict[str, Any]:
    """Extract and clean text according to the file extension."""

    ext = extension.lower()
    if not ext.startswith("."):
        ext = f".{ext}"

    if ext == ".pdf":
        result = extract_text_from_pdf(file_path)
    elif ext == ".docx":
        result = extract_text_from_docx(file_path)
    elif ext in TEXT_EXTENSIONS:
        result = extract_text_from_txt(file_path)
    elif ext in IMAGE_EXTENSIONS:
        result = extract_text_from_image(file_path)
    else:
        result = _result(
            False, pages=0, error=f"Unsupported file type for text extraction: {ext}"
        )

    if result.get("success"):
        text = clean_text(result["text"])
        if not text:
            result.update(success=False, text="", error="No readable text was found.")
        else:
            result["text"] = text

    text = result.get("text") or ""
    result["word_count"] = len(text.split())
    result["char_count"] = len(text)
    return result
