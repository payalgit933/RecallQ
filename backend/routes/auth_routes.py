"""Registration, login, logout and account management."""

import logging
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from database.storage import EmailAlreadyRegistered
from services.auth import (
    current_user_id,
    hash_password,
    login_required,
    login_user,
    logout_user,
    safe_next_url,
    validate_display_name,
    validate_email,
    validate_password,
    verify_password,
)

logger = logging.getLogger("RecallQ.auth")

auth_bp = Blueprint("auth", __name__)


def _storage():
    return current_app.config["STORAGE"]


def _remove_legacy_originals(stored_names) -> None:
    """Delete originals kept on disk by RecallQ versions before images were purged."""

    folder = current_app.config["UPLOAD_FOLDER"]
    for name in stored_names:
        try:
            (folder / Path(name).name).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove legacy file %s", name)


def _throttle_key(email: str) -> str:
    return f"{request.remote_addr}|{(email or '').strip().lower()}"


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user_id() and request.method == "GET":
        return redirect(url_for("workspace"))

    form = {"display_name": "", "email": ""}
    errors = []

    if request.method == "POST":
        form["display_name"] = request.form.get("display_name", "")
        form["email"] = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        name, name_error = validate_display_name(form["display_name"])
        email, email_error = validate_email(form["email"])
        password_error = validate_password(password)

        errors = [e for e in (name_error, email_error, password_error) if e]
        if not password_error and password != confirm:
            errors.append("The two passwords do not match.")

        if not errors:
            try:
                user = _storage().create_user(email, name, hash_password(password))
            except EmailAlreadyRegistered:
                errors.append("An account with this e-mail already exists. Sign in instead.")
            else:
                login_user(user, remember=False)
                adopted = user.get("adopted", {})
                if adopted.get("documents") or adopted.get("searches"):
                    flash(
                        f"Welcome, {name}! {adopted['documents']} document(s) and "
                        f"{adopted['searches']} search(es) saved before accounts "
                        "existed were added to your memory.",
                        "success",
                    )
                else:
                    flash(f"Welcome to RecallQ, {name}!", "success")
                return redirect(url_for("workspace"))

    status = 400 if errors else 200
    return render_template("auth.html", mode="register", form=form, errors=errors), status


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    next_url = safe_next_url(request.args.get("next") or request.form.get("next", ""))

    if current_user_id() and request.method == "GET":
        return redirect(next_url or url_for("workspace"))

    form = {"email": ""}
    errors = []
    status = 200

    if request.method == "POST":
        form["email"] = request.form.get("email", "").replace("\x00", "").strip()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"
        throttle = current_app.config["LOGIN_THROTTLE"]
        key = _throttle_key(form["email"])

        wait = throttle.retry_after(key)
        if wait:
            minutes = max(1, wait // 60)
            errors.append(
                f"Too many failed attempts. Try again in about {minutes} minute(s)."
            )
            status = 429
        else:
            user = _storage().get_user_by_email(form["email"]) if form["email"] else None
            password_hash = user["password_hash"] if user else None

            if verify_password(password_hash, password) and user:
                throttle.reset(key)
                login_user(user, remember=remember)
                _storage().record_login(user["id"])
                return redirect(next_url or url_for("workspace"))

            throttle.failure(key)
            errors.append("Incorrect e-mail or password.")
            status = 401

    return (
        render_template("auth.html", mode="login", form=form, errors=errors, next_url=next_url),
        status,
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have been signed out. Your memories stay saved.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/account", methods=["GET"])
@login_required
def account():
    stats = _storage().get_stats(g.user["id"])
    return render_template("account.html", user=g.user, stats=stats)


@auth_bp.route("/account/profile", methods=["POST"])
@login_required
def update_profile():
    name, error = validate_display_name(request.form.get("display_name", ""))
    if error:
        flash(error, "error")
    else:
        _storage().update_display_name(g.user["id"], name)
        flash("Your name was updated.", "success")
    return redirect(url_for("auth.account"))


@auth_bp.route("/account/password", methods=["POST"])
@login_required
def change_password():
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    if not verify_password(g.user["password_hash"], current):
        flash("Your current password is incorrect.", "error")
    elif validate_password(new):
        flash(validate_password(new), "error")
    elif new != confirm:
        flash("The two new passwords do not match.", "error")
    else:
        new_hash = hash_password(new)
        _storage().update_password_hash(g.user["id"], new_hash)
        # New session for this browser; sessions elsewhere are signed out.
        login_user({**g.user, "password_hash": new_hash}, remember=False)
        flash("Your password was changed.", "success")

    return redirect(url_for("auth.account"))


@auth_bp.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    password = request.form.get("password", "")
    confirmation = request.form.get("confirmation", "").strip().upper()

    if confirmation != "DELETE":
        flash('Type DELETE to confirm account deletion.', "error")
        return redirect(url_for("auth.account"))

    if not verify_password(g.user["password_hash"], password):
        flash("Your password is incorrect. Account not deleted.", "error")
        return redirect(url_for("auth.account"))

    user_id = g.user["id"]
    stored_names = _storage().stored_names(user_id)
    _storage().delete_user(user_id)
    _remove_legacy_originals(stored_names)
    current_app.config["SEARCH_CACHE"].invalidate(user_id)
    logout_user()
    flash(
        "Your account and all of its memories, searches and logs were permanently deleted.",
        "success",
    )
    return redirect(url_for("auth.login"))
