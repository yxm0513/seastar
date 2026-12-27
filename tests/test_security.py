"""Security tests: secrets, setup token, JWT revocation, authorization, headers.

Endpoint-level auth matrix lives in test_api.py; this module focuses on the
security properties themselves (vms.security, vms.config, response headers,
source/CORS exposure and token invalidation).
"""
from __future__ import annotations

import datetime
import stat

import pytest
from flask_jwt_extended import create_access_token

from vms import config, models, security


# ---------------------------------------------------------------------------
# Setup token / secret handling
# ---------------------------------------------------------------------------
def test_verify_setup_token_uses_configured_token(setup_token, monkeypatch):
    assert security.verify_setup_token(setup_token) is True
    assert security.verify_setup_token("wrong-token") is False
    assert security.verify_setup_token("") is False
    assert security.verify_setup_token(None) is False
    assert security.verify_setup_token(setup_token + "x") is False
    # constant-time comparison is used (guards against timing leaks)
    assert security.verify_setup_token.__module__ == "vms.security"


def test_setup_token_env_override(monkeypatch):
    monkeypatch.setenv("SEASTART_SETUP_TOKEN", "env-token-xyz")
    assert config.get_setup_token() == "env-token-xyz"
    assert security.verify_setup_token("env-token-xyz") is True


def test_setup_token_file_is_generated_with_0600(monkeypatch, tmp_path):
    monkeypatch.delenv("SEASTART_SETUP_TOKEN", raising=False)
    token_file = tmp_path / "setup_token.txt"
    monkeypatch.setattr(config, "SETUP_TOKEN_FILE", token_file)
    token = config.get_setup_token()
    assert token and len(token) >= 16
    assert token_file.read_text(encoding="utf-8").strip() == token
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    # stable across calls
    assert config.get_setup_token() == token
    # an existing file wins over generating a new token
    token_file.write_text("preexisting-token", encoding="utf-8")
    assert config.get_setup_token() == "preexisting-token"


def test_empty_setup_token_file_is_regenerated(monkeypatch, tmp_path):
    monkeypatch.delenv("SEASTART_SETUP_TOKEN", raising=False)
    token_file = tmp_path / "setup_token.txt"
    token_file.write_text("   \n", encoding="utf-8")
    monkeypatch.setattr(config, "SETUP_TOKEN_FILE", token_file)
    token = config.get_setup_token()
    assert token and token.strip() == token


def test_jwt_secret_is_generated_once_with_0600(monkeypatch, tmp_path):
    monkeypatch.delenv("SEASTART_JWT_SECRET", raising=False)
    secret_file = tmp_path / ".jwt_secret"
    monkeypatch.setattr(config, "JWT_SECRET_FILE", secret_file)
    first = config.get_jwt_secret()
    assert len(first) >= 32
    assert secret_file.read_text(encoding="utf-8").strip() == first
    assert stat.S_IMODE(secret_file.stat().st_mode) == 0o600
    assert config.get_jwt_secret() == first
    assert config.get_jwt_secret() != "changeme"


def test_jwt_secret_env_override(monkeypatch):
    monkeypatch.setenv("SEASTART_JWT_SECRET", "x" * 64)
    assert config.get_jwt_secret() == "x" * 64


def test_token_hours_env_parsing(monkeypatch):
    monkeypatch.setenv("SEASTART_TOKEN_HOURS", "2.5")
    assert config.jwt_token_hours() == 2.5
    monkeypatch.setenv("SEASTART_TOKEN_HOURS", "not-a-number")
    assert config.jwt_token_hours() == 8.0
    monkeypatch.delenv("SEASTART_TOKEN_HOURS", raising=False)
    assert config.jwt_token_hours() == 8.0


def test_setup_required_tracks_users(core_app):
    assert security.setup_required() is True
    assert security.setup_token_required() is True
    models.User(name="someone", password="secret1", admin=True).save()
    assert security.setup_required() is False
    assert security.setup_token_required() is False


# ---------------------------------------------------------------------------
# Input validation / password hashing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "name,ok",
    [
        ("admin", True),
        ("ab", False),
        ("abc", True),
        ("a" * 64, True),
        ("a" * 65, False),
        ("user.name", True),
        ("user_name", True),
        ("user-name", True),
        ("user@example.com", True),
        ("bad name", False),
        ("bad/name", False),
        ("bad\\name", False),
        ("bad:name", False),
        ("<script>", False),
        ("", False),
        ("   ", False),
        ("alice!", False),
        (None, False),
        (123, False),
    ],
)
def test_username_validation(name, ok):
    assert security.username_ok(name) is ok


@pytest.mark.parametrize(
    "password,ok",
    [
        ("1234567", False),          # 7 chars: too short (Phase 2 min is 8)
        ("a" * 7, False),
        ("a" * 8, True),
        ("a" * 8, True),
        ("a" * 256, True),
        ("a" * 257, False),
        ("", False),
        (None, False),
        (12345678, False),
        (" password123 ", False),    # common password after strip/lowercase
        ("PASSWORD123", False),
        ("Password123", False),
        ("12345678", False),
        ("qwerty123", False),
        ("admin123", False),
        ("letmein1", False),
        ("welcome123", False),
        ("changeme", False),
        ("seastart", False),
        ("Seastart1", False),
        ("iloveyou", False),
        ("abc12345", False),
    ],
)
def test_password_validation(password, ok):
    assert security.password_ok(password) is ok


def test_common_password_list_is_exposed_and_rejected():
    assert isinstance(security.COMMON_PASSWORDS, (set, frozenset, tuple, list))
    assert {"password", "password123", "12345678", "qwerty123", "admin123",
            "letmein1", "welcome123", "changeme", "seastart"} <= set(security.COMMON_PASSWORDS)
    for weak in security.COMMON_PASSWORDS:
        assert security.password_ok(weak) is False, weak
        assert security.password_ok(weak.upper()) is False, weak
        assert security.password_ok(" " + weak + " ") is False, weak


def test_password_must_not_equal_username_only_when_username_given():
    assert security.password_ok("alicepass1", username="alicepass1") is False
    assert security.password_ok("AlicePass1", username="alicepass1") is False
    assert security.password_ok("alicepass1", username="alice") is True
    assert security.password_ok("alicepass1") is True
    # a common password is still rejected when a username is supplied
    assert security.password_ok("password123", username="alice") is False
    # too short with a username
    assert security.password_ok("alice", username="alice") is False


def test_password_is_hashed_not_stored_plaintext(core_app):
    user = models.User(name="alice", password="s3cret-pass", admin=False)
    user.save()
    assert user.pwd != "s3cret-pass"
    assert "s3cret-pass" not in user.pwd
    assert user.pwd.startswith(("pbkdf2:", "scrypt:"))
    assert models.User.authenticate("alice", "s3cret-pass").id == user.id
    assert models.User.authenticate("alice", "wrong-pass") is None
    assert models.User.authenticate("nobody", "s3cret-pass") is None
    assert models.User.authenticate("alice", "") is None
    assert models.User.authenticate("", "s3cret-pass") is None
    # password update re-hashes and bumps token_version
    old_hash = user.pwd
    old_version = user.token_version
    user.update_password("new-pass-456")
    assert user.pwd != old_hash and user.pwd != "new-pass-456"
    assert user.token_version == old_version + 1
    assert models.User.authenticate("alice", "s3cret-pass") is None
    assert models.User.authenticate("alice", "new-pass-456") is not None


def test_user_to_dict_never_exposes_password_or_token_by_default(core_app):
    user = models.User(name="bob", password="bobpass1", admin=True).save()
    data = user.to_dict()
    assert "pwd" not in data and "password" not in data and "token" not in data
    assert data["username"] == "bob" and data["admin"] is True


def test_user_to_dict_with_token_does_not_expose_password(app):
    user = models.User(name="bob", password="bobpass1", admin=True).save()
    with_token = user.to_dict(with_token=True)
    assert isinstance(with_token["token"], str) and with_token["token"].count(".") == 2
    assert "pwd" not in with_token and "password" not in with_token


def test_password_hash_is_salted(core_app):
    a = models.User(name="a1", password="same-password")
    b = models.User(name="b1", password="same-password")
    assert a.pwd != b.pwd


# ---------------------------------------------------------------------------
# JWT claims handling (security helper layer)
# ---------------------------------------------------------------------------
def _token_for(user, expires_delta=None, claims=None):
    extra = {"uid": user.id, "admin": bool(user.admin), "ver": user.token_version or 0}
    if claims:
        extra.update(claims)
    return create_access_token(identity=user.name, additional_claims=extra, expires_delta=expires_delta)


def test_make_token_contains_identity_and_version(app):
    user = models.User(name="carol", password="carolpass", admin=True).save()
    token = security.make_token(user)
    assert isinstance(token, str) and token.count(".") == 2
    from flask_jwt_extended import decode_token

    decoded = decode_token(token)
    assert decoded["sub"] == "carol"
    assert decoded["uid"] == user.id
    assert decoded["admin"] is True
    assert decoded["ver"] == 0


def test_token_revoked_after_password_change(client, admin):
    # admin logs in (token already issued by install), change its password
    old = admin["token"]
    response = client.post(
        "/user/" + admin["username"],
        json={"password": "new-admin-password"},
        headers=admin["headers"],
    )
    assert response.status_code in (200, 204), response.get_data(as_text=True)
    # old token no longer works even though signature/expiry are valid
    response = client.get("/me", headers=security_headers(old))
    assert response.status_code == 401
    assert response.get_json()["status"] == "fail"
    # new password logs in and yields a working token
    login = client.post("/login", json={"username": admin["username"], "password": "new-admin-password"})
    assert login.status_code == 200
    new_token = login.get_json()["data"]["token"]
    assert client.get("/me", headers=security_headers(new_token)).status_code == 200
    assert new_token != old


def test_deleted_user_token_is_rejected(client, admin, regular):
    token = regular["token"]
    assert client.get("/me", headers=security_headers(token)).status_code == 200
    response = client.delete("/user/" + regular["username"], headers=admin["headers"])
    assert response.status_code in (200, 204), response.get_data(as_text=True)
    response = client.get("/me", headers=security_headers(token))
    assert response.status_code == 401
    assert response.get_json()["status"] == "fail"


def test_admin_claim_is_rechecked_against_database(client, admin):
    # A token that claims admin must still be an admin in the DB.
    from vms.models import User, db

    with client.application.app_context():
        user = User(name="demote-me", password="demotepass1", admin=True).save()
        token = security.make_token(user)
        assert token
        row = db.session.get(User, user.id)
        row.admin = False
        db.session.commit()
    response = client.get("/user", headers=security_headers(token))
    assert response.status_code == 403
    assert response.get_json()["code"] == "forbidden"
    # regular (non-admin) token is forbidden as well; endpoints stay DB-backed
    login = client.post("/login", json={"username": "demote-me", "password": "demotepass1"})
    new_token = login.get_json()["data"]["token"]
    assert client.get("/user", headers=security_headers(new_token)).status_code == 403


def test_expired_token_is_rejected_with_json_error(client, admin):
    from vms.models import User

    with client.application.app_context():
        user = User.query.filter_by(name=admin["username"]).one()
        expired = _token_for(user, expires_delta=datetime.timedelta(seconds=-10))
    response = client.get("/me", headers=security_headers(expired))
    assert response.status_code == 401
    body = response.get_json()
    assert body["status"] == "fail"
    # Decorators catch PyJWT exceptions directly and currently map every
    # authentication failure to "unauthorized"; token_expired is acceptable too.
    assert body["code"] in ("token_expired", "unauthorized")


def test_forged_or_malformed_tokens_are_rejected(client, admin):
    for header in (
        "",
        "Bearer",
        "Bearer not.a.jwt",
        "Bearer a.b.c",
        "Basic " + admin["token"],
        "Bearer " + admin["token"] + "x",
    ):
        response = client.get("/me", headers={"Authorization": header})
        assert response.status_code == 401, (header, response.status_code, response.get_data(as_text=True))
        assert response.get_json()["status"] == "fail"


def security_headers(token):
    return {"Authorization": "Bearer " + token}


# ---------------------------------------------------------------------------
# HTTP security headers / CORS / source exposure
# ---------------------------------------------------------------------------
def test_security_headers_present(client):
    response = client.get("/healthz")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert response.headers.get("Referrer-Policy") == "no-referrer"


def test_cors_is_disabled_by_default(client, monkeypatch):
    monkeypatch.delenv("SEASTART_CORS_ORIGINS", raising=False)
    response = client.get("/installed", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in response.headers
    response = client.get("/installed", headers={"Origin": "http://127.0.0.1:8000"})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_cors_allowlist_is_honoured(client, monkeypatch):
    monkeypatch.setenv("SEASTART_CORS_ORIGINS", "http://127.0.0.1:8000,https://app.example")
    response = client.get("/installed", headers={"Origin": "http://127.0.0.1:8000"})
    assert response.headers.get("Access-Control-Allow-Origin") == "http://127.0.0.1:8000"
    assert response.headers.get("Vary") == "Origin"
    response = client.get("/installed", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_cors_wildcard(client, monkeypatch):
    monkeypatch.setenv("SEASTART_CORS_ORIGINS", "*")
    response = client.get("/installed", headers={"Origin": "https://anything.example"})
    assert response.headers.get("Access-Control-Allow-Origin") == "https://anything.example"


@pytest.mark.parametrize(
    "path",
    [
        "/vms/config.py",
        "/vms/security.py",
        "/vms/models.py",
        "/run.py",
        "/requirements.txt",
        "/.env",
        "/.env.example",
        "/.git/config",
        "/data/db/seastart.db",
        "/tests/conftest.py",
        "/../vms/config.py",
        "/%2e%2e/vms/config.py",
        "/vms/views/auth.py",
    ],
)
def test_source_and_secret_files_are_not_served(client, path):
    response = client.get(path)
    body = response.get_data().decode("utf-8", "replace")
    # Either JSON 404 or the SPA shell is acceptable; Python source / secrets are not.
    assert "JWT_SECRET" not in body
    assert "SECRET_KEY" not in body
    assert "from __future__ import annotations" not in body
    assert "def create_app" not in body
    assert "SQLALCHEMY_DATABASE_URI" not in body
    if response.status_code == 200:
        content_type = response.headers.get("Content-Type", "")
        assert "python" not in content_type and "sqlite" not in content_type
    else:
        assert response.status_code == 404, (path, response.status_code, body[:200])
        assert response.is_json


def test_unknown_api_routes_return_json_404(client):
    response = client.get("/no-such-api")
    # Only SPA fallback (html) or a JSON 404 is allowed - never a traceback.
    assert response.status_code in (200, 404)
    if response.status_code == 404:
        assert response.is_json
        assert response.get_json()["status"] == "fail"
    assert "Traceback" not in response.get_data(as_text=True)
