"""Authentication / authorization helpers shared by the API views.

Decorators return JSON errors instead of HTML and validate the user against the
database on every request (so deleting a user / changing a password / demoting
an admin takes effect immediately).  Use exactly one of the decorators on a
route; they already perform JWT verification.
"""
from __future__ import annotations

import hmac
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


def password_ok(password):
    if not isinstance(password, str) or len(password) < 6:
        return False
    return len(password) <= 256


def username_ok(username):
    if not isinstance(username, str):
        return False
    username = username.strip()
    if len(username) < 3 or len(username) > 64:
        return False
    return all(ch.isalnum() or ch in "._-@" for ch in username)


def make_token(user):
    return models.make_access_token(user)


def request_json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}
