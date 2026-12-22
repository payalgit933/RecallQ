"""
Upload validation: file names, extensions and file signatures.

Checking the actual bytes (not only the extension) stops renamed or corrupt
files from reaching the extractors.
"""

import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Optional

DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
ALLOWED_EXTENSIONS = DOCUMENT_EXTENSIONS | IMAGE_EXTENSIONS

IMAGE_FORMATS = {
    ".png": {"PNG"},
    ".jpg": {"JPEG", "MPO"},
    ".jpeg": {"JPEG", "MPO"},
    ".webp": {"WEBP"},
    ".bmp": {"BMP", "DIB"},
    ".tif": {"TIFF"},
    ".tiff": {"TIFF"},
}

_UNSAFE_NAME_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


def clean_display_name(filename: Optional[str]) -> str:
    """
    A safe name to SHOW the user. Unlike werkzeug's ``secure_filename`` it
    keeps non-English names (e.g. Hindi). Files are never stored under it.
    """

    if not filename:
        return ""

    name = unicodedata.normalize("NFC", str(filename))
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_NAME_CHARS.sub("_", name).strip(" .")

    if len(name) > 200:
        path = Path(name)
        name = path.stem[: 200 - len(path.suffix)] + path.suffix

    return name


def extension_of(name: str) -> str:
    return Path(name).suffix.lower()


def human_types() -> str:
    return "PDF, DOCX, TXT, MD, PNG, JPG, JPEG, WEBP, BMP or TIFF"


def validate_file_signature(path: Path, extension: str) -> Optional[str]:
    """Return an error message, or ``None`` when the content matches."""

    try:
        with open(path, "rb") as handle:
            head = handle.read(8192)
    except OSError:
        return "The uploaded file could not be read."

    if extension == ".pdf":
        if b"%PDF-" not in head[:1024]:
            return "This file is not a valid PDF."
        return None

    if extension == ".docx":
        try:
            with zipfile.ZipFile(path) as archive:
                if "word/document.xml" not in archive.namelist():
                    return "This file is not a valid Word (.docx) document."
        except zipfile.BadZipFile:
            return "This file is not a valid Word (.docx) document."
        return None

    if extension in (".txt", ".md"):
        if head.startswith((b"\xff\xfe", b"\xfe\xff")):
            return None  # UTF-16 text legitimately contains NUL bytes
        if b"\x00" in head:
            return "This file looks like binary data, not plain text."
        return None

    if extension in IMAGE_EXTENSIONS:
        try:
            from PIL import Image

            with Image.open(path) as picture:
                detected = picture.format
                picture.verify()
        except Exception:
            return "This file is not a readable image."

        if detected not in IMAGE_FORMATS[extension]:
            return (
                f"The file content is {detected}, which does not match "
                f"its {extension} extension."
            )
        return None

    return "Unsupported file type."
