"""
RecallQ search engine.

Hybrid lexical retrieval, no paid or external services:

* TF-IDF (scikit-learn) cosine similarity over chunk text, using stemmed
  unigrams + bigrams, so "graduation", "graduate" and "graduated" match.
* Term coverage weighted by IDF: rare, specific words count for more.
* Partial matching: a query word matches words that start with it
  ("eligib" -> "eligibility").
* Exact phrases: text in "double quotes" must appear in the passage.
  Excluded words: -word removes documents containing it.
* Adjacency bonus when query words appear next to each other in order.
* Results are grouped per document, with the best passages, character
  spans to highlight, and a plain explanation of why each one matched.

Relevance percentages are the real combined score (0-100). There is no
artificial floor: weak matches show low numbers.

Indexes are built once per user and cached until that user's documents
change (see ``SearchIndexCache``).
"""

import bisect
import difflib
import logging
import math
import re
import threading
import unicodedata
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)

# Minimum CLIP cosine similarity for an image to count as a visual match.
VISUAL_SIMILARITY_THRESHOLD = 0.22

# ----------------------------------------------------------------------
# Text analysis
# ----------------------------------------------------------------------

STOP_WORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an",
    "and", "any", "are", "as", "at", "be", "because", "been", "before",
    "being", "below", "between", "both", "but", "by", "can", "cannot",
    "could", "did", "do", "does", "doing", "down", "during", "each", "few",
    "for", "from", "further", "had", "has", "have", "having", "he", "her",
    "here", "hers", "herself", "him", "himself", "his", "how", "i", "if",
    "in", "into", "is", "it", "its", "itself", "just", "me", "more", "most",
    "my", "myself", "no", "nor", "not", "of", "off", "on", "once", "only",
    "or", "other", "our", "ours", "ourselves", "out", "over", "own", "same",
    "she", "should", "so", "some", "such", "than", "that", "the", "their",
    "theirs", "them", "themselves", "then", "there", "these", "they", "this",
    "those", "through", "to", "too", "under", "until", "up", "very", "was",
    "we", "were", "what", "when", "where", "which", "while", "who", "whom",
    "why", "will", "with", "would", "you", "your", "yours", "yourself",
    "yourselves",
}

# Words people use to ask for things, not to describe the content.
QUERY_FILLER_WORDS = {
    "find", "search", "show", "get", "locate", "look", "looking", "please",
    "document", "documents", "file", "files", "doc", "docs", "pdf", "docx",
    "txt", "image", "images", "photo", "screenshot", "containing", "contains",
    "mentioned", "mentioning", "remember", "saved", "somewhere", "info",
    "information", "details", "related",
}

TYPE_HINTS = {
    "pdf": "pdf",
    "docx": "docx",
    "word": "docx",
    "txt": "txt",
    "notes": "txt",
    "image": "image",
    "images": "image",
    "photo": "image",
    "screenshot": "image",
    "picture": "image",
}

FILE_TYPE_EXTENSIONS = {
    "pdf": {".pdf"},
    "docx": {".docx"},
    "txt": {".txt", ".md"},
    "image": {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"},
}
FILE_TYPE_EXTENSIONS["document"] = (
    FILE_TYPE_EXTENSIONS["pdf"] | FILE_TYPE_EXTENSIONS["docx"] | FILE_TYPE_EXTENSIONS["txt"]
)

# Unicode-aware words: letters and digits of any script, plus the combining
# vowel signs of Indic scripts (Devanagari, Bengali ... Sinhala), which Python's
# \w does not include. "_" separates words.
_WORD_CHARS = r"(?:[^\W_]|[\u0300-\u036F\u0900-\u0DFF])+"
_TOKEN = re.compile(_WORD_CHARS)
_WORD_SPAN = re.compile(_WORD_CHARS)
_LATIN_ACCENTS = re.compile(r"[\u0300-\u036F]")


def fold(text: str) -> str:
    """
    Case- and accent-insensitive form used for every comparison:
    "Résumé" == "resume", "CAFÉ" == "cafe". Indic vowel signs are kept.
    """

    text = unicodedata.normalize("NFKD", text or "")
    text = _LATIN_ACCENTS.sub("", text)
    return unicodedata.normalize("NFC", text).casefold()

# (suffix, replacement) - first match wins. Conservative on purpose.
_SUFFIX_RULES = (
    ("ational", "ate"), ("ization", "ize"), ("ations", "ate"), ("ation", "ate"),
    ("ilities", "le"), ("ility", "le"), ("ities", "ity"), ("sses", "ss"),
    ("ies", "y"), ("ings", ""), ("ing", ""), ("ions", ""), ("ion", ""),
    ("ments", "ment"), ("edly", ""), ("ed", ""), ("ss", "ss"), ("us", "us"),
    ("is", "is"), ("s", ""),
)


def stem(word: str) -> str:
    """Light English suffix stripping (no external NLP dependency)."""

    if len(word) <= 4 or not word.isalpha():
        return word

    for suffix, replacement in _SUFFIX_RULES:
        if word.endswith(suffix):
            candidate = word[: -len(suffix)] + replacement
            if len(candidate) >= 4:
                word = candidate
            break

    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]

    return word


def normalize(text: str) -> str:
    """Lower-case text with '%' spelled out, used for every comparison."""

    return fold(text).replace("%", " percent ")


def tokenize(text: str) -> List[str]:
    return _TOKEN.findall(normalize(text))


def analyze(text: str) -> List[str]:
    """Stemmed content words plus adjacent-word bigrams (for TF-IDF)."""

    stems = [stem(token) for token in tokenize(text) if token not in STOP_WORDS]
    return stems + [f"{a} {b}" for a, b in zip(stems, stems[1:])]


# ----------------------------------------------------------------------
# Query parsing
# ----------------------------------------------------------------------

def parse_query(query: str) -> Dict[str, Any]:
    raw = (query or "").replace("\x00", "").strip()
    working = raw

    # -"exact phrase" excludes documents containing that phrase.
    excluded_phrases = [
        " ".join(tokenize(phrase))
        for phrase in re.findall(r'(?:^|\s)-"([^"]+)"', working)
        if tokenize(phrase)
    ]
    working = re.sub(r'(?:^|\s)-"[^"]*"', " ", working)

    phrases = [
        " ".join(tokenize(phrase))
        for phrase in re.findall(r'"([^"]+)"', working)
        if tokenize(phrase)
    ]
    remainder = re.sub(r'"[^"]*"', " ", working)

    excluded = [
        stem(token)
        for word in re.findall(r"(?:^|\s)-([^\s]+)", remainder)
        for token in tokenize(word)
    ]
    remainder = re.sub(r"(?:^|\s)-[^\s]+", " ", remainder)

    words = tokenize(remainder)
    type_hint = next((TYPE_HINTS[w] for w in words if w in TYPE_HINTS), None)

    terms = [w for w in words if w not in STOP_WORDS and w not in QUERY_FILLER_WORDS]
    if not terms:
        terms = [w for w in words if w not in STOP_WORDS] or words

    # Words inside quoted phrases also count as terms for ranking.
    for phrase in phrases:
        terms.extend(t for t in phrase.split() if t not in STOP_WORDS)

    unique_terms = list(dict.fromkeys(terms))

    return {
        "raw_query": raw,
        "terms": unique_terms,
        "stems": [stem(t) for t in unique_terms],
        "phrases": phrases,
        "excluded": excluded,
        "excluded_phrases": excluded_phrases,
        "type_hint": type_hint,
    }


# Kept for compatibility with earlier code and tests.
def preprocess_query(query: str) -> Dict[str, Any]:
    info = parse_query(query)
    return {
        "raw_query": info["raw_query"],
        "tokens": tokenize(info["raw_query"]),
        "content_terms": info["terms"],
        "type_hint": {
            "pdf": ".pdf", "docx": ".docx", "txt": ".txt"
        }.get(info["type_hint"]),
    }


# ----------------------------------------------------------------------
# Index
# ----------------------------------------------------------------------

class SearchIndex:
    """In-memory index over one user's chunks and visual embeddings."""

    def __init__(
        self,
        records: List[Dict[str, Any]],
        visual_records: Optional[List[Dict[str, Any]]] = None,
    ):
        self.records = records
        self.visual_records: List[Dict[str, Any]] = []
        self.visual_documents: Dict[str, Dict[str, Any]] = {}
        self._visual_matrix = None
        self.documents: Dict[str, Dict[str, Any]] = {}
        self.stem_postings: Dict[str, Set[int]] = {}
        self.raw_postings: Dict[str, Set[int]] = {}
        self.stem_sequences: List[str] = []
        self.normalized_texts: List[str] = []
        self.name_stems: Dict[str, Set[str]] = {}
        self.vectorizer = None
        self.matrix = None

        for position, record in enumerate(records):
            text = record["chunk_text"]
            tokens = tokenize(text)
            stems = [stem(t) for t in tokens]

            self.normalized_texts.append(" ".join(tokens))
            self.stem_sequences.append(
                " " + " ".join(s for t, s in zip(tokens, stems) if t not in STOP_WORDS) + " "
            )

            for token, token_stem in zip(tokens, stems):
                self.raw_postings.setdefault(token, set()).add(position)
                self.stem_postings.setdefault(token_stem, set()).add(position)

            key = record["stored_name"]
            if key not in self.documents:
                self.documents[key] = {
                    k: record.get(k)
                    for k in (
                        "document_id", "stored_name", "name", "extension",
                        "size", "upload_time", "word_count", "ocr_extracted",
                        "privacy_protected",
                    )
                }
                self.name_stems[key] = {
                    stem(t) for t in tokenize(record.get("name", "").replace("_", " "))
                }

        texts = [record["chunk_text"] for record in records]
        if texts:
            try:
                from sklearn.feature_extraction.text import TfidfVectorizer

                self.vectorizer = TfidfVectorizer(
                    analyzer=analyze, sublinear_tf=True, norm="l2"
                )
                self.matrix = self.vectorizer.fit_transform(texts)
                self.idf = dict(
                    zip(self.vectorizer.get_feature_names_out(), self.vectorizer.idf_)
                )
            except ValueError:
                # Empty vocabulary (e.g. only stop words) - keyword-only mode.
                self.vectorizer = None
                self.matrix = None
                self.idf = {}
        else:
            self.idf = {}

        self.max_idf = max(self.idf.values(), default=1.0)
        self.vocabulary = sorted(self.raw_postings)

        if visual_records:
            valid_visual = [
                r for r in visual_records
                if isinstance(r.get("embedding"), (list, tuple)) and len(r["embedding"]) == 512
            ]
            if valid_visual:
                try:
                    import numpy as np

                    mat = np.asarray(
                        [r["embedding"] for r in valid_visual], dtype=np.float32
                    )
                    norms = np.linalg.norm(mat, axis=1, keepdims=True)
                    norms = np.where(norms < 1e-12, 1.0, norms)
                    self._visual_matrix = mat / norms
                    self.visual_records = valid_visual
                    for r in valid_visual:
                        key = r["stored_name"]
                        self.visual_documents[key] = {
                            "document_id": r.get("document_id"),
                            "stored_name": key,
                            "name": r.get("name", ""),
                            "extension": r.get("extension", ""),
                            "size": r.get("size", 0),
                            "upload_time": r.get("upload_time"),
                            "word_count": r.get("word_count", 0),
                            "ocr_extracted": bool(r.get("ocr_extracted", False)),
                            "privacy_protected": True,
                        }
                        self.name_stems.setdefault(
                            key,
                            {
                                stem(t)
                                for t in tokenize(r.get("name", "").replace("_", " "))
                            },
                        )
                except Exception as error:
                    logger.warning("Could not build visual search matrix: %s", error)

    # ------------------------------------------------------------------

    def _term_matches(self, term: str, term_stem: str) -> Tuple[Set[int], Set[int]]:
        """Chunks matching a term exactly (stem) and partially (prefix)."""

        exact = set(self.stem_postings.get(term_stem, set()))
        exact |= self.raw_postings.get(term, set())

        partial: Set[int] = set()
        if len(term) >= 3:
            # Vocabulary is sorted, so prefix matches are one contiguous run.
            position = bisect.bisect_left(self.vocabulary, term)
            while position < len(self.vocabulary):
                word = self.vocabulary[position]
                if not word.startswith(term):
                    break
                if word != term:
                    partial |= self.raw_postings[word]
                position += 1
        return exact, partial - exact

    def suggest(self, terms: Sequence[str]) -> Optional[str]:
        """'Did you mean' for terms that match nothing."""

        changed = False
        corrected = []
        for term in terms:
            if term in self.raw_postings or len(term) < 4:
                corrected.append(term)
                continue
            close = difflib.get_close_matches(term, self.vocabulary, n=1, cutoff=0.8)
            if close:
                corrected.append(close[0])
                changed = True
            else:
                corrected.append(term)
        return " ".join(corrected) if changed else None

    # ------------------------------------------------------------------

    def search(
        self,
        query: str,
        file_type: str = "",
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        sort: str = "relevance",
        page: int = 1,
        per_page: int = 10,
        passages_per_document: int = 3,
        tz_offset_minutes: int = 0,
    ) -> Dict[str, Any]:
        """``tz_offset_minutes``: the user's minutes east of UTC, so date
        filters use the user's calendar day."""

        info = parse_query(query)
        empty = {
            "query": info["raw_query"], "results": [], "total_results": 0,
            "page": 1, "per_page": per_page, "pages": 1,
            "suggestion": None, "parsed": _public_parse(info),
        }

        if not info["terms"] and not info["phrases"]:
            return empty

        allowed_ext = FILE_TYPE_EXTENSIONS.get(file_type)

        def record_allowed(position: int) -> bool:
            record = self.records[position]
            if allowed_ext and record["extension"] not in allowed_ext:
                return False
            uploaded = _as_date(record.get("upload_time"), tz_offset_minutes)
            if date_from and uploaded and uploaded < date_from:
                return False
            if date_to and uploaded and uploaded > date_to:
                return False
            return True

        # --- term matching ------------------------------------------------
        term_weights = []
        exact_sets, partial_sets = [], []
        for term, term_stem in zip(info["terms"], info["stems"]):
            exact, partial = self._term_matches(term, term_stem)
            exact_sets.append(exact)
            partial_sets.append(partial)
            term_weights.append(self.idf.get(term_stem, self.max_idf))

        total_weight = sum(term_weights) or 1.0

        candidates: Set[int] = set()
        for exact, partial in zip(exact_sets, partial_sets):
            candidates |= exact | partial

        # Document-name matches make all of that document's chunks candidates.
        name_hits = {
            key for key, stems in self.name_stems.items()
            if stems & set(info["stems"])
        }
        if name_hits:
            candidates |= {
                i for i, r in enumerate(self.records) if r["stored_name"] in name_hits
            }

        if info["phrases"]:
            candidates = {
                i for i in (candidates or range(len(self.records)))
                if all(
                    f" {p} " in f" {self.normalized_texts[i]} " for p in info["phrases"]
                )
            }

        candidates = {i for i in candidates if record_allowed(i)}

        excluded_docs = set()
        for ex in info["excluded"]:
            for position in self.stem_postings.get(ex, set()):
                excluded_docs.add(self.records[position]["stored_name"])
        for phrase in info["excluded_phrases"]:
            for position, text in enumerate(self.normalized_texts):
                if f" {phrase} " in f" {text} ":
                    excluded_docs.add(self.records[position]["stored_name"])
        candidates = {
            i for i in candidates
            if self.records[i]["stored_name"] not in excluded_docs
        }

        # --- TF-IDF similarity & chunk scores -----------------------------
        chunk_hits: Dict[int, Dict[str, Any]] = {}
        documents_by_key: Dict[str, Dict[str, Any]] = {}

        if candidates:
            positions = sorted(candidates)
            similarity = {i: 0.0 for i in positions}
            if self.vectorizer is not None and info["terms"]:
                query_vector = self.vectorizer.transform([" ".join(info["terms"])])
                if query_vector.nnz:
                    scores = (self.matrix[positions] @ query_vector.T).toarray().ravel()
                    similarity = {i: float(s) for i, s in zip(positions, scores)}

            query_sequence = " " + " ".join(
                s for t, s in zip(info["terms"], info["stems"])
            ) + " "

            for i in positions:
                matched_exact = [
                    info["terms"][k] for k, s in enumerate(exact_sets) if i in s
                ]
                matched_partial = [
                    info["terms"][k] for k, s in enumerate(partial_sets) if i in s
                ]
                weight = sum(
                    term_weights[k] for k, s in enumerate(exact_sets) if i in s
                ) + 0.6 * sum(
                    term_weights[k] for k, s in enumerate(partial_sets) if i in s
                )
                coverage = weight / total_weight

                adjacency = 1.0 if (
                    len(info["terms"]) >= 2 and query_sequence in self.stem_sequences[i]
                ) else 0.0
                phrase = 1.0 if info["phrases"] else adjacency

                name_cov = 0.0
                key = self.records[i]["stored_name"]
                if info["stems"]:
                    name_cov = len(self.name_stems[key] & set(info["stems"])) / len(info["stems"])

                score = (
                    0.45 * similarity[i]
                    + 0.35 * coverage
                    + 0.10 * phrase
                    + 0.10 * name_cov
                )

                chunk_hits[i] = {
                    "score": score,
                    "coverage": coverage,
                    "similarity": similarity[i],
                    "exact": matched_exact,
                    "partial": matched_partial,
                    "adjacent": adjacency > 0,
                }

            # --- group by document ----------------------------------------
            grouped: Dict[str, List[int]] = {}
            for i in chunk_hits:
                grouped.setdefault(self.records[i]["stored_name"], []).append(i)

            for key, chunk_positions in grouped.items():
                chunk_positions.sort(key=lambda i: chunk_hits[i]["score"], reverse=True)
                best = chunk_hits[chunk_positions[0]]

                matched_anywhere = {
                    term for i in chunk_positions
                    for term in chunk_hits[i]["exact"] + chunk_hits[i]["partial"]
                }
                doc_coverage = sum(
                    term_weights[k] for k, t in enumerate(info["terms"]) if t in matched_anywhere
                ) / total_weight

                document = self.documents[key]
                type_bonus = 0.03 if info["type_hint"] and document["extension"] in (
                    FILE_TYPE_EXTENSIONS.get(info["type_hint"], set())
                ) else 0.0

                score = min(1.0, 0.85 * best["score"] + 0.15 * doc_coverage + type_bonus)

                documents_by_key[key] = {
                    "key": key,
                    "score": score,
                    "positions": chunk_positions,
                    "matched_terms": [t for t in info["terms"] if t in matched_anywhere],
                    "doc_coverage": doc_coverage,
                    "visual_similarity": None,
                }

        # --- visual (CLIP) search for images ------------------------------
        if (
            self._visual_matrix is not None
            and self.visual_records
            and file_type in ("", "image")
            and not info["phrases"]
        ):
            visual_hits = self._search_visual(
                info["raw_query"],
                excluded_docs=excluded_docs,
                excluded_stems=set(info["excluded"]),
                date_from=date_from,
                date_to=date_to,
                tz_offset_minutes=tz_offset_minutes,
            )
            for key, sim in visual_hits.items():
                # Map CLIP cosine similarity (~0.22..0.38) onto a 0..1 relevance scale.
                visual_score = min(0.98, max(0.25, (sim - 0.18) / 0.18))
                if key in documents_by_key:
                    documents_by_key[key]["visual_similarity"] = sim
                    documents_by_key[key]["score"] = max(
                        documents_by_key[key]["score"], visual_score
                    )
                else:
                    documents_by_key[key] = {
                        "key": key,
                        "score": visual_score,
                        "positions": [],
                        "matched_terms": [],
                        "doc_coverage": 0.0,
                        "visual_similarity": sim,
                    }

        documents = list(documents_by_key.values())
        if not documents:
            empty["suggestion"] = self.suggest(info["terms"])
            return empty

        def _meta_for(key: str) -> Dict[str, Any]:
            return self.documents.get(key) or self.visual_documents[key]

        documents.sort(key=lambda d: d["score"], reverse=True)

        if sort == "newest":
            documents.sort(key=lambda d: _sort_time(_meta_for(d["key"])), reverse=True)
        elif sort == "oldest":
            documents.sort(key=lambda d: _sort_time(_meta_for(d["key"])))
        elif sort == "name":
            documents.sort(key=lambda d: (_meta_for(d["key"])["name"] or "").lower())

        total = len(documents)
        per_page = max(1, min(int(per_page), 50))
        pages = max(1, math.ceil(total / per_page))
        page = max(1, min(int(page), pages))
        window = documents[(page - 1) * per_page: page * per_page]

        highlight_terms = info["terms"]
        results = []
        for rank, doc in enumerate(window, start=(page - 1) * per_page + 1):
            meta = _meta_for(doc["key"])
            relevance = int(round(doc["score"] * 100))
            visual_sim = doc.get("visual_similarity")

            if not doc["positions"]:
                sim_pct = int(round((visual_sim or 0.0) * 100))
                results.append({
                    "rank": rank,
                    "document_name": meta["name"],
                    "stored_name": meta["stored_name"],
                    "file_type": meta["extension"],
                    "size": meta.get("size") or 0,
                    "upload_time": _iso(meta.get("upload_time")),
                    "ocr_extracted": bool(meta.get("ocr_extracted")),
                    "relevance_score": relevance,
                    "matching_content": "Matched visually by image content (visual memory).",
                    "highlights": [],
                    "best_chunk_index": 0,
                    "passages": [],
                    "matching_chunks": 0,
                    "matched_terms": [],
                    "search_type": "visual",
                    "reason": (
                        f"Matched visually using CLIP image-text similarity ({sim_pct}%)."
                    ),
                })
                continue

            passages = []
            for i in doc["positions"][:passages_per_document]:
                record = self.records[i]
                snippet, spans = build_snippet(
                    record["chunk_text"], highlight_terms, info["phrases"]
                )
                passages.append({
                    "chunk_index": record["chunk_index"],
                    "text": snippet,
                    "highlights": spans,
                    "score": round(chunk_hits[i]["score"] * 100),
                })

            best_hit = chunk_hits[doc["positions"][0]]
            search_type = (
                "phrase" if info["phrases"] or best_hit["adjacent"]
                else "partial" if not best_hit["exact"] and best_hit["partial"]
                else "keyword"
            )
            reason = explain(
                meta, info, doc, best_hit, len(doc["positions"]), relevance
            )
            if visual_sim is not None:
                reason += (
                    f" Also matched visually ({int(round(visual_sim * 100))}% CLIP similarity)."
                )

            results.append({
                "rank": rank,
                "document_name": meta["name"],
                "stored_name": meta["stored_name"],
                "file_type": meta["extension"],
                "size": meta.get("size") or 0,
                "upload_time": _iso(meta.get("upload_time")),
                "ocr_extracted": bool(meta.get("ocr_extracted")),
                "relevance_score": relevance,
                "matching_content": passages[0]["text"] if passages else "",
                "highlights": passages[0]["highlights"] if passages else [],
                "best_chunk_index": passages[0]["chunk_index"] if passages else 0,
                "passages": passages,
                "matching_chunks": len(doc["positions"]),
                "matched_terms": doc["matched_terms"],
                "search_type": search_type,
                "reason": reason,
            })

        return {
            "query": info["raw_query"],
            "results": results,
            "total_results": total,
            "page": page,
            "per_page": per_page,
            "pages": pages,
            "suggestion": None,
            "parsed": _public_parse(info),
        }

    def _search_visual(
        self,
        raw_query: str,
        excluded_docs: Set[str],
        excluded_stems: Set[str],
        date_from: Optional[date],
        date_to: Optional[date],
        tz_offset_minutes: int,
    ) -> Dict[str, float]:
        """Score user image embeddings with CLIP text-to-image cosine similarity."""

        allowed_indices = []
        for idx, record in enumerate(self.visual_records):
            key = record["stored_name"]
            if key in excluded_docs:
                continue
            if excluded_stems and (self.name_stems.get(key, set()) & excluded_stems):
                continue
            uploaded = _as_date(record.get("upload_time"), tz_offset_minutes)
            if date_from and uploaded and uploaded < date_from:
                continue
            if date_to and uploaded and uploaded > date_to:
                continue
            allowed_indices.append(idx)

        if not allowed_indices:
            return {}

        try:
            import numpy as np
            from services.clip_engine import generate_text_embedding

            query_vec = np.asarray(generate_text_embedding(raw_query), dtype=np.float32)
            norm = float(np.linalg.norm(query_vec))
            if norm < 1e-12:
                return {}
            query_vec = query_vec / norm
            similarities = self._visual_matrix[allowed_indices] @ query_vec
        except Exception as error:
            logger.info("Visual search skipped: %s", error)
            return {}

        hits: Dict[str, float] = {}
        for idx, sim in zip(allowed_indices, similarities.tolist()):
            if sim >= VISUAL_SIMILARITY_THRESHOLD:
                hits[self.visual_records[idx]["stored_name"]] = float(sim)
        return hits


# ----------------------------------------------------------------------
# Snippets, highlights and explanations
# ----------------------------------------------------------------------

def _matches_term(word: str, terms: Sequence[str], stems: Set[str]) -> bool:
    lowered = fold(word)
    if lowered in terms or stem(lowered) in stems:
        return True
    return any(len(t) >= 3 and lowered.startswith(t) for t in terms)


def find_highlights(
    text: str, terms: Sequence[str], phrases: Sequence[str] = ()
) -> List[List[int]]:
    """Character spans [start, end) of matched words and phrases in text."""

    terms = [t.lower() for t in terms if t]
    stems = {stem(t) for t in terms}
    spans: List[List[int]] = []

    if terms:
        for match in _WORD_SPAN.finditer(text):
            if _matches_term(match.group(), terms, stems):
                spans.append([match.start(), match.end()])

        # The index reads "%" as "percent", so highlight it the same way.
        if "percent" in terms:
            for match in re.finditer("%", text):
                spans.append([match.start(), match.end()])

    words = list(_WORD_SPAN.finditer(text))
    lowered = [normalize(w.group()).strip() for w in words]
    for phrase in phrases:
        parts = phrase.split()
        if not parts:
            continue
        for i in range(len(lowered) - len(parts) + 1):
            if lowered[i:i + len(parts)] == parts:
                spans.append([words[i].start(), words[i + len(parts) - 1].end()])

    # Merge overlapping or touching spans.
    spans.sort()
    merged: List[List[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def build_snippet(
    text: str,
    terms: Sequence[str],
    phrases: Sequence[str] = (),
    max_len: int = 320,
) -> Tuple[str, List[List[int]]]:
    """
    Pick the window of ``text`` with the most matches and return it with
    highlight spans relative to the returned snippet.
    """

    clean = " ".join(str(text or "").split())
    spans = find_highlights(clean, terms, phrases)

    if len(clean) <= max_len:
        return clean, spans

    best_start, best_count = 0, -1
    for start, _ in spans or [[0, 0]]:
        window_start = max(0, start - 60)
        count = sum(1 for s, e in spans if s >= window_start and e <= window_start + max_len)
        if count > best_count:
            best_start, best_count = window_start, count

    # Snap to word boundaries.
    if best_start > 0:
        space = clean.rfind(" ", 0, best_start)
        best_start = space + 1 if space != -1 else best_start
    end = min(len(clean), best_start + max_len)
    if end < len(clean):
        space = clean.rfind(" ", best_start, end)
        end = space if space > best_start else end

    prefix = "…" if best_start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    snippet = prefix + clean[best_start:end] + suffix
    offset = len(prefix) - best_start

    local = [
        [s + offset, e + offset]
        for s, e in spans
        if s >= best_start and e <= end
    ]
    return snippet, local


def highlight_snippet(text: str, terms: List[str], max_len: int = 280) -> str:
    """Compatibility helper: snippet text without spans."""

    return build_snippet(text, terms, (), max_len)[0]


def explain(meta, info, doc, best_hit, matching_chunks, relevance) -> str:
    total_terms = len(info["terms"])
    found = doc["matched_terms"]
    parts = []

    if info["phrases"]:
        quoted = ", ".join(f'"{p}"' for p in info["phrases"])
        parts.append(f"Contains the exact phrase {quoted}.")

    if total_terms:
        listed = ", ".join(f"'{t}'" for t in found[:6]) or "none of the words"
        parts.append(f"Matched {len(found)} of {total_terms} search terms ({listed}).")

    if best_hit["partial"] and not best_hit["exact"]:
        parts.append("Some words matched partially (word beginnings).")
    if best_hit["adjacent"] and not info["phrases"]:
        parts.append("Your words appear together in the same order.")
    if matching_chunks > 1:
        parts.append(f"{matching_chunks} passages in this file match.")
    if meta.get("ocr_extracted"):
        parts.append("Text was read from an image with OCR.")

    parts.append(f"Relevance {relevance}% (TF-IDF similarity + term coverage).")
    return " ".join(parts)


def _public_parse(info: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "terms": info["terms"],
        "phrases": info["phrases"],
        "excluded": info["excluded"],
        "excluded_phrases": info["excluded_phrases"],
        "type_hint": info["type_hint"],
    }


def _as_datetime(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        moment = datetime(value.year, value.month, value.day)
    elif isinstance(value, str) and value:
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def _as_date(value, tz_offset_minutes: int = 0) -> Optional[date]:
    """Calendar day of ``value`` for a user ``tz_offset_minutes`` east of UTC."""

    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    moment = _as_datetime(value)
    if moment is None:
        return None
    local = moment.astimezone(timezone.utc) + timedelta(minutes=tz_offset_minutes)
    return local.date()


def _sort_time(meta) -> float:
    moment = _as_datetime(meta.get("upload_time"))
    return moment.timestamp() if moment else 0.0


def _iso(value) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value or ""


# ----------------------------------------------------------------------
# Per-user index cache
# ----------------------------------------------------------------------

class SearchIndexCache:
    """Keeps recently used user indexes; rebuilt when the corpus changes."""

    def __init__(self, max_users: int = 32):
        self.max_users = max_users
        self._items: "OrderedDict[int, Tuple[tuple, SearchIndex]]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, user_id: int, signature: tuple, loader) -> SearchIndex:
        with self._lock:
            cached = self._items.get(user_id)
            if cached and cached[0] == signature:
                self._items.move_to_end(user_id)
                return cached[1]

        loaded = loader()
        if isinstance(loaded, tuple):
            records, visual_records = loaded
            index = SearchIndex(records, visual_records=visual_records)
        else:
            index = SearchIndex(loaded)

        with self._lock:
            self._items[user_id] = (signature, index)
            self._items.move_to_end(user_id)
            while len(self._items) > self.max_users:
                self._items.popitem(last=False)
        return index

    def invalidate(self, user_id: Optional[int] = None) -> None:
        with self._lock:
            if user_id is None:
                self._items.clear()
            else:
                self._items.pop(user_id, None)


# ----------------------------------------------------------------------
# Compatibility entry point (document dictionaries -> results)
# ----------------------------------------------------------------------

def records_from_documents(documents: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    records = []
    for doc_number, doc in enumerate(documents):
        chunks = doc.get("chunks") or []
        if not chunks and doc.get("extracted_text"):
            chunks = [doc["extracted_text"]]
        for index, chunk in enumerate(chunks):
            text = chunk.get("text", "") if isinstance(chunk, dict) else str(chunk or "")
            if not text.strip():
                continue
            records.append({
                "document_id": doc.get("id", doc_number),
                "stored_name": doc.get("stored_name") or f"doc-{doc_number}",
                "name": doc.get("name", ""),
                "extension": doc.get("extension", ""),
                "size": doc.get("size", 0),
                "upload_time": doc.get("upload_time"),
                "word_count": (doc.get("metadata") or {}).get("word_count"),
                "ocr_extracted": (doc.get("metadata") or {}).get("ocr_extracted", False),
                "privacy_protected": doc.get("privacy_protected", True),
                "chunk_index": index,
                "chunk_text": text,
            })
    return records


def search_documents(
    query: str, documents: List[Dict[str, Any]], top_k: int = 10
) -> List[Dict[str, Any]]:
    """Search a list of document dictionaries (used by tests and scripts)."""

    if not query or not query.strip():
        return []
    index = SearchIndex(records_from_documents(documents))
    return index.search(query, per_page=top_k)["results"]
