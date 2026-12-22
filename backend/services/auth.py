"""
Authentication helpers for RecallQ.

* Passwords are hashed with Werkzeug (scrypt/pbkdf2 with per-password salt).
* The signed Flask session cookie stores only the user id and a CSRF token.
* Every state-changing request must carry the CSRF token.
* Repeated failed logins are throttled.
"""

import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from urllib.parse import urlparse

from flask import g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

# A real hash used to keep login timing similar for unknown e-mail addresses.
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    return check_password_hash(password_hash or _DUMMY_HASH, password or "")


def validate_email(email: str):
    email = (email or "").replace("\x00", "").strip()
    if not email or len(email) > 254 or not EMAIL_PATTERN.match(email):
        return None, "Enter a valid e-mail address."
    return email, None


def validate_password(password: str):
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
    if password.isdigit() or password.isalpha():
        return "Use a mix of letters and numbers or symbols in your password."
    return None


def validate_display_name(name: str):
    name = " ".join((name or "").replace("\x00", "").split())
    if not name:
        return None, "Enter your name."
    if len(name) > 80:
        return None, "Name must be at most 80 characters."
    return name, None


def safe_next_url(target: str) -> str:
    """Only allow redirects to paths on this site."""

    if not target:
        return ""
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return ""
    return target


# ----------------------------------------------------------------------
# Session handling
# ----------------------------------------------------------------------

def login_user(user, remember: bool = False) -> None:
    """Start a fresh session (prevents session fixation)."""

    session.clear()
    session["user_id"] = user["id"]
    session["auth_v"] = session_version(user)
    session["csrf_token"] = secrets.token_urlsafe(32)
    session.permanent = bool(remember)


def session_version(user) -> str:
    """
    Changes whenever the password changes, so sessions signed in with an
    old password (e.g. on another device) stop working.
    """

    return hmac.new(
        b"recallq-session", (user.get("password_hash") or "").encode(), "sha256"
    ).hexdigest()[:24]


def logout_user() -> None:
    session.clear()


def current_user_id():
    return session.get("user_id")


JSON_ENDPOINT_PREFIXES = (
    "/api/", "/upload", "/files", "/search", "/document/", "/documents/",
    "/delete/",
)


def wants_json() -> bool:
    if request.path.startswith(JSON_ENDPOINT_PREFIXES):
        return True
    if request.is_json or request.headers.get("X-Requested-With") == "fetch":
        return True
    accept = request.accept_mimetypes
    return accept.best == "application/json" or (
        accept["application/json"] > accept["text/html"]
    )


def login_required(view):
    """Require a signed-in user whose account still exists."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        user_id = current_user_id()
        user = g.get("user")

        if user_id and user is None:
            from flask import current_app

            user = current_app.config["STORAGE"].get_user(user_id)
            if user is None or session.get("auth_v") != session_version(user):
                # Account deleted, or password changed elsewhere.
                session.clear()
                user = None
            g.user = user

        if not user:
            if wants_json():
                return jsonify({"error": "Please sign in to continue."}), 401
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))

        return view(*args, **kwargs)

    return wrapper


# ----------------------------------------------------------------------
# CSRF
# ----------------------------------------------------------------------

def csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def csrf_is_valid() -> bool:
    expected = session.get("csrf_token")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    return bool(expected and supplied and hmac.compare_digest(expected, supplied))


# ----------------------------------------------------------------------
# Login throttling (per process)
# ----------------------------------------------------------------------

class LoginThrottle:
    def __init__(self, max_attempts: int = 5, window_seconds: int = 900):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self._failures = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key, now):
        attempts = self._failures.get(key)
        if attempts is None:
            return ()
        while attempts and now - attempts[0] > self.window:
            attempts.popleft()
        if not attempts:
            del self._failures[key]  # do not keep empty entries forever
        return attempts

    def retry_after(self, key) -> int:
        now = time.monotonic()
        with self._lock:
            attempts = self._prune(key, now)
            if len(attempts) >= self.max_attempts:
                return int(self.window - (now - attempts[0])) + 1
            return 0

    def failure(self, key) -> None:
        now = time.monotonic()
        with self._lock:
            # Occasionally sweep expired keys so memory stays bounded.
            if len(self._failures) > 10_000:
                for stale in list(self._failures):
                    self._prune(stale, now)
            self._failures[key].append(now)

    def reset(self, key) -> None:
        with self._lock:
            self._failures.pop(key, None)
