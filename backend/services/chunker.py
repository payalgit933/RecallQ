"""
Chunking for RecallQ.

Splits cleaned text into overlapping passages that respect paragraph and
sentence boundaries, so a search result shows a readable, self-contained
piece of the document.
"""

import re
from typing import Any, Dict, List

_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")
# Split after ., ! or ? followed by whitespace and an uppercase letter/digit,
# or at single line breaks (lists, headings, OCR lines).
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])|\n")


def _sentences(text: str) -> List[str]:
    units = []
    for paragraph in _PARAGRAPH_SPLIT.split(text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        for sentence in _SENTENCE_SPLIT.split(paragraph):
            sentence = " ".join(sentence.split())
            if sentence:
                units.append(sentence)
    return units


def _split_long(sentence: str, limit: int) -> List[str]:
    words = sentence.split()
    return [" ".join(words[i:i + limit]) for i in range(0, len(words), limit)]


def chunk_text(
    text: str,
    target_words_per_chunk: int = 120,
    overlap_words: int = 25,
) -> List[Dict[str, Any]]:
    """
    Group sentences into chunks of about ``target_words_per_chunk`` words.
    Consecutive chunks share up to ``overlap_words`` words of whole
    sentences, so a fact on a boundary is found in at least one chunk.
    """

    if not text or not text.strip():
        return []

    target = max(20, int(target_words_per_chunk))
    overlap = max(0, min(int(overlap_words), target // 2))

    units = []
    for sentence in _sentences(text):
        if len(sentence.split()) > target:
            units.extend(_split_long(sentence, target))
        else:
            units.append(sentence)

    chunks: List[str] = []
    current: List[str] = []
    current_words = 0
    fresh_units = 0  # units in `current` that are not carried-over overlap

    for unit in units:
        unit_words = len(unit.split())

        if current and current_words + unit_words > target:
            chunks.append(" ".join(current))
            fresh_units = 0

            # Carry trailing sentences forward as overlap.
            carried: List[str] = []
            carried_words = 0
            for previous in reversed(current):
                count = len(previous.split())
                if carried_words + count > overlap:
                    break
                carried.insert(0, previous)
                carried_words += count

            current, current_words = carried, carried_words

        current.append(unit)
        current_words += unit_words
        fresh_units += 1

    # Do not emit a final chunk that is only overlap already emitted.
    if current and fresh_units:
        chunks.append(" ".join(current))

    return [
        {
            "chunk_id": index,
            "text": chunk,
            "word_count": len(chunk.split()),
            "char_count": len(chunk),
        }
        for index, chunk in enumerate(chunks)
    ]
