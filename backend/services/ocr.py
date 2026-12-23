# """
# OCR for RecallQ.

# Engines (no paid services):
#   1. Windows built-in OCR through ``winocr`` (Windows 10/11 only)
#   2. Tesseract through ``pytesseract`` (needs the Tesseract binary)

# Images are normalised before OCR: EXIF rotation applied, converted to
# greyscale, small images upscaled and very large ones downscaled. Upscaling
# small screenshots noticeably improves accuracy (e.g. "InfCGys" -> "Infosys").
# """

# import logging
# import os
# import sys
# from typing import Dict, List, Optional

# logger = logging.getLogger(__name__)

# # Windows OCR rejects images larger than this on either side.
# WINDOWS_OCR_MAX_SIDE = 2600
# TARGET_MIN_SIDE = 1800
# MAX_UPSCALE = 3.0


# def prepare_image(image):
#     """Return a greyscale copy sized for reliable OCR."""

#     from PIL import Image, ImageOps

#     image = ImageOps.exif_transpose(image)

#     if image.mode in ("RGBA", "LA", "P"):
#         # Flatten transparency onto white so text stays visible.
#         image = image.convert("RGBA")
#         background = Image.new("RGBA", image.size, (255, 255, 255, 255))
#         image = Image.alpha_composite(background, image)

#     image = image.convert("L")

#     longest = max(image.size)
#     if longest <= 0:
#         return image

#     scale = 1.0
#     if longest < TARGET_MIN_SIDE:
#         scale = min(MAX_UPSCALE, TARGET_MIN_SIDE / longest)
#     if longest * scale > WINDOWS_OCR_MAX_SIDE:
#         scale = WINDOWS_OCR_MAX_SIDE / longest

#     if abs(scale - 1.0) > 0.01:
#         new_size = (
#             max(1, int(image.width * scale)),
#             max(1, int(image.height * scale)),
#         )
#         image = image.resize(new_size, Image.LANCZOS)

#     return image


# def _windows_ocr(image, language: str) -> str:
#     import winocr

#     result = winocr.recognize_pil_sync(image, language)

#     if isinstance(result, dict):
#         return (result.get("text") or "").strip()
#     return str(result or "").strip()


# def _tesseract_ocr(image) -> str:
#     import pytesseract

#     command = os.getenv("TESSERACT_CMD", "")
#     if command:
#         pytesseract.pytesseract.tesseract_cmd = command

#     return (pytesseract.image_to_string(image) or "").strip()


# def available_engines() -> List[str]:
#     engines = []

#     if sys.platform == "win32":
#         try:
#             import winocr  # noqa: F401
#             engines.append("Windows Native OCR")
#         except Exception:
#             pass

#     try:
#         import pytesseract

#         command = os.getenv("TESSERACT_CMD", "")
#         if command:
#             pytesseract.pytesseract.tesseract_cmd = command
#         pytesseract.get_tesseract_version()
#         engines.append("Tesseract OCR")
#     except Exception:
#         pass

#     return engines


# def ocr_image(image, language: Optional[str] = None) -> Dict[str, object]:
#     """
#     Run OCR on a PIL image.

#     Returns ``{"text", "engine", "error"}``. ``text`` is empty when nothing
#     readable was found; ``error`` explains why (never a fake success).
#     """

#     language = language or os.getenv("OCR_LANGUAGE", "en-US")
#     prepared = prepare_image(image)
#     attempted = []
#     failures = []

#     if sys.platform == "win32":
#         try:
#             attempted.append("Windows Native OCR")
#             text = _windows_ocr(prepared, language)
#             if text:
#                 return {"text": text, "engine": "Windows Native OCR", "error": None}
#         except Exception as error:
#             failures.append(f"Windows OCR: {error}")
#             logger.info("Windows OCR unavailable or failed: %s", error)

#     try:
#         attempted.append("Tesseract OCR")
#         text = _tesseract_ocr(prepared)
#         if text:
#             return {"text": text, "engine": "Tesseract OCR", "error": None}
#     except Exception as error:
#         failures.append(f"Tesseract: {error}")
#         logger.info("Tesseract unavailable or failed: %s", error)

#     if len(failures) == len(attempted):
#         return {
#             "text": "",
#             "engine": None,
#             "error": (
#                 "No OCR engine is available on this server. On Windows the "
#                 "built-in OCR needs the English language pack; elsewhere "
#                 "install Tesseract and set TESSERACT_CMD."
#             ),
#         }

#     return {
#         "text": "",
#         "engine": None,
#         "error": "No readable text was found in this image.",
#     }


"""
OCR for RecallQ.

Engines (no paid services):
  1. Windows built-in OCR through winocr (Windows 10/11 only)
  2. RapidOCR through ONNX Runtime
  3. Tesseract through pytesseract

Images are normalised before OCR: EXIF rotation applied, converted to
greyscale, small images upscaled and very large ones downscaled.
"""

import logging
import os
import sys
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

WINDOWS_OCR_MAX_SIDE = 2600
TARGET_MIN_SIDE = 1800
MAX_UPSCALE = 3.0

# Lazy-loaded RapidOCR instance. Models are loaded only when OCR is needed.
_rapidocr_engine = None


def prepare_image(image):
    """Return a greyscale copy sized for reliable OCR."""

    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(image)

    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, image)

    image = image.convert("L")

    longest = max(image.size)
    if longest <= 0:
        return image

    scale = 1.0
    if longest < TARGET_MIN_SIDE:
        scale = min(MAX_UPSCALE, TARGET_MIN_SIDE / longest)
    if longest * scale > WINDOWS_OCR_MAX_SIDE:
        scale = WINDOWS_OCR_MAX_SIDE / longest

    if abs(scale - 1.0) > 0.01:
        new_size = (
            max(1, int(image.width * scale)),
            max(1, int(image.height * scale)),
        )
        image = image.resize(new_size, Image.LANCZOS)

    return image


def _windows_ocr(image, language: str) -> str:
    import winocr

    result = winocr.recognize_pil_sync(image, language)

    if isinstance(result, dict):
        return (result.get("text") or "").strip()
    return str(result or "").strip()


def _rapidocr_ocr(image) -> str:
    """Extract text using RapidOCR."""

    global _rapidocr_engine

    from rapidocr import RapidOCR

    if _rapidocr_engine is None:
        _rapidocr_engine = RapidOCR()

    result = _rapidocr_engine(image)

    if result is None:
        return ""

    lines = getattr(result, "txts", None) or []
    return "\n".join(
        str(line).strip()
        for line in lines
        if str(line).strip()
    ).strip()


def _tesseract_ocr(image) -> str:
    import pytesseract

    command = os.getenv("TESSERACT_CMD", "")
    if command:
        pytesseract.pytesseract.tesseract_cmd = command

    return (pytesseract.image_to_string(image) or "").strip()


def available_engines() -> List[str]:
    engines = []

    if sys.platform == "win32":
        try:
            import winocr  # noqa: F401
            engines.append("Windows Native OCR")
        except Exception:
            pass

    try:
        import rapidocr  # noqa: F401
        import onnxruntime  # noqa: F401
        engines.append("RapidOCR")
    except Exception:
        pass

    try:
        import pytesseract

        command = os.getenv("TESSERACT_CMD", "")
        if command:
            pytesseract.pytesseract.tesseract_cmd = command
        pytesseract.get_tesseract_version()
        engines.append("Tesseract OCR")
    except Exception:
        pass

    return engines


def ocr_image(image, language: Optional[str] = None) -> Dict[str, object]:
    """
    Run OCR on a PIL image.

    Returns {"text", "engine", "error"}.
    """

    language = language or os.getenv("OCR_LANGUAGE", "en-US")
    prepared = prepare_image(image)
    attempted = []
    failures = []

    if sys.platform == "win32":
        try:
            attempted.append("Windows Native OCR")
            text = _windows_ocr(prepared, language)
            if text:
                return {
                    "text": text,
                    "engine": "Windows Native OCR",
                    "error": None,
                }
        except Exception as error:
            failures.append(f"Windows OCR: {error}")
            logger.info("Windows OCR unavailable or failed: %s", error)

    try:
        attempted.append("RapidOCR")
        text = _rapidocr_ocr(prepared)
        if text:
            return {
                "text": text,
                "engine": "RapidOCR",
                "error": None,
            }
    except Exception as error:
        failures.append(f"RapidOCR: {error}")
        logger.info("RapidOCR unavailable or failed: %s", error)

    try:
        attempted.append("Tesseract OCR")
        text = _tesseract_ocr(prepared)
        if text:
            return {
                "text": text,
                "engine": "Tesseract OCR",
                "error": None,
            }
    except Exception as error:
        failures.append(f"Tesseract: {error}")
        logger.info("Tesseract unavailable or failed: %s", error)

    if len(failures) == len(attempted):
        return {
            "text": "",
            "engine": None,
            "error": (
                "No OCR engine is available on this server. "
                "Install RapidOCR with ONNX Runtime, or configure "
                "Windows Native OCR or Tesseract."
            ),
        }

    return {
        "text": "",
        "engine": None,
        "error": "No readable text was found in this image.",
    }