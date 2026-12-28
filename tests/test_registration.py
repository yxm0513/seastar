"""Self-service registration tests (security.registration_enabled gate)."""
from __future__ import annotations

from helpers import audit_rows


def _h(token_or_user):
    token = token_or_user["token"] if isinstance(token_or_user, dict) else token_or_user
    return {"Authorization": "Bearer " + token}


def _finish(client, admin):
    r = client.post("/finish", headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)


def _enable_registration(client, admin):
    r = client.put(
        "/settings",
        json={"revision": 0, "values": {"security.registration_enabled": True}},
        headers=_h(admin),
    )
    assert r.status_code == 200, r.get_data(as_text=True)


def test_registration_blocked_before_install(client):
    r = client.post("/register", json={"username": "newuser", "password": "ValidPass9"})
    assert r.status_code == 409
    assert r.get_json()["code"] == "setup_required"


def test_registration_disabled_by_default(client, admin):
    _finish(client, admin)
    info = client.get("/installed").get_json()
    assert info["installed"] is True and info["registration_enabled"] is False
    r = client.post("/register", json={"username": "newuser", "password": "ValidPass9"})
    assert r.status_code == 403
    assert r.get_json()["code"] == "registration_disabled"


def test_registration_enabled_creates_regular_user(client, admin):
    _finish(client, admin)
    _enable_registration(client, admin)
    assert client.get("/installed").get_json()["registration_enabled"] is True

    r = client.post(
        "/register",
        json={"username": "newuser", "password": "ValidPass9", "admin": True},
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["username"] == "newuser"
    assert data["admin"] is False
    assert data["token"]

    me = client.get("/me", headers=_h(data["token"])).get_json()
    assert me["data"]["name"] == "newuser" and me["data"]["admin"] is False
    # Regular users cannot access admin-only endpoints.
    assert client.get("/settings", headers=_h(data["token"])).status_code == 403
    # The new account can log in with the same password.
    login = client.post("/login", json={"username": "newuser", "password": "ValidPass9"})
    assert login.status_code == 200
    rows = audit_rows(client.application, "auth.register")
    assert any(row["target"] == "newuser" for row in rows)


def test_registration_validation_and_duplicate(client, admin):
    _finish(client, admin)
    _enable_registration(client, admin)

    for payload in (
        {"username": "ab", "password": "ValidPass9"},
        {"username": "newuser", "password": "short1"},
        {"username": "newuser", "password": "password123"},
        {"username": "newuser", "password": "newuser"},
        {"username": "bad name", "password": "ValidPass9"},
    ):
        r = client.post("/register", json=payload)
        assert r.status_code == 422, (payload, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["code"] == "validation_error"

    r = client.post("/register", json={"username": "newuser", "password": "ValidPass9"})
    assert r.status_code == 200
    dup = client.post("/register", json={"username": "newuser", "password": "OtherPass9"})
    assert dup.status_code == 409
    assert dup.get_json()["code"] == "already_exists"
