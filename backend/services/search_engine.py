"""
Natural Language Search Engine & Explainability Module for RecallQ.

Uses TF-IDF vector similarity, keyword matching, and explainable retrieval.
Supports document chunks stored as either strings (PostgreSQL) or dictionaries
(legacy storage format).
"""

import math
import re
from typing import Any, Dict, List, Tuple


# Conversational stop phrases commonly used in natural language retrieval requests
QUERY_FILLER_WORDS = {
    "find", "search", "show", "get", "locate", "where", "is", "are", "which",
    "the", "a", "an", "my", "our", "me", "please", "can", "you", "about",
    "containing", "having", "with", "document", "documents", "file", "files",
    "pdf", "docx", "txt", "text", "notes", "info", "information", "details"
}

ENGLISH_STOP_WORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can't", "cannot", "could", "couldn't",
    "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during",
    "each", "few", "for", "from", "further", "had", "hadn't", "has", "hasn't",
    "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her", "here",
    "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i",
    "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's",
    "its", "itself", "let's", "me", "more", "most", "mustn't", "my", "myself",
    "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other", "ought",
    "our", "ours", "ourselves", "out", "over", "own", "same", "shan't", "she",
    "she'd", "she'll", "she's", "should", "shouldn't", "so", "some", "such",
    "than", "that", "that's", "the", "their", "theirs", "them", "themselves",
    "then", "there", "there's", "these", "they", "they'd", "they'll", "they're",
    "they've", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which",
    "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would",
    "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours",
    "yourself", "yourselves"
}


def _get_chunk_text(chunk: Any) -> str:
    """Return text from either a string chunk or a legacy dictionary chunk."""
    if isinstance(chunk, dict):
        value = chunk.get("text", "")
    else:
        value = chunk

    if value is None:
        return ""
    return str(value)


def _get_document_text(value: Any) -> str:
    """Normalize optional document text fields to a string."""
    return "" if value is None else str(value)


def preprocess_query(query: str) -> Dict[str, Any]:
    """
    Parse a user's natural language query into clean tokens,
    identifying key search terms and removing conversational fillers.
    """
    clean_query = query.strip()
    words = re.findall(r"\b[A-Za-z0-9_%+-]+\b", clean_query.lower())

    content_terms = [
        word for word in words
        if word not in QUERY_FILLER_WORDS and word not in ENGLISH_STOP_WORDS
    ]

    # If all terms were filtered out, preserve non-stop words.
    if not content_terms:
        content_terms = [word for word in words if word not in ENGLISH_STOP_WORDS]
    if not content_terms:
        content_terms = words

    # Check for document type hints in query.
    type_hint = None
    if "pdf" in words:
        type_hint = ".pdf"
    elif "docx" in words or "word" in words:
        type_hint = ".docx"
    elif "txt" in words or "text" in words or "note" in words or "notes" in words:
        type_hint = ".txt"

    return {
        "raw_query": clean_query,
        "tokens": words,
        "content_terms": content_terms,
        "type_hint": type_hint
    }


def compute_keyword_score(
    doc: Dict[str, Any],
    query_info: Dict[str, Any]
) -> Tuple[float, str, List[str]]:
    """
    Keyword scoring based on term frequency in filename, extracted text, and chunks.
    Returns (score [0-1], best_matching_snippet, matched_terms).
    """
    content_terms = query_info["content_terms"]
    if not content_terms:
        return 0.0, "", []

    name = _get_document_text(doc.get("name", "")).lower()
    full_text = _get_document_text(doc.get("extracted_text", ""))
    full_text_lower = full_text.lower()
    chunks = doc.get("chunks") or []

    matched_terms = []
    term_frequencies = {}

    for term in content_terms:
        in_filename = term in name
        count_in_text = full_text_lower.count(term)

        if in_filename or count_in_text > 0:
            matched_terms.append(term)
            term_frequencies[term] = count_in_text + (5 if in_filename else 0)

    if not matched_terms:
        return 0.0, "", []

    coverage = len(matched_terms) / len(content_terms)
    total_matches = sum(term_frequencies.values())
    frequency_factor = min(1.0, math.log(total_matches + 1, 10))
    base_score = (0.7 * coverage) + (0.3 * frequency_factor)

    if query_info.get("type_hint") and doc.get("extension") == query_info["type_hint"]:
        base_score = min(1.0, base_score + 0.1)

    # Select the chunk containing the greatest number of query-term occurrences.
    best_chunk_text = ""
    best_chunk_score = -1

    for chunk in chunks:
        chunk_text = _get_chunk_text(chunk)
        chunk_lower = chunk_text.lower()
        chunk_score = sum(chunk_lower.count(term) for term in content_terms)

        if chunk_score > best_chunk_score:
            best_chunk_score = chunk_score
            best_chunk_text = chunk_text

    if not best_chunk_text and full_text:
        best_chunk_text = full_text[:300] + ("..." if len(full_text) > 300 else "")

    return base_score, best_chunk_text, matched_terms


def semantic_search_corpus(
    documents: List[Dict[str, Any]],
    query_info: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Perform TF-IDF vector-similarity search across document text and chunks.

    Falls back to keyword matching if scikit-learn is unavailable or vectorization
    cannot be performed.
    """
    raw_query = query_info["raw_query"]
    content_terms = query_info["content_terms"]
    search_query_str = " ".join(content_terms) if content_terms else raw_query

    use_semantic = True
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
    except (ImportError, AttributeError, ModuleNotFoundError):
        use_semantic = False

    indexed_items = []
    indexed_texts = []

    for doc in documents:
        doc_name = _get_document_text(doc.get("name", ""))
        full_text = _get_document_text(doc.get("extracted_text", ""))
        chunks = doc.get("chunks") or []

        if not full_text.strip():
            # Keep filename searchable even if text extraction was unavailable.
            if not doc_name.strip():
                continue
            weighted_doc_text = f"{doc_name} {doc_name}"
        else:
            weighted_doc_text = f"{doc_name} {doc_name} {full_text}"

        chunk_texts = [
            _get_chunk_text(chunk).strip()
            for chunk in chunks
            if _get_chunk_text(chunk).strip()
        ]

        sample_snippet = (
            chunk_texts[0] if chunk_texts
            else (full_text[:250] if full_text else doc_name)
        )

        # Add one document-level entry, then one entry per actual chunk.
        indexed_items.append({
            "doc": doc,
            "type": "document",
            "text": weighted_doc_text,
            "sample_snippet": sample_snippet
        })
        indexed_texts.append(weighted_doc_text)

        for chunk_body in chunk_texts:
            indexed_items.append({
                "doc": doc,
                "type": "chunk",
                "text": chunk_body,
                "sample_snippet": chunk_body
            })
            indexed_texts.append(chunk_body)

    results = []

    if use_semantic and indexed_texts:
        try:
            vectorizer = TfidfVectorizer(
                ngram_range=(1, 2),
                stop_words="english",
                sublinear_tf=True
            )
            tfidf_matrix = vectorizer.fit_transform(indexed_texts)
            query_vector = vectorizer.transform([search_query_str])
            similarities = cosine_similarity(query_vector, tfidf_matrix).flatten()

            # Keep the strongest vector match and its snippet for each document.
            doc_scores: Dict[str, Dict[str, Any]] = {}
            for index, similarity in enumerate(similarities):
                item = indexed_items[index]
                doc = item["doc"]
                stored_name = doc.get("stored_name")

                if stored_name not in doc_scores:
                    doc_scores[stored_name] = {
                        "doc": doc,
                        "semantic_score": 0.0,
                        "best_snippet": item["sample_snippet"]
                    }

                if similarity > doc_scores[stored_name]["semantic_score"]:
                    doc_scores[stored_name]["semantic_score"] = float(similarity)
                    doc_scores[stored_name]["best_snippet"] = item["sample_snippet"]

            # Combine vector similarity and keyword score for explainable ranking.
            for entry in doc_scores.values():
                doc = entry["doc"]
                keyword_score, keyword_snippet, matched_terms = compute_keyword_score(
                    doc, query_info
                )
                semantic_score = entry["semantic_score"]

                if semantic_score > 0 and keyword_score > 0:
                    combined_score = (0.6 * semantic_score) + (0.4 * keyword_score)
                    search_type = "semantic"
                elif semantic_score > 0:
                    combined_score = semantic_score
                    search_type = "semantic"
                elif keyword_score > 0:
                    combined_score = keyword_score
                    search_type = "keyword"
                else:
                    continue

                best_snippet = entry["best_snippet"] or keyword_snippet

                results.append({
                    "doc": doc,
                    "score": combined_score,
                    "semantic_score": semantic_score,
                    "keyword_score": keyword_score,
                    "best_snippet": best_snippet,
                    "matched_terms": matched_terms,
                    "search_type": search_type
                })

        except Exception:
            # If vectorization fails (for example, an empty vocabulary),
            # preserve search availability through keyword-only retrieval.
            use_semantic = False

    if not use_semantic or not results:
        results = []
        for doc in documents:
            keyword_score, snippet, matched_terms = compute_keyword_score(doc, query_info)
            if keyword_score > 0:
                results.append({
                    "doc": doc,
                    "score": keyword_score,
                    "semantic_score": 0.0,
                    "keyword_score": keyword_score,
                    "best_snippet": snippet,
                    "matched_terms": matched_terms,
                    "search_type": "keyword"
                })

    results.sort(key=lambda result: result["score"], reverse=True)
    return results


def calibrate_relevance_score(raw_score: float, matched_terms_count: int) -> int:
    """
    Calibrate raw vector/hybrid score into a natural percentage (20% - 98%).
    """
    base = raw_score * 1.35
    boost = 0.16 if matched_terms_count >= 2 else (
        0.08 if matched_terms_count == 1 else 0.0
    )
    calibrated = min(0.98, max(0.20, base + boost))
    return int(round(calibrated * 100))


def generate_explanation(
    doc: Dict[str, Any],
    query_info: Dict[str, Any],
    score_pct: int,
    search_type: str,
    matched_terms: List[str]
) -> str:
    """
    Generate a natural-language explanation describing why a document matched.
    """
    doc_ext = _get_document_text(doc.get("extension", "")).upper().replace(".", "")
    terms_str = (
        ", ".join(f"'{term}'" for term in matched_terms[:4])
        if matched_terms else "semantic intent"
    )

    if search_type == "semantic":
        if matched_terms:
            return (
                f"Matched with {score_pct}% semantic relevance. This {doc_ext} "
                f"document discusses {terms_str} matching the context of your "
                "natural language request."
            )
        return (
            f"Matched with {score_pct}% semantic similarity based on conceptual "
            f"content aligning with your query '{query_info['raw_query']}'."
        )

    return (
        f"Matched with {score_pct}% relevance based on key content terms "
        f"({terms_str}) found directly within this {doc_ext} file."
    )


def highlight_snippet(text: str, terms: List[str], max_len: int = 280) -> str:
    """
    Produce a concise snippet focusing around the matched keywords.
    """
    if not text:
        return ""

    clean_text = " ".join(str(text).split())
    lower_text = clean_text.lower()

    first_pos = len(clean_text)
    for term in terms:
        position = lower_text.find(term.lower())
        if position != -1 and position < first_pos:
            first_pos = position

    if first_pos == len(clean_text) or first_pos < 60:
        snippet = clean_text[:max_len]
        if len(clean_text) > max_len:
            snippet += "..."
        return snippet

    start = max(0, first_pos - 40)
    end = min(len(clean_text), start + max_len)
    snippet = clean_text[start:end]

    if start > 0:
        snippet = "..." + snippet
    if end < len(clean_text):
        snippet += "..."

    return snippet


def search_documents(
    query: str,
    documents: List[Dict[str, Any]],
    top_k: int = 10
) -> List[Dict[str, Any]]:
    """
    Main search entry point for RecallQ.
    Retrieves, ranks, and explains matching documents.
    """
    if not query or not query.strip():
        return []

    query_info = preprocess_query(query)
    raw_results = semantic_search_corpus(documents, query_info)

    final_results = []
    for item in raw_results[:top_k]:
        doc = item["doc"]
        score = item["score"]
        search_type = item["search_type"]
        matched_terms = item["matched_terms"]
        raw_snippet = item["best_snippet"]

        score_pct = calibrate_relevance_score(score, len(matched_terms))
        explanation = generate_explanation(
            doc, query_info, score_pct, search_type, matched_terms
        )
        snippet = highlight_snippet(raw_snippet, matched_terms)

        final_results.append({
            "document_name": doc.get("name", "Unknown File"),
            "stored_name": doc.get("stored_name", ""),
            "file_type": doc.get("extension", ""),
            "size": doc.get("size", 0),
            "relevance_score": score_pct,
            "matching_content": snippet,
            "reason": explanation,
            "search_type": search_type,
            "matched_terms": matched_terms
        })

    return final_results

