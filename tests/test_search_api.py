"""Search API, persistent search history, dashboard and timeline."""

import unittest

from helpers import DatabaseTestCase, sample

PDF = sample("Infosys_Campus_Drive_Eligibility.pdf")
DOCX = sample("Summer_Internship_Guidelines_2026.docx")
TXT = sample("Software_Engineering_Lecture_Notes.txt")


class SearchApiTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()
        self.upload(PDF, DOCX, TXT)

    def test_master_prompt_example(self):
        data = self.client.get(
            "/search?q=Infosys+eligibility+graduation+60+percent"
        ).get_json()
        top = data["results"][0]
        self.assertEqual(top["document_name"], PDF.name)
        self.assertIn("60%", top["matching_content"])
        self.assertTrue(top["highlights"])
        self.assertTrue(top["reason"])
        self.assertIn("best_chunk_index", top)

    def test_live_search_does_not_save_history(self):
        self.client.get("/search?q=agile&save_history=true")
        self.assertEqual(self.client.get("/search-history").get_json()["total"], 0)

    def test_submitted_search_saves_history_with_result_count(self):
        response = self.api("POST", "/search", json={"query": "agile sprint"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["history_id"])
        history = self.client.get("/search-history").get_json()
        self.assertEqual(history["items"][0]["query"], "agile sprint")
        self.assertEqual(history["items"][0]["result_count"], 1)

    def test_filters_and_validation(self):
        data = self.client.get("/search?q=eligibility&type=docx").get_json()
        self.assertTrue(all(r["file_type"] == ".docx" for r in data["results"]))

        self.assertEqual(self.client.get("/search?q=x&type=exe").status_code, 400)
        self.assertEqual(self.client.get("/search?q=x&sort=random").status_code, 400)
        self.assertEqual(self.client.get("/search?q=x&from=yesterday").status_code, 400)
        self.assertEqual(
            self.client.get("/search?q=x&from=2026-12-10&to=2026-12-01").status_code, 400
        )

        today = self.client.get("/search?q=eligibility&from=2000-01-01").get_json()
        self.assertGreater(today["total_results"], 0)
        future = self.client.get("/search?q=eligibility&from=2999-01-01").get_json()
        self.assertEqual(future["total_results"], 0)

    def test_pagination(self):
        first = self.client.get("/search?q=eligibility&per_page=1").get_json()
        self.assertGreater(first["pages"], 1)
        second = self.client.get("/search?q=eligibility&per_page=1&page=2").get_json()
        self.assertNotEqual(
            first["results"][0]["stored_name"], second["results"][0]["stored_name"]
        )

    def test_empty_query(self):
        data = self.client.get("/search?q=").get_json()
        self.assertEqual(data["total_results"], 0)

    def test_index_refreshes_after_new_upload(self):
        self.assertEqual(self.client.get("/search?q=hostel").get_json()["total_results"], 0)
        self.upload((b"Hostel allotment list will be published on Monday.", "hostel.txt"))
        self.assertEqual(self.client.get("/search?q=hostel").get_json()["total_results"], 1)


class SearchHistoryTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()
        for query in ("first", "second", "third"):
            self.api("POST", "/search", json={"query": query})

    def test_list_newest_first_with_paging(self):
        history = self.client.get("/search-history?limit=2").get_json()
        self.assertEqual(history["total"], 3)
        self.assertEqual([i["query"] for i in history["items"]], ["third", "second"])
        rest = self.client.get("/search-history?limit=2&offset=2").get_json()
        self.assertEqual([i["query"] for i in rest["items"]], ["first"])

    def test_delete_one_and_clear(self):
        items = self.client.get("/search-history").get_json()["items"]
        response = self.api("DELETE", f"/search-history/{items[0]['id']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.api("DELETE", f"/search-history/{items[0]['id']}").status_code, 404)
        self.assertEqual(self.client.get("/search-history").get_json()["total"], 2)

        self.api("DELETE", "/search-history")
        self.assertEqual(self.client.get("/search-history").get_json()["total"], 0)

    def test_history_survives_logout(self):
        self.client.post("/logout", data={"csrf_token": self.csrf()})
        fresh = self.new_client()
        self.login(client=fresh)
        self.assertEqual(fresh.get("/search-history").get_json()["total"], 3)


class DashboardTimelineTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()

    def test_empty_dashboard(self):
        stats = self.client.get("/api/stats").get_json()
        self.assertEqual(stats["documents"], 0)
        self.assertEqual(stats["chunks"], 0)
        self.assertEqual(len(stats["activity"]), 14)

    def test_dashboard_reflects_real_records(self):
        self.upload(PDF, TXT, (b"", "empty.txt"))
        self.upload(TXT)  # duplicate
        self.api("POST", "/search", json={"query": "infosys"})

        stats = self.client.get("/api/stats").get_json()
        listing = self.client.get("/files").get_json()["items"]
        self.assertEqual(stats["documents"], 2)
        self.assertEqual(stats["chunks"], sum(i["chunk_count"] for i in listing))
        self.assertEqual(stats["words"], sum(i["word_count"] for i in listing))
        self.assertEqual(stats["by_type"], {".pdf": 1, ".txt": 1})
        self.assertEqual(stats["processing_30_days"],
                         {"processed": 2, "duplicate": 1, "failed": 1})
        self.assertEqual(stats["searches"]["total"], 1)
        self.assertEqual(stats["recent_searches"][0]["query"], "infosys")
        self.assertGreater(stats["stored_text_bytes"], 0)
        self.assertEqual(sum(day["documents"] for day in stats["activity"]), 2)
        self.assertEqual(sum(day["searches"] for day in stats["activity"]), 1)

    def test_timeline_merges_documents_and_searches(self):
        self.upload(TXT)
        self.api("POST", "/search", json={"query": "agile"})

        everything = self.client.get("/api/timeline").get_json()["items"]
        self.assertEqual([i["kind"] for i in everything], ["search", "document"])

        only_docs = self.client.get("/api/timeline?kind=documents").get_json()["items"]
        self.assertEqual([i["kind"] for i in only_docs], ["document"])

        future = self.client.get("/api/timeline?from=2999-01-01").get_json()["items"]
        self.assertEqual(future, [])

        paged = self.client.get("/api/timeline?limit=1").get_json()
        self.assertTrue(paged["has_more"])
        self.assertEqual(paged["next_offset"], 1)

        self.assertEqual(self.client.get("/api/timeline?kind=bad").status_code, 400)


if __name__ == "__main__":
    unittest.main()
