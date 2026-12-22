"""Unit tests for the search engine (no database needed)."""

import unittest
from datetime import datetime, timezone

from helpers import sample

from services.chunker import chunk_text
from services.extractor import extract_document_text
from services.search_engine import (
    SearchIndex,
    SearchIndexCache,
    build_snippet,
    find_highlights,
    parse_query,
    records_from_documents,
    search_documents,
    stem,
)

SAMPLE_FILES = [
    "Infosys_Campus_Drive_Eligibility.pdf",
    "Summer_Internship_Guidelines_2026.docx",
    "Software_Engineering_Lecture_Notes.txt",
]


def load_docs():
    docs = []
    for number, name in enumerate(SAMPLE_FILES):
        path = sample(name)
        result = extract_document_text(path, path.suffix)
        docs.append({
            "id": number,
            "name": name,
            "stored_name": f"doc{number}{path.suffix}",
            "extension": path.suffix,
            "size": path.stat().st_size,
            "upload_time": datetime(2026, 12, 10 + number, tzinfo=timezone.utc),
            "extracted_text": result["text"],
            "chunks": chunk_text(result["text"]),
            "metadata": {"word_count": result["word_count"]},
        })
    return docs


class SearchEngineTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.docs = load_docs()
        cls.index = SearchIndex(records_from_documents(cls.docs))

    def top(self, query, **kwargs):
        results = self.index.search(query, **kwargs)["results"]
        self.assertTrue(results, f"no results for {query!r}")
        return results[0]

    # --- ranking ---------------------------------------------------------

    def test_master_prompt_example_query(self):
        top = self.top("Infosys eligibility graduation 60 percent")
        self.assertEqual(top["document_name"], "Infosys_Campus_Drive_Eligibility.pdf")
        self.assertEqual(
            set(top["matched_terms"]),
            {"infosys", "eligibility", "graduation", "60", "percent"},
        )
        self.assertIn("60%", top["matching_content"])

    def test_natural_language_queries(self):
        cases = {
            "Find my internship eligibility document": "Summer_Internship_Guidelines_2026.docx",
            "Find the PDF containing Infosys eligibility criteria": "Infosys_Campus_Drive_Eligibility.pdf",
            "Find my notes about software engineering": "Software_Engineering_Lecture_Notes.txt",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                top = self.top(query)
                self.assertEqual(top["document_name"], expected)
                self.assertTrue(top["reason"])

    def test_case_insensitive(self):
        self.assertEqual(
            self.top("INFOSYS")["stored_name"], self.top("infosys")["stored_name"]
        )

    def test_stemming_matches_word_forms(self):
        self.assertEqual(stem("graduation"), stem("graduated"))
        self.assertEqual(stem("eligibility"), stem("eligible"))
        self.assertEqual(stem("processes"), stem("process"))

    def test_partial_keyword(self):
        top = self.top("infos")
        self.assertEqual(top["document_name"], "Infosys_Campus_Drive_Eligibility.pdf")
        self.assertEqual(top["search_type"], "partial")

    def test_exact_phrase_must_appear(self):
        response = self.index.search('"minimum 60"')
        names = [r["document_name"] for r in response["results"]]
        self.assertIn("Infosys_Campus_Drive_Eligibility.pdf", names)
        for result in response["results"]:
            self.assertIn("minimum 60", result["matching_content"].lower())
        self.assertEqual(self.index.search('"sixty percent nowhere"')["total_results"], 0)

    def test_exclusion(self):
        with_infosys = {r["stored_name"] for r in self.index.search("eligibility")["results"]}
        without = {r["stored_name"] for r in self.index.search("eligibility -infosys")["results"]}
        self.assertIn("doc0.pdf", with_infosys)
        self.assertNotIn("doc0.pdf", without)

    def test_no_match_returns_nothing_and_suggests(self):
        response = self.index.search("infosis eligbility")
        self.assertEqual(response["total_results"], 0)
        self.assertEqual(response["suggestion"], "infosys eligibility")
        self.assertEqual(self.index.search("qwertyzzz")["results"], [])

    def test_scores_are_honest(self):
        strong = self.top("Infosys eligibility graduation 60 percent")["relevance_score"]
        weak = self.index.search("Infosys eligibility graduation 60 percent")["results"][-1]
        self.assertLessEqual(strong, 100)
        self.assertGreater(strong, weak["relevance_score"])
        # No artificial floor: a one-word partial hit scores low.
        self.assertLess(self.top("infos")["relevance_score"], 40)

    # --- grouping, filters, sort, paging ----------------------------------

    def test_results_grouped_per_document_with_passages(self):
        response = self.index.search("eligibility")
        names = [r["stored_name"] for r in response["results"]]
        self.assertEqual(len(names), len(set(names)))
        for result in response["results"]:
            self.assertGreaterEqual(len(result["passages"]), 1)
            self.assertLessEqual(len(result["passages"]), 3)

    def test_file_type_and_date_filters(self):
        pdf_only = self.index.search("eligibility", file_type="pdf")["results"]
        self.assertTrue(all(r["file_type"] == ".pdf" for r in pdf_only))
        from datetime import date

        recent = self.index.search("eligibility", date_from=date(2026, 12, 11))["results"]
        self.assertNotIn("doc0.pdf", [r["stored_name"] for r in recent])
        none = self.index.search("eligibility", date_to=date(2026, 12, 1))
        self.assertEqual(none["total_results"], 0)

    def test_sort_and_pagination(self):
        response = self.index.search("eligibility", per_page=1)
        self.assertEqual(response["per_page"], 1)
        self.assertEqual(response["pages"], response["total_results"])
        second = self.index.search("eligibility", per_page=1, page=2)["results"][0]
        self.assertEqual(second["rank"], 2)

        newest = self.index.search("eligibility", sort="newest")["results"]
        times = [r["upload_time"] for r in newest]
        self.assertEqual(times, sorted(times, reverse=True))

    # --- highlights ----------------------------------------------------------

    def test_highlight_spans_point_at_matches(self):
        top = self.top("Infosys graduation")
        text = top["matching_content"]
        marked = [text[s:e].lower() for s, e in top["highlights"]]
        self.assertIn("infosys", marked)
        self.assertIn("graduation", marked)

    def test_build_snippet_windows_long_text(self):
        text = ("filler " * 200) + "the secret keyword appears here " + ("tail " * 200)
        snippet, spans = build_snippet(text, ["keyword"])
        self.assertLessEqual(len(snippet), 330)
        self.assertTrue(snippet.startswith("…"))
        self.assertEqual(snippet[spans[0][0]:spans[0][1]], "keyword")

    def test_highlights_do_not_break_on_html_words(self):
        spans = find_highlights("mark <mark> marked", ["mark"])
        self.assertEqual(len(spans), 3)

    def test_query_parsing(self):
        info = parse_query('find "exact words" budget -draft pdf')
        self.assertEqual(info["phrases"], ["exact words"])
        self.assertEqual(info["excluded"], ["draft"])
        self.assertEqual(info["type_hint"], "pdf")
        self.assertIn("budget", info["terms"])
        self.assertNotIn("find", info["terms"])

    def test_compatibility_function(self):
        results = search_documents("software engineering notes", self.docs)
        self.assertEqual(results[0]["document_name"], "Software_Engineering_Lecture_Notes.txt")
        self.assertEqual(search_documents("", self.docs), [])

    def test_empty_corpus(self):
        self.assertEqual(SearchIndex([]).search("anything")["results"], [])


class SearchIndexCacheTests(unittest.TestCase):

    def test_rebuilds_only_when_signature_changes(self):
        cache = SearchIndexCache(max_users=2)
        builds = []

        def loader():
            builds.append(1)
            return []

        cache.get(1, (1, 1, 1), loader)
        cache.get(1, (1, 1, 1), loader)
        self.assertEqual(len(builds), 1)
        cache.get(1, (2, 2, 2), loader)
        self.assertEqual(len(builds), 2)
        cache.get(2, (0,), loader)
        cache.get(3, (0,), loader)  # evicts user 1
        cache.get(1, (2, 2, 2), loader)
        self.assertEqual(len(builds), 5)


if __name__ == "__main__":
    unittest.main()
