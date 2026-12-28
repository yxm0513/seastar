"""API contract tests: setup/auth/users, settings, ffserver control, scans, stats, SPA routing."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from helpers import (
    audit_rows,
    db_count,
    get_row,
    governance_snapshot,
    make_instance,
    make_rtsp,
    make_scan,
    set_heartbeat,
)
from vms import config, models, settings

SETUP_TOKEN = "test-setup-token-0123456789"
ADMIN_PASSWORD = "adminpass123"


def _h(token_or_user):
    token = token_or_user["token"] if isinstance(token_or_user, dict) else token_or_user
    return {"Authorization": "Bearer " + token}


def _server_item(client, admin, instance_id):
    r = client.get("/ffservers", headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)
    for item in r.get_json()["items"]:
        if item["id"] == instance_id:
            return item
    return None


def _action(client, admin, action, targets, **extra):
    body = {"action": action, "targets": targets}
    body.update(extra)
    return client.post("/ffservers/actions", json=body, headers=_h(admin))


# ===========================================================================
# First-run setup, login, session
# ===========================================================================
def test_installed_is_public_before_setup(client):
    r = client.get("/installed")
    assert r.status_code == 200
    assert r.is_json
    body = r.get_json()
    assert body == {
        "status": "ok",
        "installed": False,
        "setup_required": True,
        "setup_token_required": True,
        "registration_enabled": False,
    }


def test_healthz_is_public(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok"}


def test_install_requires_valid_setup_token(client):
    for bad_body in (
        {"install": True, "username": "admin", "password": ADMIN_PASSWORD},
        {"install": True, "setup_token": "", "username": "admin", "password": ADMIN_PASSWORD},
        {"install": True, "setup_token": "wrong-token", "username": "admin", "password": ADMIN_PASSWORD},
        {"install": True, "setup_token": SETUP_TOKEN + "x", "username": "admin", "password": ADMIN_PASSWORD},
        {"install": True, "setup_token": None, "username": "admin", "password": ADMIN_PASSWORD},
    ):
        r = client.post("/user", json=bad_body)
        assert r.status_code == 403, (bad_body, r.status_code, r.get_data(as_text=True))
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "invalid_setup_token"
    assert db_count(client.application, models.User) == 0
    # failed attempts do not consume the token
    assert client.get("/installed").get_json()["setup_required"] is True


def test_install_validates_username_and_password(client):
    r = client.post(
        "/user",
        json={"install": True, "setup_token": SETUP_TOKEN, "username": "ab", "password": "123"},
    )
    assert r.status_code == 422
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "validation_error"
    fields = {e["field"] for e in body["errors"]}
    assert fields == {"username", "password"}
    assert body["data"]["errors"] == body["errors"]
    assert db_count(client.application, models.User) == 0

    r = client.post(
        "/user",
        json={"install": True, "setup_token": SETUP_TOKEN, "username": "admin", "password": "123"},
    )
    assert r.status_code == 422
    assert {e["field"] for e in r.get_json()["errors"]} == {"password"}

    # invalid JSON body
    r = client.post("/user", data="not json", content_type="application/json")
    assert r.status_code == 400
    assert r.get_json()["code"] == "invalid_request"


def test_install_creates_first_admin_and_returns_working_token(client):
    r = client.post(
        "/user",
        json={"install": True, "setup_token": SETUP_TOKEN, "username": "admin", "password": ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["id"] == 1
    assert data["username"] == "admin" and data["name"] == "admin"
    assert data["admin"] is True
    assert isinstance(data["token"], str) and data["token"].count(".") == 2
    assert "pwd" not in data

    # token works; /me does not leak the hash or re-issue tokens
    me = client.get("/me", headers=_h(data["token"]))
    assert me.status_code == 200
    me_data = me.get_json()["data"]
    assert me_data["username"] == "admin" and me_data["admin"] is True
    assert "pwd" not in me_data and "token" not in me_data

    # setup is no longer required; install flag is not usable any more
    installed = client.get("/installed").get_json()
    assert installed["setup_required"] is False
    assert installed["setup_token_required"] is False
    assert installed["installed"] is False
    r = client.post(
        "/user",
        json={"install": True, "setup_token": SETUP_TOKEN, "username": "admin2", "password": "adminpass456"},
    )
    assert r.status_code == 409 and r.get_json()["code"] == "already_installed"
    assert db_count(client.application, models.User) == 1

    # without install, anonymous creation is rejected
    r = client.post("/user", json={"username": "sneaky", "password": "sneaky123"})
    assert r.status_code == 401
    assert db_count(client.application, models.User) == 1


def test_init_admin_public_during_setup(client):
    # public while setup is required (no users yet)
    r = client.get("/init_admin")
    assert r.status_code == 200
    assert r.get_json()["data"] == {"setup_required": True, "admin_exists": False}


def test_init_admin_is_admin_only_after_setup(client, admin, regular):
    # once installed it requires an admin token
    r = client.get("/init_admin")
    assert r.status_code == 401
    r = client.get("/init_admin", headers=_h(regular))
    assert r.status_code == 403
    r = client.get("/init_admin", headers=_h(admin))
    assert r.status_code == 200
    data = r.get_json()["data"]
    assert data["username"] == "admin" and data["admin"] is True
    assert data["setup_required"] is False and data["admin_exists"] is True
    assert "pwd" not in data and "token" not in data


def test_login_logout_me(client, admin):
    r = client.post("/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["username"] == "admin" and data["admin"] is True
    assert data["id"] == admin["id"] and data["token"]
    assert "pwd" not in data

    # legacy "name" key accepted as username
    r = client.post("/login", json={"name": "admin", "password": ADMIN_PASSWORD})
    assert r.status_code == 200

    for bad in (
        {"username": "admin", "password": "wrong-password"},
        {"username": "nobody", "password": ADMIN_PASSWORD},
        {"username": "admin", "password": ""},
        {"username": "", "password": ADMIN_PASSWORD},
        {"username": "admin"},
        {"password": ADMIN_PASSWORD},
    ):
        r = client.post("/login", json=bad)
        assert r.status_code == 401, (bad, r.status_code)
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "invalid_credentials"
    r = client.post("/login", data="nope", content_type="application/json")
    assert r.status_code == 400
    assert r.get_json()["code"] == "invalid_request"
    r = client.post("/login")
    assert r.status_code == 400

    # logout without a bearer token is a 200 no-op (nothing to revoke); token
    # revocation with a bearer is covered in test_auth_phase2.py
    r = client.post("/logout")
    assert r.status_code == 200 and r.get_json()["status"] == "ok"
    assert client.get("/me", headers=_h(admin)).status_code == 200
    # /me without token
    r = client.get("/me")
    assert r.status_code == 401 and r.get_json()["status"] == "fail"


def test_finish_requires_admin_and_sets_installed(client, admin, regular):
    assert client.get("/installed").get_json()["installed"] is False
    r = client.post("/finish", headers=_h(regular))
    assert r.status_code == 403
    r = client.post("/finish")
    assert r.status_code == 401
    r = client.post("/finish", headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok" and r.get_json()["installed"] is True
    assert client.get("/installed").get_json()["installed"] is True
    # idempotent
    assert client.post("/finish", headers=_h(admin)).status_code == 200
    # sysinfo reports it
    r = client.get("/sysinfo", headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json()["config"]["installed"] == "OK"


def test_sysinfo_get_and_post_mapping(client, admin, regular):
    r = client.get("/sysinfo", headers=_h(admin))
    assert r.status_code == 200
    cfg = r.get_json()["config"]
    assert cfg["installed"] == ""
    assert cfg["ip_address"] == "127.0.0.1"
    assert cfg["ff_port"] == 9100
    assert client.get("/sysinfo", headers=_h(regular)).status_code == 403
    assert client.get("/sysinfo").status_code == 401

    client.post("/finish", headers=_h(admin))
    r = client.post(
        "/sysinfo",
        json={"ip_address": "10.0.0.9", "ff_port": 9200, "installed": "NO"},
        headers=_h(admin),
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["config"]["ip_address"] == "10.0.0.9"
    assert body["config"]["ff_port"] == 9200
    assert body["config"]["installed"] == "OK"   # "installed" is ignored on POST
    assert body["data"] == body["config"]
    # values are persisted in the real settings store
    bundle = client.get("/settings", headers=_h(admin)).get_json()
    assert bundle["values"]["network.public_ip"] == "10.0.0.9"
    assert bundle["values"]["network.rtsp_port_start"] == 9200
    assert bundle["revision"] == 1

    # validation errors are surfaced as 422 with field errors
    r = client.post("/sysinfo", json={"ip_address": "http://bad/value"}, headers=_h(admin))
    assert r.status_code == 422
    assert any(e["field"] == "network.public_ip" for e in r.get_json()["errors"])
    r = client.post("/sysinfo", json={"ff_port": 80}, headers=_h(admin))
    assert r.status_code == 422
    assert any(e["field"] == "network.rtsp_port_start" for e in r.get_json()["errors"])
    # empty patch is a no-op returning current config
    r = client.post("/sysinfo", json={}, headers=_h(admin))
    assert r.status_code == 200
    # non-admin / anonymous
    assert client.post("/sysinfo", json={"ip_address": "1.2.3.4"}, headers=_h(regular)).status_code == 403
    assert client.post("/sysinfo", json={"ip_address": "1.2.3.4"}).status_code == 401
    # malformed body
    r = client.post("/sysinfo", data="xx", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400


# ===========================================================================
# User management
# ===========================================================================
def test_user_list_create_validation(client, admin, regular):
    r = client.get("/user", headers=_h(admin))
    assert r.status_code == 200
    users = r.get_json()["data"]
    assert [u["username"] for u in users] == ["admin", "viewer"]
    for user in users:
        assert "pwd" not in user and "password" not in user and "token" not in user

    # create a regular user and an admin user
    r = client.post("/user", json={"username": "editor", "password": "editorpass1"}, headers=_h(admin))
    assert r.status_code == 200
    body = r.get_json()
    assert body["data"]["username"] == "editor" and body["data"]["admin"] is False
    assert "pwd" not in body["data"]
    r = client.post(
        "/user",
        json={"username": "admin2", "password": "admin2pass", "admin": True},
        headers=_h(admin),
    )
    assert r.status_code == 200 and r.get_json()["data"]["admin"] is True

    # duplicate
    r = client.post("/user", json={"username": "editor", "password": "whatever1"}, headers=_h(admin))
    assert r.status_code == 409 and r.get_json()["code"] == "already_exists"
    # validation
    r = client.post("/user", json={"username": "x", "password": "123"}, headers=_h(admin))
    assert r.status_code == 422
    assert {e["field"] for e in r.get_json()["errors"]} == {"username", "password"}
    r = client.post(
        "/user", json={"username": "okname", "password": "okpass123", "admin": "yes"}, headers=_h(admin)
    )
    assert r.status_code == 422
    assert {e["field"] for e in r.get_json()["errors"]} == {"admin"}
    r = client.post("/user", data="nope", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400
    # non-admin and anonymous cannot create users
    r = client.post("/user", json={"username": "sneaky", "password": "sneaky123"}, headers=_h(regular))
    assert r.status_code == 403
    r = client.post("/user", json={"username": "sneaky", "password": "sneaky123"})
    assert r.status_code == 401

    # new users can log in; admin flag reflected
    login = client.post("/login", json={"username": "editor", "password": "editorpass1"})
    assert login.status_code == 200
    assert login.get_json()["data"]["admin"] is False
    login = client.post("/login", json={"username": "admin2", "password": "admin2pass"})
    assert login.status_code == 200
    assert login.get_json()["data"]["admin"] is True
    # no authentication path grants admin implicitly
    r = client.post("/login", json={"username": "editor", "password": "editorpass1"}, headers=_h(admin))
    assert r.get_json()["data"]["admin"] is False


def test_password_change_revokes_tokens_and_requires_admin(client, admin, regular):
    old_token = regular["token"]
    assert client.get("/me", headers=_h(old_token)).status_code == 200
    # non-admin cannot change passwords (even their own)
    r = client.post(
        "/user/" + regular["username"],
        json={"password": "newpass123"},
        headers=_h(old_token),
    )
    assert r.status_code == 403
    # anonymous cannot
    r = client.post("/user/" + regular["username"], json={"password": "newpass123"})
    assert r.status_code == 401
    # validation
    r = client.post("/user/" + regular["username"], json={"password": "123"}, headers=_h(admin))
    assert r.status_code == 422
    assert {e["field"] for e in r.get_json()["errors"]} == {"password"}
    # missing user
    r = client.post("/user/ghost", json={"password": "newpass123"}, headers=_h(admin))
    assert r.status_code == 404
    # admin resets the password: old token immediately invalid
    r = client.post("/user/" + regular["username"], json={"password": "newpass123"}, headers=_h(admin))
    assert r.status_code == 200
    r = client.get("/me", headers=_h(old_token))
    assert r.status_code == 401
    assert client.post("/login", json={"username": "viewer", "password": "viewerpass123"}).status_code == 401
    login = client.post("/login", json={"username": "viewer", "password": "newpass123"})
    assert login.status_code == 200
    new_token = login.get_json()["data"]["token"]
    assert client.get("/me", headers=_h(new_token)).status_code == 200


def test_delete_user_guards_and_token_invalidations(client, admin, regular):
    # self-delete is refused
    r = client.delete("/user/" + admin["username"], headers=_h(admin))
    assert r.status_code == 409 and r.get_json()["code"] == "cannot_delete_self"
    assert db_count(client.application, models.User) == 2
    # non-admin cannot delete
    r = client.delete("/user/admin", headers=_h(regular))
    assert r.status_code == 403
    # anonymous cannot delete
    assert client.delete("/user/admin").status_code == 401
    # missing user
    assert client.delete("/user/ghost", headers=_h(admin)).status_code == 404
    # delete the viewer; its token stops working immediately
    r = client.delete("/user/viewer", headers=_h(admin))
    assert r.status_code == 200 and r.get_json()["status"] == "ok"
    r = client.get("/me", headers=_h(regular["token"]))
    assert r.status_code == 401
    assert db_count(client.application, models.User) == 1
    r = client.delete("/user/viewer", headers=_h(admin))
    assert r.status_code == 404


def test_deleting_markdown_author_detaches_authorship(client, admin):
    r = client.post(
        "/user",
        json={"username": "author", "password": "authorpass1", "admin": True},
        headers=_h(admin),
    )
    assert r.status_code == 200
    login = client.post("/login", json={"username": "author", "password": "authorpass1"})
    author_token = login.get_json()["data"]["token"]
    r = client.post("/md/notes", json={"content": "# notes"}, headers=_h(author_token))
    assert r.status_code == 200
    r = client.get("/md/notes", headers=_h(admin))
    assert r.get_json()["data"]["created_user"] == "author"
    r = client.delete("/user/author", headers=_h(admin))
    assert r.status_code == 200
    r = client.get("/md/notes", headers=_h(admin))
    assert r.status_code == 200
    data = r.get_json()["data"]
    assert data["content"] == "# notes"
    assert data["created_user"] == "" and data["updated_user"] == ""
    # the deleted author's token is rejected
    assert client.get("/me", headers=_h(author_token)).status_code == 401


# ===========================================================================
# Auth matrix
# ===========================================================================
PROTECTED_GET = [
    "/me", "/user", "/sysinfo", "/init_admin", "/rtsps", "/rtsps/1", "/md5/abc",
    "/rtsp/1", "/tags", "/tag/alpha", "/search", "/video/1", "/thumbnail/x.png",
    "/stats", "/ffservers", "/settings", "/scans", "/scans/active", "/scans/1",
    "/scan/1", "/mds", "/md/page",
]

PROTECTED_MUTATIONS = [
    ("POST", "/finish", {}),
    ("POST", "/user", {"username": "x", "password": "y"}),
    ("POST", "/sysinfo", {"ip_address": "10.0.0.1"}),
    ("POST", "/user/admin", {"password": "newpass123"}),
    ("DELETE", "/user/admin", None),
    ("PUT", "/settings", {"values": {"ffserver.max_instances": 3}}),
    ("POST", "/ffservers/actions", {"action": "stop", "targets": [1]}),
    ("DELETE", "/ffservers/1", None),
    ("POST", "/scans/start", {}),
    ("POST", "/scans/stop", {}),
    ("POST", "/action", {"event_id": 2}),
    ("PUT", "/rtsps", {"ids": [1], "form": {"tags": "x"}}),
    ("POST", "/rtsps", {"ids": [1]}),
    ("PUT", "/rtsp/1", {"tags": "x"}),
    ("DELETE", "/rtsp/1", None),
    ("POST", "/md/page", {"content": "x"}),
    ("DELETE", "/md/page", None),
]


def _request(client, method, path, body=None, headers=None):
    kwargs = {"headers": headers or {}}
    if body is not None:
        kwargs["json"] = body
    return client.open(path, method=method, **kwargs)


def test_every_protected_route_requires_jwt(client, admin, regular):
    # after setup: /init_admin is protected too
    for path in PROTECTED_GET:
        r = client.get(path)
        assert r.status_code == 401, (path, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"]
        assert "Traceback" not in r.get_data(as_text=True)
    for method, path, body in PROTECTED_MUTATIONS:
        r = _request(client, method, path, body)
        assert r.status_code == 401, (method, path, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["status"] == "fail"
    # garbage / wrong-scheme tokens are rejected everywhere
    for bad in ("Bearer not.a.jwt", "Bearer", "Basic abc", "Bearer " + admin["token"] + "x"):
        for path in ("/me", "/rtsps", "/settings", "/stats"):
            r = client.get(path, headers={"Authorization": bad})
            assert r.status_code == 401, (bad, path, r.status_code)
    # public routes stay public
    for path in ("/installed", "/healthz"):
        assert client.get(path).status_code == 200
    assert client.post("/logout").status_code == 200
    r = client.get("/ffserver")
    assert r.status_code == 410


def test_non_admin_is_forbidden_from_admin_endpoints(client, admin, regular):
    forbidden_get = ["/user", "/sysinfo", "/settings"]
    forbidden_mutations = [
        ("POST", "/finish", {}),
        ("POST", "/user", {"username": "x", "password": "yyyyyy"}),
        ("POST", "/sysinfo", {"ip_address": "10.0.0.1"}),
        ("POST", "/user/admin", {"password": "newpass123"}),
        ("DELETE", "/user/admin", None),
        ("PUT", "/settings", {"values": {"ffserver.max_instances": 3}}),
        ("POST", "/ffservers/actions", {"action": "stop", "targets": [1]}),
        ("DELETE", "/ffservers/1", None),
        ("POST", "/scans/start", {}),
        ("POST", "/scans/stop", {}),
        ("POST", "/action", {"event_id": 2}),
        ("POST", "/rtsps", {"ids": [1]}),
        ("POST", "/md/page", {"content": "x"}),
        ("DELETE", "/md/page", None),
    ]
    for path in forbidden_get:
        r = client.get(path, headers=_h(regular))
        assert r.status_code == 403, (path, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "forbidden"
    for method, path, body in forbidden_mutations:
        r = _request(client, method, path, body, headers=_h(regular))
        assert r.status_code == 403, (method, path, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["status"] == "fail"
    # nothing was changed by the rejected admin calls
    assert db_count(client.application, models.EngineInstance) == 0
    assert client.get("/installed").get_json()["installed"] is False


def test_non_admin_can_read_and_edit_tags(client, app, admin, regular):
    rid = make_rtsp(app, md5="m1", file="a.mp4", path="/videos", instance_id=None, rtsp="", tags="old")
    allowed = [
        ("GET", "/me", None),
        ("GET", "/rtsps", None),
        ("GET", "/rtsps/1", None),
        ("GET", "/md5/m1", None),
        ("GET", "/rtsp/%d" % rid, None),
        ("GET", "/tags", None),
        ("GET", "/tag/old", None),
        ("GET", "/search", None),
        ("GET", "/stats", None),
        ("GET", "/ffservers", None),
        ("GET", "/scans", None),
        ("GET", "/scans/active", None),
        ("GET", "/mds", None),
        ("GET", "/md/newpage", None),
    ]
    for method, path, body in allowed:
        r = _request(client, method, path, body, headers=_h(regular))
        assert r.status_code == 200, (path, r.status_code, r.get_data(as_text=True)[:200])
    # tag/comment edits are allowed for any authenticated user
    r = client.put("/rtsp/%d" % rid, json={"tags": "new, tag", "comments": "hi"}, headers=_h(regular))
    assert r.status_code == 200
    r = client.get("/rtsp/%d" % rid, headers=_h(regular))
    assert r.get_json()["data"]["tags"] == "new, tag"
    r = client.put("/rtsps", json={"ids": [rid], "form": {"comments": "batch"}}, headers=_h(regular))
    assert r.status_code == 200
    assert client.get("/rtsp/%d" % rid, headers=_h(regular)).get_json()["data"]["comments"] == "batch"
    # video deletion is admin-only even for their own record
    assert client.delete("/rtsp/%d" % rid, headers=_h(regular)).status_code == 403


# ===========================================================================
# Settings API
# ===========================================================================
def test_settings_get_is_admin_only_and_has_full_bundle(client, admin, regular):
    assert client.get("/settings", headers=_h(regular)).status_code == 403
    assert client.get("/settings").status_code == 401
    r = client.get("/settings", headers=_h(admin))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["values"] == settings.get_defaults()
    assert body["defaults"] == settings.get_defaults()
    assert body["groups"] == ["network", "ffserver", "storage", "scan", "upload", "alerts", "governance", "security"]
    assert body["revision"] == 0
    assert isinstance(body["schema"], list) and len(body["schema"]) == len(settings.FIELDS)
    schema = {f["key"]: f for f in body["schema"]}
    assert schema["ffserver.max_active_streams"]["default"] == 12
    assert schema["ffserver.max_active_streams"]["type"] == "int"
    assert schema["governance.mode"]["options"] == ["observe", "manual", "auto"]
    assert schema["network.public_ip"]["group"] == "network"
    # Phase-2 scan/upload groups are exposed with defaults/types in the schema
    for key, default, typ in (
        ("scan.auto_enabled", False, "bool"),
        ("scan.interval_seconds", 600, "int"),
        ("scan.on_startup", True, "bool"),
        ("scan.require_root_marker", True, "bool"),
        ("scan.missing_grace_seconds", 3600, "int"),
        ("upload.enabled", True, "bool"),
        ("upload.max_file_size_gb", 20, "int"),
        ("upload.session_retention_hours", 24, "int"),
    ):
        assert schema[key]["default"] == default and type(schema[key]["default"]) is type(default), key
        assert schema[key]["type"] == typ, key
        assert body["values"][key] == default and type(body["values"][key]) is type(default), key
    assert schema["scan.interval_seconds"]["group"] == "scan"
    assert schema["upload.max_file_size_gb"]["group"] == "upload"
    # typed values survive JSON: ints stay ints, floats stay floats, bool stays bool
    assert type(body["values"]["ffserver.max_instances"]) is int
    assert type(body["values"]["network.egress_budget_mbps"]) is float
    assert body["values"]["governance.evict_high_priority"] is False


def test_settings_put_persists_and_bumps_revision(client, app, admin, regular):
    body = {
        "values": {
            "ffserver.max_instances": 4,
            "ffserver.max_active_streams": 3,
            "governance.mode": "manual",
            "network.public_ip": "192.168.5.6",
            "alerts.cpu_warn_pct": 70,
            "alerts.cpu_crit_pct": 85,
        },
        "revision": 0,
    }
    r = client.put("/settings", json=body, headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()
    assert data["status"] == "ok" and data["revision"] == 1
    values = data["values"]
    assert values["ffserver.max_instances"] == 4
    assert values["ffserver.max_active_streams"] == 3
    assert values["governance.mode"] == "manual"
    assert values["network.public_ip"] == "192.168.5.6"
    assert values["alerts.cpu_warn_pct"] == 70 and values["alerts.cpu_crit_pct"] == 85
    assert values["network.rtsp_port_start"] == 9100  # untouched
    # GET reflects the new state
    r = client.get("/settings", headers=_h(admin))
    assert r.get_json()["revision"] == 1
    assert r.get_json()["values"]["ffserver.max_instances"] == 4
    # persisted in site_config under setting.<key>
    with models.db.session_context():
        rows = {row.key: row.value for row in models.SiteConfig.query.all()}
    assert rows["setting.ffserver.max_instances"] == "4"
    assert rows["setting.governance.mode"] == '"manual"'
    # PUT without revision is accepted and bumps revision; partial merge
    r = client.put("/settings", json={"values": {"network.public_ip": "192.168.5.7"}}, headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json()["revision"] == 2
    assert r.get_json()["values"]["ffserver.max_instances"] == 4
    assert r.get_json()["values"]["network.public_ip"] == "192.168.5.7"
    # regular user / anonymous cannot write
    r = client.put("/settings", json={"values": {"ffserver.max_instances": 3}}, headers=_h(regular))
    assert r.status_code == 403
    assert client.put("/settings", json={"values": {"ffserver.max_instances": 3}}).status_code == 401
    # nothing above changed the settings
    assert client.get("/settings", headers=_h(admin)).get_json()["values"]["ffserver.max_instances"] == 4


def test_settings_put_validation_errors(client, admin):
    cases = [
        ({"values": {"ffserver.max_instances": 0}}, "ffserver.max_instances", "invalid_value"),
        ({"values": {"ffserver.max_instances": "abc"}}, "ffserver.max_instances", "invalid_value"),
        ({"values": {"ffserver.no_such": 1}}, "ffserver.no_such", "unknown_setting"),
        ({"values": {"network.public_ip": "http://x"}}, "network.public_ip", "invalid_value"),
        ({"values": {"storage.video_root": "relative"}}, "storage.video_root", "invalid_value"),
        ({"values": {"governance.mode": "auto2"}}, "governance.mode", "invalid_value"),
        ({"values": {"alerts.cpu_warn_pct": 95}}, "alerts.cpu_crit_pct", "must_be_greater"),
        ({"values": {"alerts.capacity_crit_pct": 100}}, "alerts.capacity_crit_pct", "invalid_value"),
        ({"values": {"network.status_port_start": 9101}}, "network.status_port_start", "port_range_overlap"),
        ({"values": {"network.rtsp_port_start": config.BE_PORT, "ffserver.max_instances": 10}},
         "network.rtsp_port_start", "port_conflict"),
    ]
    for payload, field, code in cases:
        r = client.put("/settings", json=payload, headers=_h(admin))
        assert r.status_code == 422, (payload, r.status_code, r.get_data(as_text=True)[:300])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "validation_error"
        assert any(e["field"] == field and e["code"] == code for e in body["errors"]), (
            payload, body["errors"]
        )
        assert body["data"]["errors"] == body["errors"]
    # structural body errors
    for payload in ({"values": {}}, {"values": "nope"}, {}, {"values": None}):
        r = client.put("/settings", json=payload, headers=_h(admin))
        assert r.status_code == 422, (payload, r.status_code)
    r = client.put("/settings", data="xx", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400
    r = client.put("/settings", json={"values": {"ffserver.max_instances": 4}, "revision": "abc"}, headers=_h(admin))
    assert r.status_code == 422
    assert any(e["field"] == "revision" for e in r.get_json()["errors"])
    # no invalid write persisted and revision is still 0
    bundle = client.get("/settings", headers=_h(admin)).get_json()
    assert bundle["revision"] == 0
    assert bundle["values"] == settings.get_defaults()


def test_settings_put_updates_scan_and_upload_groups(client, admin):
    r = client.put(
        "/settings",
        json={"values": {
            "scan.auto_enabled": True,
            "scan.interval_seconds": 60,
            "scan.on_startup": False,
            "scan.missing_grace_seconds": 120,
            "upload.enabled": False,
            "upload.max_file_size_gb": 2,
        }},
        headers=_h(admin),
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    values = r.get_json()["values"]
    assert values["scan.auto_enabled"] is True
    assert values["scan.interval_seconds"] == 60
    assert values["scan.on_startup"] is False
    assert values["scan.missing_grace_seconds"] == 120
    assert values["upload.enabled"] is False
    assert values["upload.max_file_size_gb"] == 2
    assert r.get_json()["revision"] == 1
    # out-of-range values in the new groups are rejected with field errors
    for payload, field in (
        ({"scan.interval_seconds": 29}, "scan.interval_seconds"),
        ({"scan.missing_grace_seconds": -1}, "scan.missing_grace_seconds"),
        ({"upload.max_file_size_gb": 0}, "upload.max_file_size_gb"),
        ({"upload.session_retention_hours": 1000}, "upload.session_retention_hours"),
    ):
        rr = client.put("/settings", json={"values": payload}, headers=_h(admin))
        assert rr.status_code == 422, (payload, rr.status_code)
        assert any(e["field"] == field for e in rr.get_json()["errors"]), (payload, rr.get_json())
    # rejected updates did not change values or revision
    bundle = client.get("/settings", headers=_h(admin)).get_json()
    assert bundle["revision"] == 1
    assert bundle["values"]["upload.max_file_size_gb"] == 2


def test_settings_put_revision_conflict(client, admin):
    r = client.put(
        "/settings",
        json={"values": {"ffserver.max_instances": 5}, "revision": 0},
        headers=_h(admin),
    )
    assert r.status_code == 200 and r.get_json()["revision"] == 1
    # stale revision -> 409, no write
    r = client.put(
        "/settings",
        json={"values": {"ffserver.max_instances": 6}, "revision": 0},
        headers=_h(admin),
    )
    assert r.status_code == 409
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "revision_conflict"
    assert body["data"]["current_revision"] == 1
    assert client.get("/settings", headers=_h(admin)).get_json()["values"]["ffserver.max_instances"] == 5
    # current revision succeeds
    r = client.put(
        "/settings",
        json={"values": {"ffserver.max_instances": 6}, "revision": 1},
        headers=_h(admin),
    )
    assert r.status_code == 200 and r.get_json()["revision"] == 2
    # invalid value + stale revision still reports validation error (422)
    r = client.put(
        "/settings",
        json={"values": {"ffserver.max_instances": 0}, "revision": 0},
        headers=_h(admin),
    )
    assert r.status_code == 422


def test_settings_update_is_audited(client, app, admin):
    client.put("/settings", json={"values": {"ffserver.max_instances": 7}}, headers=_h(admin))
    rows = audit_rows(app, "settings.update")
    assert rows
    assert rows[-1]["actor"] == "admin"
    assert "ffserver.max_instances" in rows[-1]["detail"]


# ===========================================================================
# FFserver (engine instance) API
# ===========================================================================
def test_ffservers_list_shape_and_capacity(client, app, admin, regular):
    r = client.get("/ffservers", headers=_h(regular))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["revision"] == 0
    assert body["agent_online"] is False
    assert body["items"] == []
    cap = body["capacity"]
    assert cap == {
        "max_instances": 10,
        "instance_rows": 0,
        "live_instances": 0,
        "streams": 0,
        "streams_max": 100,
        "pending_streams": 0,
        "full": False,
    }
    i_running = make_instance(app, 9100, observed="running", desired="running", pid=1234, generation=2,
                              stream_count=1, active_readers=2, cpu_pct=1.5, rss_bytes=30000000)
    i_stopped = make_instance(app, 9101, observed="stopped", desired="stopped")
    make_rtsp(app, rtsp="rtsp://192.168.1.5:9100/1", file="a.mp4", path="/videos",
              instance_id=i_running, assignment_state="active", tags="t1,t2")
    make_rtsp(app, rtsp="", file="b.mp4", path="/videos", instance_id=None, tags="t1")
    make_instance(app, 9102, observed="failed", desired="running", last_error="boom")
    body = client.get("/ffservers", headers=_h(regular)).get_json()
    cap = body["capacity"]
    assert cap["instance_rows"] == 3
    assert cap["live_instances"] == 1
    assert cap["streams"] == 1
    assert cap["pending_streams"] == 1
    assert cap["streams_max"] == 100
    assert cap["full"] is False
    assert [item["id"] for item in body["items"]] == [i_running, i_stopped, i_running + 2]
    item = next(x for x in body["items"] if x["id"] == i_running)
    for key in ("id", "port", "api_port", "filename", "state", "desired", "pid", "streams",
                "readers", "started_at", "stopped_at", "last_error", "auto_evicted",
                "cpu_pct", "rss_bytes", "generation"):
        assert key in item, key
    assert item["state"] == "running" and item["desired"] == "running"
    assert item["port"] == 9100 and item["api_port"] == 10100 and item["filename"] == "9100.yml"
    assert item["pid"] == 1234 and item["streams"] == 1 and item["readers"] == 2
    assert item["generation"] == 2 and item["cpu_pct"] == 1.5 and item["rss_bytes"] == 30000000
    failed = next(x for x in body["items"] if x["id"] == i_running + 2)
    assert failed["state"] == "failed" and failed["last_error"] == "boom"
    # capacity full when live instances reach max_instances; target stream set drives full too
    client.put("/settings", json={"values": {"ffserver.max_instances": 1}}, headers=_h(admin))
    body = client.get("/ffservers", headers=_h(regular)).get_json()
    assert body["capacity"]["max_instances"] == 1
    assert body["capacity"]["live_instances"] == 1
    assert body["capacity"]["full"] is True
    client.put("/settings", json={"values": {"ffserver.max_instances": 10, "ffserver.max_streams_per_instance": 1}}, headers=_h(admin))
    body = client.get("/ffservers", headers=_h(regular)).get_json()
    assert body["capacity"]["streams_max"] == 10
    assert body["capacity"]["full"] is False  # streams=1 < 10
    # agent online only with a fresh heartbeat
    set_heartbeat(app, ts=time.time())
    assert client.get("/ffservers", headers=_h(regular)).get_json()["agent_online"] is True
    set_heartbeat(app, ts=time.time() - 60)
    assert client.get("/ffservers", headers=_h(regular)).get_json()["agent_online"] is False
    set_heartbeat(app, ts=time.time(), state="error")
    assert client.get("/ffservers", headers=_h(regular)).get_json()["agent_online"] is False


def test_ffservers_actions_validation(client, app, admin, regular):
    inst = make_instance(app, 9100, observed="running", desired="running")
    # auth
    r = client.post("/ffservers/actions", json={"action": "stop", "targets": [inst]})
    assert r.status_code == 401
    r = client.post("/ffservers/actions", json={"action": "stop", "targets": [inst]}, headers=_h(regular))
    assert r.status_code == 403
    # body / action / targets
    bad_bodies = [
        (None, 400),
        ({}, 400),
        ({"targets": [inst]}, 400),
        ({"action": "bogus", "targets": [inst]}, 400),
        ({"action": "start", "targets": []}, 400),
        ({"action": "start"}, 400),
        ({"action": "start", "targets": "1"}, 400),
        ({"action": "start", "targets": ["abc"]}, 400),
        ({"action": "start", "targets": [True]}, 400),
        ({"action": "start", "targets": [0]}, 400),
        ({"action": "start", "targets": [-1]}, 400),
        ({"action": "start", "targets": [1.5]}, 400),
        ({"action": "start", "targets": [inst], "from_state": "bogus"}, 400),
        ({"action": "start", "targets": [inst], "from_state": {"x": "running"}}, 400),
        ({"action": "start", "targets": [inst], "from_state": 5}, 400),
        ({"action": "drain", "targets": [inst], "drain_timeout": -1}, 400),
        ({"action": "drain", "targets": [inst], "drain_timeout": 601}, 400),
        ({"action": "drain", "targets": [inst], "drain_timeout": "soon"}, 400),
    ]
    for body, status in bad_bodies:
        if body is None:
            r = client.post("/ffservers/actions", data="nope", content_type="application/json", headers=_h(admin))
        else:
            r = client.post("/ffservers/actions", json=body, headers=_h(admin))
        assert r.status_code == status, (body, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["status"] == "fail"
    # unknown target -> 404, nothing changes
    r = client.post("/ffservers/actions", json={"action": "stop", "targets": [9999]}, headers=_h(admin))
    assert r.status_code == 404 and r.get_json()["code"] == "not_found"
    r = client.post("/ffservers/actions", json={"action": "stop", "targets": [inst, 9999]}, headers=_h(admin))
    assert r.status_code == 404
    assert _server_item(client, admin, inst)["desired"] == "running"
    # deduped targets are processed once
    r = _action(client, admin, "restart", [inst, inst])
    assert r.status_code == 202
    assert len(r.get_json()["results"]) == 1


def test_ffservers_start_stop_restart_drain_cycle(client, app, admin):
    i_stopped = make_instance(app, 9100, observed="stopped", desired="stopped")
    i_running = make_instance(app, 9101, observed="running", desired="running")

    # start a stopped instance
    r = _action(client, admin, "start", [i_stopped])
    assert r.status_code == 202, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok" and body["revision"] == 0
    assert body["results"] == [
        {"id": i_stopped, "ok": True, "state": "stopped", "desired": "running"}
    ]
    item = _server_item(client, admin, i_stopped)
    assert item["desired"] == "running" and item["state"] == "stopped"
    # start on a running instance is a no-op (202)
    r = _action(client, admin, "start", [i_running])
    assert r.status_code == 202
    assert r.get_json()["results"][0]["desired"] == "running"

    # restart bumps generation and sets desired running
    r = _action(client, admin, "restart", [i_running])
    assert r.status_code == 202
    assert _server_item(client, admin, i_running)["generation"] == 1
    assert _server_item(client, admin, i_running)["desired"] == "running"

    # drain sets desired draining + deadlines
    r = _action(client, admin, "drain", [i_running])
    assert r.status_code == 202
    item = _server_item(client, admin, i_running)
    assert item["desired"] == "draining"
    assert item["drain_deadline"] is not None
    with models.db.session_context():
        row = models.db.session.get(models.EngineInstance, i_running)
        assert row.drain_started_at is not None
        delta = (row.drain_deadline - row.drain_started_at).total_seconds()
        assert 9 <= delta <= 11  # default drain_timeout_seconds=10
    # while draining: start/restart are conflicts, cancel_drain works
    for act in ("start", "restart"):
        r = _action(client, admin, act, [i_running])
        assert r.status_code == 409 and r.get_json()["code"] == "state_conflict"
    r = _action(client, admin, "cancel_drain", [i_running])
    assert r.status_code == 202
    item = _server_item(client, admin, i_running)
    assert item["desired"] == "running" and item["drain_deadline"] is None
    # cancel_drain again -> state conflict
    r = _action(client, admin, "cancel_drain", [i_running])
    assert r.status_code == 409 and r.get_json()["code"] == "state_conflict"

    # stop always allowed; clears drain fields and auto_evicted
    r = _action(client, admin, "stop", [i_running, i_stopped])
    assert r.status_code == 202
    assert _server_item(client, admin, i_running)["desired"] == "stopped"
    assert _server_item(client, admin, i_stopped)["desired"] == "stopped"
    # restart from stopped is allowed
    r = _action(client, admin, "restart", [i_stopped])
    assert r.status_code == 202
    item = _server_item(client, admin, i_stopped)
    assert item["desired"] == "running" and item["generation"] == 1
    # drain on a stopped instance is a conflict
    i_stopped2 = make_instance(app, 9102, observed="stopped", desired="stopped")
    r = _action(client, admin, "drain", [i_stopped2])
    assert r.status_code == 409 and r.get_json()["code"] == "state_conflict"


def test_ffservers_action_state_conflicts_are_atomic(client, app, admin):
    i_stopped = make_instance(app, 9100, observed="stopped", desired="stopped")
    i_running = make_instance(app, 9101, observed="running", desired="running")
    # multi-target conflict: nothing is changed
    r = _action(client, admin, "drain", [i_running, i_stopped])
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "state_conflict"
    assert [c["id"] for c in body["data"]["conflicts"]] == [i_stopped]
    assert _server_item(client, admin, i_running)["desired"] == "running"
    # from_state mismatch: nothing changes, conflicts reported
    r = _action(client, admin, "stop", [i_running], from_state="stopped")
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "state_conflict"
    c = body["data"]["conflicts"][0]
    assert c["id"] == i_running and c["expected"] == "stopped" and c["actual"] == "running"
    assert _server_item(client, admin, i_running)["desired"] == "running"
    # from_state map (JSON keys are strings) matching actual state allows the action
    r = _action(client, admin, "stop", [i_running], from_state={str(i_running): "running"})
    assert r.status_code == 202
    assert _server_item(client, admin, i_running)["desired"] == "stopped"
    # drain custom timeout
    i2 = make_instance(app, 9102, observed="running", desired="running")
    r = _action(client, admin, "drain", [i2], drain_timeout=45)
    assert r.status_code == 202
    with models.db.session_context():
        row = models.db.session.get(models.EngineInstance, i2)
        delta = (row.drain_deadline - row.drain_started_at).total_seconds()
        assert 44 <= delta <= 46
    # draining/stopping states restrict actions
    i_drain = make_instance(app, 9103, observed="running", desired="running")
    assert _action(client, admin, "drain", [i_drain]).status_code == 202
    assert _action(client, admin, "start", [i_drain]).status_code == 409
    assert _action(client, admin, "restart", [i_drain]).status_code == 409
    stop_drain = make_instance(app, 9104, observed="stopping", desired="draining")
    assert _action(client, admin, "start", [stop_drain]).status_code == 409
    assert _action(client, admin, "restart", [stop_drain]).status_code == 409
    assert _action(client, admin, "drain", [stop_drain]).status_code == 409
    assert _action(client, admin, "cancel_drain", [stop_drain]).status_code == 409
    r = _action(client, admin, "stop", [stop_drain])
    assert r.status_code == 202
    assert _server_item(client, admin, stop_drain)["desired"] == "stopped"
    # failed / unknown are startable
    for state in ("failed", "unknown"):
        i_state = make_instance(app, 9105 if state == "failed" else 9106, observed=state, desired="stopped")
        r = _action(client, admin, "start", [i_state])
        assert r.status_code == 202, state
        assert _server_item(client, admin, i_state)["desired"] == "running"


def test_ffservers_start_restart_blocked_by_governance_admission(client, app, admin):
    i_stopped = make_instance(app, 9100, observed="stopped", desired="stopped")
    i_running = make_instance(app, 9101, observed="running", desired="running")
    governance_snapshot(
        app,
        mode="manual",
        level="critical",
        admission={"block_starts": True, "enforced": True, "reasons": ["cpu_crit"]},
    )
    r = _action(client, admin, "start", [i_stopped])
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "resource_critical"
    assert body["data"]["admission"]["block_starts"] is True
    assert _server_item(client, admin, i_stopped)["desired"] == "stopped"
    r = _action(client, admin, "restart", [i_running])
    assert r.status_code == 409 and r.get_json()["code"] == "resource_critical"
    assert _server_item(client, admin, i_running)["generation"] == 0
    # stop/drain/cancel are still allowed under critical admission
    assert _action(client, admin, "stop", [i_running]).status_code == 202
    assert _action(client, admin, "drain", [i_running]).status_code == 202
    assert _action(client, admin, "cancel_drain", [i_running]).status_code == 202
    # a stale snapshot never blocks starts
    governance_snapshot(
        app, ts=time.time() - 120, mode="manual", level="critical",
        admission={"block_starts": True, "enforced": True},
    )
    r = _action(client, admin, "start", [i_stopped])
    assert r.status_code == 202
    # a fresh snapshot without block_starts does not block
    governance_snapshot(app, mode="manual", level="warning", admission={"block_starts": False})
    r = _action(client, admin, "start", [i_stopped])
    assert r.status_code == 202
    # observe mode with a (hypothetical) block_start flag is still honoured from the snapshot
    governance_snapshot(app, mode="observe", level="critical", admission={"block_starts": True, "enforced": False})
    r = _action(client, admin, "start", [i_stopped])
    assert r.status_code == 409


def test_ffservers_request_id_idempotency(client, app, admin):
    inst = make_instance(app, 9100, observed="running", desired="running", generation=0)
    r1 = _action(client, admin, "restart", [inst], request_id="op-restart-1")
    assert r1.status_code == 202
    body1 = r1.get_json()
    assert _server_item(client, admin, inst)["generation"] == 1
    # identical replay returns the same cached response and does not act again
    r2 = _action(client, admin, "restart", [inst], request_id="op-restart-1")
    assert r2.status_code == 202
    assert r2.get_json() == body1
    assert _server_item(client, admin, inst)["generation"] == 1
    # same request_id with a different request is a client error
    r3 = _action(client, admin, "stop", [inst], request_id="op-restart-1")
    assert r3.status_code == 400
    assert r3.get_json()["code"] == "invalid_request"
    assert _server_item(client, admin, inst)["desired"] == "running"
    # invalid request ids are rejected
    for bad in ("bad id!", "a" * 65, 123, ["x"], {"x": 1}, "x/y"):
        r = _action(client, admin, "restart", [inst], request_id=bad)
        assert r.status_code == 400, (bad, r.status_code)
    # a new request_id acts again
    r4 = _action(client, admin, "restart", [inst], request_id="op-restart-2")
    assert r4.status_code == 202
    assert _server_item(client, admin, inst)["generation"] == 2
    # failed operations are not cached: the same id succeeds once the target exists
    r = _action(client, admin, "stop", [9999], request_id="op-fail-1")
    assert r.status_code == 404
    r = _action(client, admin, "stop", [inst], request_id="op-fail-1")
    assert r.status_code == 202
    assert _server_item(client, admin, inst)["desired"] == "stopped"
    # a used request id cannot be reused with a different payload even after another op
    r = _action(client, admin, "restart", [inst], request_id="op-fail-1")
    assert r.status_code == 400


def test_ffserver_delete_guards(client, app, admin, regular):
    running = make_instance(app, 9100, observed="running", desired="running")
    stopped_stream = make_instance(app, 9101, observed="stopped", desired="stopped", stream_count=1)
    stopped_db_stream = make_instance(app, 9102, observed="stopped", desired="stopped")
    make_rtsp(app, rtsp="rtsp://1.2.3.4:9102/1", file="x.mp4", path="/videos",
              instance_id=stopped_db_stream, assignment_state="active")
    stopped_count = make_instance(app, 9103, observed="stopped", desired="stopped", stream_count=2)
    stopped_empty = make_instance(app, 9104, observed="stopped", desired="stopped")

    # auth
    assert client.delete("/ffservers/%d" % stopped_empty).status_code == 401
    assert client.delete("/ffservers/%d" % stopped_empty, headers=_h(regular)).status_code == 403
    # state / stream guards
    for iid in (running, stopped_stream, stopped_db_stream, stopped_count):
        r = client.delete("/ffservers/%d" % iid, headers=_h(admin))
        assert r.status_code == 409, (iid, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["code"] == "state_conflict"
        assert db_count(client.application, models.EngineInstance) == 5
    # missing
    r = client.delete("/ffservers/9999", headers=_h(admin))
    assert r.status_code == 404 and r.get_json()["code"] == "not_found"
    # stopped with no streams can be deleted
    r = client.delete("/ffservers/%d" % stopped_empty, headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok" and body["id"] == stopped_empty and body["deleted"] is True
    assert "revision" in body
    assert get_row(client.application, models.EngineInstance, stopped_empty) is None
    assert db_count(client.application, models.EngineInstance) == 4
    assert client.delete("/ffservers/%d" % stopped_empty, headers=_h(admin)).status_code == 404
    # deletion is audited
    rows = audit_rows(app, "ffserver.delete")
    assert rows and rows[-1]["target"] == str(stopped_empty)


def test_ffserver_actions_are_audited(client, app, admin):
    inst = make_instance(app, 9100, observed="running", desired="running")
    _action(client, admin, "stop", [inst])
    rows = audit_rows(app, "ffserver.stop")
    assert rows
    assert rows[-1]["actor"] == "admin"
    assert rows[-1]["result"] == "ok"


def test_legacy_ffserver_endpoint_is_gone(client, admin):
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        for headers in ({}, _h(admin)):
            r = client.open("/ffserver", method=method, headers=headers)
            assert r.status_code == 410, (method, r.status_code, r.get_data(as_text=True)[:120])
            body = r.get_json()
            assert body["status"] == "fail" and body["code"] == "gone"
    r = client.open("/ffserver", method="GET", data="x", content_type="application/json", headers=_h(admin))
    assert r.status_code == 410


def test_legacy_init_db_route_is_gone(client, admin):
    for method in ("GET", "POST"):
        for headers in ({}, _h(admin)):
            r = client.open("/init_db", method=method, headers=headers)
            assert r.status_code == 404, (method, r.status_code, r.get_data(as_text=True)[:120])
            assert r.is_json
            body = r.get_json()
            assert body["status"] == "fail" and body["code"] == "not_found"
            assert "migrate_legacy" in str(body.get("data", ""))


# ===========================================================================
# Scans API + legacy /action
# ===========================================================================
def test_scans_start_and_stop_cycle(client, app, admin, regular):
    r = client.post("/scans/start", headers=_h(admin))
    assert r.status_code == 202, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    scan = body["data"]
    scan_id = scan["id"]
    for key, value in {
        "percentage": 0, "status": None, "state": "queued", "phase": "",
        "cancel_requested": False, "paused_reason": "", "total_files": 0,
        "processed_files": 0, "error": "", "md5": "", "log": "",
        "log_truncated": False, "started_at": None, "finished_at": None,
    }.items():
        assert scan[key] == value, (key, scan.get(key))
    assert scan["created_at"]

    # duplicate start is rejected and points at the active scan
    r = client.post("/scans/start", headers=_h(admin))
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "scan_already_running"
    assert body["data"]["active"]["id"] == scan_id

    # active / list / detail (regular users may read)
    for headers in (_h(regular), _h(admin)):
        active = client.get("/scans/active", headers=headers)
        assert active.status_code == 200
        assert active.get_json()["data"]["id"] == scan_id
        assert active.get_json()["data"]["state"] == "queued"
        listing = client.get("/scans", headers=headers)
        assert listing.status_code == 200
        items = listing.get_json()["data"]
        assert len(items) == 1 and items[0]["id"] == scan_id
        for path in ("/scans/%d" % scan_id, "/scan/%d" % scan_id):
            detail = client.get(path, headers=headers)
            assert detail.status_code == 200
            assert detail.get_json()["data"]["id"] == scan_id
            assert detail.get_json()["data"]["log"] == ""
            assert detail.get_json()["data"]["log_truncated"] is False

    # stop: queued -> stopping
    r = client.post("/scans/stop", headers=_h(admin))
    assert r.status_code == 202, r.get_data(as_text=True)
    data = r.get_json()["data"]
    assert data["id"] == scan_id and data["state"] == "stopping" and data["cancel_requested"] is True
    # still active while stopping; stop is idempotent
    assert client.get("/scans/active", headers=_h(regular)).get_json()["data"]["state"] == "stopping"
    r = client.post("/scans/stop", headers=_h(admin))
    assert r.status_code == 202
    assert r.get_json()["data"]["state"] == "stopping"
    assert client.get("/scans/%d" % scan_id, headers=_h(admin)).get_json()["data"]["state"] == "stopping"

    # simulate the scanner finishing the scan
    with models.db.session_context():
        row = models.db.session.get(models.Scan, scan_id)
        row.state = "success"
        row.status = 1
        row.percentage = 100
        row.finished_at = models.utcnow()
        models.db.session.commit()
    assert client.get("/scans/active", headers=_h(regular)).get_json()["data"] is None
    r = client.post("/scans/stop", headers=_h(admin))
    assert r.status_code == 409 and r.get_json()["code"] == "no_active_scan"
    # now a new scan may be started
    r = client.post("/scans/start", headers=_h(admin))
    assert r.status_code == 202
    assert r.get_json()["data"]["id"] != scan_id
    assert client.get("/scans/active", headers=_h(regular)).get_json()["data"]["state"] == "queued"


def test_scans_permissions_and_errors(client, app, admin, regular):
    for method, path in (("POST", "/scans/start"), ("POST", "/scans/stop")):
        assert client.open(path, method=method).status_code == 401
        assert client.open(path, method=method, json={}, headers=_h(regular)).status_code == 403
    # malformed JSON bodies are rejected
    r = client.post("/scans/start", data="nope", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400 and r.get_json()["code"] == "invalid_request"
    r = client.post("/scans/stop", data="nope", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400 and r.get_json()["code"] == "invalid_request"
    # stop with no scan
    r = client.post("/scans/stop", headers=_h(admin))
    assert r.status_code == 409 and r.get_json()["code"] == "no_active_scan"
    # limit / list behaviour
    for _ in range(12):
        make_scan(app, state="success", status=1, percentage=100, created_at=models.utcnow())
    r = client.get("/scans", headers=_h(regular))
    assert r.status_code == 200
    items = r.get_json()["data"]
    assert len(items) == 10
    assert [x["id"] for x in items] == sorted([x["id"] for x in items], reverse=True)
    r = client.get("/scans?limit=3", headers=_h(regular))
    assert len(r.get_json()["data"]) == 3
    for bad in ("0", "51", "abc", "-1"):
        r = client.get("/scans?limit=" + bad, headers=_h(regular))
        assert r.status_code == 400, bad
        assert r.get_json()["code"] == "invalid_request"
    # 404s
    assert client.get("/scans/9999", headers=_h(regular)).status_code == 404
    assert client.get("/scan/9999", headers=_h(regular)).status_code == 404
    assert client.get("/scans/9999", headers=_h(regular)).get_json()["code"] == "not_found"


def test_scans_log_tail_is_bounded(client, app, admin, regular):
    sid = make_scan(app, state="success", status=1, percentage=100, log="x" * 9000)
    r = client.get("/scans", headers=_h(regular))
    item = next(x for x in r.get_json()["data"] if x["id"] == sid)
    assert len(item["log"]) == 4000 and item["log_truncated"] is True
    assert item["log"] == "x" * 4000
    r = client.get("/scans/%d" % sid, headers=_h(regular))
    detail = r.get_json()["data"]
    assert len(detail["log"]) == 9000 and detail["log_truncated"] is False


def test_scans_start_blocked_by_governance_and_stop_allowed(client, app, admin):
    # block only affects starting a new scan
    governance_snapshot(app, mode="manual", level="warning",
                        admission={"block_scans": True, "enforced": True})
    r = client.post("/scans/start", headers=_h(admin))
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "resource_critical"
    assert body["data"]["admission"]["block_scans"] is True
    assert db_count(client.application, models.Scan) == 0
    # stale snapshot does not block
    governance_snapshot(app, ts=time.time() - 120, mode="manual", level="warning",
                        admission={"block_scans": True, "enforced": True})
    r = client.post("/scans/start", headers=_h(admin))
    assert r.status_code == 202
    sid = r.get_json()["data"]["id"]
    # stop remains possible even while blocked
    governance_snapshot(app, mode="manual", level="critical",
                        admission={"block_scans": True, "enforced": True})
    r = client.post("/scans/stop", headers=_h(admin))
    assert r.status_code == 202
    assert r.get_json()["data"]["id"] == sid and r.get_json()["data"]["state"] == "stopping"
    assert client.get("/scans/active", headers=_h(admin)).get_json()["data"]["state"] == "stopping"


def test_scans_request_id_idempotency(client, app, admin):
    r1 = client.post("/scans/start", json={"request_id": "scan-start-1"}, headers=_h(admin))
    assert r1.status_code == 202
    body1 = r1.get_json()
    sid = body1["data"]["id"]
    # replay returns the same scan even though a scan is now active
    r2 = client.post("/scans/start", json={"request_id": "scan-start-1"}, headers=_h(admin))
    assert r2.status_code == 202
    assert r2.get_json() == body1
    assert db_count(client.application, models.Scan) == 1
    # without the id, the active-scan guard applies
    assert client.post("/scans/start", headers=_h(admin)).status_code == 409
    # stop idempotency
    r1 = client.post("/scans/stop", json={"request_id": "scan-stop-1"}, headers=_h(admin))
    assert r1.status_code == 202
    stop_body = r1.get_json()
    assert stop_body["data"]["id"] == sid and stop_body["data"]["state"] == "stopping"
    r2 = client.post("/scans/stop", json={"request_id": "scan-stop-1"}, headers=_h(admin))
    assert r2.status_code == 202
    assert r2.get_json() == stop_body
    # same id, different payload -> invalid_request
    r = client.post("/scans/stop", json={"request_id": "scan-stop-1", "extra": 1}, headers=_h(admin))
    assert r.status_code == 202  # stop request fingerprint ignores extra fields
    # invalid request id format
    r = client.post("/scans/start", json={"request_id": "bad id!"}, headers=_h(admin))
    assert r.status_code == 400


def test_legacy_action_endpoint_is_db_backed(client, app, admin, regular):
    # non-admin / anonymous
    r = client.post("/action", json={"event_id": 2})
    assert r.status_code == 401
    r = client.post("/action", json={"event_id": 2}, headers=_h(regular))
    assert r.status_code == 403
    # no active scan -> Stopped
    r = client.post("/action", json={"event_id": 2}, headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok", "data": "Stopped"}
    # bad event ids
    for body in ({}, {"event_id": 0}, {"event_id": 4}, {"event_id": "x"}, {"event_id": True}, {"event_id": None}):
        r = client.post("/action", json=body, headers=_h(admin))
        assert r.status_code == 400, (body, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["status"] == "fail"
    r = client.post("/action", data="nope", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400

    # start through event 1
    r = client.post("/action", json={"event_id": 1}, headers=_h(admin))
    assert r.status_code == 202
    sid = r.get_json()["data"]["id"]
    assert r.get_json()["data"]["state"] == "queued"
    # active status via event 2
    r = client.post("/action", json={"event_id": "2"}, headers=_h(admin))
    assert r.status_code == 200 and r.get_json()["data"] == "Running"
    # duplicate start via event 1 no longer double-starts
    r = client.post("/action", json={"event_id": 1}, headers=_h(admin))
    assert r.status_code == 409
    assert r.get_json()["code"] == "scan_already_running"
    assert db_count(client.application, models.Scan) == 1
    # stop through event 3
    r = client.post("/action", json={"event_id": 3}, headers=_h(admin))
    assert r.status_code == 202
    assert r.get_json()["data"]["state"] == "stopping"
    assert r.get_json()["data"]["cancel_requested"] is True
    # active until the scanner marks it terminal
    r = client.post("/action", json={"event_id": 2}, headers=_h(admin))
    assert r.get_json()["data"] == "Running"
    with models.db.session_context():
        row = models.db.session.get(models.Scan, sid)
        row.state = "stopped"
        row.status = 2
        row.finished_at = models.utcnow()
        models.db.session.commit()
    r = client.post("/action", json={"event_id": 2}, headers=_h(admin))
    assert r.get_json()["data"] == "Stopped"
    # event 3 with nothing active -> 409 no_active_scan
    r = client.post("/action", json={"event_id": 3}, headers=_h(admin))
    assert r.status_code == 409 and r.get_json()["code"] == "no_active_scan"


# ===========================================================================
# Stats
# ===========================================================================
def test_stats_shape_without_snapshot(client, admin, regular):
    r = client.get("/stats", headers=_h(regular))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    for key in ("ts", "stale", "sample_age_s", "scope", "mode", "level", "agent_online",
                "cpu", "mem", "disk", "capacity", "bw", "clients", "alerts", "admission",
                "ffservers", "governor", "governance", "scan"):
        assert key in data, key
    for legacy in ("cpu_usage", "mem_usage", "disk_usage", "mem_total", "mem_used",
                   "mem_avail", "disk_total", "dis_total", "disk_used", "disk_avail",
                   "ffserver_live", "ffserver_all", "rtsp", "tags"):
        assert legacy in data, legacy
    assert data["stale"] is True
    assert data["level"] == "ok"
    assert data["mode"] == "observe"
    assert data["agent_online"] is False
    assert data["alerts"] == []
    assert data["ffservers"] == []
    assert data["admission"]["enforced"] is False
    assert data["admission"]["block_starts"] is False
    assert data["admission"]["block_scans"] is False
    assert data["admission"]["block_new_streams"] is False
    assert data["scan"]["active"] is False
    # typed defaults
    assert data["cpu"]["usage_pct"] == 0.0 and data["cpu"]["level"] == "ok"
    assert data["cpu"]["warn_pct"] == 80 and data["cpu"]["crit_pct"] == 90
    assert data["mem"]["warn_pct"] == 80 and data["mem"]["crit_pct"] == 90
    assert data["disk"]["warn_pct"] == 80 and data["disk"]["crit_pct"] == 90
    assert data["bw"]["budget_mbps"] == 100.0
    assert data["capacity"]["max"] == 100 and data["capacity"]["used"] == 0
    assert data["capacity"]["full"] is False
    assert data["cpu_usage"] == "0.0%" and data["mem_usage"] == "0.0%" and data["disk_usage"] == "0.0%"
    assert data["ffserver_live"] == 0 and data["ffserver_all"] == 0
    assert data["rtsp"] == 0 and data["tags"] == 0
    # stats is authenticated
    assert client.get("/stats").status_code == 401


def test_stats_and_ffservers_do_not_share_cache(client, admin):
    ff = client.get("/ffservers", headers=_h(admin))
    assert ff.status_code == 200 and ff.get_json()["status"] == "ok"
    stats = client.get("/stats", headers=_h(admin))
    assert stats.status_code == 200 and "ffserver_live" in stats.get_json()["data"]


def test_stats_reflects_engine_and_library_counts(client, app, admin, regular):
    i1 = make_instance(app, 9100, observed="running", desired="running", active_readers=3)
    make_instance(app, 9101, observed="stopped", desired="stopped", active_readers=1)
    make_instance(app, 9102, observed="failed", desired="running")
    make_rtsp(app, rtsp="rtsp://1.2.3.4:9100/1", file="a.mp4", path="/videos",
              instance_id=i1, assignment_state="active", tags="one,two")
    make_rtsp(app, rtsp="rtsp://1.2.3.4:9100/2", file="b.mp4", path="/videos",
              instance_id=i1, assignment_state="active", tags="two")
    make_rtsp(app, rtsp="", file="c.mp4", path="/videos", instance_id=None, tags="")
    make_scan(app, state="running", status=None, percentage=40, phase="probe")
    data = client.get("/stats", headers=_h(regular)).get_json()["data"]
    assert data["ffserver_live"] == 1
    assert data["ffserver_all"] == 3
    assert data["rtsp"] == 3
    assert data["tags"] == 2   # "one", "two"
    assert data["capacity"]["used"] == 2      # active rows (instance_id set)
    assert data["capacity"]["max"] == 100
    assert data["capacity"]["pending"] == 1
    assert data["capacity"]["used_pct"] == 2.0
    assert data["capacity"]["level"] == "ok"
    # clients: readers 3+1=4 over active(2) * max_readers(16) = 32 -> 12.5%
    assert data["clients"]["connections"] == 4
    assert data["clients"]["capacity"] == 32
    assert data["clients"]["usage_pct"] == 12.5
    assert data["clients"]["level"] == "ok"
    assert data["scan"]["active"] is True
    assert data["scan"]["state"] == "running"
    assert data["scan"]["percentage"] == 40
    assert data["scan"]["phase"] == "probe"


def test_stats_merges_fresh_governance_snapshot(client, app, admin):
    i1 = make_instance(app, 9100, observed="running", desired="running", active_readers=2)
    make_rtsp(app, rtsp="rtsp://1.2.3.4:9100/1", file="a.mp4", path="/videos",
              instance_id=i1, assignment_state="active")
    snap = governance_snapshot(
        app,
        mode="auto",
        level="critical",
        admission={"block_starts": True, "block_scans": True, "block_new_streams": True,
                   "enforced": True, "reasons": ["cpu_crit"]},
        alerts=[{"code": "cpu_critical", "severity": "critical", "scope": "host",
                 "value_pct": 95.0, "threshold_pct": 90, "message_key": "alert.cpu",
                 "params": {"value": 95}}],
        cpu={"usage_pct": 95.0, "level": "critical", "warn_pct": 80, "crit_pct": 90},
        mem={"usage_pct": 50.0, "used_bytes": 1024, "total_bytes": 2048, "level": "ok",
             "warn_pct": 80, "crit_pct": 90},
        disk={"usage_pct": 30.0, "used_bytes": 100, "total_bytes": 1000, "free_bytes": 900,
              "level": "ok", "warn_pct": 80, "crit_pct": 90, "mount": "/videos"},
        bw={"usage_pct": 10.0, "egress_mbps": 10.0, "budget_mbps": 100.0, "level": "ok",
            "warn_pct": 80, "crit_pct": 90},
        clients={"usage_pct": 25.0, "connections": 4, "capacity": 16, "level": "ok",
                 "warn_pct": 80, "crit_pct": 90},
        capacity={"used": 1, "max": 100, "pending": 0, "used_pct": 1.0, "level": "ok",
                  "warn_pct": 80, "crit_pct": 95, "full": False, "live_instances": 1,
                  "max_instances": 10},
        governor={"last_action": "evict", "last_action_ts": 1700000000.0,
                  "next_allowed_action_ts": 1700000060.0, "eviction_candidate": None},
        ffservers=[{"id": i1, "port": 9100, "health": "ok"}],
        scope="host",
    )
    with models.db.session_context():
        row = models.db.session.get(models.RuntimeState, "governance_snapshot")
        assert row is not None
    data = client.get("/stats", headers=_h(admin)).get_json()["data"]
    assert data["stale"] is False
    assert data["sample_age_s"] is not None and data["sample_age_s"] < 15
    assert abs(data["ts"] - snap["ts"]) < 10
    assert data["mode"] == "auto"
    assert data["level"] == "critical"
    assert data["scope"] == "host"
    assert data["alerts"] == snap["alerts"]
    assert data["admission"]["block_starts"] is True
    assert data["admission"]["block_scans"] is True
    assert data["admission"]["block_new_streams"] is True
    assert data["admission"]["enforced"] is True
    assert data["admission"]["reasons"] == ["cpu_crit"]
    assert data["cpu"]["usage_pct"] == 95.0 and data["cpu"]["level"] == "critical"
    assert data["cpu_usage"] == "95.0%"
    assert data["mem_usage"] == "50.0%"
    assert data["disk_usage"] == "30.0%"
    assert data["disk"]["mount"] == "/videos"
    assert data["bw"]["egress_mbps"] == 10.0 and data["bw"]["budget_mbps"] == 100.0
    assert data["clients"]["usage_pct"] == 25.0
    assert data["capacity"]["used_pct"] == 1.0
    assert data["governor"]["last_action"] == "evict"
    assert data["governance"]["last_action"] == "evict"
    assert data["ffservers"] == [{"id": i1, "port": 9100, "health": "ok"}]
    # legacy totals still come from the DB, not the snapshot
    assert data["ffserver_live"] == 1 and data["rtsp"] == 1
    # stale snapshot is ignored for admission and flagged
    snap["ts"] = time.time() - 60
    with models.db.session_context():
        models.set_runtime("governance_snapshot", snap)
    data = client.get("/stats", headers=_h(admin)).get_json()["data"]
    assert data["stale"] is True
    assert data["admission"]["block_starts"] is False
    assert data["admission"]["enforced"] is False
    assert data["level"] == "critical"  # snapshot still rendered but marked stale
    # malformed snapshot degrades gracefully
    with models.db.session_context():
        models.set_runtime("governance_snapshot", {"ts": "not-a-number", "admission": "bad"})
    r = client.get("/stats", headers=_h(admin))
    assert r.status_code == 200
    data = r.get_json()["data"]
    # bad/missing ts falls back to the RuntimeState row's updated_at, which is
    # fresh here; malformed admission is ignored and replaced by safe defaults.
    assert data["admission"]["block_starts"] is False
    assert data["admission"]["enforced"] is False
    assert data["admission"]["mode"] in ("observe", "auto")
    # heartbeat drives agent_online in /stats too
    set_heartbeat(app, ts=time.time())
    assert client.get("/stats", headers=_h(admin)).get_json()["data"]["agent_online"] is True
    set_heartbeat(app, ts=time.time() - 60)
    assert client.get("/stats", headers=_h(admin)).get_json()["data"]["agent_online"] is False


# ===========================================================================
# SPA / routing edge cases
# ===========================================================================
DIST_INDEX = Path(config.BASE_DIR) / "web" / "dist" / "index.html"


def test_spa_routes_vs_api_routes(client):
    if not DIST_INDEX.exists():
        pytest.skip("web/dist not built; SPA fallback not registered")
    shell = DIST_INDEX.read_text(encoding="utf-8", errors="replace")
    # GET /login is the SPA shell; POST /login is the JSON API.
    r = client.get("/login")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("Content-Type", "")
    assert "application/json" not in r.headers.get("Content-Type", "")
    assert "<html" in r.get_data(as_text=True).lower()
    r = client.post("/login", json={"username": "nobody", "password": "nope"})
    assert r.status_code == 401
    assert r.is_json and r.get_json()["code"] == "invalid_credentials"
    # SPA routes (including nested ones) all serve the shell
    for path in ("/", "/install", "/vms", "/vms/ffservers", "/vms/setting",
                 "/vms/scan", "/vms/tags", "/vms/api", "/vms/about", "/admin/user",
                 "/docs", "/docs/some-page"):
        r = client.get(path)
        assert r.status_code == 200, (path, r.status_code)
        assert "text/html" in r.headers.get("Content-Type", ""), path
        body = r.get_data(as_text=True)
        assert "<html" in body.lower(), path
        assert body == shell or len(body) > 100
    # static files from web/dist are served
    for asset, ctype in (("/favicon.ico", "image/"), ("/config.json", "json")):
        if (Path(config.BASE_DIR) / "web" / "dist" / asset.lstrip("/")).is_file():
            r = client.get(asset)
            assert r.status_code == 200, asset
            assert ctype in r.headers.get("Content-Type", ""), (asset, r.headers.get("Content-Type"))
    # API routes are never swallowed by the SPA fallback
    r = client.get("/rtsps")
    assert r.status_code == 401 and r.is_json
    r = client.get("/stats/does-not-exist")
    assert r.status_code == 404 and r.is_json
    assert r.get_json()["code"] == "not_found"
    r = client.get("/ffserver/whatever")
    assert r.status_code == 404 and r.is_json
    r = client.get("/vms/ffservers/extra")
    assert r.status_code == 200 and "text/html" in r.headers.get("Content-Type", "")
    # unknown non-API path serves the SPA shell
    r = client.get("/some/unknown/spa/path")
    assert r.status_code == 200
    assert "text/html" in r.headers.get("Content-Type", "")


def test_http_error_shapes(client):
    # 405 on a known API route
    r = client.post("/healthz")
    assert r.status_code == 405
    assert r.is_json and r.get_json()["status"] == "fail"
    assert r.get_json()["code"] == "method_not_allowed"
    # An unknown non-API POST has no SPA fallback (the catch-all is GET only).
    # With the SPA catch-all registered Flask answers 405; without it 404.
    r = client.post("/definitely/not/a/route", json={})
    assert r.status_code in (404, 405), r.status_code
    assert r.is_json and r.get_json()["status"] == "fail"
    # spray unknown routes / methods -> no tracebacks or source
    for method in ("GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        for path in ("/does-not-exist", "/stats/nope", "/rtsps/abc", "/user/../admin"):
            r = client.open(path, method=method)
            body = r.get_data(as_text=True)
            assert "Traceback" not in body, (method, path)
            assert "SECRET" not in body, (method, path)
            assert r.status_code in (200, 400, 401, 403, 404, 405, 410, 422), (method, path, r.status_code)
