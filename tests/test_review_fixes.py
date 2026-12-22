"""Regression tests for issues found in the independent code review."""

import unittest
from datetime import date, datetime, timezone

from helpers import DatabaseTestCase

from services.auth import LoginThrottle
from services.search_engine import (
    SearchIndex,
    find_highlights,
    parse_query,
    records_from_documents,
)


def index_of(*texts):
    docs = [
        {"name": f"doc{i}.txt", "stored_name": f"d{i}.txt", "extension": ".txt",
         "chunks": [text],
         "upload_time": datetime(2026, 12, 20, 20, 0, tzinfo=timezone.utc)}
        for i, text in enumerate(texts)
    ]
    return SearchIndex(records_from_documents(docs))


class UnicodeSearchTests(unittest.TestCase):

    def test_hindi_accents_and_cjk_runs(self):
        index = index_of(
            "नमस्ते दुनिया छात्रवृत्ति की अंतिम तिथि",
            "My résumé is in the café folder",
            "東京 meeting notes",
        )
        self.assertEqual(index.search("छात्रवृत्ति")["results"][0]["stored_name"], "d0.txt")
        self.assertEqual(index.search("resume")["results"][0]["stored_name"], "d1.txt")
        self.assertEqual(index.search("RÉSUMÉ")["results"][0]["stored_name"], "d1.txt")
        self.assertEqual(index.search("東京")["results"][0]["stored_name"], "d2.txt")
        self.assertEqual(index.search("folder -cafe")["total_results"], 0)

    def test_highlight_spans_cover_whole_unicode_words(self):
        text = "Résumé और छात्रवृत्ति"
        spans = find_highlights(text, parse_query("resume छात्रवृत्ति")["terms"])
        self.assertEqual([text[s:e] for s, e in spans], ["Résumé", "छात्रवृत्ति"])

    def test_spans_are_code_point_offsets(self):
        text = "😀😀 budget meeting"
        spans = find_highlights(text, ["budget"])
        self.assertEqual(text[spans[0][0]:spans[0][1]], "budget")


class QuerySyntaxTests(unittest.TestCase):

    def test_negated_phrase_excludes(self):
        index = index_of("the budget meeting is on monday", "budget review only")
        response = index.search('budget -"budget meeting"')
        self.assertEqual([r["stored_name"] for r in response["results"]], ["d1.txt"])
        self.assertEqual(parse_query('-"a b"')["excluded_phrases"], ["a b"])

    def test_nul_characters_are_ignored(self):
        self.assertEqual(parse_query("bud\x00get")["terms"], ["budget"])

    def test_date_filter_uses_user_time_zone(self):
        # 20:00 UTC on 20 Dec is already 21 Dec in India (UTC+5:30).
        index = index_of("budget plan")
        india = index.search("budget", date_from=date(2026, 12, 21), tz_offset_minutes=330)
        utc = index.search("budget", date_from=date(2026, 12, 21), tz_offset_minutes=0)
        self.assertEqual(india["total_results"], 1)
        self.assertEqual(utc["total_results"], 0)


class ThrottleMemoryTests(unittest.TestCase):

    def test_checking_unknown_keys_does_not_store_them(self):
        throttle = LoginThrottle(max_attempts=2, window_seconds=60)
        for n in range(100):
            throttle.retry_after(f"ip|user{n}")
        self.assertEqual(len(throttle._failures), 0)


class BadInputApiTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()

    def test_bad_inputs_return_400_not_500(self):
        self.assertEqual(self.client.get("/files?q=a%00b").status_code, 200)
        self.assertEqual(self.client.get("/search?q=bud%00get").status_code, 200)
        self.assertEqual(self.api("POST", "/search", json={"query": "x\u0000y"}).status_code, 200)
        self.assertEqual(self.api("POST", "/search", json={"query": "x", "from": 5}).status_code, 400)
        self.assertEqual(self.api("POST", "/search", json=["not", "an", "object"]).status_code, 400)

    def test_files_page_past_the_end_reports_last_page(self):
        self.upload((b"only document here", "one.txt"))
        data = self.client.get("/files?per_page=1&page=5").get_json()
        self.assertEqual(data["items"], [])
        self.assertEqual(data["pages"], 1)
        self.assertGreater(data["page"], data["pages"])  # the UI steps back on this signal


if __name__ == "__main__":
    unittest.main()
