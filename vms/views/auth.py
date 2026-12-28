"""Authentication, one-time setup, account and user management endpoints."""
from __future__ import annotations

import hashlib
import math
import time

from vms.http import Router, g, jsonify, request
from vms.security import get_jwt, verify_jwt_in_request
from sqlalchemy.exc import IntegrityError
from vms.passwords import check_password_hash

from vms import models, security, settings
from vms.views._helpers import audit, control_lock, json_body, validation_error

auth_mod = Router()

LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 300.0
LOGIN_LOCK_SECONDS = 300.0
LOGIN_KEY_PREFIX = "login_fail:"

PASSWORD_MSG = "password must be 8-256 characters, not a common password, and not equal to the username"


def _installed_flag():
    row = models.SiteConfig.query.filter_by(key="installed").first()
    return bool(row and row.value == "OK")


def registration_enabled():
    try:
        return bool(settings.get_flat().get("security.registration_enabled", False))
    except Exception:
        return False


def _password_errors(password, username, field="password"):
    if security.password_ok(password, username):
        return []
    return [{"field": field, "code": "invalid", "msg": PASSWORD_MSG}]


def _admin_user_or_error():
    """Manual admin check for routes that are public during setup.

    Dependencies: returns (user, None) or (None, response).  Uses the shared
    security helper so token_version / deleted-user checks behave exactly like
    @admin_required.
    """
    # Let the JWT verifier emit the specific code
    # (unauthorized / invalid_token / token_expired); only then resolve the user.
    verify_jwt_in_request()
    user = security.get_current_user()
    if user is None:
        return None, security.json_error("invalid_token", "user no longer exists", 401)
    if not user.admin:
        return None, security.json_error("forbidden", "administrator privileges required", 403)
    g.current_user = user
    return user, None


def _create_admin(data, require_setup=True):
    """Create the first admin after validating the one-time setup token."""
    name = data.get("username")
    password = data.get("password")
    if isinstance(name, str):
        name = name.strip()
    errors = []
    if not security.username_ok(name):
        errors.append({
            "field": "username",
            "code": "invalid",
            "msg": "username must be 3-64 characters and use letters, digits, . _ - @",
        })
    errors.extend(_password_errors(password, name))
    if errors:
        return None, validation_error(errors, "invalid username or password"), None

    with control_lock("setup"):
        if require_setup and not security.setup_required():
            return None, security.json_error(
                "already_installed", "setup has already been completed", 409
            ), None
        if models.User.query.filter_by(name=name).first() is not None:
            return None, security.json_error("already_exists", "user already exists", 409), None
        user = models.User(name, password, admin=True)
        models.db.session.add(user)
        try:
            models.db.session.commit()
        except IntegrityError:
            models.db.session.rollback()
            return None, security.json_error("already_exists", "user already exists", 409), None
        token = security.make_token(user)
        body = {"status": "ok", "data": user.to_dict(with_token=True)}
        return body, None, token


# ---------------------------------------------------------------------------
# Login / logout throttle + revocation
# ---------------------------------------------------------------------------
def _client_ip():
    return (request.remote_addr or "unknown").strip() or "unknown"


def _throttle_key(ip, username):
    digest = hashlib.sha256((ip + "|" + (username or "").strip().lower()).encode("utf-8")).hexdigest()
    return LOGIN_KEY_PREFIX + digest


def _read_throttle(key):
    data = models.get_runtime(key, None)
    if not isinstance(data, dict):
        return None
    try:
        return {
            "count": int(data.get("count") or 0),
            "first_ts": float(data.get("first_ts") or 0),
            "locked_until": float(data.get("locked_until") or 0),
        }
    except (TypeError, ValueError):
        return None


def _clear_throttle(key):
    try:
        row = models.db.session.get(models.RuntimeState, key)
        if row is not None:
            models.db.session.delete(row)
            models.db.session.commit()
    except Exception:
        try:
            models.db.session.rollback()
        except Exception:
            pass


def _audit_login(username, ip, result, failures=None):
    detail = {"ip": ip}
    if failures is not None:
        detail["failures"] = failures
    uname = (username or "")[:128]
    audit("auth.login", target=uname, actor=uname or "anonymous", result=result, detail=detail)


@auth_mod.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return security.json_error("invalid_request", "JSON object body required", 400)
    username = data.get("username", data.get("name"))
    password = data.get("password")
    ip = _client_ip()
    uname = username.strip() if isinstance(username, str) else ""
    key = _throttle_key(ip, uname)
    now = time.time()
    state = _read_throttle(key)
    if state and state["locked_until"] > now:
        retry_after = max(1, int(math.ceil(state["locked_until"] - now)))
        _audit_login(uname, ip, "throttled")
        response = security.json_error(
            "too_many_attempts",
            "Too many failed login attempts. Try again later.",
            429,
            data={"retry_after": retry_after},
        )
        response.headers["Retry-After"] = str(retry_after)
        return response
    if state and (
        (state["locked_until"] and state["locked_until"] <= now)
        or (state["first_ts"] and now - state["first_ts"] > LOGIN_WINDOW_SECONDS)
    ):
        # Lock served or failure window expired: start a fresh window.
        state = None
    user = (
        models.User.authenticate(username, password)
        if isinstance(username, str) and isinstance(password, str)
        else None
    )
    if user is not None:
        _clear_throttle(key)
        _audit_login(user.name, ip, "ok")
        token = security.make_token(user)
        return jsonify({
            "status": "ok",
            "message": "Login successful",
            "data": {
                "id": user.id,
                "token": token,
                "username": user.name,
                "admin": bool(user.admin),
            },
        })
    count = (state["count"] if state else 0) + 1
    first_ts = state["first_ts"] if state and state["first_ts"] else now
    locked_until = now + LOGIN_LOCK_SECONDS if count >= LOGIN_MAX_FAILURES else 0.0
    try:
        models.set_runtime(key, {"count": count, "first_ts": first_ts, "locked_until": locked_until})
    except Exception:
        try:
            models.db.session.rollback()
        except Exception:
            pass
    _audit_login(uname, ip, "failure", failures=count)
    return security.json_error("invalid_credentials", "invalid username or password", 401)


@auth_mod.route("/register", methods=["POST"])
def register():
    """Self-service account creation, enabled by security.registration_enabled."""
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    if security.setup_required() or not _installed_flag():
        return security.json_error(
            "setup_required",
            "complete initial setup before creating accounts",
            409,
        )
    if not registration_enabled():
        return security.json_error(
            "registration_disabled",
            "self-registration is disabled",
            403,
        )
    name = data.get("username")
    password = data.get("password")
    if isinstance(name, str):
        name = name.strip()
    errors = []
    if not security.username_ok(name):
        errors.append({
            "field": "username",
            "code": "invalid",
            "msg": "username must be 3-64 characters and use letters, digits, . _ - @",
        })
    errors.extend(_password_errors(password, name))
    if errors:
        return validation_error(errors, "invalid username or password")
    with control_lock("register"):
        if models.User.query.filter_by(name=name).first() is not None:
            return security.json_error("already_exists", "user already exists", 409)
        user = models.User(name, password, admin=False)
        models.db.session.add(user)
        try:
            models.db.session.commit()
        except IntegrityError:
            models.db.session.rollback()
            return security.json_error("already_exists", "user already exists", 409)
        token = security.make_token(user)
        result = {
            "id": user.id,
            "token": token,
            "username": user.name,
            "admin": False,
        }
    audit("auth.register", target=user.name, actor=user.name, detail={"admin": False})
    return jsonify({"status": "ok", "data": result})


@auth_mod.route("/logout", methods=["POST"])
def logout():
    """Best-effort token revocation. Always returns 200, even for bad tokens."""
    revoked = None
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt() or {}
    except Exception:
        claims = {}
    jti = claims.get("jti") if isinstance(claims, dict) else None
    if jti:
        exp = claims.get("exp")
        try:
            exp_ts = float(exp)
        except (TypeError, ValueError):
            exp_ts = exp.timestamp() if hasattr(exp, "timestamp") else None
        try:
            security.revoke_token(jti, exp_ts)
            revoked = str(jti)
            sub = str(claims.get("sub") or "")
            audit("auth.logout", target=sub[:128], actor=(sub or "anonymous")[:128], detail={"jti": revoked[:64]})
        except Exception:
            pass
    return jsonify({"status": "ok"})


@auth_mod.route("/me", methods=["GET"])
@security.login_required
def me():
    user = g.current_user
    return jsonify({"status": "ok", "data": user.to_dict()})


@auth_mod.route("/me/password", methods=["POST"])
@security.login_required
def change_own_password():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    user = g.current_user
    current_password = data.get("current_password")
    new_password = data.get("new_password")
    if not isinstance(current_password, str) or not check_password_hash(user.pwd, current_password):
        return security.json_error("invalid_password", "current password is incorrect", 403)
    errors = _password_errors(new_password, user.name, field="new_password")
    if errors:
        return validation_error(errors, "invalid new password")
    user.update_password(new_password)
    token = security.make_token(user)
    audit("auth.password_change", target=user.name)
    return jsonify({"status": "ok", "data": {"token": token, "user": user.to_dict()}})


@auth_mod.route("/installed", methods=["GET"])
def installed():
    setup_required = security.setup_required()
    return jsonify({
        "status": "ok",
        "installed": _installed_flag(),
        "setup_required": setup_required,
        "setup_token_required": security.setup_token_required(),
        "registration_enabled": registration_enabled(),
    })


@auth_mod.route("/finish", methods=["POST"])
@security.admin_required
def finish():
    with control_lock("setup"):
        row = models.SiteConfig.query.filter_by(key="installed").first()
        if row is None:
            row = models.SiteConfig("installed", "OK")
            models.db.session.add(row)
        else:
            row.value = "OK"
        models.db.session.commit()
    audit("setup.finish", target="site_config", detail={"installed": "OK"})
    return jsonify({"status": "ok", "installed": True})


@auth_mod.route("/init_admin", methods=["GET"])
def init_admin():
    if security.setup_required():
        return jsonify({
            "status": "ok",
            "data": {"setup_required": True, "admin_exists": False},
        })
    user, error = _admin_user_or_error()
    if error:
        return error
    data = user.to_dict()
    data.update({"setup_required": False, "admin_exists": True})
    return jsonify({"status": "ok", "data": data})


@auth_mod.route("/user", methods=["GET"])
@security.admin_required
def list_users():
    users = models.User.query.order_by(models.User.id.asc()).all()
    return jsonify({"status": "ok", "data": [u.to_dict() for u in users]})


@auth_mod.route("/user", methods=["POST"])
def create_user():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)

    if bool(data.get("install")):
        if not security.setup_required():
            return security.json_error("already_installed", "setup has already been completed", 409)
        setup_token = data.get("setup_token")
        if not security.verify_setup_token(setup_token):
            return security.json_error("invalid_setup_token", "invalid or missing setup token", 403)
        body, error, _token = _create_admin(data, require_setup=True)
        if error:
            return error
        audit("setup.admin", target=data.get("username", ""), actor=data.get("username", ""))
        return jsonify(body)

    user, error = _admin_user_or_error()
    if error:
        return error

    name = data.get("username")
    password = data.get("password")
    if isinstance(name, str):
        name = name.strip()
    errors = []
    if not security.username_ok(name):
        errors.append({
            "field": "username",
            "code": "invalid",
            "msg": "username must be 3-64 characters and use letters, digits, . _ - @",
        })
    errors.extend(_password_errors(password, name))
    is_admin = data.get("admin", False)
    if not isinstance(is_admin, bool):
        errors.append({"field": "admin", "code": "invalid", "msg": "admin must be a boolean"})
    if errors:
        return validation_error(errors, "invalid user fields")
    if models.User.query.filter_by(name=name).first() is not None:
        return security.json_error("already_exists", "user already exists", 409)
    new_user = models.User(name, password, admin=is_admin)
    models.db.session.add(new_user)
    try:
        models.db.session.commit()
    except IntegrityError:
        models.db.session.rollback()
        return security.json_error("already_exists", "user already exists", 409)
    audit("user.create", target=name, detail={"admin": bool(is_admin)})
    return jsonify({"status": "ok", "data": new_user.to_dict()})


@auth_mod.route("/user/<string:username>", methods=["PATCH"])
@security.admin_required
def update_user_role(username):
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    if "admin" not in data or not isinstance(data.get("admin"), bool):
        return validation_error(
            [{"field": "admin", "code": "invalid", "msg": "admin must be a boolean"}],
            "invalid admin value",
        )
    new_admin = bool(data["admin"])
    actor = g.current_user
    changed = False
    with control_lock("users"):
        user = models.User.query.filter_by(name=username).first()
        if user is None:
            return security.json_error("not_found", "user not found", 404)
        if bool(user.admin) != new_admin:
            if not new_admin and user.admin:
                admin_count = models.User.query.filter_by(admin=True).count()
                if admin_count <= 1:
                    return security.json_error(
                        "cannot_demote_last_admin",
                        "the last administrator cannot be demoted",
                        409,
                    )
            if not new_admin and user.id == actor.id:
                return security.json_error("cannot_demote_self", "you cannot demote your own account", 409)
            user.admin = new_admin
            user.token_version = (user.token_version or 0) + 1
            models.db.session.commit()
            changed = True
            result = user.to_dict()
        else:
            result = user.to_dict()
    if changed:
        audit("user.promote" if new_admin else "user.demote", target=username, detail={"admin": new_admin})
    return jsonify({"status": "ok", "data": result})


@auth_mod.route("/user/<string:username>", methods=["POST"])
@security.admin_required
def update_user_password(username):
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    password = data.get("password")
    errors = _password_errors(password, username)
    if errors:
        return validation_error(errors, "invalid password")
    user = models.User.query.filter_by(name=username).first()
    if user is None:
        return security.json_error("not_found", "user not found", 404)
    user.update_password(password)
    audit("user.password", target=username)
    return jsonify({"status": "ok"})


@auth_mod.route("/user/<string:username>", methods=["DELETE"])
@security.admin_required
def delete_user(username):
    actor = g.current_user
    user = models.User.query.filter_by(name=username).first()
    if user is None:
        return security.json_error("not_found", "user not found", 404)
    if user.id == actor.id:
        return security.json_error("cannot_delete_self", "you cannot delete your own account", 409)
    if user.admin:
        admin_count = models.User.query.filter_by(admin=True).count()
        if admin_count <= 1:
            return security.json_error(
                "cannot_delete_last_admin", "the last administrator cannot be deleted", 409
            )
    # markdown rows keep nullable author references; detach before deleting the
    # user so the FK constraints (PRAGMA foreign_keys=ON) do not block deletion.
    with control_lock("users"):
        try:
            models.Markdown.query.filter_by(created_by=user.id).update(
                {"created_by": None}, synchronize_session=False
            )
            models.Markdown.query.filter_by(updated_by=user.id).update(
                {"updated_by": None}, synchronize_session=False
            )
            models.db.session.delete(user)
            models.db.session.commit()
        except IntegrityError:
            models.db.session.rollback()
            return security.json_error("user_in_use", "user is still referenced by other records", 409)
    audit("user.delete", target=username)
    return jsonify({"status": "ok"})
