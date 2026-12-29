"""SeaStar FastAPI application factory.

Runtime pieces:
  - web: this app (uvicorn/gunicorn); reads/writes SQLite; never starts engines/scans.
  - agent: python -m vms.agent; reconciles MediaMTX instances, runs scans/sampler.
  - SQLite is shared between web and agent.
"""
from __future__ import annotations

import gzip
import logging
import mimetypes
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from vms import config, http
from vms.db import db
from vms.http import MAX_BODY_BYTES, jsonify, send_from_directory
from vms.models import User

log = logging.getLogger(__name__)

API_PREFIXES = {
    "login", "logout", "register", "me", "installed", "finish", "init_admin", "user", "sysinfo",
    "rtsps", "md5", "rtsp", "tags", "tag", "search", "video", "thumbnail", "stats",
    "ffservers", "ffserver", "settings", "scan", "scans", "action", "mds", "md",
    "uploads", "audit", "alerts", "healthz", "metrics",
}

_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'"
)
_CORS_HEADERS = "Authorization, Content-Type, Upload-Offset, Upload-Length, Tus-Resumable"
_CORS_METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
_CORS_EXPOSE = "Retry-After, Upload-Offset, Location"


def _cors_allowed(origin: str | None) -> bool:
    if not origin:
        return False
    origins = config.cors_origins()
    return "*" in origins or origin in origins


class _ASGIHelper:
    """Single pure-ASGI pass for body buffering, security headers, gzip and CORS.

    Avoids BaseHTTPMiddleware's task-group overhead and never buffers large
    static/video responses: only small JSON GET responses are compressed.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status_code = 200
        state = scope.setdefault("state", {})
        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > MAX_BODY_BYTES:
                resp = JSONResponse(
                    {"status": "fail", "code": "payload_too_large", "msg": "request body too large"},
                    status_code=413,
                )
                await resp(scope, receive, send)
                return
            if chunk:
                chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        state["_body"] = body

        async def body_receive():
            nonlocal body
            if body is not None:
                payload, body = body, None
                return {"type": "http.request", "body": payload, "more_body": False}
            return await receive()

        ext_client = scope.get("extensions", {}).get("client")
        if ext_client:
            scope["client"] = (ext_client[0], ext_client[1] or 0)
        req = Request(scope, body_receive)
        token = http._CURRENT_REQUEST.set(req)
        origin = req.headers.get("Origin")
        cors = _cors_allowed(origin)

        if req.method == "OPTIONS" and cors and "Access-Control-Request-Method" in req.headers:
            preflight = Response(status_code=204, headers={
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Headers": _CORS_HEADERS,
                "Access-Control-Allow-Methods": _CORS_METHODS,
                "Access-Control-Expose-Headers": _CORS_EXPOSE,
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            })
            http._CURRENT_REQUEST.reset(token)
            await preflight(scope, body_receive, send)
            return

        compress = False

        async def send_wrapper(message: Message) -> None:
            nonlocal compress
            if message["type"] == "http.response.start":
                status_code = message.get("status", 200)
                headers = list(message.get("headers") or [])
                low = {k.lower(): v for k, v in headers}
                headers.extend([
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"SAMEORIGIN"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-security-policy", _CSP.encode()),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                ])
                if cors:
                    headers.extend([
                        (b"access-control-allow-origin", origin.encode()),
                        (b"access-control-allow-headers", _CORS_HEADERS.encode()),
                        (b"access-control-allow-methods", _CORS_METHODS.encode()),
                        (b"access-control-expose-headers", _CORS_EXPOSE.encode()),
                    ])
                    vary = low.get(b"vary", b"")
                    if b"Origin" not in vary:
                        headers.append((b"vary", vary + b", Origin" if vary else b"Origin"))
                status = message.get("status", 200)
                ctype = low.get(b"content-type", b"").decode("latin-1").split(";", 1)[0].strip().lower()
                accept = (req.headers.get("Accept-Encoding") or "").lower()
                clen = low.get(b"content-length")
                if (
                    req.method == "GET"
                    and status == 200
                    and ctype == "application/json"
                    and b"content-encoding" not in low
                    and "gzip" in accept
                    and (clen is None or int(clen) >= 1024)
                ):
                    compress = True
                    headers = [(k, v) for k, v in headers if k.lower() != b"content-length"]
                    headers.append((b"content-encoding", b"gzip"))
                    vary = low.get(b"vary", b"")
                    headers.append((b"vary", vary + b", Accept-Encoding" if vary else b"Accept-Encoding"))
                message = {**message, "headers": headers}
            elif message["type"] == "http.response.body" and compress:
                chunk = message.get("body", b"")
                if chunk:
                    message = {**message, "body": gzip.compress(chunk, compresslevel=5)}
            await send(message)

        try:
            await self.app(scope, body_receive, send_wrapper)
        finally:
            http._CURRENT_REQUEST.reset(token)
            try:
                db.session.remove()
            except Exception:  # pragma: no cover
                pass
            try:
                from vms.metrics import record_request
                route = scope.get("route")
                record_request(
                    scope["method"],
                    getattr(route, "path", ""),
                    status_code,
                    time.perf_counter() - started,
                )
            except Exception:  # pragma: no cover
                pass


def create_app(register_blueprints=True, testing=False):
    config.ensure_dirs()
    db.init_engine()
    log.info("SeaStar web starting in %s mode", config.APP_ENV)
    app = FastAPI(title="SeaStar", version="3.1.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.testing = testing
    app.state.env = config.APP_ENV
    app.add_middleware(_ASGIHelper)

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception(_request: Request, exc: StarletteHTTPException):
        code = "not_found" if exc.status_code == 404 else (
            "method_not_allowed" if exc.status_code == 405 else "http_error"
        )
        return jsonify({"status": "fail", "code": code, "msg": str(exc.detail)}, status_code=exc.status_code)

    from vms.security import _JWTError

    @app.exception_handler(_JWTError)
    async def _jwt_exception(_request: Request, exc: _JWTError):
        return jsonify({"status": "fail", "code": exc.code, "msg": exc.msg}, status_code=401)

    @app.exception_handler(RequestValidationError)
    async def _validation_exception(_request: Request, exc: RequestValidationError):
        return jsonify({
            "status": "fail", "code": "invalid_request", "msg": "invalid request",
            "errors": [{"field": ".".join(str(x) for x in e.get("loc", [])), "code": "invalid", "msg": e.get("msg", "")}
                       for e in exc.errors()],
        }, status_code=400)

    @app.exception_handler(Exception)
    async def _server_error(_request: Request, _exc: Exception):
        try:
            db.session.rollback()
        except Exception:
            pass
        log.exception("unhandled server error")
        return jsonify({"status": "fail", "code": "internal_error", "msg": "internal server error"}, status_code=500)

    if register_blueprints:
        from vms.views.auth import auth_mod
        from vms.views.admin import admin_mod
        from vms.views.rtsp import rtsp_mod
        from vms.views.stat import stat_mod
        from vms.views.settings_api import settings_mod
        from vms.views.scans import scans_mod
        from vms.views.markdown import md_mod
        from vms.views.uploads import uploads_mod
        from vms.views.alerts import alerts_mod
        for router in (auth_mod, admin_mod, rtsp_mod, stat_mod, settings_mod, scans_mod, md_mod, uploads_mod, alerts_mod):
            app.include_router(router)

    from vms.schema import ensure_schema
    ensure_schema()
    try:
        if User.query.count() == 0:
            token = config.get_setup_token()
            if token:
                log.warning("Initial setup required. Setup token: %s (also in %s)", token, config.SETUP_TOKEN_FILE)
    except Exception:
        log.exception("initial setup check failed")

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    if register_blueprints:
        from vms import security

        @app.get("/metrics")
        @security.admin_required
        def metrics():
            from vms.metrics import render
            return Response(content=render(), media_type="text/plain; version=0.0.4; charset=utf-8")

    web_dist = Path(config.BASE_DIR) / "web" / "dist"
    if web_dist.is_dir() and (web_dist / "index.html").is_file():
        def _is_api(path):
            first = (path or "").split("/", 1)[0]
            if first not in API_PREFIXES:
                return False
            # /login and /register are POST-only APIs; GET serves the SPA page.
            if first in ("login", "register") and http.request.method == "GET":
                return False
            return True

        @app.api_route("/", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
        @app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
        def spa(path: str = ""):
            method = http.request.method
            if method not in ("GET", "HEAD"):
                if _is_api(path):
                    return jsonify({"status": "fail", "code": "method_not_allowed", "msg": "method not allowed"}, status_code=405)
                return jsonify({"status": "fail", "code": "not_found", "msg": "not found"}, status_code=404)
            if _is_api(path) and path.strip("/") not in ("login", "register"):
                return jsonify({"status": "fail", "code": "not_found", "msg": "not found"}, status_code=404)
            if path and (web_dist / path).is_file():
                accept = (http.request.headers.get("Accept-Encoding") or "").lower()
                gz_path = web_dist / (path + ".gz")
                if "gzip" in accept and gz_path.is_file():
                    resp = send_from_directory(
                        str(web_dist),
                        path + ".gz",
                        mimetype=mimetypes.guess_type(path)[0] or "application/octet-stream",
                    )
                    resp.headers["Content-Encoding"] = "gzip"
                    resp.headers["Vary"] = "Accept-Encoding"
                else:
                    resp = send_from_directory(str(web_dist), path)
                if path.startswith("assets/"):
                    resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                else:
                    resp.headers["Cache-Control"] = "public, max-age=3600"
                return resp
            resp = send_from_directory(str(web_dist), "index.html")
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            return resp

    return app


app = None
# Creating the app at import time is required for gunicorn (run:app) and for
# compatibility with modules that import "from vms import app".  Tests can set
# SEASTART_* env vars before importing this package, or use create_app().
try:
    app = create_app()
except Exception as exc:  # pragma: no cover - allows tools to introspect modules before views exist
    logging.getLogger(__name__).exception("could not create default app at import: %s", exc)
