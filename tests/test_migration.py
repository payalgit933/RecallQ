"""
Upgrading a database created by the previous RecallQ version (no users,
no owner columns, global unique hash) keeps the old memories.
"""

import unittest

from helpers import DatabaseTestCase, database_available

from database.connection import get_connection
from database.migrate import init_db

OLD_SCHEMA = """
DROP TABLE IF EXISTS processing_events, search_history, document_chunks, documents, users CASCADE;

CREATE TABLE documents (
    id SERIAL PRIMARY KEY,
    stored_name VARCHAR(255) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    extension VARCHAR(20),
    size BIGINT,
    document_hash CHAR(64) UNIQUE,
    extracted_text TEXT,
    upload_time TIMESTAMPTZ DEFAULT NOW(),
    word_count INTEGER DEFAULT 0,
    char_count INTEGER DEFAULT 0,
    pages INTEGER NOT NULL DEFAULT 1,
    chunk_count INTEGER DEFAULT 0,
    ocr_extracted BOOLEAN DEFAULT FALSE,
    ocr_engine VARCHAR(100),
    privacy_protected BOOLEAN DEFAULT FALSE,
    metadata JSONB
);
CREATE TABLE document_chunks (
    id SERIAL PRIMARY KEY,
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER,
    chunk_text TEXT
);
CREATE TABLE search_history (
    id SERIAL PRIMARY KEY,
    query TEXT NOT NULL,
    searched_at TIMESTAMPTZ DEFAULT NOW()
);

INSERT INTO documents (stored_name, name, extension, size, document_hash,
                       extracted_text, word_count, chunk_count)
VALUES ('old1.txt', 'old_notes.txt', '.txt', 10,
        'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
        'Legacy hostel memo about the library', 6, 1);
INSERT INTO document_chunks (document_id, chunk_index, chunk_text)
VALUES (1, 0, 'Legacy hostel memo about the library');
INSERT INTO search_history (query) VALUES ('old query');
"""


class MigrationTests(DatabaseTestCase):

    def tearDown(self):
        # Leave a clean, current schema for the other tests.
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DROP TABLE IF EXISTS processing_events, search_history, "
                "document_chunks, documents, users CASCADE"
            )
        init_db()

    def test_upgrade_keeps_and_adopts_legacy_memories(self):
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(OLD_SCHEMA)

        init_db()
        init_db()  # idempotent

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM pg_constraint "
                "WHERE conrelid = 'documents'::regclass AND contype = 'u' "
                "AND conname LIKE '%%document_hash%%'"
            )
            self.assertEqual(cur.fetchone()[0], 0, "global hash constraint dropped")

        response = self.register()
        self.assertEqual(response.status_code, 302)

        files = self.client.get("/files").get_json()
        self.assertEqual([f["name"] for f in files["items"]], ["old_notes.txt"])
        self.assertEqual(
            self.client.get("/search?q=hostel").get_json()["results"][0]["document_name"],
            "old_notes.txt",
        )
        self.assertEqual(self.client.get("/search-history").get_json()["items"][0]["query"], "old query")

        # Second account does NOT receive anything.
        other = self.new_client()
        self.register(email="second@example.com", client=other)
        self.assertEqual(other.get("/files").get_json()["total"], 0)

        # The same legacy hash can now exist for another user.
        self.upload((b"Legacy hostel memo about the library", "copy.txt"), client=other)
        self.assertEqual(other.get("/files").get_json()["total"], 1)


if __name__ == "__main__":
    unittest.main()
