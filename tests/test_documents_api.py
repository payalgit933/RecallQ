"""Upload pipeline, document memory management and preview."""

import os
import unittest
from unittest import mock

from helpers import DatabaseTestCase, sample

from services.ocr import available_engines

PDF = sample("Infosys_Campus_Drive_Eligibility.pdf")
DOCX = sample("Summer_Internship_Guidelines_2026.docx")
TXT = sample("Software_Engineering_Lecture_Notes.txt")
PNG = sample("Campus_Placement_Notice.png")


class UploadTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()
        self.upload_dir = self.app.config["UPLOAD_FOLDER"]
        for path in self.upload_dir.iterdir():
            if path.is_file():
                path.unlink()

    def leftover_files(self):
        return [p for p in self.upload_dir.iterdir() if p.is_file()]

    def part_files(self):
        return [
            p for p in self.upload_dir.iterdir()
            if p.is_file() and p.name.endswith(".part")
        ]

    def upload_with_visual_embedding(self, *files):
        """Upload images using a predictable fake CLIP embedding."""

        import sys

        fake_clip = mock.Mock()
        fake_clip.generate_image_embedding.return_value = [0.01] * 512

        original_module = sys.modules.get("services.clip_engine")
        sys.modules["services.clip_engine"] = fake_clip

        try:
            return self.upload(*files)
        finally:
            if original_module is None:
                sys.modules.pop("services.clip_engine", None)
            else:
                sys.modules["services.clip_engine"] = original_module

    def test_upload_three_documents(self):
        response = self.upload(PDF, DOCX, TXT)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["summary"], {"processed": 3, "duplicate": 0, "failed": 0})

        for result in data["results"]:
            self.assertEqual(result["status"], "processed")
            self.assertGreater(result["document"]["chunk_count"], 0)

        listing = self.client.get("/files").get_json()
        self.assertEqual(listing["total"], 3)
        self.assertEqual(
            {f["name"] for f in listing["items"]},
            {PDF.name, DOCX.name, TXT.name},
        )

        # Originals are retained at their stored filenames with no .part files left.
        expected_stored = {r["stored_name"] for r in data["results"]}
        for stored_name in expected_stored:
            self.assertTrue((self.upload_dir / stored_name).is_file())
        self.assertEqual({p.name for p in self.leftover_files()}, expected_stored)
        self.assertEqual(self.part_files(), [])

    def test_persisted_text_and_chunks(self):
        self.upload(PDF)

        stored = self.client.get("/files").get_json()["items"][0]["stored_name"]
        document = self.client.get(f"/document/{stored}").get_json()

        self.assertIn("Infosys", document["extracted_text"])
        self.assertEqual(len(document["chunks"]), document["chunk_count"])
        self.assertEqual(len(document["document_hash"]), 64)
        self.assertTrue(document["privacy_protected"])

    def test_duplicate_detection(self):
        first = self.upload(TXT).get_json()["results"][0]
        original_stored = first["stored_name"]

        response = self.upload((TXT.read_bytes(), "Copy_of_notes.txt"))

        self.assertEqual(response.status_code, 200)

        result = response.get_json()["results"][0]
        self.assertEqual(result["status"], "duplicate")
        self.assertIn(TXT.name, result["message"])
        self.assertTrue(response.get_json()["files"][0]["redundancy_prevented"])
        self.assertEqual(self.client.get("/files").get_json()["total"], 1)
        self.assertTrue((self.upload_dir / original_stored).is_file())
        self.assertEqual({p.name for p in self.leftover_files()}, {original_stored})
        self.assertEqual(self.part_files(), [])

    def test_invalid_files_are_rejected_with_reasons(self):
        response = self.upload(
            (b"", "empty.txt"),
            (b"MZ\x90\x00binary", "program.exe"),
            (b"not a pdf at all", "fake.pdf"),
            (b"\x00\x01\x02\x03", "binary.txt"),
        )

        self.assertEqual(response.status_code, 400)

        messages = [r["message"] for r in response.get_json()["results"]]
        self.assertIn("empty", messages[0])
        self.assertIn("not supported", messages[1])
        self.assertIn("not a valid PDF", messages[2])
        self.assertIn("binary", messages[3])

        self.assertEqual(self.client.get("/files").get_json()["total"], 0)
        self.assertEqual(self.leftover_files(), [])
        self.assertEqual(self.part_files(), [])

    def test_mixed_results_return_207(self):
        response = self.upload(TXT, (b"", "empty.txt"))

        self.assertEqual(response.status_code, 207)
        self.assertEqual(response.get_json()["summary"]["failed"], 1)

    def test_unicode_file_name_is_kept(self):
        response = self.upload((b"Hostel fees due on Monday", "नोट्स.txt"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.get("/files").get_json()["items"][0]["name"],
            "नोट्स.txt",
        )

    def test_no_files(self):
        response = self.api(
            "POST",
            "/upload",
            data={},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)

    def test_failed_database_write_keeps_old_memories_and_cleans_up(self):
        first = self.upload(TXT).get_json()["results"][0]
        original_stored = first["stored_name"]

        storage = self.app.config["STORAGE"]

        with mock.patch.object(
            storage,
            "save_document",
            side_effect=RuntimeError("db down"),
        ):
            response = self.upload(PDF)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["results"][0]["status"], "failed")
        self.assertEqual(self.client.get("/files").get_json()["total"], 1)
        self.assertTrue((self.upload_dir / original_stored).is_file())
        self.assertEqual({p.name for p in self.leftover_files()}, {original_stored})
        self.assertEqual(self.part_files(), [])

    def test_partial_chunk_write_rolls_back(self):
        """A failure in the middle of the transaction leaves no half document."""

        from database import storage as storage_module

        real_execute_values = storage_module.execute_values

        def broken(*args, **kwargs):
            real_execute_values(*args, **kwargs)
            raise RuntimeError("crash after chunks were inserted")

        with mock.patch.object(
            storage_module,
            "execute_values",
            side_effect=broken,
        ):
            self.upload(TXT)

        from database.connection import get_connection

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM documents")
            self.assertEqual(cur.fetchone()[0], 0)

            cur.execute("SELECT COUNT(*) FROM document_chunks")
            self.assertEqual(cur.fetchone()[0], 0)

    def test_too_many_files(self):
        self.app.config["MAX_FILES_PER_UPLOAD"] = 2

        try:
            response = self.upload(PDF, DOCX, TXT)
        finally:
            self.app.config["MAX_FILES_PER_UPLOAD"] = 20

        self.assertEqual(response.status_code, 400)

    def test_per_file_size_limit(self):
        self.app.config["MAX_FILE_MB"] = 0

        try:
            response = self.upload(TXT)
        finally:
            self.app.config["MAX_FILE_MB"] = 25

        self.assertIn(
            "larger than",
            response.get_json()["results"][0]["message"],
        )

    @unittest.skipUnless(available_engines(), "No OCR engine installed")
    def test_image_upload_is_ocr_indexed_and_original_deleted(self):
        response = self.upload_with_visual_embedding(PNG)

        self.assertEqual(response.status_code, 200)

        document = response.get_json()["results"][0]["document"]
        stored_name = document["stored_name"]

        self.assertTrue(document["ocr_extracted"])
        self.assertEqual(document["category"], "image")
        self.assertTrue((self.upload_dir / stored_name).is_file())
        self.assertEqual({p.name for p in self.leftover_files()}, {stored_name})
        self.assertEqual(self.part_files(), [])

        results = self.client.get(
            "/search?q=placement+cell+coding+challenge"
        ).get_json()

        self.assertEqual(
            results["results"][0]["document_name"],
            PNG.name,
        )

    @unittest.skipUnless(available_engines(), "No OCR engine installed")
    def test_blank_image_is_saved_as_visual_memory(self):
        import io
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (600, 300), "white").save(buffer, "PNG")

        response = self.upload_with_visual_embedding(
            (buffer.getvalue(), "blank.png")
        )

        self.assertEqual(response.status_code, 200)

        result = response.get_json()["results"][0]

        self.assertEqual(result["status"], "processed")
        self.assertIn("visual memory", result["message"].lower())

        document = result["document"]
        stored_name = document["stored_name"]

        self.assertEqual(document["category"], "image")
        self.assertFalse(document["has_text"])
        self.assertEqual(document["chunk_count"], 0)

        self.assertEqual(self.client.get("/files").get_json()["total"], 1)
        self.assertTrue((self.upload_dir / stored_name).is_file())
        self.assertEqual({p.name for p in self.leftover_files()}, {stored_name})
        self.assertEqual(self.part_files(), [])


class DocumentManagementTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()
        self.upload(PDF, DOCX, TXT)
        self.items = self.client.get("/files?sort=name").get_json()["items"]

    def test_list_filters_sort_and_paging(self):
        names = [i["name"] for i in self.items]
        self.assertEqual(names, sorted(names, key=str.lower))

        pdfs = self.client.get("/files?type=pdf").get_json()
        self.assertEqual([i["extension"] for i in pdfs["items"]], [".pdf"])

        matching = self.client.get("/files?q=internship").get_json()
        self.assertEqual(matching["total"], 1)

        wildcard = self.client.get("/files?q=%25").get_json()
        self.assertEqual(wildcard["total"], 0)

        page = self.client.get("/files?per_page=2&page=2").get_json()
        self.assertEqual(page["pages"], 2)
        self.assertEqual(len(page["items"]), 1)

    def test_delete_single(self):
        target = self.items[0]["stored_name"]

        response = self.api("DELETE", f"/delete/{target}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/files").get_json()["total"], 2)
        self.assertEqual(self.api("DELETE", f"/delete/{target}").status_code, 404)
        self.assertEqual(self.client.get(f"/document/{target}").status_code, 404)

    def test_bulk_delete(self):
        names = [i["stored_name"] for i in self.items[:2]] + ["missing.pdf"]

        response = self.api(
            "POST",
            "/documents/delete",
            json={"stored_names": names},
        )

        self.assertEqual(response.get_json()["count"], 2)
        self.assertEqual(self.client.get("/files").get_json()["total"], 1)

        empty = self.api(
            "POST",
            "/documents/delete",
            json={"stored_names": []},
        )
        self.assertEqual(empty.status_code, 400)

        everything = self.api(
            "POST",
            "/documents/delete",
            json={"all": True},
        )

        self.assertEqual(everything.get_json()["count"], 1)
        self.assertEqual(self.client.get("/files").get_json()["total"], 0)

    def test_deleted_documents_disappear_from_search(self):
        before = self.client.get("/search?q=agile").get_json()["total_results"]

        self.assertEqual(before, 1)

        txt = next(i for i in self.items if i["extension"] == ".txt")

        self.api("DELETE", f"/delete/{txt['stored_name']}")

        self.assertEqual(
            self.client.get("/search?q=agile").get_json()["total_results"],
            0,
        )

    def test_preview_page_highlights_and_focuses(self):
        pdf = next(i for i in self.items if i["extension"] == ".pdf")

        response = self.client.get(
            f"/preview/{pdf['stored_name']}?q=Infosys&chunk=0"
        )

        self.assertEqual(response.status_code, 200)

        html = response.get_data(as_text=True)

        self.assertIn("<mark>Infosys</mark>", html)
        self.assertIn('id="chunk-0"', html)
        self.assertIn("Original file deleted after processing", html)
        self.assertEqual(self.client.get("/preview/nope.pdf").status_code, 404)

    def test_preview_escapes_document_text(self):
        self.upload((b"<script>alert('x')</script> secret plan", "xss.txt"))

        stored = self.client.get("/files?q=xss").get_json()["items"][0]["stored_name"]

        html = self.client.get(
            f"/preview/{stored}?q=secret"
        ).get_data(as_text=True)

        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)


class LegacyFileTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.upload_dir = self.app.config["UPLOAD_FOLDER"]
        for path in self.upload_dir.iterdir():
            if path.is_file():
                path.unlink()

    def test_legacy_original_served_only_to_owner_and_removed_on_delete(self):
        self.register()
        self.upload(TXT)

        stored = self.client.get("/files").get_json()["items"][0]["stored_name"]
        legacy = self.upload_dir / stored
        legacy.write_bytes(b"legacy original")

        response = self.client.get(f"/preview/{stored}/original")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"legacy original")
        self.assertEqual(response.headers.get("Cache-Control"), "private, no-store")
        self.assertEqual(response.headers.get("Pragma"), "no-cache")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        response.close()

        other = self.new_client()
        self.register(email="b@example.com", client=other)

        self.assertEqual(
            other.get(f"/preview/{stored}/original").status_code,
            404,
        )

        self.api("DELETE", f"/delete/{stored}")

        self.assertFalse(os.path.exists(legacy))

    def test_original_missing_file_returns_404(self):
        self.register()
        self.upload(TXT)

        stored = self.client.get("/files").get_json()["items"][0]["stored_name"]
        (self.upload_dir / stored).unlink()

        response = self.client.get(f"/preview/{stored}/original")
        self.assertEqual(response.status_code, 404)
        response.close()

    def test_original_rejects_traversal_and_part_filenames(self):
        from app import _resolve_stored_original

        self.register()
        part_file = self.upload_dir / "temp_upload.txt.part"
        part_file.write_bytes(b"partial upload")

        outside_file = self.upload_dir.parent / "recallq_outside_secret.txt"
        outside_file.write_bytes(b"outside")
        try:
            self.assertIsNone(_resolve_stored_original(self.upload_dir, "."))
            self.assertIsNone(_resolve_stored_original(self.upload_dir, ".."))
            self.assertIsNone(_resolve_stored_original(self.upload_dir, f"../{outside_file.name}"))
            self.assertIsNone(_resolve_stored_original(self.upload_dir, f"..\\{outside_file.name}"))
            self.assertIsNone(_resolve_stored_original(self.upload_dir, "nested/file.txt"))
            self.assertIsNone(_resolve_stored_original(self.upload_dir, part_file.name))
            symlink = self.upload_dir / "linked_original.txt"

            try:
                symlink.symlink_to(outside_file)
            except (OSError, NotImplementedError):
                pass
            else:
                self.assertIsNone(
                    _resolve_stored_original(self.upload_dir, symlink.name)
                )
            finally:
                symlink.unlink(missing_ok=True)


            storage = self.app.config["STORAGE"]
            with mock.patch.object(
                storage,
                "get_document",
                return_value={"name": "temp.txt", "stored_name": part_file.name},
            ):
                part_resp = self.client.get(f"/preview/{part_file.name}/original")
                self.assertEqual(part_resp.status_code, 404)
                part_resp.close()

            with mock.patch.object(
                storage,
                "get_document",
                return_value={"name": "secret.txt", "stored_name": f"../{outside_file.name}"},
            ):
                trav_resp = self.client.get(f"/preview/..%2F{outside_file.name}/original")
                self.assertEqual(trav_resp.status_code, 404)
                trav_resp.close()
        finally:
            outside_file.unlink(missing_ok=True)
            part_file.unlink(missing_ok=True)

    def test_original_inline_and_attachment_headers(self):
        import io
        import sys
        from PIL import Image

        self.register()
        self.upload(PDF, DOCX, TXT, (b"# Heading\nMarkdown body", "notes.md"))

        img_buf = io.BytesIO()
        Image.new("RGB", (64, 64), "blue").save(img_buf, "PNG")
        fake_clip = mock.Mock()
        fake_clip.generate_image_embedding.return_value = [0.01] * 512
        original_module = sys.modules.get("services.clip_engine")
        sys.modules["services.clip_engine"] = fake_clip
        try:
            img_upload = self.upload((img_buf.getvalue(), "photo.png"))
            self.assertEqual(img_upload.status_code, 200)
        finally:
            if original_module is None:
                sys.modules.pop("services.clip_engine", None)
            else:
                sys.modules["services.clip_engine"] = original_module

        items = {
            item["name"]: item["stored_name"]
            for item in self.client.get("/files").get_json()["items"]
        }

        # PDF served inline with private no-store headers and display filename.
        pdf_resp = self.client.get(f"/preview/{items[PDF.name]}/original")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertIn("inline", pdf_resp.headers.get("Content-Disposition", "").lower())
        self.assertIn(PDF.name, pdf_resp.headers.get("Content-Disposition", ""))
        self.assertIn("application/pdf", pdf_resp.headers.get("Content-Type", ""))
        self.assertEqual(pdf_resp.headers.get("Cache-Control"), "private, no-store")
        self.assertEqual(pdf_resp.headers.get("Pragma"), "no-cache")
        self.assertEqual(pdf_resp.headers.get("X-Content-Type-Options"), "nosniff")
        pdf_resp.close()

        # PNG image served inline with private no-store headers.
        img_resp = self.client.get(f"/preview/{items['photo.png']}/original")
        self.assertEqual(img_resp.status_code, 200)
        self.assertIn("inline", img_resp.headers.get("Content-Disposition", "").lower())
        self.assertIn("photo.png", img_resp.headers.get("Content-Disposition", ""))
        self.assertIn("image/png", img_resp.headers.get("Content-Type", ""))
        self.assertEqual(img_resp.headers.get("Cache-Control"), "private, no-store")
        self.assertEqual(img_resp.headers.get("Pragma"), "no-cache")
        self.assertEqual(img_resp.headers.get("X-Content-Type-Options"), "nosniff")
        img_resp.close()

        # TXT and Markdown served inline with text/plain; charset=utf-8.
        for name in (TXT.name, "notes.md"):
            text_resp = self.client.get(f"/preview/{items[name]}/original")
            self.assertEqual(text_resp.status_code, 200)
            self.assertIn("inline", text_resp.headers.get("Content-Disposition", "").lower())
            self.assertIn(name, text_resp.headers.get("Content-Disposition", ""))
            self.assertEqual(text_resp.headers.get("Content-Type"), "text/plain; charset=utf-8")
            self.assertEqual(text_resp.headers.get("Cache-Control"), "private, no-store")
            self.assertEqual(text_resp.headers.get("Pragma"), "no-cache")
            self.assertEqual(text_resp.headers.get("X-Content-Type-Options"), "nosniff")
            text_resp.close()

        # DOCX served as attachment with private no-store headers.
        docx_resp = self.client.get(f"/preview/{items[DOCX.name]}/original")
        self.assertEqual(docx_resp.status_code, 200)
        self.assertIn("attachment", docx_resp.headers.get("Content-Disposition", "").lower())
        self.assertIn(DOCX.name, docx_resp.headers.get("Content-Disposition", ""))
        self.assertEqual(docx_resp.headers.get("Cache-Control"), "private, no-store")
        self.assertEqual(docx_resp.headers.get("Pragma"), "no-cache")
        self.assertEqual(docx_resp.headers.get("X-Content-Type-Options"), "nosniff")
        docx_resp.close()


if __name__ == "__main__":
    unittest.main()
