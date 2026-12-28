"""FastAPI/Starlette request helpers for the SeaStar API views.

This module is the only place that bridges the synchronous view functions to
Starlette's request object.  A pure ASGI middleware buffers the request body
once (bounded by MAX_BODY_BYTES) so synchronous route handlers can read it
without ``await``, and stores the active ``Request`` in a ContextVar so
``request`` / ``g`` proxies resolve to the current request.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import inspect
import json
import mimetypes
import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.requests import Request

MAX_BODY_BYTES = 16 * 1024 * 1024


class PayloadTooLarge(Exception):
    """Raised when an incoming request body exceeds MAX_BODY_BYTES."""

_CURRENT_REQUEST: contextvars.ContextVar[Request | None] = contextvars.ContextVar(
    "seastar_current_request", default=None
)


@contextlib.contextmanager
def request_scope(request: Request):
    token = _CURRENT_REQUEST.set(request)
    try:
        yield request
    finally:
        _CURRENT_REQUEST.reset(token)


def current_request() -> Request:
    req = _CURRENT_REQUEST.get()
    if req is None:
        raise RuntimeError("no active HTTP request")
    return req


class _QueryArgs:
    """Flask-compatible MultiDict view of Starlette's query_params."""

    def __init__(self, query_params):
        self._qp = query_params

    def get(self, key, default=None, type=None):
        value = self._qp.get(key)
        if value is None:
            return default
        if type is not None:
            try:
                return type(value)
            except (TypeError, ValueError):
                return default
        return value

    def getlist(self, key):
        return self._qp.getlist(key)

    getall = getlist

    def __contains__(self, key):
        return key in self._qp

    def items(self):
        return self._qp.multi_items()

    def to_dict(self, flat=True):
        if flat:
            return dict(self._qp.items())
        out = {}
        for key, value in self._qp.multi_items():
            out.setdefault(key, []).append(value)
        return out


class RequestProxy:
    """Subset of the Flask request interface used by vms.views."""

    @property
    def _req(self) -> Request:
        return current_request()

    @property
    def args(self) -> _QueryArgs:
        return _QueryArgs(self._req.query_params)

    @property
    def headers(self):
        return self._req.headers

    @property
    def method(self) -> str:
        return self._req.method

    @property
    def remote_addr(self) -> str | None:
        return self._req.client.host if self._req.client else None

    @property
    def mimetype(self) -> str:
        return (self._req.headers.get("content-type") or "").split(";", 1)[0].strip().lower()

    @property
    def state(self):
        return self._req.state

    def get_data(self, cache=True, as_text=False):
        data = getattr(self._req.state, "_body", b"")
        if as_text:
            return data.decode("utf-8", errors="replace")
        return data

    def get_json(self, silent=False, cache=True):
        raw = self.get_data(cache=cache)
        if not raw:
            if silent:
                return None
            raise ValueError("empty JSON body")
        try:
            return json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            if silent:
                return None
            raise


class _G:
    """Per-request attribute bag (``g.current_user``)."""

    def __getattr__(self, name: str) -> Any:
        return getattr(current_request().state, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(current_request().state, name, value)

    def __delattr__(self, name: str) -> None:
        delattr(current_request().state, name)


request = RequestProxy()
g = _G()


def jsonify(obj: Any = None, status_code: int = 200, headers=None, **kwargs) -> JSONResponse:
    if obj is None:
        obj = kwargs
    elif kwargs:
        if isinstance(obj, dict):
            obj = {**obj, **kwargs}
        else:
            raise TypeError("jsonify cannot combine positional and keyword arguments")
    return JSONResponse(content=obj, status_code=status_code, headers=headers)


def send_from_directory(directory, path, mimetype=None, conditional=False, **_kwargs) -> FileResponse:
    base = Path(directory).resolve()
    target = (base / path).resolve()
    if base != target and base not in target.parents:
        raise ValueError("path escapes directory")
    if not target.is_file():
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="not found")
    media_type = mimetype or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    return FileResponse(str(target), media_type=media_type, method="GET")


# ---------------------------------------------------------------------------
# Flask-style route registration on top of FastAPI's APIRouter
# ---------------------------------------------------------------------------
_PATH_PARAM_RE = re.compile(r"<(?:([a-zA-Z_]+):)?([A-Za-z_][A-Za-z0-9_]*)>")


def _convert_path(path: str) -> tuple[str, set[str]]:
    int_params: set[str] = set()

    def _sub(match):
        converter, name = match.group(1), match.group(2)
        if converter == "int":
            int_params.add(name)
            return "{" + name + "}"
        if converter == "path":
            return "{" + name + ":path}"
        return "{" + name + "}"

    return _PATH_PARAM_RE.sub(_sub, path), int_params


def _normalize_result(result):
    """Accept Flask-style ``(body, status)`` route returns."""
    if (
        isinstance(result, tuple)
        and len(result) == 2
        and isinstance(result[1], int)
        and isinstance(result[0], (dict, list, str, Response))
    ):
        payload, status = result
        if isinstance(payload, Response):
            payload.status_code = status
            return payload
        return JSONResponse(content=payload, status_code=status)
    return result


def _adapt_signature(func, defaults: dict, int_params: set[str]):
    sig = inspect.signature(func)
    params = []
    for name, param in sig.parameters.items():
        if name in int_params:
            param = param.replace(annotation=int)
        if name in defaults and param.default is inspect.Parameter.empty:
            param = param.replace(default=defaults[name])
        params.append(param)
    new_sig = sig.replace(parameters=params)

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        from vms.db import db
        try:
            return _normalize_result(func(*args, **kwargs))
        finally:
            # Release the scoped session in the same worker thread that used it.
            db.session.remove()

    wrapper.__signature__ = new_sig  # type: ignore[attr-defined]
    return wrapper


class Router(APIRouter):
    """APIRouter accepting ``@router.route("/x/<int:id>", methods=[...])``."""

    def route(self, path: str, methods=None, defaults=None, **kwargs):
        methods = [m.upper() for m in (methods or ["GET"])]
        converted, int_params = _convert_path(path)
        defaults = defaults or {}

        def decorator(func):
            handler = _adapt_signature(func, defaults, int_params)
            self.add_api_route(converted, handler, methods=methods, **kwargs)
            return func

        return decorator
