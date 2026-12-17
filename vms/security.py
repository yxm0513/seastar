"""Authentication / authorization helpers shared by the API views.

Decorators return JSON errors instead of HTML and validate the user against the
database on every request (so deleting a user / changing a password / demoting
an admin takes effect immediately).  Use exactly one of the decorators on a
route; they already perform JWT verification.
"""
from __future__ import annotations

import hmac
import time
from functools import wraps

from flask import g, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request

from vms import config, models


def json_error(code, msg, status=400, data=None):
    body = {"status": "fail", "code": code, "msg": msg}
    if data is not None:
        body["data"] = data
    return jsonify(body), status


def setup_required():
    return models.User.query.count() == 0


def setup_token_required():
    return setup_required()


def verify_setup_token(token):
    expected = config.get_setup_token()
    if not expected:
        return False
    if token is None:
        token = ""
    return hmac.compare_digest(str(token), str(expected))


def _user_from_claims(strict_admin=False):
    claims = get_jwt() or {}
    username = get_jwt_identity()
    uid = claims.get("uid")
    user = models.db.session.get(models.User, uid) if uid else None
    if user is None and username:
        user = models.User.query.filter_by(name=username).first()
    if user is None:
        return None, json_error("invalid_token", "user no longer exists", 401), 401
    if int(claims.get("ver", -1)) != int(user.token_version or 0):
        return None, json_error("token_revoked", "token is no longer valid; please log in again", 401), 401
    if strict_admin and not user.admin:
        return None, json_error("forbidden", "administrator privileges required", 403), 403
    return user, None, None


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        # Let Flask-JWT-Extended's registered error handlers produce the JSON
        # error (unauthorized / invalid_token / token_expired / ...).
        verify_jwt_in_request()
        user, error, _ = _user_from_claims(strict_admin=False)
        if error:
            return error
        g.current_user = user
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        user, error, _ = _user_from_claims(strict_admin=True)
        if error:
            return error
        g.current_user = user
        return fn(*args, **kwargs)
    return wrapper


def media_auth_required(fn):
    """Allow JWT via Authorization header or ?jwt= query param (for <img>/<video>)."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request(locations=["headers", "query_string"])
        user, error, _ = _user_from_claims(strict_admin=False)
        if error:
            return error
        g.current_user = user
        return fn(*args, **kwargs)
    return wrapper


def get_current_user():
    user = getattr(g, "current_user", None)
    if user is not None:
        return user
    try:
        verify_jwt_in_request()
    except Exception:
        return None
    user, _error, _status = _user_from_claims(strict_admin=False)
    return user


# Common/weak passwords rejected for new accounts and password changes.
# Keep this list small and deterministic; handlers additionally reject a
# password equal to the username.
COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789",
    "1234567890", "qwerty123", "qwertyuiop", "admin123", "admin1234",
    "letmein1", "welcome1", "welcome123", "iloveyou", "abc12345",
    "11111111", "00000000", "changeme", "changeme1", "seastart",
    "seastart1",
}


def password_ok(password, username=None):
    if not isinstance(password, str):
        return False
    if len(password) < 8 or len(password) > 256:
        return False
    lowered = password.strip().lower()
    if not lowered or lowered in COMMON_PASSWORDS:
        return False
    if username and lowered == str(username).strip().lower():
        return False
    return True


def username_ok(username):
    if not isinstance(username, str):
        return False
    username = username.strip()
    if len(username) < 3 or len(username) > 64:
        return False
    return all(ch.isalnum() or ch in "._-@" for ch in username)


def make_token(user):
    return models.make_access_token(user)


# ---------------------------------------------------------------------------
# JWT revocation (logout) and blocklist support
# ---------------------------------------------------------------------------
REVOKED_PREFIX = "revoked_jti:"


def revoke_token(jti, exp_ts=None):
    """Record a JWT id as revoked until its expiry (epoch seconds)."""
    if not jti:
        return False
    try:
        exp = float(exp_ts)
    except (TypeError, ValueError):
        exp = time.time() + 8 * 3600
    try:
        models.set_runtime(REVOKED_PREFIX + str(jti), {"ts": time.time(), "exp": exp})
        return True
    except Exception:
        try:
            models.db.session.rollback()
        except Exception:
            pass
        return False


def is_token_revoked(payload):
    """JWTManager token_in_blocklist_loader helper."""
    if not isinstance(payload, dict):
        return False
    jti = payload.get("jti")
    if not jti:
        return False
    try:
        entry = models.get_runtime(REVOKED_PREFIX + str(jti))
    except Exception:
        return False
    if not isinstance(entry, dict):
        return False
    try:
        exp = float(entry.get("exp") or 0)
    except (TypeError, ValueError):
        exp = 0
    # Expired tokens are rejected by the JWT layer anyway; treat as revoked.
    return exp == 0 or exp > time.time()


def purge_expired_revocations(now=None):
    """Remove expired jti entries (called by agent housekeeping)."""
    from vms.models import RuntimeState, db
    now = time.time() if now is None else now
    removed = 0
    try:
        rows = RuntimeState.query.filter(RuntimeState.key.like(REVOKED_PREFIX + "%")).all()
        for row in rows:
            try:
                import json
                entry = json.loads(row.value or "{}")
                if float(entry.get("exp") or 0) <= now:
                    db.session.delete(row)
                    removed += 1
            except Exception:
                continue
        if removed:
            db.session.commit()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
    return removed


def request_json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}
