"""
PostgreSQL storage for RecallQ.

Every document, chunk, search and processing-log query is scoped by
``user_id``: one user can never read, change or delete another user's data.
"""
import math
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

import psycopg2
from psycopg2.extras import Json, RealDictCursor, execute_values

from database.connection import get_connection

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
TEXT_EXTENSIONS = (".txt", ".md")

FILE_TYPE_FILTERS = {
    "pdf": (".pdf",),
    "docx": (".docx",),
    "txt": TEXT_EXTENSIONS,
    "image": IMAGE_EXTENSIONS,
    "document": (".pdf", ".docx") + TEXT_EXTENSIONS,
}

DOCUMENT_SORTS = {
    "newest": "d.upload_time DESC, d.id DESC",
    "oldest": "d.upload_time ASC, d.id ASC",
    "name": "LOWER(d.name) ASC, d.id ASC",
    "name_desc": "LOWER(d.name) DESC, d.id DESC",
    "largest": "d.size DESC, d.id DESC",
    "words": "d.word_count DESC, d.id DESC",
}


class EmailAlreadyRegistered(Exception):
    """Raised when registering an e-mail address that already exists."""


class DuplicateDocument(Exception):
    """Raised when the same user stores the same content twice concurrently."""


class PersistenceVerificationError(Exception):
    """Raised when a saved document cannot be read back intact."""


def _iso(value) -> str:
    return value.isoformat() if value else ""


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _document_summary(row: Dict[str, Any]) -> Dict[str, Any]:
    """Lightweight JSON-ready document description (no full text)."""

    metadata = row.get("metadata") or {}

    return {
        "id": row["id"],
        "name": row["name"],
        "stored_name": row["stored_name"],
        "extension": row["extension"],
        "size": row["size"],
        "word_count": row["word_count"],
        "char_count": row.get("char_count"),
        "pages": row.get("pages"),
        "chunk_count": row["chunk_count"],
        "upload_time": _iso(row["upload_time"]),
        "ocr_extracted": row["ocr_extracted"],
        "ocr_engine": row.get("ocr_engine"),
        "privacy_protected": row["privacy_protected"],
        "has_text": (
            bool(row["has_text"])
            if row.get("has_text") is not None
            else bool(row.get("char_count") or row.get("chunk_count"))
        ),
        "has_visual_embedding": bool(row.get("has_visual_embedding", False)),
        "category": "image" if row["extension"] in IMAGE_EXTENSIONS else "document",
        "ocr_pages": metadata.get("ocr_pages"),
    }


class DocumentStorage:
    """Data access layer used by the Flask routes."""

    def __init__(self, *_legacy_args, **_legacy_kwargs):
        # Earlier versions took an upload folder; it is no longer needed here.
        pass

    # ==================================================================
    # USERS
    # ==================================================================

    def create_user(
        self, email: str, display_name: str, password_hash: str
    ) -> Dict[str, Any]:
        """
        Create an account.

        The very first account also adopts documents and searches created
        before accounts existed (rows with no owner), so nothing indexed by
        an earlier RecallQ version is lost.
        """

        try:
            with get_connection() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    # Serialise registrations so "first user" is unambiguous.
                    cur.execute("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE")

                    cur.execute(
                        """
                        INSERT INTO users (email, display_name, password_hash)
                        VALUES (%s, %s, %s)
                        RETURNING id, email, display_name, password_hash, created_at
                        """,
                        (email, display_name, password_hash),
                    )
                    user = dict(cur.fetchone())

                    cur.execute("SELECT COUNT(*) AS total FROM users")
                    adopted = {"documents": 0, "searches": 0}

                    if cur.fetchone()["total"] == 1:
                        cur.execute(
                            "UPDATE documents SET user_id = %s WHERE user_id IS NULL",
                            (user["id"],),
                        )
                        adopted["documents"] = cur.rowcount
                        cur.execute(
                            "UPDATE search_history SET user_id = %s WHERE user_id IS NULL",
                            (user["id"],),
                        )
                        adopted["searches"] = cur.rowcount

                    user["adopted"] = adopted
                    user["created_at"] = _iso(user["created_at"])
                    return user

        except psycopg2.errors.UniqueViolation as error:
            raise EmailAlreadyRegistered(email) from error

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM users WHERE LOWER(email) = LOWER(%s)",
                    (email,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                return dict(row) if row else None

    def record_login(self, user_id: int) -> None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET last_login_at = NOW() WHERE id = %s",
                    (user_id,),
                )

    def update_display_name(self, user_id: int, display_name: str) -> bool:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET display_name = %s WHERE id = %s",
                    (display_name, user_id),
                )
                return cur.rowcount == 1

    def update_password_hash(self, user_id: int, password_hash: str) -> bool:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s",
                    (password_hash, user_id),
                )
                return cur.rowcount == 1

    def delete_user(self, user_id: int) -> bool:
        """Delete an account; documents, chunks, history and logs cascade."""

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
                return cur.rowcount == 1

    # ==================================================================
    # DOCUMENTS
    # ==================================================================

    def find_by_hash(
        self, user_id: int, doc_hash: str
    ) -> Optional[Dict[str, Any]]:
        """Return this user's document with the same SHA-256 hash, if any."""

        if not doc_hash:
            return None

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM documents
                    WHERE user_id = %s AND document_hash = %s
                    """,
                    (user_id, doc_hash),
                )
                row = cur.fetchone()
                return _document_summary(row) if row else None

    def save_document(
        self, user_id: int, stored_name: str, record: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Save a document, its text chunks and optional visual embedding
        atomically. Verify persistence before the original upload is deleted.
        """

        metadata = dict(record.get("metadata") or {})

        chunks = [
            chunk for chunk in (record.get("chunks") or [])
            if (chunk.get("text") if isinstance(chunk, dict) else chunk)
        ]

        chunk_rows = []

        for index, chunk in enumerate(chunks):
            text = (
                chunk.get("text", "")
                if isinstance(chunk, dict)
                else str(chunk)
            )

            words = (
                chunk.get("word_count")
                if isinstance(chunk, dict)
                else None
            ) or len(text.split())

            chunk_rows.append((index, text, words))

        extension = str(record.get("extension", "")).lower()

        if extension and not extension.startswith("."):
            extension = f".{extension}"

        is_image = extension in IMAGE_EXTENSIONS

        extracted_text = record.get("extracted_text", "") or ""

        visual_embedding = record.get("visual_embedding")
        visual_model_name = (
            record.get("visual_model_name")
            or "ViT-B-32/laion2b_s34b_b79k"
        )

        # Validate visual embeddings before opening a transaction.
        has_visual_embedding = visual_embedding is not None
        if is_image:
            if not has_visual_embedding:
                if not chunk_rows:
                    raise PersistenceVerificationError(
                        "Image document requires a visual embedding."
                    )
            else:
                if not isinstance(visual_embedding, (list, tuple)):
                    raise PersistenceVerificationError(
                        "Image document requires a visual embedding."
                    )

                if len(visual_embedding) != 512:
                    raise PersistenceVerificationError(
                        "Visual embedding must contain exactly 512 values."
                    )

                try:
                    visual_embedding = [
                        float(value) for value in visual_embedding
                    ]
                except (TypeError, ValueError, OverflowError) as error:
                    raise PersistenceVerificationError(
                        "Visual embedding contains invalid values."
                    ) from error

                if not all(math.isfinite(value) for value in visual_embedding):
                    raise PersistenceVerificationError(
                        "Visual embedding contains non-finite values."
                    )

                if not visual_model_name:
                    raise PersistenceVerificationError(
                        "Visual embedding model name is missing."
                    )

        elif not chunk_rows:
            raise PersistenceVerificationError(
                "Document has no searchable text."
            )

        try:
            with get_connection() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:

                    # 1. Insert document metadata.
                    cur.execute(
                        """
                        INSERT INTO documents (
                            user_id, stored_name, name, extension, size,
                            document_hash, extracted_text, upload_time,
                            word_count, char_count, pages, chunk_count,
                            ocr_extracted, ocr_engine, privacy_protected,
                            metadata
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s,
                            COALESCE(%s, NOW()),
                            %s, %s, %s, %s, %s, %s, %s, %s
                        )
                        RETURNING *
                        """,
                        (
                            user_id,
                            stored_name,
                            record["name"],
                            record["extension"],
                            record.get("size", 0),
                            record.get("document_hash"),
                            extracted_text,
                            record.get("upload_time"),
                            metadata.get(
                                "word_count",
                                len(extracted_text.split())
                            ),
                            metadata.get(
                                "char_count",
                                len(extracted_text)
                            ),
                            metadata.get("pages"),
                            len(chunk_rows),
                            bool(metadata.get("ocr_extracted", False)),
                            metadata.get("ocr_engine"),
                            bool(record.get("privacy_protected", True)),
                            Json(metadata),
                        ),
                    )

                    document = dict(cur.fetchone())

                    # 2. Insert text chunks when available.
                    if chunk_rows:
                        execute_values(
                            cur,
                            """
                            INSERT INTO document_chunks (
                                document_id, chunk_index,
                                chunk_text, word_count
                            )
                            VALUES %s
                            """,
                            [
                                (document["id"], i, text, words)
                                for i, text, words in chunk_rows
                            ],
                            page_size=500,
                        )

                    # 3. Insert visual embedding for images when available.
                    if is_image and has_visual_embedding:
                        cur.execute(
                            """
                            INSERT INTO document_embeddings (
                                document_id, embedding, model_name
                            )
                            VALUES (%s, %s, %s)
                            """,
                            (
                                document["id"],
                                visual_embedding,
                                visual_model_name,
                            ),
                        )

                    # 4. Verify text persistence.
                    cur.execute(
                        """
                        SELECT COUNT(*) AS stored_chunks,
                               COALESCE(
                                   SUM(LENGTH(chunk_text)), 0
                               ) AS stored_chars
                        FROM document_chunks
                        WHERE document_id = %s
                        """,
                        (document["id"],),
                    )

                    check = cur.fetchone()

                    expected_chars = sum(
                        len(text) for _, text, _ in chunk_rows
                    )

                    if (
                        check["stored_chunks"] != len(chunk_rows)
                        or check["stored_chars"] != expected_chars
                    ):
                        raise PersistenceVerificationError(
                            "Stored chunks do not match the processed document."
                        )

                    # 5. Verify visual embedding persistence.
                    if is_image and has_visual_embedding:
                        cur.execute(
                            """
                            SELECT embedding, model_name
                            FROM document_embeddings
                            WHERE document_id = %s
                            """,
                            (document["id"],),
                        )

                        stored_embedding = cur.fetchone()

                        if not stored_embedding:
                            raise PersistenceVerificationError(
                                "Visual embedding was not persisted."
                            )

                        saved_vector = stored_embedding["embedding"]

                        if (
                            len(saved_vector) != 512
                            or stored_embedding["model_name"]
                            != visual_model_name
                        ):
                            raise PersistenceVerificationError(
                                "Stored visual embedding is invalid."
                            )

                        # PostgreSQL REAL values have float32 precision.
                        if not all(
                            math.isclose(
                                saved,
                                original,
                                rel_tol=1e-6,
                                abs_tol=1e-6,
                            )
                            for saved, original in zip(
                                saved_vector, visual_embedding
                            )
                        ):
                            raise PersistenceVerificationError(
                                "Stored visual embedding does not match."
                            )

                    # Correctly identify image-only documents.
                    document["has_text"] = bool(
                        extracted_text.strip() or chunk_rows
                    )

                    return _document_summary(document)

        except psycopg2.errors.UniqueViolation as error:
            raise DuplicateDocument(
                record.get("document_hash")
            ) from error
    def get_document(
        self, user_id: int, stored_name: str, with_chunks: bool = True
    ) -> Optional[Dict[str, Any]]:
        """Full document (text + chunks) if it belongs to ``user_id``."""

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT d.*,
                           EXISTS (
                               SELECT 1
                               FROM document_embeddings e
                               WHERE e.document_id = d.id
                           ) AS has_visual_embedding
                    FROM documents d
                    WHERE d.user_id = %s AND d.stored_name = %s
                    """,
                    (user_id, stored_name),
                )
                row = cur.fetchone()

                if not row:
                    return None

                document = _document_summary(row)
                document["document_hash"] = (row["document_hash"] or "").strip() or None
                document["extracted_text"] = row["extracted_text"] or ""
                document["metadata"] = {
                    **(row["metadata"] or {}),
                    "word_count": row["word_count"],
                    "char_count": row["char_count"],
                    "pages": row["pages"],
                    "chunk_count": row["chunk_count"],
                    "ocr_extracted": row["ocr_extracted"],
                    "ocr_engine": row["ocr_engine"],
                }
                document["chunks"] = []

                if with_chunks:
                    cur.execute(
                        """
                        SELECT chunk_index, chunk_text, word_count
                        FROM document_chunks
                        WHERE document_id = %s
                        ORDER BY chunk_index
                        """,
                        (row["id"],),
                    )
                    document["chunks"] = [
                        {
                            "chunk_id": item["chunk_index"],
                            "text": item["chunk_text"],
                            "word_count": item["word_count"]
                            or len(item["chunk_text"].split()),
                        }
                        for item in cur.fetchall()
                    ]

                return document

    def list_documents(
        self,
        user_id: int,
        query: str = "",
        file_type: str = "",
        sort: str = "newest",
        page: int = 1,
        per_page: int = 20,
    ) -> Dict[str, Any]:
        """Paginated, filterable list of the user's documents."""

        page = max(1, int(page))
        per_page = max(1, min(int(per_page), 100))
        order_by = DOCUMENT_SORTS.get(sort, DOCUMENT_SORTS["newest"])

        conditions = ["d.user_id = %s"]
        params: List[Any] = [user_id]

        if query:
            conditions.append("d.name ILIKE %s ESCAPE '\\'")
            params.append(f"%{_like_escape(query.strip())}%")

        extensions = FILE_TYPE_FILTERS.get(file_type)
        if extensions:
            conditions.append("d.extension = ANY(%s)")
            params.append(list(extensions))

        where = " AND ".join(conditions)

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"SELECT COUNT(*) AS total FROM documents d WHERE {where}",
                    params,
                )
                total = cur.fetchone()["total"]

                cur.execute(
                    f"""
                    SELECT d.id, d.name, d.stored_name, d.extension, d.size,
                           d.word_count, d.char_count, d.pages, d.chunk_count,
                           d.upload_time, d.ocr_extracted, d.ocr_engine,
                           d.privacy_protected, d.metadata,
                           (d.char_count > 0) AS has_text
                    FROM documents d
                    WHERE {where}
                    ORDER BY {order_by}
                    LIMIT %s OFFSET %s
                    """,
                    params + [per_page, (page - 1) * per_page],
                )
                items = [_document_summary(row) for row in cur.fetchall()]

        return {
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": max(1, -(-total // per_page)),
        }

    def delete_documents(
        self, user_id: int, stored_names: Iterable[str]
    ) -> List[Dict[str, Any]]:
        """Delete the given documents of this user; returns what was deleted."""

        names = [name for name in dict.fromkeys(stored_names) if name]
        if not names:
            return []

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    DELETE FROM documents
                    WHERE user_id = %s AND stored_name = ANY(%s)
                    RETURNING stored_name, name
                    """,
                    (user_id, names),
                )
                return [dict(row) for row in cur.fetchall()]

    def stored_names(self, user_id: int) -> List[str]:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT stored_name FROM documents WHERE user_id = %s", (user_id,)
                )
                return [row[0] for row in cur.fetchall()]

    def delete_all_documents(self, user_id: int) -> List[Dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    DELETE FROM documents WHERE user_id = %s
                    RETURNING stored_name, name
                    """,
                    (user_id,),
                )
                return [dict(row) for row in cur.fetchall()]

    def delete_document(self, user_id: int, stored_name: str) -> bool:
        return bool(self.delete_documents(user_id, [stored_name]))

    # ==================================================================
    # SEARCH CORPUS
    # ==================================================================

    def corpus_signature(self, user_id: int) -> tuple:
        """Content-aware fingerprint that changes whenever the user's corpus changes."""

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH user_docs AS (
                        SELECT id, stored_name, name, extension, size,
                               document_hash, extracted_text, upload_time,
                               word_count, char_count, chunk_count,
                               ocr_extracted, privacy_protected, metadata
                        FROM documents
                        WHERE user_id = %s
                    ),
                    doc_sig AS (
                        SELECT COUNT(*) AS doc_count,
                               COALESCE(MAX(id), 0) AS max_doc_id,
                               COALESCE(SUM(chunk_count), 0) AS total_chunks,
                               COALESCE(
                                   md5(string_agg(
                                       md5(jsonb_build_array(
                                           id,
                                           stored_name,
                                           name,
                                           extension,
                                           size,
                                           document_hash,
                                           upload_time,
                                           word_count,
                                           char_count,
                                           chunk_count,
                                           ocr_extracted,
                                           privacy_protected,
                                           md5(COALESCE(extracted_text, '')),
                                           md5(COALESCE(metadata::text, ''))
                                       )::text),
                                       ',' ORDER BY id
                                   )),
                                   ''
                               ) AS doc_digest
                        FROM user_docs
                    ),
                    chunk_sig AS (
                        SELECT COUNT(*) AS chunk_rows,
                               COALESCE(
                                   md5(string_agg(
                                       md5(jsonb_build_array(
                                           c.id,
                                           c.document_id,
                                           c.chunk_index,
                                           c.word_count,
                                           md5(COALESCE(c.chunk_text, ''))
                                       )::text),
                                       ',' ORDER BY c.document_id, c.chunk_index, c.id
                                   )),
                                   ''
                               ) AS chunk_digest
                        FROM document_chunks c
                        JOIN user_docs d ON d.id = c.document_id
                    ),
                    emb_sig AS (
                        SELECT COUNT(*) AS emb_count,
                               COALESCE(
                                   md5(string_agg(
                                       md5(jsonb_build_array(
                                           e.document_id,
                                           e.model_name,
                                           e.created_at,
                                           md5(e.embedding::text)
                                       )::text),
                                       ',' ORDER BY e.document_id
                                   )),
                                   ''
                               ) AS emb_digest
                        FROM document_embeddings e
                        JOIN user_docs d ON d.id = e.document_id
                    )
                    SELECT doc_sig.doc_count,
                           doc_sig.max_doc_id,
                           doc_sig.total_chunks,
                           doc_sig.doc_digest,
                           chunk_sig.chunk_rows,
                           chunk_sig.chunk_digest,
                           emb_sig.emb_count,
                           emb_sig.emb_digest
                    FROM doc_sig, chunk_sig, emb_sig
                    """,
                    (user_id,),
                )
                return tuple(cur.fetchone())

    def load_search_corpus(self, user_id: int) -> List[Dict[str, Any]]:
        """Every chunk of the user's documents with its document details."""

        with get_connection() as conn:
            with conn.cursor(
                name="recallq_corpus", cursor_factory=RealDictCursor
            ) as cur:
                cur.itersize = 2000
                cur.execute(
                    """
                    SELECT d.id AS document_id, d.stored_name, d.name,
                           d.extension, d.size, d.upload_time, d.word_count,
                           d.ocr_extracted, d.privacy_protected,
                           c.chunk_index, c.chunk_text
                    FROM documents d
                    JOIN document_chunks c ON c.document_id = d.id
                    WHERE d.user_id = %s
                    ORDER BY d.id, c.chunk_index
                    """,
                    (user_id,),
                )
                return [dict(row) for row in cur]

    def load_visual_search_corpus(self, user_id: int) -> List[Dict[str, Any]]:
        """Load image embeddings belonging only to the specified user."""

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        d.id AS document_id,
                        d.stored_name,
                        d.name,
                        d.extension,
                        d.size,
                        d.upload_time,
                        e.embedding,
                        e.model_name
                    FROM documents d
                    JOIN document_embeddings e
                        ON e.document_id = d.id
                    WHERE d.user_id = %s
                      AND LOWER(d.extension) = ANY(%s)
                    ORDER BY d.id
                    """,
                    (user_id, list(IMAGE_EXTENSIONS)),
                )

                return [dict(row) for row in cur]

    # ==================================================================
    # SEARCH HISTORY
    # ==================================================================

    def save_search(
        self, user_id: int, query: str, result_count: Optional[int] = None
    ) -> Optional[int]:
        query = (query or "").strip()
        if not query:
            return None

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO search_history (user_id, query, result_count)
                    VALUES (%s, %s, %s)
                    RETURNING id
                    """,
                    (user_id, query[:500], result_count),
                )
                return cur.fetchone()[0]

    def get_search_history(
        self, user_id: int, limit: int = 20, offset: int = 0
    ) -> Dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT COUNT(*) AS total FROM search_history WHERE user_id = %s",
                    (user_id,),
                )
                total = cur.fetchone()["total"]

                cur.execute(
                    """
                    SELECT id, query, searched_at, result_count
                    FROM search_history
                    WHERE user_id = %s
                    ORDER BY searched_at DESC, id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (user_id, limit, offset),
                )
                items = [
                    {
                        "id": row["id"],
                        "query": row["query"],
                        "searched_at": _iso(row["searched_at"]),
                        "result_count": row["result_count"],
                    }
                    for row in cur.fetchall()
                ]

        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def delete_search(self, user_id: int, search_id: int) -> bool:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM search_history WHERE user_id = %s AND id = %s",
                    (user_id, search_id),
                )
                return cur.rowcount == 1

    def clear_search_history(self, user_id: int) -> int:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM search_history WHERE user_id = %s", (user_id,)
                )
                return cur.rowcount

    # ==================================================================
    # PROCESSING LOG
    # ==================================================================

    def log_processing_event(
        self,
        user_id: int,
        file_name: str,
        status: str,
        message: str = "",
        extension: str = "",
        size: Optional[int] = None,
        stored_name: Optional[str] = None,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Best-effort audit of an upload attempt; never breaks an upload."""

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO processing_events (
                            user_id, file_name, extension, size, status,
                            message, stored_name, duration_ms
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            user_id, file_name[:255], extension[:10], size,
                            status, message, stored_name, duration_ms,
                        ),
                    )
        except Exception:
            logger.exception("Could not record processing event for %s", file_name)

    # ==================================================================
    # DASHBOARD
    # ==================================================================

    def get_stats(
        self, user_id: int, activity_days: int = 14, tz_offset_minutes: int = 0
    ) -> Dict[str, Any]:
        """Dashboard figures, all computed from the user's own rows."""

        since = datetime.now(timezone.utc) - timedelta(days=30)
        # Shift timestamps into the viewer's local day (minutes east of UTC).
        shift = f"{int(tz_offset_minutes)} minutes"

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT COUNT(*) AS documents,
                           COALESCE(SUM(chunk_count), 0) AS chunks,
                           COALESCE(SUM(word_count), 0) AS words,
                           COALESCE(SUM(size), 0) AS original_bytes,
                           COALESCE(SUM(OCTET_LENGTH(extracted_text)), 0) AS text_bytes,
                           COUNT(*) FILTER (WHERE ocr_extracted) AS ocr_documents,
                           MIN(upload_time) AS first_upload,
                           MAX(upload_time) AS last_upload
                    FROM documents WHERE user_id = %s
                    """,
                    (user_id,),
                )
                totals = dict(cur.fetchone())

                cur.execute(
                    """
                    SELECT COALESCE(SUM(OCTET_LENGTH(c.chunk_text)), 0) AS chunk_bytes
                    FROM document_chunks c
                    JOIN documents d ON d.id = c.document_id
                    WHERE d.user_id = %s
                    """,
                    (user_id,),
                )
                chunk_bytes = cur.fetchone()["chunk_bytes"]

                cur.execute(
                    """
                    SELECT COALESCE(extension, 'unknown') AS extension,
                           COUNT(*) AS total
                    FROM documents WHERE user_id = %s
                    GROUP BY COALESCE(extension, 'unknown')
                    ORDER BY total DESC
                    """,
                    (user_id,),
                )
                by_type = {row["extension"]: row["total"] for row in cur.fetchall()}

                cur.execute(
                    """
                    SELECT COUNT(*) AS total,
                           COUNT(*) FILTER (
                               WHERE searched_at >= NOW() - INTERVAL '7 days'
                           ) AS last_7_days
                    FROM search_history WHERE user_id = %s
                    """,
                    (user_id,),
                )
                searches = dict(cur.fetchone())

                cur.execute(
                    """
                    SELECT status, COUNT(*) AS total
                    FROM processing_events
                    WHERE user_id = %s AND created_at >= %s
                    GROUP BY status
                    """,
                    (user_id, since),
                )
                processing = {"processed": 0, "duplicate": 0, "failed": 0}
                processing.update(
                    {row["status"]: row["total"] for row in cur.fetchall()}
                )

                cur.execute(
                    """
                    SELECT file_name, status, message, stored_name, created_at,
                           duration_ms
                    FROM processing_events
                    WHERE user_id = %s
                    ORDER BY created_at DESC, id DESC
                    LIMIT 6
                    """,
                    (user_id,),
                )
                recent_processing = [
                    {**dict(row), "created_at": _iso(row["created_at"])}
                    for row in cur.fetchall()
                ]

                cur.execute(
                    """
                    SELECT id, name, stored_name, extension, size, word_count,
                           char_count, pages, chunk_count, upload_time,
                           ocr_extracted, ocr_engine, privacy_protected, metadata
                    FROM documents WHERE user_id = %s
                    ORDER BY upload_time DESC, id DESC
                    LIMIT 5
                    """,
                    (user_id,),
                )
                recent_documents = [_document_summary(row) for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT id, query, searched_at, result_count
                    FROM search_history WHERE user_id = %s
                    ORDER BY searched_at DESC, id DESC
                    LIMIT 5
                    """,
                    (user_id,),
                )
                recent_searches = [
                    {**dict(row), "searched_at": _iso(row["searched_at"])}
                    for row in cur.fetchall()
                ]

                cur.execute(
                    """
                    WITH days AS (
                        SELECT generate_series(
                            ((NOW() AT TIME ZONE 'UTC') + %(shift)s::interval)::date
                                - (%(days)s - 1),
                            ((NOW() AT TIME ZONE 'UTC') + %(shift)s::interval)::date,
                            INTERVAL '1 day'
                        )::date AS day
                    )
                    SELECT days.day,
                        (SELECT COUNT(*) FROM documents d
                          WHERE d.user_id = %(user)s
                            AND ((d.upload_time AT TIME ZONE 'UTC')
                                 + %(shift)s::interval)::date = days.day
                        ) AS documents,
                        (SELECT COUNT(*) FROM search_history s
                          WHERE s.user_id = %(user)s
                            AND ((s.searched_at AT TIME ZONE 'UTC')
                                 + %(shift)s::interval)::date = days.day
                        ) AS searches
                    FROM days ORDER BY days.day
                    """,
                    {"days": activity_days, "user": user_id, "shift": shift},
                )
                activity = [
                    {
                        "date": row["day"].isoformat(),
                        "documents": row["documents"],
                        "searches": row["searches"],
                    }
                    for row in cur.fetchall()
                ]

        return {
            "documents": totals["documents"],
            "chunks": totals["chunks"],
            "words": totals["words"],
            "ocr_documents": totals["ocr_documents"],
            "original_bytes_processed": totals["original_bytes"],
            "stored_text_bytes": totals["text_bytes"] + chunk_bytes,
            "first_upload": _iso(totals["first_upload"]),
            "last_upload": _iso(totals["last_upload"]),
            "by_type": by_type,
            "searches": searches,
            "processing_30_days": processing,
            "recent_processing": recent_processing,
            "recent_documents": recent_documents,
            "recent_searches": recent_searches,
            "activity": activity,
        }

    # ==================================================================
    # TIMELINE
    # ==================================================================

    def get_timeline(
        self,
        user_id: int,
        kind: str = "all",
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 40,
        offset: int = 0,
        tz_offset_minutes: int = 0,
    ) -> Dict[str, Any]:
        """Chronological feed of processed documents and searches."""

        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        shift = f"{int(tz_offset_minutes)} minutes"

        parts = []
        params: List[Any] = []

        def date_clause(column: str) -> str:
            # Compare calendar days in the user's time zone.
            local_day = f"(({column} AT TIME ZONE 'UTC') + %s::interval)::date"
            clause = ""
            if date_from:
                clause += f" AND {local_day} >= %s::date"
                params.extend([shift, date_from])
            if date_to:
                clause += f" AND {local_day} <= %s::date"
                params.extend([shift, date_to])
            return clause

        if kind in ("all", "documents"):
            params.append(user_id)
            parts.append(
                """
                SELECT 'document' AS kind, d.upload_time AS at, d.name AS title,
                       d.stored_name AS ref, d.extension, d.word_count,
                       d.chunk_count, d.ocr_extracted, NULL::int AS result_count
                FROM documents d WHERE d.user_id = %s
                """
                + date_clause("d.upload_time")
            )

        if kind in ("all", "searches"):
            params.append(user_id)
            parts.append(
                """
                SELECT 'search' AS kind, s.searched_at AS at, s.query AS title,
                       s.id::text AS ref, NULL AS extension, NULL::int AS word_count,
                       NULL::int AS chunk_count, NULL::boolean AS ocr_extracted,
                       s.result_count
                FROM search_history s WHERE s.user_id = %s
                """
                + date_clause("s.searched_at")
            )

        if not parts:
            return {"items": [], "has_more": False, "offset": offset}

        sql = (
            " UNION ALL ".join(parts)
            + " ORDER BY at DESC, ref DESC LIMIT %s OFFSET %s"
        )
        params.extend([limit + 1, offset])

        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        items = [{**dict(row), "at": _iso(row["at"])} for row in rows[:limit]]
        return {
            "items": items,
            "has_more": len(rows) > limit,
            "offset": offset,
            "next_offset": offset + len(items),
        }
