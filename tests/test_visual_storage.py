"""Tests for RecallQ visual-memory persistence."""

import unittest

from helpers import DatabaseTestCase
from database.storage import PersistenceVerificationError


class VisualStorageTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()

        self.user = self.app.config["STORAGE"].get_user_by_email(
            "asha@example.com"
        )
        self.assertIsNotNone(self.user)
        self.user_id = self.user["id"]

        self.storage = self.app.config["STORAGE"]

    def make_image_record(self, with_text=True):
        extracted_text = (
            "Campus placement notice for eligible students."
            if with_text else ""
        )

        chunks = (
            [{"text": extracted_text}]
            if with_text else []
        )

        return {
            "name": "placement_notice.png",
            "extension": ".png",
            "size": 1024,
            "document_hash": None,
            "extracted_text": extracted_text,
            "chunks": chunks,
            "visual_embedding": [0.01] * 512,
            "visual_model_name": "ViT-B-32/laion2b_s34b_b79k",
            "metadata": {
                "ocr_extracted": bool(with_text),
                "ocr_engine": "test-engine" if with_text else None,
                "word_count": len(extracted_text.split()),
                "char_count": len(extracted_text),
            },
        }

    def test_image_with_text_and_embedding_is_saved(self):
        record = self.make_image_record(with_text=True)

        result = self.storage.save_document(
            self.user_id,
            "placement_notice_1.png",
            record,
        )

        self.assertEqual(result["category"], "image")
        self.assertTrue(result["has_text"])
        self.assertEqual(result["chunk_count"], 1)

    def test_image_without_text_can_be_saved_with_embedding(self):
        record = self.make_image_record(with_text=False)

        result = self.storage.save_document(
            self.user_id,
            "blank_image_1.png",
            record,
        )

        self.assertEqual(result["category"], "image")
        self.assertFalse(result["has_text"])
        self.assertEqual(result["chunk_count"], 0)

    def test_image_without_embedding_is_rejected(self):
        record = self.make_image_record(with_text=False)
        record.pop("visual_embedding")

        with self.assertRaisesRegex(
            PersistenceVerificationError,
            "requires a visual embedding",
        ):
            self.storage.save_document(
                self.user_id,
                "invalid_image.png",
                record,
            )

    def test_non_image_without_searchable_text_is_rejected(self):
        record = {
            "name": "empty_document.pdf",
            "extension": ".pdf",
            "size": 100,
            "document_hash": None,
            "extracted_text": "",
            "chunks": [],
            "metadata": {},
        }

        with self.assertRaisesRegex(
            PersistenceVerificationError,
            "no searchable text",
        ):
            self.storage.save_document(
                self.user_id,
                "empty_document.pdf",
                record,
            )
    def test_visual_search_corpus_returns_saved_embeddings(self):
        record = self.make_image_record(with_text=False)

        self.storage.save_document(
            self.user_id,
            "visual_image_1.png",
            record,
        )

        results = self.storage.load_visual_search_corpus(self.user_id)

        self.assertEqual(len(results), 1)

        result = results[0]

        self.assertEqual(result["stored_name"], "visual_image_1.png")
        self.assertEqual(result["extension"], ".png")
        self.assertEqual(len(result["embedding"]), 512)
        self.assertEqual(
            result["model_name"],
            "ViT-B-32/laion2b_s34b_b79k",
        )

    def test_visual_search_corpus_is_user_isolated(self):
        record = self.make_image_record(with_text=False)

        self.storage.save_document(
            self.user_id,
            "asha_image.png",
            record,
        )

        self.assertEqual(
            len(self.storage.load_visual_search_corpus(self.user_id)),
            1,
        )

        self.assertEqual(
            len(self.storage.load_visual_search_corpus(self.user_id + 999)),
            0,
        )

    def test_visual_search_corpus_returns_empty_for_no_images(self):
        results = self.storage.load_visual_search_corpus(self.user_id)

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
