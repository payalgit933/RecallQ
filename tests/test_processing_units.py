"""Unit tests: extraction, cleaning, OCR, chunking, validation, privacy."""

import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from helpers import sample  # noqa: F401  (sets sys.path)

from services.chunker import chunk_text
from services.extractor import clean_text, extract_document_text
from services.ocr import available_engines, prepare_image
from services.privacy import compute_file_hash, purge_original_upload
from services.validation import clean_display_name, validate_file_signature


class ExtractionTests(unittest.TestCase):

    def test_txt_extraction(self):
        result = extract_document_text(sample("Software_Engineering_Lecture_Notes.txt"), ".txt")
        self.assertTrue(result["success"])
        self.assertGreater(result["word_count"], 50)
        self.assertIn("software engineering", result["text"].lower())

    def test_docx_extraction_includes_tables_in_order(self):
        result = extract_document_text(sample("Summer_Internship_Guidelines_2026.docx"), ".docx")
        self.assertTrue(result["success"])
        self.assertIn("internship", result["text"].lower())
        self.assertIn("eligibility", result["text"].lower())

    def test_pdf_extraction(self):
        result = extract_document_text(sample("Infosys_Campus_Drive_Eligibility.pdf"), ".pdf")
        self.assertTrue(result["success"])
        self.assertIn("infosys", result["text"].lower())
        self.assertIn("60%", result["text"])
        self.assertEqual(result["pages"], 1)
        self.assertFalse(result["ocr_extracted"])

    def test_empty_txt_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.txt"
            path.write_text("   \n", encoding="utf-8")
            result = extract_document_text(path, ".txt")
        self.assertFalse(result["success"])
        self.assertIn("empty", result["error"].lower())

    def test_txt_encodings(self):
        with tempfile.TemporaryDirectory() as folder:
            utf16 = Path(folder) / "u16.txt"
            utf16.write_text("Résumé deadline Friday", encoding="utf-16")
            cp1252 = Path(folder) / "cp.txt"
            cp1252.write_bytes("Price €100 – final".encode("cp1252"))
            self.assertIn("Résumé", extract_document_text(utf16, ".txt")["text"])
            self.assertIn("€100", extract_document_text(cp1252, ".txt")["text"])

    def test_unsupported_extension(self):
        result = extract_document_text(Path("whatever.exe"), ".exe")
        self.assertFalse(result["success"])
        self.assertIn("unsupported", result["error"].lower())

    def test_corrupt_pdf_reports_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broken.pdf"
            path.write_bytes(b"%PDF-1.4 this is not really a pdf")
            result = extract_document_text(path, ".pdf")
        self.assertFalse(result["success"])
        self.assertTrue(result["error"])


class CleaningTests(unittest.TestCase):

    def test_clean_text_fixes_hyphenation_and_whitespace(self):
        raw = "Eligi-\nbility  criteria\r\n\r\n\r\n\tMinimum\u00a060%\x00 marks\ufffd"
        cleaned = clean_text(raw)
        self.assertIn("Eligibility criteria", cleaned)
        self.assertNotIn("\x00", cleaned)
        self.assertNotIn("\ufffd", cleaned)
        self.assertNotIn("\n\n\n", cleaned)
        self.assertIn("Minimum 60% marks", cleaned)


@unittest.skipUnless(available_engines(), "No OCR engine installed on this machine")
class OcrTests(unittest.TestCase):

    def test_image_ocr_reads_notice(self):
        result = extract_document_text(sample("Campus_Placement_Notice.png"), ".png")
        self.assertTrue(result["success"])
        self.assertTrue(result["ocr_extracted"])
        self.assertIn(result["engine"], ["Windows Native OCR", "RapidOCR", "Tesseract OCR"])
        text = result["text"].lower()
        # Preprocessing (upscaling) makes these words readable.
        for word in ("placement", "infosys", "specialist", "coding challenge"):
            self.assertIn(word, text)

    def test_blank_image_is_not_a_fake_success(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blank.png"
            Image.new("RGB", (800, 400), "white").save(path)
            result = extract_document_text(path, ".png")
        self.assertFalse(result["success"])
        self.assertEqual(result["text"], "")
        self.assertIn("no readable text", result["error"].lower())

    def test_scanned_pdf_uses_ocr(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            image = Image.open(sample("Campus_Placement_Notice.png")).convert("RGB")
            pdf_path = Path(folder) / "scan.pdf"
            image.save(pdf_path, "PDF")
            result = extract_document_text(pdf_path, ".pdf")
        self.assertTrue(result["success"], result["error"])
        self.assertTrue(result["ocr_extracted"])
        self.assertEqual(result["ocr_pages"], 1)
        self.assertIn("placement", result["text"].lower())


class OcrPreprocessingTests(unittest.TestCase):

    def test_small_images_are_upscaled_and_large_ones_capped(self):
        from PIL import Image

        small = prepare_image(Image.new("RGB", (600, 200), "white"))
        self.assertEqual(small.mode, "L")
        self.assertGreaterEqual(max(small.size), 1700)

        large = prepare_image(Image.new("RGB", (8000, 3000), "white"))
        self.assertLessEqual(max(large.size), 2600)

    def test_transparent_png_is_flattened(self):
        from PIL import Image

        prepared = prepare_image(Image.new("RGBA", (100, 100), (0, 0, 0, 0)))
        self.assertEqual(prepared.getpixel((5, 5)), 255)


class ChunkingTests(unittest.TestCase):

    def test_chunks_respect_sentences_and_overlap(self):
        sentences = [f"Sentence number {i} talks about topic {i} in detail." for i in range(60)]
        chunks = chunk_text(" ".join(sentences), target_words_per_chunk=50, overlap_words=10)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertIn("chunk_id", chunk)
            self.assertTrue(chunk["text"].endswith("."), chunk["text"][-30:])
            self.assertLessEqual(chunk["word_count"], 50 + 10)
        # Overlap: the last sentence of chunk 0 starts chunk 1.
        last_sentence = chunks[0]["text"].split(". ")[-1]
        self.assertTrue(chunks[1]["text"].startswith(last_sentence.rstrip(".")))

    def test_short_text_is_one_chunk(self):
        chunks = chunk_text("Just a short note.")
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["word_count"], 4)

    def test_very_long_sentence_is_split(self):
        chunks = chunk_text("word " * 500, target_words_per_chunk=100, overlap_words=0)
        self.assertEqual(len(chunks), 5)

    def test_empty_text(self):
        self.assertEqual(chunk_text("   "), [])


class ValidationTests(unittest.TestCase):

    def test_display_names_keep_unicode_but_drop_paths(self):
        self.assertEqual(clean_display_name("C:\\fakepath\\नोट्स 2026.txt"), "नोट्स 2026.txt")
        self.assertEqual(clean_display_name("../../etc/passwd"), "passwd")
        self.assertEqual(clean_display_name('bad<name>?.pdf'), "bad_name__.pdf")
        self.assertEqual(clean_display_name(""), "")

    def test_signatures(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            fake_pdf = folder / "fake.pdf"
            fake_pdf.write_text("hello", encoding="utf-8")
            self.assertIsNotNone(validate_file_signature(fake_pdf, ".pdf"))
            self.assertIsNone(validate_file_signature(sample("Infosys_Campus_Drive_Eligibility.pdf"), ".pdf"))

            fake_docx = folder / "fake.docx"
            with zipfile.ZipFile(fake_docx, "w") as archive:
                archive.writestr("hello.txt", "not word")
            self.assertIsNotNone(validate_file_signature(fake_docx, ".docx"))

            binary_txt = folder / "bin.txt"
            binary_txt.write_bytes(b"abc\x00\x01\x02")
            self.assertIsNotNone(validate_file_signature(binary_txt, ".txt"))

            png_named_jpg = folder / "pic.jpg"
            png_named_jpg.write_bytes(sample("Campus_Placement_Notice.png").read_bytes())
            self.assertIn("does not match", validate_file_signature(png_named_jpg, ".jpg"))


class PrivacyTests(unittest.TestCase):

    def test_hash_and_purge(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secret.txt"
            path.write_text("Confidential", encoding="utf-8")
            self.assertEqual(len(compute_file_hash(path)), 64)
            self.assertTrue(purge_original_upload(path))
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
