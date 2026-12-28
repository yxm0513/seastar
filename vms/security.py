"""Authentication / authorization helpers shared by the FastAPI views.

JWT tokens are signed with PyJWT (HS256) using the configured secret, carry
``sub`` / ``uid`` / ``admin`` / ``ver`` / ``jti`` / ``exp`` claims, and are
validated against the user table on every request so password changes, user
deletion and role demotion take effect immediately.  Use exactly one of the
decorators on a route; they already perform JWT verification.
"""
from __future__ import annotations

import hmac
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from fastapi import HTTPException

from vms import config, http, models


def json_error(code, msg, status=400, data=None):
    body = {"status": "fail", "code": code, "msg": msg}
    if data is not None:
        body["data"] = data
    return http.jsonify(body, status_code=status)


def create_access_token(identity, additional_claims=None, expires_delta=None):
    now = datetime.now(timezone.utc)
    delta = expires_delta if expires_delta is not None else timedelta(hours=config.jwt_token_hours())
    claims = {
        "sub": str(identity),
        "iat": now,
        "nbf": now,
        "exp": now + delta,
        "jti": uuid.uuid4().hex,
        "type": "access",
        "fresh": False,
    }
    if additional_claims:
        claims.update(additional_claims)
    return jwt.encode(claims, config.get_jwt_secret(), algorithm="HS256")


def decode_token(token, secret=None):
    return jwt.decode(
        token,
        secret or config.get_jwt_secret(),
        algorithms=["HS256"],
        options={"require": ["exp", "sub", "jti"]},
    )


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


class _JWTError(Exception):
    def __init__(self, code: str, msg: str):
        super().__init__(msg)
        self.code = code
        self.msg = msg


def _extract_token(locations):
    req = http.current_request()
    if "headers" in locations:
        header = req.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            return header[7:].strip()
    if "query_string" in locations:
        token = req.query_params.get("jwt")
        if token:
            return token
    return None


def verify_jwt_in_request(locations=("headers",), optional=False):
    """Verify the bearer token and populate ``g._jwt_claims`` / ``g._jwt_identity``."""
    token = _extract_token(locations)
    if not token:
        if optional:
            http.g._jwt_claims = {}
            http.g._jwt_identity = None
            return None
        raise _JWTError("unauthorized", "Missing authorization header")
    try:
        claims = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise _JWTError("token_expired", "token expired")
    except jwt.PyJWTError:
        raise _JWTError("invalid_token", "invalid token")
    if claims.get("type") != "access":
        raise _JWTError("invalid_token", "invalid token")
    if is_token_revoked(claims):
        raise _JWTError("token_revoked", "token has been revoked")
    http.g._jwt_claims = claims
    http.g._jwt_identity = claims.get("sub")
    return claims


def get_jwt():
    return getattr(http.g, "_jwt_claims", None) or {}


def get_jwt_identity():
    return getattr(http.g, "_jwt_identity", None)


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


def _auth_decorator(locations=("headers",), strict_admin=False):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                verify_jwt_in_request(locations)
            except _JWTError as exc:
                return json_error(exc.code, exc.msg, 401)
            user, error, _ = _user_from_claims(strict_admin=strict_admin)
            if error:
                return error
            http.g.current_user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def login_required(fn):
    return _auth_decorator()(fn)


def admin_required(fn):
    return _auth_decorator(strict_admin=True)(fn)


def media_auth_required(fn):
    """Allow JWT via Authorization header or ?jwt= query param (for <img>/<video>)."""
    return _auth_decorator(locations=("headers", "query_string"))(fn)


def get_current_user():
    user = getattr(http.g, "current_user", None)
    if user is not None:
        return user
    try:
        verify_jwt_in_request()
    except Exception:
        return None
    user, _error, _status = _user_from_claims(strict_admin=False)
    return user


def current_user() -> models.User:
    """FastAPI dependency for routes that want injection instead of a decorator."""
    user = get_current_user()
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return user


def require_admin() -> models.User:
    user = get_current_user()
    if user is None or not user.admin:
        raise HTTPException(status_code=403, detail="administrator privileges required")
    return user


# Common/weak passwords rejected for new accounts and password changes.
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
    data = http.request.get_json(silent=True)
    return data if isinstance(data, dict) else {}
