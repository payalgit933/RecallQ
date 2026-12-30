"""
Document processing pipeline for RecallQ.

    upload -> validate -> hash -> duplicate check -> extract (OCR if needed)
    -> clean -> chunk -> save in PostgreSQL (verified) -> delete original

The temporary copy of the upload is always removed when processing ends.
It is only removed on success AFTER the database confirmed the memory was
stored, so a stored memory never depends on a file that no longer exists.
"""

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict
from uuid import uuid4

from database.storage import (
    DocumentStorage,
    DuplicateDocument,
    PersistenceVerificationError,
)
from services.chunker import chunk_text
from services.extractor import extract_document_text
from services.privacy import compute_file_hash, purge_original_upload
from services.validation import (
    ALLOWED_EXTENSIONS,
    IMAGE_EXTENSIONS,
    clean_display_name,
    extension_of,
    human_types,
    validate_file_signature,
)

logger = logging.getLogger(__name__)


def _outcome(status, name, message, **extra) -> Dict[str, Any]:
    return {"status": status, "name": name, "message": message, **extra}


def process_upload(
    storage: DocumentStorage,
    user_id: int,
    file_storage,
    work_dir: Path,
    max_file_bytes: int,
) -> Dict[str, Any]:
    """Process one uploaded file for one user and report what happened."""

    started = time.monotonic()
    name = clean_display_name(getattr(file_storage, "filename", ""))
    extension = extension_of(name)
    size = None
    temp_path = None
    retained_path = None
    saved_to_db = False

    def finish(outcome: Dict[str, Any]) -> Dict[str, Any]:
        duration = int((time.monotonic() - started) * 1000)
        outcome["duration_ms"] = duration
        storage.log_processing_event(
            user_id,
            file_name=name or "(unnamed file)",
            status=outcome["status"],
            message=outcome["message"],
            extension=extension,
            size=size,
            stored_name=outcome.get("stored_name"),
            duration_ms=duration,
        )
        return outcome

    if not name:
        return finish(_outcome("failed", "(unnamed file)", "The file has no name."))

    if extension not in ALLOWED_EXTENSIONS:
        return finish(_outcome(
            "failed", name,
            f"'{extension or 'no extension'}' files are not supported. "
            f"Upload {human_types()}.",
        ))

    work_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{extension}"
    temp_path = work_dir / f"{stored_name}.part"

    try:
        file_storage.save(temp_path)
        size = temp_path.stat().st_size

        if size == 0:
            return finish(_outcome("failed", name, "The file is empty (0 bytes)."))

        if size > max_file_bytes:
            limit_mb = max_file_bytes // (1024 * 1024)
            return finish(_outcome(
                "failed", name, f"The file is larger than the {limit_mb} MB limit."
            ))

        signature_error = validate_file_signature(temp_path, extension)
        if signature_error:
            return finish(_outcome("failed", name, signature_error))

        document_hash = compute_file_hash(temp_path)
        if not document_hash:
            return finish(_outcome("failed", name, "The file could not be read."))

        existing = storage.find_by_hash(user_id, document_hash)
        if existing:
            return finish(_outcome(
                "duplicate", name,
                f"Already in your memory as '{existing['name']}'.",
                stored_name=existing["stored_name"],
                document=existing,
            ))

        is_image = extension in IMAGE_EXTENSIONS

        extraction = extract_document_text(temp_path, extension)


        # Non-image documents still require successfully extracted text.
        if not extraction.get("success") and not is_image:
            return finish(_outcome(
                "failed", name,
                extraction.get("error") or "No readable text could be extracted.",
            ))

        # Images can become visual memories even when OCR finds no text.
        text = extraction.get("text") or ""
        chunks = chunk_text(text) if text.strip() else []

        visual_embedding = None
        visual_model_name = None

        if is_image:
            # Import lazily so ordinary documents don't load PyTorch/OpenCLIP.
            try:
                from services.clip_engine import generate_image_embedding

                visual_embedding = generate_image_embedding(temp_path)
                visual_model_name = "ViT-B-32/laion2b_s34b_b79k"
            except Exception as error:
                logger.warning("Visual embedding failed for %s: %s", name, error)
                if not chunks:
                    return finish(_outcome(
                        "failed",
                        name,
                        extraction.get("error")
                        or "No readable text was found and visual indexing failed.",
                    ))

        record = {
            "name": name,
            "extension": extension,
            "size": size,
            "document_hash": document_hash,
            "upload_time": datetime.now(timezone.utc),
            "extracted_text": text,
            "chunks": chunks,
            "privacy_protected": True,
            "metadata": {
                "word_count": extraction.get("word_count", len(text.split())),
                "char_count": extraction.get("char_count", len(text)),
                "pages": extraction.get("pages"),
                "chunk_count": len(chunks),
                "ocr_extracted": bool(extraction.get("ocr_extracted")),
                "ocr_engine": extraction.get("engine"),
                "ocr_pages": extraction.get("ocr_pages", 0),
                "source_kind": "image" if is_image else "document",
                "visual_indexed": visual_embedding is not None,
            },
        }

        if is_image and visual_embedding is not None:
            record["visual_embedding"] = visual_embedding
            record["visual_model_name"] = visual_model_name

        final_path = work_dir / stored_name
        temp_path.replace(final_path)
        temp_path = None
        retained_path = final_path

        try:
            document = storage.save_document(user_id, stored_name, record)
            saved_to_db = True
        except DuplicateDocument:
            # Same file uploaded twice at the same moment.
            existing = storage.find_by_hash(user_id, document_hash) or {}
            return finish(_outcome(
                "duplicate", name,
                f"Already in your memory as '{existing.get('name', name)}'.",
                stored_name=existing.get("stored_name"),
                document=existing or None,
            ))
        except PersistenceVerificationError as error:
            return finish(_outcome("failed", name, f"Could not be saved: {error}"))

        ocr_note = ""
        if record["metadata"]["ocr_extracted"]:
            ocr_note = f" (text read with {extraction.get('engine')})"

        if is_image and not text.strip():
            success_message = (
                "Saved visual memory successfully. OCR could not read text, "
                "but the image can still be found using visual search."
            )
        else:
            success_message = (
                f"Processed {record['metadata']['word_count']} words into "
                f"{len(chunks)} searchable chunk(s){ocr_note}."
            )

        return finish(_outcome(
            "processed", name,
            success_message,
            stored_name=stored_name,
            document=document,
        ))

    except Exception:
        logger.exception("Unexpected error while processing %s", name)
        return finish(_outcome(
            "failed", name, "An unexpected error occurred while processing the file."
        ))

    finally:
        if temp_path is not None:
            purge_original_upload(temp_path)
        if retained_path is not None and not saved_to_db:
            purge_original_upload(retained_path)
