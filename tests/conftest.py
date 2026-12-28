"""Shared pytest fixtures for SeaStar tests.

Environment isolation
---------------------
`vms.config` resolves SEASTART_* variables at import time and `vms` builds a
default app at import time, so the environment for the whole test session is
configured *here*, before any test module imports `vms`.  Everything the tests
write lives under a private temp directory which is removed at session end
(set SEASTART_TEST_KEEP=1 to keep it for debugging).

Fixtures
--------
app        full FastAPI app (create_app(testing=True)); routers registered
client     ASGI test client for `app` (Flask-compatible get_json shim)
core_app   alias of `app`; tests use `models.db.session_context()` for direct DB work
video_root pathlib.Path of the temp video library root (SEASTART_VIDEO_ROOT)
data_dir   pathlib.Path of the temp data dir (SEASTART_DATA_DIR)
admin      installs the first admin through the HTTP API; dict with token,
           username, password, id and `headers`
regular    creates + logs in a non-admin user through the admin API
auth       function(token) -> {"Authorization": "Bearer <token>"}
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="seastart-pytest-"))
DATA_DIR = _TMP_ROOT / "data"
VIDEO_ROOT = _TMP_ROOT / "videos"
VIDEO_ROOT.mkdir(parents=True, exist_ok=True)

SETUP_TOKEN = "test-setup-token-0123456789"
JWT_SECRET = "test-jwt-secret-0123456789abcdefghijklmnopqrstuvwxyz"

# Values used by the test session.  Keep in sync with tests that build their
# own subprocess environment (e2e): they start from os.environ.copy().
TEST_ENV = {
    "SEASTART_ENV": "test",
    "SEASTART_DATA_DIR": str(DATA_DIR),
    "SEASTART_DB_PATH": str(DATA_DIR / "db" / "seastart.db"),
    "SEASTART_VIDEO_ROOT": str(VIDEO_ROOT),
    "SEASTART_JWT_SECRET": JWT_SECRET,
    "SEASTART_SETUP_TOKEN": SETUP_TOKEN,
    "SEASTART_BE_PORT": "13700",
    "SEASTART_TOKEN_HOURS": "8",
}
for _key, _value in TEST_ENV.items():
    os.environ[_key] = _value

# Do not inherit CORS settings from the developer's shell.
os.environ.pop("SEASTART_CORS_ORIGINS", None)

_MEDIAMTX = Path(__file__).resolve().parents[1] / ".tools" / "mediamtx"
if _MEDIAMTX.is_file() and "SEASTART_MEDIAMTX_BIN" not in os.environ:
    os.environ["SEASTART_MEDIAMTX_BIN"] = str(_MEDIAMTX)


def pytest_configure(config):
    # Keep tmp_path inside the checkout: some sandboxed hosts reject mkdir on
    # an already-existing /var/folders/.../pytest-of-<user> directory.
    if not config.option.basetemp:
        config.option.basetemp = str(REPO_ROOT / ".pytest_tmp")


# ---------------------------------------------------------------------------
# Session setup / cleanup
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session", autouse=True)
def _session_temp_cleanup():
    yield
    if os.environ.get("SEASTART_TEST_KEEP") != "1":
        shutil.rmtree(_TMP_ROOT, ignore_errors=True)


@pytest.fixture(scope="session")
def data_dir():
    return DATA_DIR


@pytest.fixture(scope="session")
def video_root():
    return VIDEO_ROOT


@pytest.fixture(scope="session")
def setup_token():
    return SETUP_TOKEN


@pytest.fixture(scope="session")
def test_env():
    return dict(TEST_ENV)


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
_FULL_APP = None
_CORE_APP = None


def _get_full_app():
    global _FULL_APP
    if _FULL_APP is None:
        from vms import create_app

        _FULL_APP = create_app(testing=True)
    return _FULL_APP


def _get_core_app():
    return _get_full_app()


class _Response:
    """httpx.Response with Flask's ``get_json()`` alias for existing tests."""

    def __init__(self, response):
        self._response = response

    def get_json(self):
        return self._response.json()

    def get_data(self, as_text=False):
        return self._response.text if as_text else self._response.content

    @property
    def data(self):
        return self._response.content

    @property
    def is_json(self):
        return "json" in self._response.headers.get("content-type", "").lower()

    def __getattr__(self, name):
        return getattr(self._response, name)


class _Client(TestClient):
    """FastAPI TestClient adapter accepting Flask-style test kwargs."""

    def __init__(self, application):
        super().__init__(application)
        self.application = application
        self.app = application

    @staticmethod
    def _translate(content_type, environ_base, query_string, kwargs):
        if content_type is not None:
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("Content-Type", content_type)
            kwargs["headers"] = headers
        if query_string is not None:
            kwargs["params"] = query_string
        remote_addr = (environ_base or {}).get("REMOTE_ADDR")
        if remote_addr:
            kwargs["extensions"] = {**kwargs.get("extensions", {}), "client": (remote_addr, 0)}

    def request(self, method, url, *, content_type=None, environ_base=None, query_string=None, **kwargs):
        self._translate(content_type, environ_base, query_string, kwargs)
        extensions = kwargs.pop("extensions", None)
        if extensions and extensions.get("client"):
            with TestClient(self.app, client=extensions["client"]) as scoped:
                return _Response(scoped.request(method, url, **kwargs))
        return _Response(super().request(method, url, **kwargs))

    def open(self, *args, **kwargs):
        if args:
            method = kwargs.pop("method", "GET")
            return self.request(method, args[0], *args[1:], **kwargs)
        return self.request(**kwargs)


def _compat_method(name):
    def method(self, url, *, content_type=None, environ_base=None, query_string=None, **kwargs):
        self._translate(content_type, environ_base, query_string, kwargs)
        if kwargs.get("extensions", {}).get("client"):
            return self.request(name.upper(), url, **kwargs)
        return _Response(getattr(super(_Client, self), name)(url, **kwargs))
    method.__name__ = name
    return method


for _name in ("get", "post", "put", "patch", "delete", "head", "options"):
    setattr(_Client, _name, _compat_method(_name))


@pytest.fixture(scope="session")
def app():
    return _get_full_app()


@pytest.fixture(scope="session")
def core_app():
    return _get_core_app()


@pytest.fixture()
def client(app):
    return _Client(app)


def _reset_database(_application=None):
    from vms.models import db

    db.session.remove()
    db.drop_all()
    db.create_all()
    db.session.remove()


def _clean_runtime_dirs():
    """Remove files produced by a test (video library, thumbnails, engines)."""
    for path in (VIDEO_ROOT, DATA_DIR / "thumbnail", DATA_DIR / "engines", DATA_DIR / "logs"):
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)


@pytest.fixture(autouse=True)
def _fresh_database(request):
    """Give every DB-using test an empty database and a clean media directory."""
    names = set(request.fixturenames)
    needs_db = bool({"app", "client", "core_app", "admin", "regular"} & names)
    if not needs_db:
        yield
        return
    uses_full_app = bool({"app", "client", "admin", "regular"} & names)
    application = _get_full_app() if uses_full_app else _get_core_app()
    _reset_database(application)
    _clean_runtime_dirs()
    try:
        yield
    finally:
        try:
            from vms.models import db

            db.session.remove()
        except Exception:  # pragma: no cover
            pass
        _reset_database(application)
        _clean_runtime_dirs()


# ---------------------------------------------------------------------------
# Auth helpers / fixtures
# ---------------------------------------------------------------------------
def auth_headers(token):
    return {"Authorization": "Bearer " + token}


@pytest.fixture()
def auth():
    return auth_headers


def _json(response):
    try:
        return response.get_json()
    except Exception:  # pragma: no cover
        return None


def install_admin(client, setup_token_value=SETUP_TOKEN, username="admin", password="adminpass123"):
    """Create the first admin through POST /user (install flow) and log in.

    Returns a dict with token/headers/id/username/password.
    """
    response = client.post(
        "/user",
        json={
            "install": True,
            "setup_token": setup_token_value,
            "username": username,
            "password": password,
        },
    )
    body = _json(response)
    if response.status_code != 200 or not isinstance(body, dict) or body.get("status") != "ok":
        pytest.fail("admin install failed: HTTP %s %r" % (response.status_code, body))
    data = body.get("data") or {}
    token = data.get("token")
    if not token:
        login = client.post("/login", json={"username": username, "password": password})
        login_body = _json(login)
        token = ((login_body or {}).get("data") or {}).get("token")
    if not token:
        pytest.fail("admin install did not return a token: %r" % (body,))
    return {
        "id": data.get("id"),
        "username": data.get("username", username),
        "password": password,
        "token": token,
        "headers": auth_headers(token),
    }


def create_user(client, admin, username, password="userpass123", admin_role=False):
    """Create a user via the admin API and return its login dict."""
    response = client.post(
        "/user",
        json={"username": username, "password": password, "admin": admin_role},
        headers=admin["headers"],
    )
    body = _json(response)
    if response.status_code not in (200, 201) or not isinstance(body, dict) or body.get("status") != "ok":
        pytest.fail("user creation failed: HTTP %s %r" % (response.status_code, body))
    login = client.post("/login", json={"username": username, "password": password})
    login_body = _json(login)
    if login.status_code != 200 or not isinstance(login_body, dict) or login_body.get("status") != "ok":
        pytest.fail("user login failed: HTTP %s %r" % (login.status_code, login_body))
    data = login_body.get("data") or {}
    return {
        "id": data.get("id"),
        "username": data.get("username", username),
        "password": password,
        "token": data.get("token"),
        "headers": auth_headers(data.get("token") or ""),
    }


@pytest.fixture()
def admin(client):
    return install_admin(client)


@pytest.fixture()
def regular(client, admin):
    return create_user(client, admin, "viewer", password="viewerpass123", admin_role=False)
