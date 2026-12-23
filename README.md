# RecallQ — AI-Powered Digital Memory & Intelligent File Retrieval System

> **Remember what you need — not where you saved it.**

**Project Type:** MCA Mini Project
**Project Status:** Feature-complete MVP — multi-user, tested (105 automated tests)
**Team Size:** 3 Members
**Project Repository:** [RecallQ on GitHub](https://github.com/payalgit933/RecallQ)

---

## ⚡ Quick Start

### 1. Prerequisites

- Python 3.10 or newer (developed and tested on Python 3.14)
- PostgreSQL 14 or newer (tested on PostgreSQL 18)
- OCR: on Windows 10/11 nothing extra is needed (built-in Windows OCR with the English
  language pack). On Linux/macOS install [Tesseract](https://github.com/tesseract-ocr/tesseract)
  and set `TESSERACT_CMD` if it is not on `PATH`.

### 2. Install dependencies

```powershell
cd RecallQ
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 3. Create the database

In `psql` (or pgAdmin), as a PostgreSQL superuser:

```sql
CREATE USER recallq_user WITH PASSWORD 'choose-a-strong-password';
CREATE DATABASE recallq_db OWNER recallq_user;
CREATE DATABASE recallq_db_test OWNER recallq_user;   -- only for automated tests
```

### 4. Configure `backend/.env`

```powershell
Copy-Item backend\.env.example backend\.env
.\backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Open `backend\.env`, fill in `DB_*`, and paste the printed value into `SECRET_KEY`.
Never commit `backend/.env`.

### 5. Run

```powershell
.\backend\.venv\Scripts\python.exe backend\app.py
```

The schema (`backend/database/schema.sql`) is applied automatically at start-up. To apply it
by hand: `cd backend` then `.\.venv\Scripts\python.exe -m database.migrate`.

Open <http://127.0.0.1:5000/>, click through the intro, **create an account**, and add documents.

> **Upgrading from an earlier RecallQ database?** Start the app once: the migration adds the
> new tables/columns and keeps your data. The **first account you register** receives every
> document and search saved before accounts existed.

### 6. Run the tests

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s tests -t tests -v
```

Database tests use `TEST_DB_NAME` (default `recallq_db_test`) and **wipe it** on every test.
They refuse to run if it equals `DB_NAME`. See [docs/testing.md](docs/testing.md).

---

## 📚 Documentation

- [docs/api-documentation.md](docs/api-documentation.md) — every route, parameter and response
- [docs/testing.md](docs/testing.md) — what the automated tests cover and how to run them
- [docs/demo-workflow.md](docs/demo-workflow.md) — step-by-step demo script
- [docs/gap-analysis.md](docs/gap-analysis.md) — feature matrix before this round of work

---

## 1. Project Overview

RecallQ is an AI-powered digital memory and intelligent file retrieval system designed to help users find information stored across their documents and images without remembering the exact filename or folder location.

Users often store important information in PDFs, Word documents, text files, notes, and images. Finding a particular piece of information later can be difficult when many files have similar names or when the user remembers only a small part of the content.

RecallQ addresses this problem by processing uploaded files, extracting their readable content, and creating searchable document memory. Users can search using remembered words or phrases and receive relevant results with matching text excerpts.

RecallQ is an intelligent retrieval platform, not a permanent file-storage service or cloud drive. Its purpose is to remember and retrieve information extracted from users' files.

**Example:**

A user remembers that an Infosys eligibility document mentioned a minimum of 60% marks but cannot remember its filename.

Instead of manually opening multiple files, the user can search:

> Find the Infosys eligibility document that mentions 60% marks.

RecallQ searches its indexed content, displays relevant results, and shows the text that helped identify each document.

---

## 2. Problem Statement

As the number of digital documents and images increases, users often struggle to locate specific information stored across multiple files and folders.

Traditional file search commonly depends on filenames, folder locations, or exact keywords. This makes it difficult to find information when users remember the content but not the document name or where it was saved.

Therefore, a system is needed that can process different file formats, search their extracted content, rank relevant passages, and explain why a particular document matches the user's query.

---


## 3. Implemented Features

### Accounts and privacy
* Registration, sign-in, sign-out, "keep me signed in", account page (rename, change password,
  delete account with password + typed confirmation).
* Passwords hashed with Werkzeug (salted scrypt). Sessions are signed cookies (HttpOnly,
  SameSite=Lax, optional Secure). Changing the password signs out other devices.
* Every document, chunk, search, log entry and dashboard figure is scoped to the signed-in user.
* CSRF token required on every state-changing request; repeated failed logins are throttled.

### Document processing
* Formats: **PDF, DOCX, TXT, MD** and images **PNG, JPG/JPEG, WEBP, BMP, TIFF** (25 MB per file,
  20 files per upload by default).
* Pipeline: upload → validate (extension **and** file signature) → SHA-256 → per-user duplicate
  check → extract text → OCR when needed → clean → chunk → save in one PostgreSQL transaction →
  read back and verify → delete the original file.
* **OCR:** Windows built-in OCR, Tesseract fallback. Images are EXIF-rotated, converted to
  greyscale and resized (small screenshots are upscaled, which fixes most misreads).
  **Scanned PDFs**: pages without a text layer are OCR'd from their embedded images.
* An image or PDF with no readable text is **rejected with a reason** — nothing fake is stored.
* Text cleaning: Unicode normalisation, control characters removed, hyphenated line breaks
  re-joined, whitespace collapsed.
* Chunking: ~120-word passages built from whole sentences with ~25 words of overlap.
* Every upload attempt (saved / already saved / not saved + reason + time taken) is logged.
* If saving fails, the transaction rolls back: no half-saved document, older memories untouched.

### Intelligent search
* TF-IDF (scikit-learn) cosine similarity over stemmed words and word pairs, combined with
  IDF-weighted term coverage, a word-order bonus and a file-name bonus.
* Case-insensitive; light stemming (`graduation` ≈ `graduated`, `eligibility` ≈ `eligible`);
  `%` is read as "percent".
* Partial words (`eligib` → eligibility), multi-keyword queries, **"exact phrases"** in quotes,
  and **-exclusions**.
* Results grouped per document with up to 3 best passages, server-computed highlight spans,
  the matched terms and a plain-English "why this matched".
* Honest relevance percentages (no artificial minimum score).
* Filters: file type, added-from / added-to dates. Sort: relevance, newest, oldest, name.
  Pagination. "Did you mean …?" for misspelled words.
* Per-user index cached in memory and rebuilt only when that user's documents change.
* No paid or external AI service is used.

### Workspace (HTML, CSS, vanilla JavaScript)
* **Search** with live results while typing (not saved) and saved searches on Enter/Search,
  keyboard navigation (↓/↑/Enter), "Open at match" jumping to the matching chunk.
* **Dashboard:** documents, searchable chunks, words, stored text size, searches; processing
  results for the last 30 days; 14-day activity chart (with table view); recent documents,
  searches and uploads. All values come from the database.
* **Memories:** filter by type and name, sort, paginate, select and bulk-delete, view text.
* **Search history:** repeat, delete one, clear all, load older entries. Persists across logout.
* **Timeline:** documents added and searches made, grouped by day, filter by kind and date range.
* **Preview page:** extracted text and chunks with highlighted matches, previous/next match.
* Upload progress bar, per-file results, toasts, empty states, error messages, responsive
  layout from phone to desktop, skip link and keyboard focus styles.

### Security headers and reliability
* Content-Security-Policy, X-Frame-Options, nosniff, Referrer-Policy; `Cache-Control: no-store`
  on private pages; JSON errors for API calls; friendly error pages.
* Connection pool, parameterised SQL everywhere, indexes on all per-user queries.
* `GET /health` reports database and OCR availability.

### Optional enhancement evaluated, not included
Embedding-based semantic search (e.g. sentence-transformers) was evaluated. It would add
PyTorch (~1–2 GB) as a dependency, so it is not included; the TF-IDF engine with stemming,
partial and phrase matching covers the required behaviour without paid or heavy services.

---

## 4. Technology Stack

| Component | Technology | Purpose |
| --- | --- | --- |
| Frontend | HTML5, CSS3, vanilla JavaScript | Workspace, auth pages, preview |
| Backend | Python, Flask 3 | Routes, sessions, CSRF, application logic |
| Database | PostgreSQL (psycopg2-binary) | Users, documents, chunks, history, processing log |
| Configuration | python-dotenv | `backend/.env` settings |
| PDF | pypdf | Text layer + embedded page images for OCR |
| DOCX | python-docx | Paragraphs, tables, headers/footers |
| OCR | winocr (Windows OCR), pytesseract (Tesseract), Pillow | Image and scanned-PDF text |
| Search | scikit-learn TF-IDF + custom ranking | Retrieval, ranking, highlighting |
| Duplicate detection | SHA-256 | Per-user duplicate check |
| Passwords | Werkzeug security | Salted password hashing |

---

## 5. System Workflow

```
Browser (HTML/CSS/JS)
   |  HTTPS + session cookie + CSRF token
   v
Flask (backend/app.py, routes/auth_routes.py)
   |-- services/validation.py   file name, extension, file signature
   |-- services/processing.py   pipeline + processing log
   |     |-- services/extractor.py   PDF / DOCX / TXT / images, text cleaning
   |     |-- services/ocr.py         Windows OCR / Tesseract, image preprocessing
   |     `-- services/chunker.py     sentence-aware overlapping chunks
   |-- services/search_engine.py  TF-IDF + coverage ranking, per-user cache
   `-- database/storage.py        every query scoped by user_id
   v
PostgreSQL: users, documents, document_chunks, search_history, processing_events
```

---

## 6. Database Schema

Defined in [`backend/database/schema.sql`](backend/database/schema.sql) (idempotent; also
upgrades databases created by earlier versions).

| Table | Key columns |
| --- | --- |
| `users` | `id`, `email` (unique, case-insensitive), `display_name`, `password_hash`, `created_at`, `last_login_at` |
| `documents` | `id`, `user_id` → users, `stored_name` (public id), `name`, `extension`, `size`, `document_hash` (unique per user), `extracted_text`, `upload_time`, `word_count`, `char_count`, `pages`, `chunk_count`, `ocr_extracted`, `ocr_engine`, `privacy_protected`, `metadata` (JSONB) |
| `document_chunks` | `id`, `document_id` → documents (cascade), `chunk_index`, `chunk_text`, `word_count` |
| `search_history` | `id`, `user_id` → users, `query`, `searched_at`, `result_count` |
| `processing_events` | `id`, `user_id` → users, `file_name`, `status` (processed/duplicate/failed), `message`, `stored_name`, `duration_ms`, `created_at` |

Deleting a user cascades to all of their rows.

---

## 7. Project Folder Structure

```
RecallQ/
|-- backend/
|   |-- app.py                 Flask app factory + routes
|   |-- config.py              settings from backend/.env
|   |-- wsgi.py                entry point for waitress / gunicorn
|   |-- requirements.txt
|   |-- .env.example           copy to .env
|   |-- database/
|   |   |-- connection.py      pooled connections, commit/rollback
|   |   |-- schema.sql         tables, indexes, upgrades
|   |   |-- migrate.py         applies schema.sql
|   |   `-- storage.py         all SQL, user-scoped
|   |-- routes/
|   |   `-- auth_routes.py     register, login, logout, account
|   |-- services/
|   |   |-- auth.py            hashing, sessions, CSRF, login throttle
|   |   |-- processing.py      upload pipeline
|   |   |-- extractor.py       text extraction + cleaning
|   |   |-- ocr.py             OCR engines + preprocessing
|   |   |-- chunker.py
|   |   |-- validation.py
|   |   |-- privacy.py         SHA-256, original-file purge
|   |   `-- search_engine.py
|   |-- templates/             base, landing, auth, account, workspace, document_preview, error
|   |-- static/css|js|img/
|   `-- uploads/               temporary processing folder (git-ignored, emptied after each upload)
|-- docs/
|-- sample_documents/
|-- tests/                     unittest suite (105 tests)
|-- requirements.txt           -> backend/requirements.txt
`-- README.md
```

---

## 8. Team Members and Responsibilities

The team has three members. Each member owns a major area while coordinating with the other members.

### Member 1 — Payal Kumari: Backend and Integration

**Primary responsibility:** Backend development and application integration.

Tasks:

* Develop and maintain Flask backend functionality.
* Work on application routes and backend integration.
* Coordinate frontend-backend communication.
* Help test application workflows and resolve integration issues.
* Review code changes and coordinate team development.

### Member 2 — Nitish Kumar Yadav: Frontend Developer

**Primary responsibility:** Frontend interface and user experience.

Tasks:

* Develop the landing page and workspace interface.
* Build the search interface and upload interactions.
* Create responsive layouts using HTML and CSS.
* Implement frontend behaviour using vanilla JavaScript.
* Display search results, matching excerpts, uploaded files, and timeline information.
* Improve loading, empty-result, and error states.
* Integrate frontend components with Flask routes.

### Member 3 — Rahematullah: File Processing and Database

**Primary responsibility:** Document processing and database-related development.

Tasks:

* Work on supported document and image processing.
* Implement or maintain text extraction and OCR workflows.
* Work on text chunking and indexed content.
* Design and maintain PostgreSQL data storage.
* Coordinate database operations with the backend.
* Help test file processing and retrieval workflows.

**Team rule:** Responsibilities identify ownership, not isolation. All members should understand the overall workflow, review one another's work, and help test the complete application.

---

## 9. Git and GitHub Collaboration Workflow

We use Git branches so team members can work independently and review changes before they are merged into the shared project.

### Main branches

* `main`: Shared, integrated project code.
* `Nitish_Yadav`: Nitish's working branch.
* Other team members should use their agreed individual working branches.

Each member should normally work on their own branch. Additional feature branches can be created when necessary.

### Step 1 — Clone the repository

Each teammate should accept the GitHub collaborator invitation, install Git, configure their Git identity, and clone the repository.

```
git clone https://github.com/payalgit933/RecallQ.git
cd RecallQ
```

Open the cloned project folder in VS Code.

### Step 2 — Switch to your working branch

For Nitish:

```
git switch Nitish_Yadav
git pull origin Nitish_Yadav
```

For another team member, switch to the branch assigned to them:

```
git switch your-branch-name
git pull origin your-branch-name
```

Replace `your-branch-name` with the actual branch name. If the branch does not exist locally, it may need to be checked out from the remote repository.

### Step 3 — Make and commit changes

After making a small, focused change, check its status:

```
git status
```

Stage and commit the relevant files:

```
git add .
git commit -m "Describe your changes"
```

Use a clear commit message that describes the change.

### Step 4 — Push your branch

For Nitish:

```
git push origin Nitish_Yadav
```

For another team member:

```
git push origin your-branch-name
```

The first push of a new local branch may use `git push -u origin your-branch-name` to set its upstream branch.

### Step 5 — Create a pull request

On GitHub:

1. Open the RecallQ repository.
2. Select Pull requests.
3. Click New pull request.
4. Select the intended base branch and compare branch.
5. Review the changes and create the pull request.
6. Ask another team member to review it.
7. Merge the pull request after the changes are approved and tested.

The target branch should be agreed by the team before creating the pull request. Do not assume that every working branch should be merged directly into `main`.

### Step 6 — Update your working branch

Before starting a new task, update your local branch carefully and coordinate with the team if shared changes have been merged.

### Important Git rules

* Check the current branch using `git branch` before making changes.
* Save your work before switching branches.
* Commit only the changes you intend to include.
* Do not commit `.env` files, database passwords, virtual environments, or uploaded user documents.
* Avoid having multiple people edit the same files unnecessarily.
* Review pull requests before merging.
* Do not force-push shared branches.
* If a merge conflict occurs, discuss it with the team before resolving it.
* Do not merge unfinished or untested features into the shared branch.

---

## 10. Testing

The automated suite lives in `tests/` (Python `unittest`, no extra packages). Latest run:
**105 tests, all passing** (Windows 11, Python 3.14, PostgreSQL 18, Windows OCR).

| Area | File | Examples of what is checked |
| --- | --- | --- |
| Extraction, OCR, chunking, validation | `test_processing_units.py` | PDF/DOCX/TXT/encodings, scanned-PDF OCR, blank image rejected, chunk overlap, signature checks |
| Search engine | `test_search_engine.py` | Example query ranking, stemming, partial, phrase, exclusion, filters, paging, honest scores, highlights |
| Authentication | `test_auth.py` | Register/login/logout, hashing, throttling, CSRF, open redirect, password change, account deletion |
| Documents | `test_documents_api.py` | Upload pipeline, duplicates, invalid files, rollback on failure, temp files removed, bulk delete, preview escaping |
| Search, history, dashboard, timeline | `test_search_api.py` | Saved vs live searches, filters, history paging/deletion, dashboard numbers equal database rows |
| User isolation | `test_isolation.py` | A second user cannot list, search, open, delete or count another user's data |
| Review regressions | `test_review_fixes.py` | Unicode/Hindi search, emoji-safe highlights, `-"phrase"`, bad input → 400, time-zone date filters |
| Migration | `test_migration.py` | An old-schema database upgrades, keeps its data and hands it to the first account |

Details: [docs/testing.md](docs/testing.md).

---

## 11. Security and Privacy

* Original uploads are deleted after processing (documents **and** images); only extracted text,
  chunks, metadata and a SHA-256 fingerprint are stored.
* Users only ever see their own data; all SQL is parameterised and filtered by `user_id`.
* Passwords are salted hashes; sessions are signed, HttpOnly, SameSite=Lax cookies.
* CSRF protection on all POST/DELETE requests; strict Content-Security-Policy; no inline scripts.
* Searchable memory stays until the user deletes it (signing out never deletes data).
* Secrets live only in `backend/.env` (git-ignored); `uploads/` is git-ignored.

**Before a public deployment:** serve over HTTPS and set `SESSION_COOKIE_SECURE=true`, use a
long random `SECRET_KEY`, run behind waitress/gunicorn (`backend/wsgi.py`) instead of the Flask
development server, and set up database backups.

---

## 12. Known Limitations

* OCR quality depends on the image; Windows OCR needs the English language pack, Linux needs
  Tesseract. Scanned PDFs are OCR'd from embedded page images (first 30 pages by default).
* The search index lives in each server process's memory; very large libraries (hundreds of
  thousands of chunks per user) would need a dedicated search backend.
* Login throttling is kept in process memory (resets on restart, not shared between workers).
* Search is lexical (TF-IDF + stemming); it does not understand synonyms ("salary" vs "pay").
  Stemming is English-only; other scripts (e.g. Hindi) match whole words or word beginnings.
  Chinese/Japanese text without spaces is matched by its leading characters only.
* Processing happens during the upload request; very large batches take a while to return.
* DOCX page counts come from Word's saved metadata and may be missing.

---

## 13. Current Project Status

* [x] Multi-user authentication, account management and strict data isolation
* [x] PDF, DOCX, TXT/MD, image and scanned-PDF processing with OCR
* [x] Verified transactional storage; originals deleted after processing
* [x] Ranked search with phrases, partial words, exclusions, filters, sorting, paging, highlights
* [x] Dashboard, memory management (bulk delete), search history, timeline, preview
* [x] Responsive UI, accessibility basics, security headers, CSRF
* [x] 105 automated tests passing
* [ ] Production deployment (HTTPS, WSGI server, backups)
* [ ] Final project report, screenshots, and presentation preparation

---

## 14. Conclusion

RecallQ helps users search for what they remember instead of where they saved it. It combines
document processing, OCR, PostgreSQL storage and relevance-ranked search in a private,
multi-user web application.
