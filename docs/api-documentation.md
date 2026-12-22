# RecallQ — API Documentation

All routes are served by `backend/app.py` and `backend/routes/auth_routes.py`.

## Conventions

* **Authentication:** a signed session cookie set by `/login` or `/register`. Without it,
  pages redirect to `/login?next=…` and JSON routes return `401 {"error": "Please sign in to continue."}`.
* **CSRF:** every `POST`/`PUT`/`PATCH`/`DELETE` must send the session's token, either as the
  `X-CSRF-Token` header (JavaScript) or a `csrf_token` form field (HTML forms). The token is in
  `<meta name="csrf-token">` on every page. Missing/wrong token → `400`.
* **Errors:** JSON routes return `{"error": "<message>"}` with a 4xx/5xx status.
* **Isolation:** every route only reads or changes the signed-in user's data. Another user's
  `stored_name` or history `id` behaves exactly like one that does not exist (`404`).
* `stored_name` is the public id of a document memory (e.g. `3f2a…e1.pdf`).

---

## Pages (HTML)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/` | – | Landing page with intro animation |
| GET, POST | `/register` | – | Create an account (`display_name`, `email`, `password`, `confirm_password`). The first account adopts data saved before accounts existed. |
| GET, POST | `/login` | – | Sign in (`email`, `password`, optional `remember=on`, optional `next`). 5 failures in 15 min → `429`. |
| POST | `/logout` | ✓ | Sign out (data is kept) |
| GET | `/workspace` | ✓ | Search, dashboard, memories, history, timeline |
| GET | `/account` | ✓ | Account page |
| POST | `/account/profile` | ✓ | `display_name` |
| POST | `/account/password` | ✓ | `current_password`, `new_password`, `confirm_password`; signs out other sessions |
| POST | `/account/delete` | ✓ | `password`, `confirmation=DELETE`; deletes the user and all their data |
| GET | `/preview/<stored_name>?q=&chunk=` | ✓ | Extracted text and chunks; `q` highlights matches, `chunk` focuses a chunk |
| GET | `/preview/<stored_name>/original` | ✓ | Only for originals kept by RecallQ versions before images were purged |
| GET | `/health` | – | `{"status", "database", "ocr_engines"}`; `503` if the database is down |

---

## Upload

### `POST /upload`

`multipart/form-data` with one or more `files` fields. Limits: 25 MB per file
(`MAX_FILE_MB`), 100 MB per request (`MAX_REQUEST_MB`, else `413`), 20 files per request
(`MAX_FILES_PER_UPLOAD`).

Status: `200` all saved or duplicates · `207` some failed · `400` all failed / no files.

```json
{
  "message": "Upload finished: 1 processed, 1 failed.",
  "summary": {"processed": 1, "duplicate": 0, "failed": 1},
  "results": [
    {
      "status": "processed",
      "name": "Infosys_Campus_Drive_Eligibility.pdf",
      "message": "Processed 159 words into 2 searchable chunk(s).",
      "stored_name": "6eab…0f.pdf",
      "duration_ms": 41,
      "document": {"id": 1, "name": "…", "stored_name": "…", "extension": ".pdf", "size": 2541,
                    "word_count": 159, "chunk_count": 2, "pages": 1, "upload_time": "…",
                    "ocr_extracted": false, "ocr_engine": null, "category": "document"}
    },
    {"status": "failed", "name": "blank.png", "message": "No readable text was found in this image."}
  ],
  "files": ["…compatibility list of saved/duplicate files…"],
  "errors": ["blank.png: No readable text was found in this image."]
}
```

`status` is `processed`, `duplicate` (same content already in *your* memory) or `failed`
(with the reason: unsupported type, empty, wrong file signature, too large, no readable text,
password-protected PDF, database error…). Every attempt is also written to the processing log.

---

## Document memories

### `GET /files`

| Param | Default | Notes |
| --- | --- | --- |
| `q` | – | Case-insensitive substring of the file name (`%` and `_` are literal) |
| `type` | – | `pdf`, `docx`, `txt`, `image`, `document` |
| `sort` | `newest` | `newest`, `oldest`, `name`, `name_desc`, `largest`, `words` |
| `page`, `per_page` | 1, 20 | `per_page` ≤ 100 |

```json
{"items": [{"id": 1, "name": "…", "stored_name": "…", "extension": ".pdf", "size": 2541,
            "word_count": 159, "char_count": 1150, "pages": 1, "chunk_count": 2,
            "upload_time": "2026-12-21T16:21:26+00:00", "ocr_extracted": false,
            "ocr_engine": null, "category": "document", "has_text": true}],
 "total": 4, "page": 1, "per_page": 20, "pages": 1, "files": ["same as items"]}
```

### `GET /document/<stored_name>`
Full memory: the fields above plus `document_hash`, `extracted_text`, `metadata` and
`chunks: [{"chunk_id", "text", "word_count"}]`. `404` if not yours.

### `DELETE /delete/<stored_name>`
Deletes one memory (chunks cascade). `{"message", "deleted": [{"stored_name", "name"}]}`.

### `POST /documents/delete`
JSON `{"stored_names": ["…", "…"]}` (max 500) or `{"all": true}`.
Returns `{"message", "deleted": […], "count": n}`; unknown or other users' names are ignored.

---

## Search

### `GET /search` — live search (never saved to history)
### `POST /search` — submitted search (saved to history unless `"save_history": false`)

Parameters (query string for GET, JSON body for POST):

| Param | Notes |
| --- | --- |
| `q` / `query` | Up to 300 characters. `"exact phrase"`, `-exclude`, partial words allowed |
| `type` | `pdf`, `docx`, `txt`, `image`, `document` |
| `from`, `to` | `YYYY-MM-DD`, filter by date added (inclusive) |
| `sort` | `relevance` (default), `newest`, `oldest`, `name` |
| `page`, `per_page` | default 1, 10 (max 50) |
| `tz_offset` | Browser's minutes east of UTC (e.g. `330`), so `from`/`to` use the user's calendar day |

Query syntax: `"exact phrase"` must appear; `-word` and `-"exact phrase"` exclude documents.
Matching is case- and accent-insensitive and works for any script (English words are also stemmed).

```json
{
  "query": "Infosys eligibility graduation 60 percent",
  "total_results": 3, "page": 1, "per_page": 10, "pages": 1,
  "suggestion": null,
  "parsed": {"terms": ["infosys", "eligibility", "graduation", "60", "percent"],
             "phrases": [], "excluded": [], "excluded_phrases": [], "type_hint": null},
  "history_id": 7,
  "results": [{
    "rank": 1,
    "document_name": "Infosys_Campus_Drive_Eligibility.pdf",
    "stored_name": "6eab…0f.pdf",
    "file_type": ".pdf", "size": 2541, "upload_time": "…", "ocr_extracted": false,
    "relevance_score": 56,
    "search_type": "keyword",
    "matching_content": "Infosys Campus Recruitment Drive - Eligibility Criteria …",
    "highlights": [[0, 7], [33, 44]],
    "best_chunk_index": 0,
    "passages": [{"chunk_index": 0, "text": "…", "highlights": [[0, 7]], "score": 61}],
    "matching_chunks": 2,
    "matched_terms": ["infosys", "eligibility", "graduation", "60", "percent"],
    "reason": "Matched 5 of 5 search terms (…). 2 passages in this file match. Relevance 56% (TF-IDF similarity + term coverage)."
  }]
}
```

* `highlights` are `[start, end)` character offsets into the matching `text` — render with
  escaping and wrap those ranges in `<mark>`.
* `search_type`: `keyword`, `phrase` (quoted phrase or words found together in order) or
  `partial` (only word beginnings matched).
* `relevance_score` = 100 × (0.85 × best passage score + 0.15 × share of query terms found in the
  document); passage score = 0.45 TF-IDF cosine + 0.35 IDF-weighted term coverage + 0.10 phrase
  + 0.10 file-name match. No artificial minimum.
* With no matches, `suggestion` may contain a corrected query ("Did you mean").
* Errors: `400` for unknown `type`/`sort`, malformed dates, or `from` after `to`.

---

## Search history

| Method | Path | Description |
| --- | --- | --- |
| GET | `/search-history?limit=20&offset=0` | `{"items": [{"id", "query", "searched_at", "result_count"}], "total", "limit", "offset", "history": [same]}` |
| DELETE | `/search-history/<id>` | Delete one entry (`404` if not yours) |
| DELETE | `/search-history` | Clear all; `{"message", "removed": n}` |

---

## Dashboard and timeline

### `GET /api/stats?tz_offset=330`
`tz_offset` = the browser's minutes east of UTC (so "today" in the chart is the user's today).

```json
{"documents": 4, "chunks": 7, "words": 544, "ocr_documents": 1,
 "original_bytes_processed": 59392, "stored_text_bytes": 8704,
 "first_upload": "…", "last_upload": "…",
 "by_type": {".pdf": 1, ".docx": 1, ".txt": 1, ".png": 1},
 "searches": {"total": 1, "last_7_days": 1},
 "processing_30_days": {"processed": 4, "duplicate": 0, "failed": 0},
 "recent_processing": [{"file_name", "status", "message", "stored_name", "created_at", "duration_ms"}],
 "recent_documents": [ "…5 newest documents…" ],
 "recent_searches": [{"id", "query", "searched_at", "result_count"}],
 "activity": [{"date": "2026-12-21", "documents": 4, "searches": 1}, "…14 days…"]}
```

`stored_text_bytes` is the size of the extracted text plus chunk text actually stored.

### `GET /api/timeline`

| Param | Notes |
| --- | --- |
| `kind` | `all` (default), `documents`, `searches` |
| `from`, `to` | `YYYY-MM-DD` |
| `limit`, `offset` | default 40, 0 (limit ≤ 100) |
| `tz_offset` | Browser's minutes east of UTC, applied to `from`/`to` |

```json
{"items": [{"kind": "search", "at": "…", "title": "agile sprint", "ref": "7",
            "extension": null, "word_count": null, "chunk_count": null,
            "ocr_extracted": null, "result_count": 1},
           {"kind": "document", "at": "…", "title": "notes.txt", "ref": "ab12….txt",
            "extension": ".txt", "word_count": 179, "chunk_count": 2,
            "ocr_extracted": false, "result_count": null}],
 "has_more": false, "offset": 0, "next_offset": 2}
```
