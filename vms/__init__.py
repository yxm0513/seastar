"""SeaStar Flask application factory.

Runtime pieces:
  - web: this app (gunicorn/Flask); reads/writes SQLite; never starts engines/scans.
  - agent: python -m vms.agent; reconciles MediaMTX instances, runs scans/sampler.
  - SQLite is shared; see docs/IMPLEMENTATION_PLAN.md.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from flask_jwt_extended import JWTManager

from vms import config
from vms.models import db

log = logging.getLogger(__name__)

API_PREFIXES = {
    "login", "logout", "me", "installed", "finish", "init_admin", "user", "sysinfo",
    "rtsps", "md5", "rtsp", "tags", "tag", "search", "video", "thumbnail", "stats",
    "ffservers", "ffserver", "settings", "scan", "scans", "action", "mds", "md",
    "uploads", "audit", "healthz",
}


def create_app(register_blueprints=True, testing=False):
    config.ensure_dirs()
    app = Flask(__name__, static_folder=None, static_url_path=None)
    app.config.update(
        SECRET_KEY=config.get_jwt_secret(),
        JWT_SECRET_KEY=config.get_jwt_secret(),
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(hours=config.jwt_token_hours()),
        JWT_TOKEN_LOCATION=["headers"],
        JWT_HEADER_TYPE="Bearer",
        JWT_ERROR_MESSAGE_KEY="msg",
        SQLALCHEMY_DATABASE_URI="sqlite:///" + str(config.DB_PATH),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"connect_args": {"timeout": 15}, "pool_pre_ping": True},
        JSON_AS_ASCII=False,
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
        TESTING=testing,
    )
    db.init_app(app)
    jwt = JWTManager(app)

    @jwt.unauthorized_loader
    def _unauthorized(reason):
        return jsonify({"status": "fail", "code": "unauthorized", "msg": reason or "authentication required"}), 401

    @jwt.invalid_token_loader
    def _invalid(reason):
        return jsonify({"status": "fail", "code": "invalid_token", "msg": "invalid token"}), 401

    @jwt.expired_token_loader
    def _expired(_hdr, _payload):
        return jsonify({"status": "fail", "code": "token_expired", "msg": "token expired"}), 401

    @jwt.revoked_token_loader
    def _revoked(_hdr, _payload):
        return jsonify({"status": "fail", "code": "token_revoked", "msg": "token revoked"}), 401

    @jwt.needs_fresh_token_loader
    def _fresh(_hdr, _payload):
        return jsonify({"status": "fail", "code": "fresh_token_required", "msg": "fresh token required"}), 401

    @jwt.token_verification_failed_loader
    def _verify_failed(_hdr, _payload):
        return jsonify({"status": "fail", "code": "invalid_token", "msg": "token verification failed"}), 401

    @jwt.token_in_blocklist_loader
    def _token_revoked(_header, payload):
        try:
            from vms import security
            return security.is_token_revoked(payload)
        except Exception:
            return False

    if register_blueprints:
        from vms.views.auth import auth_mod
        from vms.views.admin import admin_mod
        from vms.views.rtsp import rtsp_mod
        from vms.views.stat import stat_mod
        from vms.views.settings_api import settings_mod
        from vms.views.scans import scans_mod
        from vms.views.markdown import md_mod
        from vms.views.uploads import uploads_mod
        for blueprint in (auth_mod, admin_mod, rtsp_mod, stat_mod, settings_mod, scans_mod, md_mod, uploads_mod):
            app.register_blueprint(blueprint)

    from vms.schema import ensure_schema
    with app.app_context():
        ensure_schema()
        try:
            from vms.models import User
            setup_required = User.query.count() == 0
        except Exception:
            setup_required = True
        if setup_required:
            token = config.get_setup_token()
            if token:
                app.logger.warning("Initial setup required. Setup token: %s (also in %s)", token, config.SETUP_TOKEN_FILE)

    @app.after_request
    def _headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        origins = config.cors_origins()
        origin = request.headers.get("Origin")
        if origin and (origin in origins or "*" in origins):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Upload-Offset, Upload-Length, Tus-Resumable"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            response.headers["Access-Control-Expose-Headers"] = "Retry-After, Upload-Offset, Location"
            response.headers["Vary"] = "Origin"
        return response

    @app.route("/healthz", methods=["GET"])
    def healthz():
        return jsonify({"status": "ok"})

    web_dist = Path(config.BASE_DIR) / "web" / "dist"
    if web_dist.is_dir() and (web_dist / "index.html").is_file():
        def _is_api(path):
            first = (path or "").split("/", 1)[0]
            if first not in API_PREFIXES:
                return False
            # /login is POST-only API; GET /login is the SPA login page.
            if first == "login" and request.method == "GET":
                return False
            return True

        @app.route("/", defaults={"path": ""}, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
        @app.route("/<path:path>", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
        def spa(path):
            # Non-GET requests never receive the SPA shell: API-looking paths get
            # 405 (wrong method), everything else is a JSON 404.
            if request.method not in ("GET", "HEAD"):
                if _is_api(path):
                    return jsonify({"status": "fail", "code": "method_not_allowed", "msg": "method not allowed"}), 405
                return jsonify({"status": "fail", "code": "not_found", "msg": "not found"}), 404
            # /login is POST-only API; GET /login is the SPA login page.
            if _is_api(path) and not (path.strip("/") == "login"):
                return jsonify({"status": "fail", "code": "not_found", "msg": "not found"}), 404
            if path and (web_dist / path).is_file():
                return send_from_directory(str(web_dist), path)
            return send_from_directory(str(web_dist), "index.html")

    @app.errorhandler(404)
    def _not_found(_err):
        return jsonify({"status": "fail", "code": "not_found", "msg": "not found"}), 404

    @app.errorhandler(405)
    def _method_not_allowed(_err):
        return jsonify({"status": "fail", "code": "method_not_allowed", "msg": "method not allowed"}), 405

    @app.errorhandler(500)
    def _server_error(_err):
        try:
            db.session.rollback()
        except Exception:
            pass
        app.logger.exception("unhandled server error")
        return jsonify({"status": "fail", "code": "internal_error", "msg": "internal server error"}), 500

    return app


app = None
# Creating the app at import time is required for gunicorn (run:app) and for
# compatibility with modules that import "from vms import app".  Tests can set
# SEASTART_* env vars before importing this package, or use create_app().
try:
    app = create_app()
except Exception as exc:  # pragma: no cover - allows tools to introspect modules before views exist
    logging.getLogger(__name__).exception("could not create default app at import: %s", exc)
