"""
Shared test setup.

Database tests run against TEST_DB_NAME (from backend/.env or the
environment), never against DB_NAME. Every table is emptied before each
test. Uploads are processed in a temporary folder.
"""

import io
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
SAMPLES = ROOT / "sample_documents"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND / ".env", override=False)

_REAL_DB = os.getenv("DB_NAME", "")
TEST_DB = os.getenv("TEST_DB_NAME") or (f"{_REAL_DB}_test" if _REAL_DB else "")

if TEST_DB and TEST_DB == _REAL_DB:
    raise RuntimeError("TEST_DB_NAME must differ from DB_NAME: tests wipe the database.")

os.environ["DB_NAME"] = TEST_DB
os.environ["AUTO_MIGRATE"] = "false"
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
_UPLOAD_DIR = tempfile.mkdtemp(prefix="recallq-test-uploads-")
os.environ["UPLOAD_FOLDER"] = _UPLOAD_DIR

import config  # noqa: E402

config.Config.UPLOAD_FOLDER = Path(_UPLOAD_DIR)

from database.connection import get_connection, reset_pool  # noqa: E402

_DB_STATE = {"checked": False, "error": None}


def database_available():
    if not _DB_STATE["checked"]:
        _DB_STATE["checked"] = True
        try:
            from database.migrate import init_db

            init_db()
        except Exception as error:  # pragma: no cover - depends on machine
            _DB_STATE["error"] = f"{type(error).__name__}: {error}"
    return _DB_STATE["error"] is None


def wipe_database():
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "TRUNCATE processing_events, search_history, document_chunks, "
            "documents, users RESTART IDENTITY CASCADE"
        )


_APP = {}


def get_app():
    if "app" not in _APP:
        from app import create_app

        _APP["app"] = create_app({"TESTING": True, "AUTO_MIGRATE": False})
        # Keep test output readable; errors are still shown.
        logging.getLogger().setLevel(logging.WARNING)
    return _APP["app"]


class DatabaseTestCase(unittest.TestCase):
    """Base class: fresh database + Flask test client per test."""

    PASSWORD = "Recall-Pass-123"

    @classmethod
    def setUpClass(cls):
        if not database_available():
            raise unittest.SkipTest(
                f"PostgreSQL test database '{TEST_DB}' unavailable: {_DB_STATE['error']}"
            )
        cls.app = get_app()

    def setUp(self):
        wipe_database()
        self.app.config["SEARCH_CACHE"].invalidate()
        self.app.config["LOGIN_THROTTLE"]._failures.clear()
        self.client = self.app.test_client()

    # ------------------------------------------------------------ helpers

    def csrf(self, client=None):
        client = client or self.client
        with client.session_transaction() as session:
            token = session.get("csrf_token")
        if not token:
            client.get("/login")
            with client.session_transaction() as session:
                token = session.get("csrf_token")
        return token

    def register(self, email="asha@example.com", name="Asha", password=None, client=None):
        client = client or self.client
        response = client.post(
            "/register",
            data={
                "display_name": name,
                "email": email,
                "password": password or self.PASSWORD,
                "confirm_password": password or self.PASSWORD,
                "csrf_token": self.csrf(client),
            },
        )
        return response

    def login(self, email="asha@example.com", password=None, client=None, remember=False):
        client = client or self.client
        data = {
            "email": email,
            "password": password or self.PASSWORD,
            "csrf_token": self.csrf(client),
        }
        if remember:
            data["remember"] = "on"
        return client.post("/login", data=data)

    def new_client(self):
        return self.app.test_client()

    def upload(self, *paths_or_pairs, client=None):
        client = client or self.client
        files = []
        for item in paths_or_pairs:
            if isinstance(item, tuple):
                content, name = item
                files.append((io.BytesIO(content), name))
            else:
                path = Path(item)
                files.append((io.BytesIO(path.read_bytes()), path.name))
        return client.post(
            "/upload",
            data={"files": files},
            headers={"X-CSRF-Token": self.csrf(client)},
            content_type="multipart/form-data",
        )

    def api(self, method, url, client=None, **kwargs):
        client = client or self.client
        headers = kwargs.pop("headers", {})
        headers["X-CSRF-Token"] = self.csrf(client)
        return client.open(url, method=method, headers=headers, **kwargs)


def sample(name):
    return SAMPLES / name
