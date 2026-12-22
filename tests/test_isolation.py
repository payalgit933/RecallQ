"""User isolation: one user can never reach another user's data."""

import unittest

from helpers import DatabaseTestCase, sample

TXT = sample("Software_Engineering_Lecture_Notes.txt")


class IsolationTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.alice = self.new_client()
        self.bob = self.new_client()
        self.register(email="alice@example.com", name="Alice", client=self.alice)
        self.register(email="bob@example.com", name="Bob", client=self.bob)

        self.upload((b"Alice private salary slip 98765 rupees", "alice_salary.txt"),
                    client=self.alice)
        self.api("POST", "/search", json={"query": "salary"}, client=self.alice)
        self.alice_doc = self.alice.get("/files").get_json()["items"][0]["stored_name"]
        self.alice_search = self.alice.get("/search-history").get_json()["items"][0]["id"]

    def test_bob_cannot_list_or_search_alice_documents(self):
        self.assertEqual(self.bob.get("/files").get_json()["total"], 0)
        self.assertEqual(self.bob.get("/search?q=salary").get_json()["total_results"], 0)
        self.assertEqual(self.bob.get("/search?q=98765").get_json()["total_results"], 0)

    def test_bob_cannot_open_alice_document(self):
        self.assertEqual(self.bob.get(f"/document/{self.alice_doc}").status_code, 404)
        self.assertEqual(self.bob.get(f"/preview/{self.alice_doc}").status_code, 404)

    def test_bob_cannot_delete_alice_document(self):
        self.assertEqual(self.api("DELETE", f"/delete/{self.alice_doc}", client=self.bob).status_code, 404)
        bulk = self.api("POST", "/documents/delete",
                        json={"stored_names": [self.alice_doc]}, client=self.bob)
        self.assertEqual(bulk.get_json()["count"], 0)
        self.api("POST", "/documents/delete", json={"all": True}, client=self.bob)
        self.assertEqual(self.alice.get("/files").get_json()["total"], 1)

    def test_history_is_private(self):
        self.assertEqual(self.bob.get("/search-history").get_json()["total"], 0)
        self.assertEqual(
            self.api("DELETE", f"/search-history/{self.alice_search}", client=self.bob).status_code,
            404,
        )
        self.api("DELETE", "/search-history", client=self.bob)
        self.assertEqual(self.alice.get("/search-history").get_json()["total"], 1)

    def test_dashboard_and_timeline_are_private(self):
        stats = self.bob.get("/api/stats").get_json()
        self.assertEqual(stats["documents"], 0)
        self.assertEqual(stats["searches"]["total"], 0)
        self.assertEqual(stats["recent_processing"], [])
        self.assertEqual(self.bob.get("/api/timeline").get_json()["items"], [])

    def test_same_file_can_be_stored_by_both_users(self):
        """Duplicate detection is per user and never reveals other users' files."""

        content = TXT.read_bytes()
        first = self.upload((content, "notes.txt"), client=self.alice)
        second = self.upload((content, "notes.txt"), client=self.bob)
        self.assertEqual(first.get_json()["results"][0]["status"], "processed")
        self.assertEqual(second.get_json()["results"][0]["status"], "processed")


if __name__ == "__main__":
    unittest.main()
