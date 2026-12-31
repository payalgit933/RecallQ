"""
RecallQ — AI-Powered Digital Memory & Intelligent File Retrieval System.

Flask application factory and routes.
"""

import logging
from datetime import date, timedelta
from pathlib import Path

from flask import (
    Flask,
    abort,
    current_app,
    g,
    get_flashed_messages,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from markupsafe import Markup, escape
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from config import Config, resolve_secret_key
from database.storage import DocumentStorage
from routes.auth_routes import auth_bp
from services.auth import (
    LoginThrottle,
    csrf_is_valid,
    csrf_token,
    current_user_id,
    login_required,
    wants_json,
)
from services.ocr import available_engines
from services.processing import process_upload
from services.search_engine import SearchIndexCache, find_highlights, parse_query
from services.validation import ALLOWED_EXTENSIONS, clean_display_name, extension_of

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("RecallQ")

SEARCH_SORTS = {"relevance", "newest", "oldest", "name"}
SEARCH_TYPES = {"", "pdf", "docx", "txt", "image", "document"}
INLINE_TEXT_EXTENSIONS = {".txt", ".md"}
INLINE_ORIGINAL_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif",
} | INLINE_TEXT_EXTENSIONS


def create_app(overrides=None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)

    app.config["SECRET_KEY"] = resolve_secret_key(
        app.config.get("SECRET_KEY", ""), app.config["DEBUG"], app.config["TESTING"]
    )
    app.config["MAX_CONTENT_LENGTH"] = Config.max_content_length()
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=Config.SESSION_DAYS)

    upload_folder = Path(app.config["UPLOAD_FOLDER"])
    upload_folder.mkdir(parents=True, exist_ok=True)
    app.config["UPLOAD_FOLDER"] = upload_folder

    app.config.setdefault("STORAGE", DocumentStorage())
    app.config.setdefault("SEARCH_CACHE", SearchIndexCache())
    app.config.setdefault(
        "LOGIN_THROTTLE",
        LoginThrottle(
            max_attempts=Config.LOGIN_MAX_ATTEMPTS,
            window_seconds=Config.LOGIN_LOCKOUT_MINUTES * 60,
        ),
    )

    if app.config.get("AUTO_MIGRATE"):
        from database.migrate import init_db

        try:
            init_db()
        except Exception:
            logger.exception(
                "Could not apply the database schema. Check backend/.env; "
                "pages that need the database will fail until it is reachable."
            )

    app.register_blueprint(auth_bp)
    register_hooks(app)
    register_routes(app)
    register_error_handlers(app)
    return app


# ======================================================================
# Hooks: CSRF, security headers, template helpers
# ======================================================================

def register_hooks(app: Flask) -> None:

    @app.before_request
    def protect_against_csrf():
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and not csrf_is_valid():
            message = "Your session expired or the request was not trusted. Reload the page and try again."
            if wants_json():
                return jsonify({"error": message}), 400
            return render_template("error.html", code=400, message=message), 400

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "script-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'",
        )
        if current_user_id() and response.mimetype in ("application/json", "text/html"):
            # Private memories must not be cached by shared caches or the back button.
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.context_processor
    def template_helpers():
        return {
            "csrf_token": csrf_token,
            "current_user": g.get("user"),
            "accepted_extensions": ",".join(sorted(ALLOWED_EXTENSIONS)),
        }


# ======================================================================
# Helpers
# ======================================================================

def storage() -> DocumentStorage:
    return current_app.config["STORAGE"]


def user_id() -> int:
    return g.user["id"]


def _int_arg(name, default, minimum=1, maximum=1000):
    try:
        value = int(request.args.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _date_arg(value):
    if value in (None, ""):
        return None
    try:
        if not isinstance(value, str):
            raise TypeError
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        abort(400, description=f"Invalid date '{value}'. Use YYYY-MM-DD.")


def _clean_text_arg(value, limit):
    """User text for queries: NUL bytes removed (PostgreSQL rejects them)."""

    return str(value or "").replace("\x00", "").strip()[:limit]


def _tz_offset(source=None):
    """The browser's minutes east of UTC (e.g. 330 for India)."""

    source = source if source is not None else request.args
    try:
        return max(-840, min(int(source.get("tz_offset") or 0), 840))
    except (TypeError, ValueError):
        return 0


def get_search_index(uid: int):
    return current_app.config["SEARCH_CACHE"].get(
        uid,
        storage().corpus_signature(uid),
        lambda: (
            storage().load_search_corpus(uid),
            storage().load_visual_search_corpus(uid),
        ),
    )


def highlight_markup(text: str, terms, phrases=()) -> Markup:
    """Escape ``text`` and wrap matched words in <mark>."""

    if not text:
        return Markup("")
    spans = find_highlights(text, terms, phrases) if (terms or phrases) else []
    pieces, cursor = [], 0
    for start, end in spans:
        pieces.append(escape(text[cursor:start]))
        pieces.append(Markup("<mark>") + escape(text[start:end]) + Markup("</mark>"))
        cursor = end
    pieces.append(escape(text[cursor:]))
    return Markup("").join(pieces)


def _resolve_stored_original(folder: Path, stored_name: str):
    """Return the resolved original file inside ``folder``, or None."""

    if not stored_name or not isinstance(stored_name, str):
        return None
    if stored_name in (".", "..") or "/" in stored_name or "\\" in stored_name:
        return None
    if Path(stored_name).name != stored_name or stored_name.lower().endswith(".part"):
        return None

    base_dir = folder.resolve()
    candidate = folder / stored_name
    if candidate.is_symlink():
        return None
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None

    if resolved.parent != base_dir or not resolved.is_file():
        return None
    return resolved


# ======================================================================
# Routes
# ======================================================================

def register_routes(app: Flask) -> None:

    # ---------------------------------------------------------------- pages

    @app.route("/")
    def home():
        return render_template("landing.html")

    @app.route("/workspace")
    @login_required
    def workspace():
        return render_template("workspace.html", flashes=get_flashed_messages(with_categories=True))

    @app.route("/health")
    def health():
        database_ok = True
        try:
            from database.connection import get_connection

            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1")
        except Exception:
            database_ok = False
        return jsonify({
            "status": "ok" if database_ok else "degraded",
            "database": database_ok,
            "ocr_engines": available_engines(),
        }), (200 if database_ok else 503)

    # --------------------------------------------------------------- upload

    @app.route("/upload", methods=["POST"])
    @login_required
    def upload_files():
        files = [f for f in request.files.getlist("files") if f and f.filename]

        if not files:
            return jsonify({"error": "Please select at least one file to upload."}), 400

        limit = current_app.config["MAX_FILES_PER_UPLOAD"]
        if len(files) > limit:
            return jsonify({"error": f"Upload at most {limit} files at a time."}), 400

        max_bytes = current_app.config["MAX_FILE_MB"] * 1024 * 1024
        results = [
            process_upload(
                storage(), user_id(), file, current_app.config["UPLOAD_FOLDER"], max_bytes
            )
            for file in files
        ]

        summary = {s: sum(1 for r in results if r["status"] == s)
                   for s in ("processed", "duplicate", "failed")}

        # Backwards-compatible fields used by earlier frontends/tests.
        compatible_files, errors = [], []
        for result in results:
            if result["status"] == "failed":
                errors.append(f"{result['name']}: {result['message']}")
                continue
            document = result.get("document") or {}
            compatible_files.append({
                "name": result["name"],
                "stored_name": result.get("stored_name"),
                "size": document.get("size"),
                "word_count": document.get("word_count"),
                "chunks": document.get("chunk_count"),
                "ocr_extracted": document.get("ocr_extracted"),
                "privacy_protected": True,
                "redundancy_prevented": result["status"] == "duplicate",
                "note": result["message"] if result["status"] == "duplicate" else "",
            })

        parts = []
        if summary["processed"]:
            parts.append(f"{summary['processed']} processed")
        if summary["duplicate"]:
            parts.append(f"{summary['duplicate']} already in memory")
        if summary["failed"]:
            parts.append(f"{summary['failed']} failed")

        ok = summary["processed"] + summary["duplicate"]
        status_code = 200 if ok and not summary["failed"] else 207 if ok else 400

        return jsonify({
            "message": "Upload finished: " + ", ".join(parts) + ".",
            "summary": summary,
            "results": results,
            "files": compatible_files,
            "errors": errors,
        }), status_code

    # ------------------------------------------------------------ documents

    @app.route("/files", methods=["GET"])
    @login_required
    def list_files():
        file_type = request.args.get("type", "")
        sort = request.args.get("sort", "newest")
        listing = storage().list_documents(
            user_id(),
            query=_clean_text_arg(request.args.get("q"), 200),
            file_type=file_type if file_type in SEARCH_TYPES else "",
            sort=sort,
            page=_int_arg("page", 1),
            per_page=_int_arg("per_page", 20, maximum=100),
        )
        listing["files"] = listing["items"]  # compatibility key
        return jsonify(listing)

    @app.route("/document/<stored_name>", methods=["GET"])
    @login_required
    def document_details(stored_name):
        document = storage().get_document(user_id(), stored_name)
        if not document:
            return jsonify({"error": "Document not found."}), 404
        return jsonify(document)

    @app.route("/preview/<stored_name>", methods=["GET"])
    @login_required
    def preview_document(stored_name):
        document = storage().get_document(user_id(), stored_name)
        if not document:
            abort(404)

        query = request.args.get("q", "")[:300]
        info = parse_query(query) if query else {"terms": [], "phrases": []}
        focus_chunk = _int_arg("chunk", -1, minimum=-1, maximum=10**6)

        chunks = [
            {
                **chunk,
                "html": highlight_markup(chunk["text"], info["terms"], info["phrases"]),
                "has_match": bool(
                    (info["terms"] or info["phrases"])
                    and find_highlights(chunk["text"], info["terms"], info["phrases"])
                ),
            }
            for chunk in document["chunks"]
        ]
        original_available = (
            _resolve_stored_original(current_app.config["UPLOAD_FOLDER"], stored_name)
            is not None
        )

        return render_template(
            "document_preview.html",
            document=document,
            chunks=chunks,
            full_text_html=highlight_markup(
                document["extracted_text"], info["terms"], info["phrases"]
            ),
            query=query,
            focus_chunk=focus_chunk,
            match_count=sum(1 for c in chunks if c["has_match"]),
            original_available=original_available,
        )

    @app.route("/preview/<stored_name>/original", methods=["GET"])
    @login_required
    def legacy_original(stored_name):
        """Serve the authenticated user's retained original uploaded file."""

        document = storage().get_document(user_id(), stored_name, with_chunks=False)
        if not document:
            abort(404)

        resolved = _resolve_stored_original(
            current_app.config["UPLOAD_FOLDER"], stored_name
        )
        if resolved is None:
            abort(404)

        extension = extension_of(resolved.name)
        as_attachment = extension not in INLINE_ORIGINAL_EXTENSIONS
        download_name = clean_display_name(document.get("name")) or resolved.name
        mimetype = (
            "text/plain"
            if extension in INLINE_TEXT_EXTENSIONS
            else None
        )

        response = send_from_directory(
            resolved.parent,
            resolved.name,
            as_attachment=as_attachment,
            download_name=download_name,
            mimetype=mimetype,
            max_age=0,
        )
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Pragma"] = "no-cache"
        return response

    def _remove_legacy_files(names):
        folder = current_app.config["UPLOAD_FOLDER"]
        for name in names:
            path = folder / Path(name).name
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove legacy file %s", path)

    @app.route("/delete/<stored_name>", methods=["DELETE"])
    @login_required
    def delete_document(stored_name):
        deleted = storage().delete_documents(user_id(), [stored_name])
        if not deleted:
            return jsonify({"error": "Document not found."}), 404
        _remove_legacy_files([stored_name])
        return jsonify({
            "message": f"Deleted '{deleted[0]['name']}' from your memory.",
            "deleted": deleted,
        })

    @app.route("/documents/delete", methods=["POST"])
    @login_required
    def bulk_delete_documents():
        payload = request.get_json(silent=True) or {}

        if payload.get("all") is True:
            deleted = storage().delete_all_documents(user_id())
        else:
            names = payload.get("stored_names")
            if not isinstance(names, list) or not names:
                return jsonify({"error": "Select at least one document to delete."}), 400
            if len(names) > 500:
                return jsonify({"error": "Delete at most 500 documents at a time."}), 400
            deleted = storage().delete_documents(
                user_id(), [str(n) for n in names if isinstance(n, str)]
            )

        _remove_legacy_files([d["stored_name"] for d in deleted])
        return jsonify({
            "message": f"Deleted {len(deleted)} document(s) from your memory.",
            "deleted": deleted,
            "count": len(deleted),
        })

    # --------------------------------------------------------------- search

    @app.route("/search", methods=["GET", "POST"])
    @login_required
    def search():
        if request.method == "POST":
            params = request.get_json(silent=True) or request.form.to_dict()
            if not isinstance(params, dict):
                return jsonify({"error": "Send the search as a JSON object."}), 400
            save_history = str(params.get("save_history", "true")).lower() == "true"
        else:
            params = request.args.to_dict()
            # GET requests never change data (live search while typing).
            save_history = False

        query = _clean_text_arg(params.get("query") or params.get("q"), 300)
        file_type = str(params.get("type") or "")
        sort = str(params.get("sort") or "relevance")

        if file_type not in SEARCH_TYPES:
            return jsonify({"error": f"Unknown file type filter '{file_type}'."}), 400
        if sort not in SEARCH_SORTS:
            return jsonify({"error": f"Unknown sort order '{sort}'."}), 400

        date_from = _date_arg(params.get("from"))
        date_to = _date_arg(params.get("to"))
        if date_from and date_to and date_from > date_to:
            return jsonify({"error": "'From' date must be before 'To' date."}), 400

        try:
            page = max(1, int(params.get("page") or 1))
            per_page = max(1, min(int(params.get("per_page") or 10), 50))
        except (TypeError, ValueError):
            return jsonify({"error": "page and per_page must be numbers."}), 400

        if not query:
            return jsonify({
                "query": "", "total_results": 0, "results": [],
                "page": 1, "pages": 1, "per_page": per_page, "suggestion": None,
            })

        index = get_search_index(user_id())
        response = index.search(
            query,
            file_type=file_type,
            date_from=date_from,
            date_to=date_to,
            sort=sort,
            page=page,
            per_page=per_page,
            tz_offset_minutes=_tz_offset(params),
        )

        if save_history:
            response["history_id"] = storage().save_search(
                user_id(), query, response["total_results"]
            )

        return jsonify(response)

    @app.route("/search-history", methods=["GET"])
    @login_required
    def search_history():
        history = storage().get_search_history(
            user_id(),
            limit=_int_arg("limit", 20, maximum=100),
            offset=_int_arg("offset", 0, minimum=0, maximum=10**6),
        )
        history["history"] = history["items"]  # compatibility key
        return jsonify(history)

    @app.route("/search-history", methods=["DELETE"])
    @login_required
    def clear_search_history():
        removed = storage().clear_search_history(user_id())
        return jsonify({"message": "Search history cleared.", "removed": removed})

    @app.route("/search-history/<int:search_id>", methods=["DELETE"])
    @login_required
    def delete_search_history_entry(search_id):
        if not storage().delete_search(user_id(), search_id):
            return jsonify({"error": "History entry not found."}), 404
        return jsonify({"message": "Search removed from history."})

    # ------------------------------------------------- dashboard & timeline

    @app.route("/api/stats", methods=["GET"])
    @login_required
    def dashboard_stats():
        # Minutes east of UTC, so "today" in the chart is the user's today.
        return jsonify(storage().get_stats(user_id(), tz_offset_minutes=_tz_offset()))

    @app.route("/api/timeline", methods=["GET"])
    @login_required
    def timeline():
        kind = request.args.get("kind", "all")
        if kind not in ("all", "documents", "searches"):
            return jsonify({"error": "kind must be all, documents or searches."}), 400
        date_from = _date_arg(request.args.get("from"))
        date_to = _date_arg(request.args.get("to"))
        if date_from and date_to and date_from > date_to:
            return jsonify({"error": "'From' date must be before 'To' date."}), 400
        return jsonify(storage().get_timeline(
            user_id(),
            kind=kind,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
            limit=_int_arg("limit", 40, maximum=100),
            offset=_int_arg("offset", 0, minimum=0, maximum=10**6),
            tz_offset_minutes=_tz_offset(),
        ))


# ======================================================================
# Errors
# ======================================================================

def register_error_handlers(app: Flask) -> None:

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        max_request_mb = current_app.config.get("MAX_REQUEST_MB", Config.MAX_REQUEST_MB)
        message = (
            f"The upload is larger than {max_request_mb} MB in total. "
            "Upload fewer or smaller files at a time."
        )
        if wants_json() or request.path == "/upload":
            return jsonify({"error": message}), 413
        return render_template("error.html", code=413, message=message), 413

    @app.errorhandler(HTTPException)
    def http_error(error):
        message = error.description or error.name
        if wants_json():
            return jsonify({"error": message}), error.code
        return render_template("error.html", code=error.code, message=message), error.code

    @app.errorhandler(Exception)
    def unexpected_error(error):
        logger.exception("Unhandled error on %s %s", request.method, request.path)
        message = "Something went wrong on our side. Please try again."
        if wants_json():
            return jsonify({"error": message}), 500
        return render_template("error.html", code=500, message=message), 500


def __getattr__(name):
    """``from app import app`` still works: the app is created on first use."""

    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)


if __name__ == "__main__":
    app = create_app()
    app.run(
        host="127.0.0.1",
        port=int(__import__("os").getenv("PORT", "5000")),
        debug=Config.DEBUG,
    )
