# RecallQ — Testing

## Running the suite

```powershell
# from the repository root
.\backend\.venv\Scripts\python.exe -m unittest discover -s tests -t tests -v
```

Only the standard library `unittest` is used — no extra test packages.

### Test database

Database tests connect with the `DB_*` settings from `backend/.env`, but to the database named
in `TEST_DB_NAME` (default: `<DB_NAME>_test`). **Every table in that database is emptied before
each test.** The suite refuses to start if `TEST_DB_NAME` equals `DB_NAME`.

```sql
CREATE DATABASE recallq_db_test OWNER recallq_user;
```

If the test database cannot be reached, database test classes are **skipped** (with the
connection error in the skip reason) and the pure unit tests still run.

OCR tests are skipped automatically when no OCR engine is installed.

Uploads in tests are processed in a temporary folder, never `backend/uploads/`.

## What is covered (105 tests)

| File | Tests | Coverage |
| --- | --- | --- |
| `test_processing_units.py` | 20 | PDF/DOCX/TXT extraction; UTF-16 and cp1252 text; corrupt PDF; empty file; text cleaning; OCR of the sample notice; blank image rejected (no fake text); scanned PDF read through OCR; image preprocessing (upscale, size cap, transparency); sentence-aware chunking with overlap; long-sentence split; file-signature validation (fake PDF, fake DOCX, binary TXT, PNG renamed to JPG); Unicode file names; SHA-256 and purge |
| `test_search_engine.py` | 19 | Master-prompt example query ranks the Infosys PDF first with all five terms; natural-language queries; case-insensitivity; stemming; partial words; exact phrases; exclusions; "did you mean"; honest scores; grouping and passages; type and date filters; sort and paging; highlight spans; snippet windowing; query parsing; empty corpus; index cache invalidation and eviction |
| `test_auth.py` | 17 | Registration, hashing, duplicate e-mail (case-insensitive), validation errors, login/logout, wrong password, unknown e-mail, throttling (`429`), remember-me cookie, open-redirect protection, `401` for every API without a session, CSRF enforcement, security headers, rename, password change signs out other sessions, account deletion removes every row |
| `test_documents_api.py` | 20 | Multi-file upload, persisted text/chunks/hash, originals deleted, duplicates, invalid files with reasons, `207` mixed results, Unicode names, database failure keeps older memories and cleans up, mid-transaction crash rolls back, file-count and size limits, image OCR upload + search, blank image rejected, list filters/sort/paging, `%` treated literally, single and bulk delete, deleted documents leave search, preview highlighting, preview escapes HTML, legacy originals only for their owner |
| `test_search_api.py` | 13 | Example query via API, live search never saves history, submitted search saves query + result count, filter validation, date filters, paging, index refresh after upload, history paging, delete one, clear all, history survives logout, empty and populated dashboard numbers equal database rows, timeline merge/filter/paging |
| `test_isolation.py` | 6 | A second user cannot list, search, open, preview, delete (single, bulk, "all"), see history, delete history or see dashboard/timeline data of the first user; same file can be stored by both users |
| `test_review_fixes.py` | 9 | Regressions from the independent code review: Hindi, accented and CJK words searchable; highlight spans for Unicode/emoji text; `-"phrase"` excludes; NUL characters and malformed JSON/dates give 200/400 instead of 500; date filters follow the user's time zone; login-throttle memory bounded; past-the-end file page reports the last page |
| `test_migration.py` | 1 | A database in the previous schema (no users, global unique hash) upgrades twice idempotently, keeps documents/chunks/history, hands them to the first account only, and allows the same content for another user |

## Latest result

```
Ran 105 tests in ~18s
OK
```

Environment: Windows 11, Python 3.14.6, PostgreSQL 18.6, Windows built-in OCR (Tesseract not
installed).

## Manual checks performed in a browser

* Register → workspace welcome toast; account menu (desktop and 375 px phone width).
* Upload of the four sample files; image read with OCR; dashboard counts, chart and lists.
* Search "Infosys eligibility graduation 60 percent" → Infosys PDF first with highlights;
  "Open at match" opens the preview at the matching chunk with previous/next match buttons.
* Memories filters, history and timeline sections; no console errors; no horizontal scrolling
  on a phone-sized screen.
