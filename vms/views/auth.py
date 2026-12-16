"""Authentication, one-time setup and user management endpoints."""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request
from flask_jwt_extended import verify_jwt_in_request
from sqlalchemy.exc import IntegrityError

from vms import models, security
from vms.views._helpers import audit, control_lock, json_body, validation_error

auth_mod = Blueprint("auth", __name__)


def _installed_flag():
    row = models.SiteConfig.query.filter_by(key="installed").first()
    return bool(row and row.value == "OK")


def _admin_user_or_error():
    """Manual admin check for routes that are public during setup.

    Dependencies: returns (user, None) or (None, response).  Uses the shared
    security helper so token_version / deleted-user checks behave exactly like
    @admin_required.
    """
    # Let Flask-JWT-Extended's registered error handlers emit the specific code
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
    if not security.password_ok(password):
        errors.append({
            "field": "password",
            "code": "invalid",
            "msg": "password must be 6-256 characters",
        })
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


@auth_mod.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return security.json_error("invalid_request", "JSON object body required", 400)
    username = data.get("username", data.get("name"))
    password = data.get("password")
    user = models.User.authenticate(username, password) if isinstance(username, str) and isinstance(password, str) else None
    if user is None:
        return security.json_error("invalid_credentials", "invalid username or password", 401)
    token = security.make_token(user)
    return jsonify({
        "status": "ok",
        "message": "登录成功",
        "data": {
            "id": user.id,
            "token": token,
            "username": user.name,
            "admin": bool(user.admin),
        },
    })


@auth_mod.route("/logout", methods=["POST"])
def logout():
    # JWT access tokens are stateless; the client discards the token.  A token
    # can only be invalidated server-side by changing the password / deleting
    # the user (token_version / missing user).
    return jsonify({"status": "ok"})


@auth_mod.route("/me", methods=["GET"])
@security.login_required
def me():
    user = g.current_user
    return jsonify({"status": "ok", "data": user.to_dict()})


@auth_mod.route("/installed", methods=["GET"])
def installed():
    setup_required = security.setup_required()
    return jsonify({
        "status": "ok",
        "installed": _installed_flag(),
        "setup_required": setup_required,
        "setup_token_required": security.setup_token_required(),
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
    if not security.password_ok(password):
        errors.append({
            "field": "password",
            "code": "invalid",
            "msg": "password must be 6-256 characters",
        })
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


@auth_mod.route("/user/<string:username>", methods=["POST"])
@security.admin_required
def update_user_password(username):
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    password = data.get("password")
    if not security.password_ok(password):
        return validation_error(
            [{"field": "password", "code": "invalid", "msg": "password must be 6-256 characters"}],
            "invalid password",
        )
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
