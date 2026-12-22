"""
PostgreSQL connection management for RecallQ.

Connections come from a small thread-safe pool. ``get_connection()`` keeps
the original contract: commit on success, roll back on any exception.
"""

import logging
import os
import threading
from contextlib import contextmanager

import psycopg2
from psycopg2 import pool as pg_pool

import config  # noqa: F401  (loads backend/.env)

logger = logging.getLogger(__name__)

REQUIRED_VARIABLES = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER"]

_pool = None
_pool_lock = threading.Lock()


def connection_params() -> dict:
    missing = [name for name in REQUIRED_VARIABLES if not os.getenv(name)]

    if missing:
        raise RuntimeError(
            f"Missing database configuration: {', '.join(missing)}. "
            "Copy backend/.env.example to backend/.env and fill it in."
        )

    params = {
        "host": os.getenv("DB_HOST"),
        "port": os.getenv("DB_PORT"),
        "dbname": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "connect_timeout": 5,
        "application_name": "RecallQ",
        # Timestamps come back in UTC whatever the server's time zone is;
        # user-facing days are computed with the browser's offset.
        "options": "-c TimeZone=UTC",
    }

    # Optional: trust/peer authentication needs no password.
    if os.getenv("DB_PASSWORD"):
        params["password"] = os.getenv("DB_PASSWORD")

    return params


def _get_pool():
    global _pool

    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = pg_pool.ThreadedConnectionPool(
                    minconn=1,
                    maxconn=int(os.getenv("DB_POOL_MAX", "10")),
                    **connection_params(),
                )
    return _pool


def reset_pool() -> None:
    """Close every pooled connection (used by tests and on shutdown)."""

    global _pool

    with _pool_lock:
        if _pool is not None:
            _pool.closeall()
            _pool = None


@contextmanager
def get_connection():
    """Yield a pooled connection inside a transaction."""

    connection_pool = _get_pool()
    conn = connection_pool.getconn()
    broken = False

    try:
        yield conn
        conn.commit()

    except Exception as error:
        broken = isinstance(
            error, (psycopg2.OperationalError, psycopg2.InterfaceError)
        )
        try:
            conn.rollback()
        except Exception:
            broken = True
        raise

    finally:
        connection_pool.putconn(conn, close=broken or bool(conn.closed))
