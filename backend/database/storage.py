"""
PostgreSQL-based document storage for RecallQ.

Preserves the existing DocumentStorage interface so that
the Flask routes and frontend remain compatible.
"""

import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

from psycopg2.extras import Json

from database.connection import get_connection

logger = logging.getLogger(__name__)


class DocumentStorage:

    def __init__(self, storage_path: Path):
        self.storage_path = Path(storage_path)
        self.metadata_file = self.storage_path / "metadata.json"
        self.storage_path.mkdir(parents=True, exist_ok=True)

    def _document_to_dict(self, row, chunks=None):
        """Convert a PostgreSQL document row into the existing app format."""

        metadata = row["metadata"] or {}

        return {
            "name": row["name"],
            "stored_name": row["stored_name"],
            "extension": row["extension"],
            "size": row["size"],
            "document_hash": (
                row["document_hash"].strip()
                if row["document_hash"]
                else None
            ),
            "upload_time": (
                row["upload_time"].isoformat()
                if row["upload_time"]
                else ""
            ),
            "extracted_text": row["extracted_text"] or "",
            "chunks": chunks or [],
            "metadata": {
                **metadata,
                "word_count": row["word_count"],
                "char_count": row["char_count"],
                "pages": row["pages"],
                "chunk_count": row["chunk_count"],
                "ocr_extracted": row["ocr_extracted"],
                "ocr_engine": row["ocr_engine"],
            },
            "privacy_protected": row["privacy_protected"],
        }

    # --------------------------------------------------
    # LOAD ALL DOCUMENTS - OPTIMIZED
    # --------------------------------------------------

    def load_all(self) -> Dict[str, Dict[str, Any]]:
        """
        Load all documents and their chunks using one SQL query.
        Avoids the previous N+1 query problem.
        """

        try:
            documents = {}

            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT
                            d.*,
                            COALESCE(
                                ARRAY_AGG(
                                    c.chunk_text
                                    ORDER BY c.chunk_index
                                ) FILTER (WHERE c.id IS NOT NULL),
                                ARRAY[]::TEXT[]
                            ) AS chunks
                        FROM documents d
                        LEFT JOIN document_chunks c
                            ON c.document_id = d.id
                        GROUP BY d.id
                        ORDER BY d.id
                    """)

                    rows = cur.fetchall()

                    columns = [
                        desc[0] for desc in cur.description
                    ]

                    for row in rows:
                        document = dict(zip(columns, row))

                        chunks = document.pop("chunks", [])

                        result = self._document_to_dict(
                            document,
                            chunks
                        )

                        documents[result["stored_name"]] = result

            return documents

        except Exception:
            logger.exception(
                "Error loading documents from PostgreSQL"
            )
            raise

    # --------------------------------------------------
    # SAVE DOCUMENT
    # --------------------------------------------------

    def save_document(
        self,
        doc_id: str,
        doc_data: Dict[str, Any]
    ) -> bool:
        """Insert or update a document and its chunks."""

        try:
            metadata = doc_data.get("metadata") or {}
            chunks = doc_data.get("chunks") or []

            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        INSERT INTO documents (
                            stored_name,
                            name,
                            extension,
                            size,
                            document_hash,
                            extracted_text,
                            upload_time,
                            word_count,
                            char_count,
                            pages,
                            chunk_count,
                            ocr_extracted,
                            ocr_engine,
                            privacy_protected,
                            metadata
                        )
                        VALUES (
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s
                        )
                        ON CONFLICT (stored_name)
                        DO UPDATE SET
                            name = EXCLUDED.name,
                            extension = EXCLUDED.extension,
                            size = EXCLUDED.size,
                            document_hash = EXCLUDED.document_hash,
                            extracted_text = EXCLUDED.extracted_text,
                            upload_time = EXCLUDED.upload_time,
                            word_count = EXCLUDED.word_count,
                            char_count = EXCLUDED.char_count,
                            pages = EXCLUDED.pages,
                            chunk_count = EXCLUDED.chunk_count,
                            ocr_extracted = EXCLUDED.ocr_extracted,
                            ocr_engine = EXCLUDED.ocr_engine,
                            privacy_protected = EXCLUDED.privacy_protected,
                            metadata = EXCLUDED.metadata
                        RETURNING id
                    """, (
                        doc_id,
                        doc_data.get("name", doc_id),
                        doc_data.get("extension", ""),
                        doc_data.get("size", 0),
                        doc_data.get("document_hash"),
                        doc_data.get("extracted_text", ""),
                        doc_data.get("upload_time") or None,
                        metadata.get("word_count", 0),
                        metadata.get("char_count", 0),
                        metadata.get("pages", 1),
                        len(chunks),
                        metadata.get("ocr_extracted", False),
                        metadata.get("ocr_engine"),
                        doc_data.get("privacy_protected", False),
                        Json(metadata),
                    ))

                    document_id = cur.fetchone()[0]

                    # Replace existing chunks.
                    cur.execute("""
                        DELETE FROM document_chunks
                        WHERE document_id = %s
                    """, (document_id,))

                    for index, chunk in enumerate(chunks):

                        if isinstance(chunk, dict):
                            chunk = chunk.get("text", "")

                        if chunk:
                            cur.execute("""
                                INSERT INTO document_chunks (
                                    document_id,
                                    chunk_index,
                                    chunk_text
                                )
                                VALUES (%s, %s, %s)
                            """, (document_id, index, chunk))

            return True

        except Exception:
            logger.exception("Error saving document: %s", doc_id)
            return False

    # --------------------------------------------------
    # GET SINGLE DOCUMENT
    # --------------------------------------------------

    def get_document(
        self,
        doc_id: str
    ) -> Optional[Dict[str, Any]]:
        """Retrieve one document using its stored filename."""

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT *
                        FROM documents
                        WHERE stored_name = %s
                    """, (doc_id,))

                    row = cur.fetchone()

                    if not row:
                        return None

                    columns = [
                        desc[0] for desc in cur.description
                    ]

                    document = dict(zip(columns, row))

                    cur.execute("""
                        SELECT chunk_text
                        FROM document_chunks
                        WHERE document_id = %s
                        ORDER BY chunk_index
                    """, (document["id"],))

                    chunks = [
                        item[0] for item in cur.fetchall()
                    ]

                    return self._document_to_dict(
                        document,
                        chunks
                    )

        except Exception:
            logger.exception(
                "Error retrieving document: %s",
                doc_id
            )
            raise

    # --------------------------------------------------
    # DELETE DOCUMENT
    # --------------------------------------------------

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document and its associated chunks."""

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        DELETE FROM documents
                        WHERE stored_name = %s
                    """, (doc_id,))

                    return cur.rowcount > 0

        except Exception:
            logger.exception(
                "Error deleting document: %s",
                doc_id
            )
            return False

    # --------------------------------------------------
    # DUPLICATE DETECTION
    # --------------------------------------------------

    def find_by_hash(
        self,
        doc_hash: str
    ) -> Optional[Dict[str, Any]]:
        """Find an existing document using its SHA-256 hash."""

        if not doc_hash:
            return None

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT stored_name
                        FROM documents
                        WHERE document_hash = %s
                    """, (doc_hash,))

                    row = cur.fetchone()

                    if not row:
                        return None

                    stored_name = row[0]

            return self.get_document(stored_name)

        except Exception:
            logger.exception("Error checking document hash")
            raise

    # --------------------------------------------------
    # LIST DOCUMENTS - OPTIMIZED
    # --------------------------------------------------

    def list_documents(self) -> List[Dict[str, Any]]:
        """
        Return lightweight document summaries.

        Avoids transferring complete extracted text when
        the frontend only needs to know whether text exists.
        """

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT
                            name,
                            stored_name,
                            size,
                            extension,
                            word_count,
                            upload_time,
                            privacy_protected,
                            (
                                COALESCE(extracted_text, '') <> ''
                            ) AS has_text,
                            chunk_count,
                            ocr_extracted
                        FROM documents
                        ORDER BY LOWER(name)
                    """)

                    rows = cur.fetchall()

                    documents = []

                    for row in rows:
                        documents.append({
                            "name": row[0],
                            "stored_name": row[1],
                            "size": row[2],
                            "extension": row[3],
                            "word_count": row[4],
                            "upload_time": (
                                row[5].isoformat()
                                if row[5] else ""
                            ),
                            "privacy_protected": row[6],
                            "has_text": row[7],
                            "chunk_count": row[8],
                            "ocr_extracted": row[9],
                        })

                    return documents

        except Exception:
            logger.exception("Error listing documents")
            raise

    # --------------------------------------------------
    # SAVE ALL - COMPATIBILITY
    # --------------------------------------------------

    def save_all(
        self,
        data: Dict[str, Dict[str, Any]]
    ) -> bool:
        """
        Compatibility method.

        Saves or updates supplied documents without deleting
        existing PostgreSQL records absent from the input.
        """

        try:
            for doc_id, doc_data in data.items():

                if not self.save_document(doc_id, doc_data):
                    return False

            return True

        except Exception:
            logger.exception("Error saving document collection")
            return False

    # --------------------------------------------------
    # SEARCH HISTORY
    # --------------------------------------------------

    def save_search(self, query: str) -> bool:
        """Save a user's search query."""

        query = (query or "").strip()

        if not query:
            return False

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        INSERT INTO search_history (query)
                        VALUES (%s)
                    """, (query,))

            return True

        except Exception:
            logger.exception("Error saving search history")
            return False

    def get_search_history(
        self,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Retrieve recent search history."""

        try:
            limit = max(1, min(int(limit), 100))

            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT id, query, searched_at
                        FROM search_history
                        ORDER BY searched_at DESC, id DESC
                        LIMIT %s
                    """, (limit,))

                    rows = cur.fetchall()

                    return [
                        {
                            "id": row[0],
                            "query": row[1],
                            "searched_at": (
                                row[2].isoformat()
                                if row[2] else ""
                            )
                        }
                        for row in rows
                    ]

        except Exception:
            logger.exception(
                "Error retrieving search history"
            )
            raise

    def clear_search_history(self) -> bool:
        """Clear all search history."""

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        DELETE FROM search_history
                    """)

            return True

        except Exception:
            logger.exception(
                "Error clearing search history"
            )
            return False

