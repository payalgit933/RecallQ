"""
Apply the RecallQ schema.

Usage (inside backend/):
    python -m database.migrate
"""

import logging
from pathlib import Path

from database.connection import get_connection

logger = logging.getLogger(__name__)

SCHEMA_FILE = Path(__file__).resolve().parent / "schema.sql"

# Arbitrary constant: serialises concurrent start-ups running the migration.
MIGRATION_LOCK_ID = 7_212_026


def init_db() -> None:
    """Create or upgrade every RecallQ table, index and constraint."""

    sql = SCHEMA_FILE.read_text(encoding="utf-8")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_ID,))
            cur.execute(sql)

    logger.info("RecallQ database schema is up to date.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    init_db()
    print("RecallQ schema applied successfully.")
