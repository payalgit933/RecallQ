# RecallQ — Completion Work: Change Report

Base: branch `Nitish_Yadav` at commit `fdd5e99` ("updating readme").
Stack kept: Python · Flask · PostgreSQL · HTML/CSS/vanilla JS · scikit-learn TF-IDF · OCR.
No new runtime dependencies were added (Werkzeug, already installed, provides password hashing).

---

## 1. Bugs found in the existing code and fixed

| # | Problem in `fdd5e99` | Fix |
| --- | --- | --- |
| 1 | **No database schema in the repo** — a fresh clone could not create `documents`, `document_chunks`, `search_history`. | `backend/database/schema.sql` + `migrate.py`, applied automatically at start-up; also upgrades old databases. |
| 2 | **No users at all** — every visitor saw and could delete every document and search. | Accounts, sessions, and `user_id` on every table and query. |
| 3 | Duplicate check was global — user B uploading a file user A had would be told "already indexed" and shown A's record. | Duplicate check is per user (`UNIQUE (user_id, document_hash)`). |
| 4 | **Image originals were never deleted** (contradicting the privacy rule). | All originals are deleted after the memory is saved and verified. |
| 5 | When OCR found no text, `"Image file: <name>"` was stored and indexed as if it were content. | Upload is rejected with "No readable text was found in this image." |
| 6 | Preview page crashed for documents with more than one chunk (`chunk.chunk_id + 1` on a plain string). | Chunks are returned as objects; preview rewritten. |
| 7 | Every search loaded every document's full text and refitted TF-IDF from scratch. | Per-user index cached and rebuilt only when that user's documents change. |
| 8 | Relevance scores had a 20 % floor and a +16 % bonus, and lexical TF-IDF was labelled "semantic". | Honest 0–100 % scores; labels `keyword` / `phrase` / `partial`. |
| 9 | Substring keyword matching (`"art"` matched `"start"`). | Word-level matching with stemming; partial matching only on word beginnings. |
| 10 | Frontend highlighting ran one regex per term over already-highlighted HTML (could match inside `<mark>`). | Server returns character spans; client escapes text and wraps spans. |
| 11 | Searches saved through a `GET` request (state change without CSRF protection). | Live search uses `GET` (never saved); saving uses `POST` with CSRF. |
| 12 | `app.run(debug=True)` — the Werkzeug debugger allows code execution if reachable. | Debug off by default (`FLASK_DEBUG`), host `127.0.0.1`. |
| 13 | 413 (upload too large) returned Flask's HTML page to the JavaScript uploader. | JSON error for API calls. |
| 14 | `secure_filename` turned non-English names (e.g. Hindi) into an empty string → "invalid filename". | Display names keep Unicode; files are stored under random names. |
| 15 | File type checked by extension only. | Real file signature checked (PDF header, DOCX structure, image format, no binary in TXT). |
| 16 | TXT decoding: `cp1252` came after `latin-1`, so it could never be used; UTF-16 files misread. | Correct order + UTF-16 BOM detection. |
| 17 | Scanned (image-only) PDFs were rejected. | Pages without text are OCR'd from their embedded images. |
| 18 | OCR misread small screenshots ("InfCGys", "SIB2iaIist"). | Image preprocessing: EXIF rotation, greyscale, upscaling/capping. Now reads "Infosys Technologies Specialist Programmer". |
| 19 | Chunker ignored sentence boundaries despite its docstring. | Sentence/paragraph-aware chunks with whole-sentence overlap. |
| 20 | DOCX tables were appended after all paragraphs; headers/footers ignored; page count always 1. | Body read in document order; headers/footers included; page count from Word metadata. |
| 21 | `.gitignore` contained `**pycache**` (Markdown-mangled `__pycache__`) and did not ignore root `uploads/`. | Rewritten. |
| 22 | **156 real uploaded files** (65 PDFs, 87 images, 3 DOCX, `metadata.json`) were committed in root `uploads/`. | Removed from git tracking (still in old history — see "Notes for the team"). |
| 23 | `backend/requirements.txt` was saved as UTF-16 and listed unused packages; root `requirements.txt` listed a non-existent `winocr>=1.0.0`. | UTF-8, direct dependencies only, `winocr` only on Windows; root file points to backend. |
| 24 | Duplicate legacy app at the repo root (`app.py`, `app_backup.py`, `templates/`, `static/`) — an older JSON-file version. | Removed; `backend/` is the only app. |
| 25 | Workspace avatar hidden on phones (would hide the account menu); header avatar colour nearly invisible on the light theme. | Fixed in `workspace-features.css`. |

### Found by an independent review of this work, then fixed (with tests in `tests/test_review_fixes.py`)

| # | Problem | Fix |
| --- | --- | --- |
| R1 | After deleting the last item on a page, the memories list showed "No memories yet". | UI steps back to the last page. |
| R2 | Hindi, other Indian scripts, Chinese/Japanese and accented words could not be searched (`[a-z0-9]` tokenizer). | Unicode-aware tokenizer incl. Indic vowel signs; accent-insensitive (`résumé` = `resume`). |
| R3 | Highlights shifted after emoji (Python vs JavaScript string offsets). | JavaScript slices by code points. |
| R4 | A NUL character in a query, or a non-text date in JSON, caused HTTP 500. | Cleaned / rejected with 400. |
| R5 | Scanned-PDF OCR page limit counted only successful pages (a 500-page unreadable scan OCR'd every page). | Limit counts attempts. |
| R6 | `-"exact phrase"` meant "must contain". | Now excludes documents containing the phrase. |
| R7 | Overlapping list refreshes could show results for an older filter or duplicate timeline entries. | Only the latest request's response is rendered. |
| R8 | Deleting an account left legacy original files (from older versions) on disk. | Removed with the account. |
| R9 | Date filters depended on the database server's time zone. | Connections use UTC; filters use the browser's time-zone offset. |
| R10 | Login-throttle memory grew with every e-mail/IP tried. | Empty entries removed; periodic sweep. |

## 2. Features already present and preserved

Landing page and intro animation; PDF/DOCX/TXT extraction; image OCR (Windows OCR + Tesseract);
SHA-256 duplicate detection; chunking; PostgreSQL storage; TF-IDF + keyword search with
explanations; search history (save on submit, re-run, clear all); file list with type filters;
preview; delete; timeline; light theme and existing visual design. All existing routes
(`/upload`, `/files`, `/search`, `/search-history`, `/preview/<id>`, `/document/<id>`,
`/delete/<id>`) still exist with compatible response keys.

## 3. New features

* **Accounts:** register, login, logout, remember-me, account page (rename, change password,
  delete account), login throttling, sessions invalidated on password change.
* **User isolation** for documents, chunks, history, processing log, dashboard and timeline.
* **Processing:** signature validation, scanned-PDF OCR, OCR preprocessing, text cleaning,
  verified transactional save, processing log (saved / duplicate / failed + reason + duration),
  more formats (MD, WEBP, BMP, TIFF), per-file and per-request limits.
* **Search:** stemming, partial words, `"exact phrases"`, `-exclusions`, multi-passage results,
  "did you mean", type/date filters, sorting, pagination, keyboard navigation, "open at match".
* **Dashboard** (`/api/stats`): totals, stored text size, processing results, 14-day activity
  chart with table view, recent documents/searches/uploads.
* **Memory management:** name filter, sort options, pagination, select + bulk delete,
  delete all (API).
* **Search history:** delete one entry, paging ("show older"), result counts.
* **Timeline** (`/api/timeline`): documents + searches grouped by day, kind and date filters.
* **Preview:** highlighted matches, focused chunk, previous/next match, full-text view.
* **UI:** upload progress bar, per-file results, toasts, empty states, skeleton loading,
  responsive layout, skip link, focus styles.
* **Security:** CSRF on all state changes, CSP and other security headers, `no-store` on private
  pages, JSON/HTML error handlers, `/health` endpoint.
* **Ops:** connection pool, app factory, `wsgi.py`, `.env.example`, configurable limits.

## 4. Files changed

**Removed:** `app.py`, `app_backup.py`, `templates/` (3 files), `static/` (8 files),
`tests/test_recallq.py` (scenarios moved to the new test files), and the 156 files under
`uploads/` (untracked).

**Modified:**
`.gitignore`, `README.md`, `requirements.txt`, `docs/api-documentation.md`,
`docs/demo-workflow.md`, `backend/app.py`, `backend/requirements.txt`,
`backend/database/connection.py`, `backend/database/storage.py`,
`backend/services/chunker.py`, `backend/services/extractor.py`, `backend/services/privacy.py`,
`backend/services/search_engine.py`, `backend/templates/base.html`,
`backend/templates/document_preview.html`, `backend/templates/workspace.html`,
`backend/static/js/workspace.js`.

**Added:**
`CHANGES.md`, `docs/gap-analysis.md`, `docs/testing.md`,
`backend/config.py`, `backend/wsgi.py`, `backend/.env.example`,
`backend/database/schema.sql`, `backend/database/migrate.py`,
`backend/routes/__init__.py`, `backend/routes/auth_routes.py`,
`backend/services/auth.py`, `backend/services/ocr.py`, `backend/services/processing.py`,
`backend/services/validation.py`,
`backend/templates/auth.html`, `backend/templates/account.html`, `backend/templates/error.html`,
`backend/static/css/auth.css`, `backend/static/css/preview.css`,
`backend/static/css/workspace-features.css`, `backend/static/js/preview.js`,
`backend/static/img/favicon.svg`,
`tests/helpers.py`, `tests/test_processing_units.py`, `tests/test_search_engine.py`,
`tests/test_auth.py`, `tests/test_documents_api.py`, `tests/test_search_api.py`,
`tests/test_isolation.py`, `tests/test_migration.py`, `tests/test_review_fixes.py`.

Unchanged: landing page (`landing.html`, `intro.*`, `landing*`), `style.css`, `workspace.css`,
`sample_documents/`.

## 5. Database changes

All in `backend/database/schema.sql`, applied automatically; safe on existing databases.

* New table `users` (unique lower-case e-mail).
* New table `processing_events` (upload log).
* `documents`: new `user_id` (FK → users, cascade); `pages` may be NULL; any old global unique
  constraint/index on `document_hash` dropped; new unique index `(user_id, document_hash)`;
  indexes `(user_id, upload_time DESC)`, `(user_id, LOWER(name))`. Exact duplicate rows of the
  same owner (possible in old data) are removed before the unique index is created.
* `document_chunks`: new `word_count`; index `(document_id, chunk_index)`; FK cascade.
* `search_history`: new `user_id` (FK, cascade), `result_count`; index `(user_id, searched_at DESC)`.
* Existing rows without an owner are given to the **first account registered**.

## 6. Tests

`python -m unittest discover -s tests -t tests` → **105 tests, OK** (Windows 11, Python 3.14.6,
PostgreSQL 18.6, Windows OCR). Breakdown and manual browser checks: `docs/testing.md`.

## 7. Known limitations

See README § 12. Main ones: OCR quality depends on the image; per-process in-memory search
index and login throttle; lexical (not synonym-aware) search; processing runs inside the upload
request.

## 8. Deployment requirements

PostgreSQL 14+, Python 3.10+, `pip install -r backend/requirements.txt`, `backend/.env` from
`.env.example` with a random `SECRET_KEY`; Windows OCR (Windows) or Tesseract (other OS);
HTTPS + `SESSION_COOKIE_SECURE=true` + a WSGI server (`waitress-serve wsgi:app` /
`gunicorn wsgi:app`) for anything beyond local use.

## 9. Notes for the team

* The 156 uploaded files are no longer tracked, but they remain in the repository's **history**
  on GitHub. If any of them are private, the history must be rewritten (needs a force-push and
  everyone re-cloning) — decide that as a team.
* After pulling these changes, each teammate needs `backend/.env` with a `SECRET_KEY` and should
  start the app once to migrate their database, then register (the first account receives
  their existing documents).
