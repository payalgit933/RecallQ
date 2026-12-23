"""
Central configuration for RecallQ.

Every value can be overridden through environment variables or the
``backend/.env`` file (see ``backend/.env.example``). Nothing secret is
hard-coded here.
"""

import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Values already present in the environment win over the .env file, so the
# test-suite and deployment platforms can override them safely.
load_dotenv(BASE_DIR / ".env", override=False)

logger = logging.getLogger("RecallQ.config")


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    """Flask + RecallQ settings."""

    DEBUG = env_bool("FLASK_DEBUG", False)
    TESTING = False

    # ---- Sessions & security -------------------------------------------
    SECRET_KEY = os.getenv("SECRET_KEY") or ""
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", False)
    SESSION_DAYS = env_int("SESSION_DAYS", 14)
    LOGIN_MAX_ATTEMPTS = env_int("LOGIN_MAX_ATTEMPTS", 5)
    LOGIN_LOCKOUT_MINUTES = env_int("LOGIN_LOCKOUT_MINUTES", 15)

    # ---- Uploads ---------------------------------------------------------
    # Temporary working folder; originals are deleted after processing.
    UPLOAD_FOLDER = Path(os.getenv("UPLOAD_FOLDER") or (BASE_DIR / "uploads"))
    MAX_FILE_MB = env_int("MAX_FILE_MB", 25)
    MAX_REQUEST_MB = env_int("MAX_REQUEST_MB", 100)
    MAX_FILES_PER_UPLOAD = env_int("MAX_FILES_PER_UPLOAD", 50)

    # ---- OCR ---------------------------------------------------------------
    OCR_LANGUAGE = os.getenv("OCR_LANGUAGE", "en-US")
    TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
    OCR_MAX_PDF_PAGES = env_int("OCR_MAX_PDF_PAGES", 30)

    # ---- Database migrations --------------------------------------------
    AUTO_MIGRATE = env_bool("AUTO_MIGRATE", True)

    @classmethod
    def max_content_length(cls) -> int:
        return cls.MAX_REQUEST_MB * 1024 * 1024


def resolve_secret_key(configured: str, debug: bool, testing: bool) -> str:
    """Return a usable secret key, refusing to run production without one."""

    if configured:
        return configured

    if debug or testing:
        logger.warning(
            "SECRET_KEY is not set; using a temporary key. "
            "Sessions will be lost when the server restarts."
        )
        return secrets.token_hex(32)

    raise RuntimeError(
        "SECRET_KEY is not set. Add a long random value to backend/.env "
        "(see backend/.env.example) before starting RecallQ."
    )
