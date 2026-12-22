# RecallQ — Gap Analysis & Feature Completion Matrix

> **Snapshot taken before the completion work** (branch state `fdd5e99`). It records what was
> missing or broken at that point; the README's "Implemented Features" and `CHANGES.md` describe
> the current state.

Branch inspected: `Nitish_Yadav` @ `fdd5e99` (2026-12-20). Source of truth: `backend/` (the
root-level `app.py`, `app_backup.py`, `templates/`, `static/` are an older JSON-file version
that `backend/` superseded).

Environment check: Python 3.14 installs every pinned dependency (incl. `winocr`); PostgreSQL 18
runs locally; Tesseract is **not** installed. Existing suite: **12/15 pass**; the 3 failures are
the upload tests, which need a database (no `backend/.env` yet).

Legend: ✅ working · 🟡 partial / needs improvement · ❌ missing · ⚠️ bug or risk

## A. User management & authentication

| Requirement | Status | Evidence |
|---|---|---|
| Registration, login, logout | ❌ | No user model, no routes, no session secret |
| Password hashing | ❌ | — (Werkzeug's `generate_password_hash` is already a dependency) |
| Session management | ❌ | `app.secret_key` never set |
| Per-user documents / chunks / history | ❌ | `documents`, `search_history` have no owner column; every query is global |
| Account management / deletion | ❌ | — |
| Duplicate detection scoped per user | ⚠️ | `find_by_hash` is global: with multiple users, user B uploading a file user A has would be told "already indexed" and shown A's record |

## B. Document processing

| Requirement | Status | Evidence |
|---|---|---|
| PDF / DOCX / TXT extraction | ✅ | `services/extractor.py`; encrypted/empty PDFs and empty files give clear errors |
| Validation (extension, empty file, 25 MB cap) | 🟡 | Extension-only check; no content/magic-byte check; 413 from the size cap returns Flask's HTML page, not JSON |
| Text cleaning | 🟡 | Whitespace normalisation only; no de-hyphenation, no control-char stripping |
| Chunking | 🟡 | Fixed 120-word windows, 25 overlap; ignores paragraph/sentence boundaries despite the docstring |
| Persist text + chunks in PostgreSQL | ✅ | `storage.save_document`, one transaction |
| Verify persistence before deleting original | 🟡 | Deletes after `save_document` returns True; no read-back check |
| Delete original after processing (documents) | ✅ | `purge_original_upload` |
| Delete original after processing (images) | ❌ ⚠️ | Images are **kept** in `backend/uploads/` (`privacy_protected: False`) — contradicts the "memories, not files" policy |
| **Database schema in repo** | ❌ ⚠️ | No `CREATE TABLE` anywhere; a fresh clone cannot create `documents`, `document_chunks`, `search_history` |
| Processing status | 🟡 | Synchronous request; per-file errors returned; no stored status per document |
| DOCX page count | 🟡 | Always stored as 1 |

## C. Search engine

| Requirement | Status | Evidence |
|---|---|---|
| Keyword retrieval, case-insensitive | ✅ | `compute_keyword_score` |
| TF-IDF ranking | 🟡 | Works, but refits the vectorizer over **every document and chunk on every query** (`storage.load_all()` loads all text) — cost grows with the corpus |
| Partial keyword match | 🟡 | Substring `count()` — accidental: `"art"` matches `"start"`, inflating scores |
| Multi-keyword | ✅ | Coverage term in keyword score |
| Phrase search (`"exact phrase"`) | ❌ | Quotes are stripped by the tokenizer |
| Relevant chunk retrieval | ✅ | Best chunk per document returned |
| Document-level grouping | ✅ | One result per document |
| Ranking honesty | ⚠️ | `calibrate_relevance_score` floors every result at 20 % and adds up to +16 %; results are labelled "semantic" though TF-IDF is lexical |
| Highlighting | ✅ | Frontend `highlightHtml` + backend snippet windowing |
| Semantic embeddings | ❌ | Optional; not started |
| No paid API | ✅ | None used |

## D. Search experience

| Requirement | Status | Evidence |
|---|---|---|
| Search box, live search, suggestions | ✅ | `workspace.js performSearch`, debounced |
| Show document, snippet, highlighted terms, reason | ✅ | Result cards |
| Detailed preview | 🟡 | `/preview/<id>` renders extracted text; no jump to the matching chunk |
| Filter / sort results | ❌ | Only the My Files list has type filters |
| Pagination / navigate between results | ❌ | Hard `top_k=10` |

## E. Dashboard

| Requirement | Status |
|---|---|
| Totals (documents, chunks), recent searches, recent documents, storage figures | ❌ — the workspace header is static marketing text; counts are only implied by the file list. No stats endpoint. |

## F. Document memory management

| Requirement | Status | Evidence |
|---|---|---|
| List all documents | ✅ | `/files`, light query (no full text) |
| Filter by type / recent | ✅ | Client-side category cards |
| Search / sort documents list | ❌ | — |
| Metadata + extracted text view | ✅ | `/document/<id>`, preview page |
| Delete one | ✅ | `DELETE /delete/<id>` (chunks cascade — to be confirmed once a schema exists) |
| Bulk delete | ❌ | — |
| Categories / tags | ❌ | — |
| Pagination of the list | ❌ | — |

## G. Search history

| Requirement | Status | Evidence |
|---|---|---|
| Persistent history | ✅ | `search_history` table, saved on explicit submit only |
| View / repeat | ✅ | Last 10, click to re-run |
| Delete one entry | ❌ | Only "clear all" |
| Clear all | ✅ | `DELETE /search-history` |
| Per-user | ❌ | Global |

## H. Timeline

| Requirement | Status |
|---|---|
| Documents by processing date | ✅ (client-side, from `/files`) |
| Search-activity timeline | ❌ |
| Date-range filtering / grouping by period | 🟡 basic grouping only |

## I. OCR

| Requirement | Status | Evidence |
|---|---|---|
| PNG/JPG/JPEG OCR | ✅ | Windows OCR (`winocr`), Tesseract fallback |
| Accuracy on small images | 🟡 | Sample notice reads "InfCGys … SIB2iaIist"; **upscaling 2× + greyscale fixes most of it** (tested: "Infosys Technologies Specialist Programmer") |
| Empty / unreadable image | ⚠️ | When OCR finds nothing, the app stores `"Image file: <name>"` as if it were the content and indexes it |
| Scanned (image-only) PDFs | ❌ | Rejected as "no extractable text"; no OCR fallback |
| Portability | ⚠️ | Primary engine is Windows-only; Linux deploys need Tesseract installed |
| WEBP/BMP/TIFF | ❌ | Not accepted |

## Security, performance, repo hygiene

| Item | Status | Notes |
|---|---|---|
| **156 user uploads committed to git** (`uploads/`, root) | ⚠️ | 65 PDFs, 87 images, 3 DOCX, `metadata.json`. `.gitignore` covers `backend/uploads/` but not root `uploads/` |
| `app.run(debug=True)` | ⚠️ | Werkzeug debugger allows code execution if exposed |
| CSRF protection | ❌ | Needed once sessions exist |
| Secret key / config via env | ❌ | Only DB vars come from `.env`; no `.env.example` |
| Indexes | ❌ | Unknown (no schema); need `document_hash`, `document_id`, `searched_at`, and owner indexes |
| Connection pooling | ❌ | New connection per call |
| `backend/requirements.txt` | 🟡 | Saved as UTF-16; contains unused packages (`cloudpickle`, `lxml`, `narwhals`) |
| Duplicate legacy app at root | 🟡 | Two copies of every template/CSS/JS; confusing |
| Tests | 🟡 | Run against the real DB and real `uploads/`; no test DB, no cleanup, no permission tests |
| README accuracy | 🟡 | Says schema "must be initialized" but gives no schema |

## External dependencies

- PostgreSQL (required).
- OCR: Windows OCR (built into Windows 10/11) or Tesseract binary (optional, needed on Linux).
- No paid or network services.

## Proposed order (adjusted)

0. **Foundation:** schema + migration script, `.env.example`, config, test DB fixture, untrack root `uploads/`. Every later stage depends on this.
1. Auth + user isolation (adds `users`, `user_id` on documents and history).
2. Processing: purge images, honest empty-OCR handling, OCR preprocessing, scanned-PDF OCR, boundary-aware chunking.
3. Search: SQL prefilter + cached per-user TF-IDF, word-boundary matching, phrase search, honest scores.
4. Search UX: filters, sort, pagination, chunk-level preview.
5. Dashboard (`/api/stats`).
6. Documents: list search/sort/pagination, bulk delete.
7. History: per-user, delete one entry.
8. Timeline: search activity, date grouping.
9. UI/responsive pass.
10. Security (CSRF, debug off, headers), indexes, pooling, docs, final regression.
