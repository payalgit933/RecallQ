# RecallQ — Demonstration Workflow

A 7–8 minute script for a project review. Uses the files in `sample_documents/`.

## 1. Before the demo (2 minutes)

1. Start PostgreSQL and run `.\backend\.venv\Scripts\python.exe backend\app.py`.
2. Open <http://127.0.0.1:5000/health> — `"database": true` and an OCR engine listed.
3. Optional: run the tests once — `.\backend\.venv\Scripts\python.exe -m unittest discover -s tests -t tests`.
4. Use a fresh browser profile so the audience sees registration.

## 2. Script

### Act 1 — The problem (landing page)
* Open `http://127.0.0.1:5000/`. Explain: people remember *content* ("Infosys needed 60%"),
  not file names or folders. Skip or watch the intro; it leads to sign-in.

### Act 2 — Private accounts
* **Create an account.** Point out: password rules, hashed passwords, and that every memory,
  search and statistic belongs only to this account.

### Act 3 — Adding documents (processing pipeline)
* Click **Add documents** and select all five sample files.
* Show the progress bar, then the per-file results: words, chunks, and "text read with
  Windows Native OCR" for the PNG screenshots.
* Explain the pipeline: validate (extension + real file signature) → SHA-256 → duplicate check →
  extract / OCR → clean → chunk → save in one transaction → verify → **delete the original**.
* Upload `Software_Engineering_Lecture_Notes.txt` again → **"Already saved"** (duplicate).
* Upload a blank image or a renamed file → **"Not saved"** with a clear reason (no fake text).

### Act 4 — Searching what you remember
* Search `Infosys eligibility graduation 60 percent` and press Enter:
  the Infosys PDF ranks first, all five words are highlighted, the relevance % and the
  "Why this matched" explanation are shown.
* `eligib` → partial-word matching. `"coding challenge"` → exact phrase (only the placement
  notice image). `eligibility -infosys` → exclusion. `infosis` → "Did you mean infosys?".
* Use the **Type** filter (Images) and **Sort** (Newest). Use ↓/↑ and Enter to move between
  results. Click **Open at match** → the preview jumps to the matching chunk with highlights.

### Act 5 — Dashboard
* Scroll to **Dashboard**: documents, chunks, words, stored text size, searches, processing
  results (saved / already saved / not saved), the 14-day activity chart ("Show as table" for
  exact numbers), recent documents, searches and uploads. Every number is counted live from the
  database.

### Act 6 — Managing memories
* **Memories:** filter by type and name, sort, select two items and **Delete selected**.
  Search again to show deleted memories no longer appear.

### Act 7 — History and timeline
* **History:** re-run a search, remove one entry, explain it persists after sign-out.
* **Timeline:** documents and searches grouped by day; filter to "Searches" or a date range.

### Act 8 — Isolation and account
* Sign out, register a second account: it sees an empty memory — nothing from the first user.
* Open **Account settings**: rename, change password (signs out other devices), delete account.

## 3. Likely questions

**Where are the files stored?** They are not. RecallQ stores extracted text, chunks, metadata
and a SHA-256 fingerprint in PostgreSQL, then deletes the uploaded file.

**Is it "AI"?** Retrieval uses TF-IDF vectors and cosine similarity (scikit-learn) combined with
stemming, IDF-weighted term coverage, phrase and partial matching. OCR uses Windows OCR or
Tesseract. No paid or external AI service is used; embedding-based semantic search was
evaluated and left out to avoid a 1–2 GB dependency.

**How do you stop one user seeing another's documents?** Every SQL query is filtered by the
signed-in user's id; the isolation tests try to list, search, open and delete another user's
data and must get nothing.

**What if processing fails half-way?** The document and its chunks are saved in one
transaction and read back before the original is deleted; any failure rolls back, leaving older
memories untouched.
