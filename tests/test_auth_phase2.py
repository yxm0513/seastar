"""Phase-2 auth tests: password policy, self-password, promote/demote, login throttle,
logout revocation, audit endpoint, and auth requirements of the new endpoints.

Existing endpoint behaviour (setup, login, user CRUD, token_version invalidation,
media auth, headers) remains covered by test_security.py / test_api.py.
"""
from __future__ import annotations

import json
import time

from helpers import audit_rows
from vms import models, security


def _h(token_or_user):
    token = token_or_user["token"] if isinstance(token_or_user, dict) else token_or_user
    return {"Authorization": "Bearer " + token}


def _create_and_login(client, admin, username, password, admin_role=False):
    r = client.post(
        "/user",
        json={"username": username, "password": password, "admin": admin_role},
        headers=_h(admin),
    )
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True)[:300])
    login = client.post("/login", json={"username": username, "password": password})
    assert login.status_code == 200, (login.status_code, login.get_data(as_text=True)[:300])
    data = login.get_json()["data"]
    return {
        "id": data["id"],
        "username": data["username"],
        "password": password,
        "token": data["token"],
        "headers": _h(data["token"]),
        "admin": data["admin"],
    }


def _runtime_keys(app, prefix):
    with models.db.session_context():
        return [row.key for row in models.RuntimeState.query.filter(models.RuntimeState.key.like(prefix + "%")).all()]


# ===========================================================================
# Password policy at every entry point
# ===========================================================================
def test_install_enforces_password_policy(client):
    weak = ["short1", "1234567", "password123", "12345678", "qwerty123", "admin123"]
    for pw in weak:
        r = client.post(
            "/user",
            json={"install": True, "setup_token": "test-setup-token-0123456789",
                  "username": "longadmin", "password": pw},
        )
        assert r.status_code == 422, (pw, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "validation_error"
        assert any(e["field"] == "password" for e in body["errors"]), (pw, body["errors"])
    # password equal to the username
    r = client.post(
        "/user",
        json={"install": True, "setup_token": "test-setup-token-0123456789",
              "username": "longadmin", "password": "longadmin"},
    )
    assert r.status_code == 422
    assert any(e["field"] == "password" for e in r.get_json()["errors"])
    assert client.get("/installed").get_json()["setup_required"] is True
    # a valid 8-char password works
    r = client.post(
        "/user",
        json={"install": True, "setup_token": "test-setup-token-0123456789",
              "username": "longadmin", "password": "ValidPass1"},
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["data"]["admin"] is True


def test_create_user_and_admin_reset_enforce_password_policy(client, admin):
    cases = [
        ("short1", "password"),
        ("1234567", "password"),
        ("password123", "password"),
        ("12345678", "password"),
        ("longusername", "password"),      # equals username
    ]
    for password, field in cases:
        r = client.post(
            "/user",
            json={"username": "longusername", "password": password},
            headers=_h(admin),
        )
        assert r.status_code == 422, (password, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["code"] == "validation_error"
        assert any(e["field"] == field for e in body["errors"]), (password, body["errors"])
    # valid creation works (8 characters)
    r = client.post(
        "/user",
        json={"username": "longusername", "password": "Abcd1234"},
        headers=_h(admin),
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    # admin password reset rejects weak/common/equal-to-username passwords
    for password in ("short1", "password123", "longusername"):
        r = client.post("/user/longusername", json={"password": password}, headers=_h(admin))
        assert r.status_code == 422, (password, r.status_code)
        assert any(e["field"] == "password" for e in r.get_json()["errors"])
    # and accepts a valid one; old login stops working
    r = client.post("/user/longusername", json={"password": "NewValidPass9"}, headers=_h(admin))
    assert r.status_code == 200
    assert client.post("/login", json={"username": "longusername", "password": "Abcd1234"}).status_code == 401
    assert client.post("/login", json={"username": "longusername", "password": "NewValidPass9"}).status_code == 200


# ===========================================================================
# Self-service password change
# ===========================================================================
def test_self_password_change_flow(client, app, admin, regular):
    old_token = regular["token"]
    old_password = regular["password"]
    assert old_password == "viewerpass123"
    assert client.get("/me", headers=_h(old_token)).status_code == 200

    # unauthenticated
    r = client.post("/me/password", json={"current_password": old_password, "new_password": "BrandNewPass9"})
    assert r.status_code == 401

    # wrong current password -> 403 invalid_password; nothing changes
    r = client.post(
        "/me/password",
        json={"current_password": "not-the-current-password", "new_password": "BrandNewPass9"},
        headers=_h(old_token),
    )
    assert r.status_code == 403, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "invalid_password"
    assert client.get("/me", headers=_h(old_token)).status_code == 200

    # weak / common / equal-to-username new passwords -> 422 on new_password
    for weak in ("short1", "password123", "12345678", "viewer"):
        r = client.post(
            "/me/password",
            json={"current_password": old_password, "new_password": weak},
            headers=_h(old_token),
        )
        assert r.status_code == 422, (weak, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["code"] == "validation_error"
        assert any(e["field"] == "new_password" for e in body["errors"]), (weak, body["errors"])
    assert client.get("/me", headers=_h(old_token)).status_code == 200
    assert client.post("/login", json={"username": "viewer", "password": old_password}).status_code == 200

    # missing/invalid JSON bodies
    r = client.post("/me/password", data="nope", content_type="application/json", headers=_h(old_token))
    assert r.status_code == 400 and r.get_json()["code"] == "invalid_request"

    # valid change: fresh token returned, old token immediately invalid, new password works
    r = client.post(
        "/me/password",
        json={"current_password": old_password, "new_password": "BrandNewPass9"},
        headers=_h(old_token),
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert isinstance(data["token"], str) and data["token"].count(".") == 2
    assert data["token"] != old_token
    assert data["user"]["username"] == "viewer" and data["user"]["admin"] is False
    assert "pwd" not in data["user"] and "token" not in data["user"]
    # old token (also the one used for the request) is revoked by token_version
    r = client.get("/me", headers=_h(old_token))
    assert r.status_code == 401
    assert r.get_json()["code"] == "token_revoked"
    # fresh token works, old password fails, new password logs in
    assert client.get("/me", headers=_h(data["token"])).status_code == 200
    assert client.post("/login", json={"username": "viewer", "password": old_password}).status_code == 401
    assert client.post("/login", json={"username": "viewer", "password": "BrandNewPass9"}).status_code == 200
    # audit written, no passwords in detail
    rows = audit_rows(app, "auth.password_change")
    assert rows, "missing auth.password_change audit"
    assert rows[-1]["actor"] == "viewer"
    assert rows[-1]["target"] == "viewer"
    assert "BrandNewPass9" not in json.dumps(rows[-1])
    assert old_password not in json.dumps(rows[-1])


def test_self_password_change_accepts_8_char_password(client, regular):
    r = client.post(
        "/me/password",
        json={"current_password": regular["password"], "new_password": "Abcd1234"},
        headers=_h(regular),
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    new_token = r.get_json()["data"]["token"]
    assert client.get("/me", headers=_h(new_token)).status_code == 200
    assert client.get("/me", headers=_h(regular["token"])).status_code == 401


# ===========================================================================
# Admin promote / demote
# ===========================================================================
def test_promote_and_demote_flow(client, app, admin, regular):
    username = regular["username"]
    old_token = regular["token"]

    # auth / method checks
    assert client.patch("/user/" + username, json={"admin": True}).status_code == 401
    assert client.patch("/user/" + username, json={"admin": True}, headers=_h(regular)).status_code == 403
    # body validation
    r = client.patch("/user/" + username, data="nope", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400
    for bad in ({}, {"admin": "yes"}, {"admin": 1}, {"admin": None}, {"admin": [True]}):
        r = client.patch("/user/" + username, json=bad, headers=_h(admin))
        assert r.status_code == 422, (bad, r.status_code)
        assert any(e["field"] == "admin" for e in r.get_json()["errors"])
    # unknown user
    r = client.patch("/user/ghost", json={"admin": True}, headers=_h(admin))
    assert r.status_code == 404 and r.get_json()["code"] == "not_found"

    # promote viewer -> admin: bumps token_version, old token invalid, new login is admin
    r = client.patch("/user/" + username, json={"admin": True}, headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["data"]["username"] == "viewer" and body["data"]["admin"] is True
    assert "pwd" not in body["data"] and "token" not in body["data"]
    assert client.get("/me", headers=_h(old_token)).status_code == 401
    assert client.get("/me", headers=_h(old_token)).get_json()["code"] == "token_revoked"
    promoted = _create_login(client, username, regular["password"])
    assert promoted["admin"] is True
    assert client.get("/user", headers=_h(promoted)).status_code == 200   # admin-only read now allowed
    assert client.get("/settings", headers=_h(promoted)).status_code == 200
    rows = audit_rows(app, "user.promote")
    assert rows and rows[-1]["target"] == username

    # setting the same value is a no-op: 200 and no token_version bump
    r = client.patch("/user/" + username, json={"admin": True}, headers=_h(admin))
    assert r.status_code == 200 and r.get_json()["data"]["admin"] is True
    assert client.get("/user", headers=_h(promoted)).status_code == 200
    with models.db.session_context():
        assert models.User.query.filter_by(name=username).one().token_version == 1

    # demote back -> token_version bumps again, old token invalid, new token non-admin
    r = client.patch("/user/" + username, json={"admin": False}, headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json()["data"]["admin"] is False
    assert client.get("/me", headers=_h(promoted)).status_code == 401
    demoted = _create_login(client, username, regular["password"])
    assert demoted["admin"] is False
    assert client.get("/user", headers=_h(demoted)).status_code == 403
    rows = audit_rows(app, "user.demote")
    assert rows and rows[-1]["target"] == username

    # sole admin self-demote is refused as the last admin (account/token intact)
    r = client.patch("/user/" + admin["username"], json={"admin": False}, headers=_h(admin))
    assert r.status_code == 409
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "cannot_demote_last_admin"
    assert client.get("/user", headers=_h(admin)).status_code == 200
    # with a second admin, self-demote is refused as cannot_demote_self
    r = client.patch("/user/" + username, json={"admin": True}, headers=_h(admin))
    assert r.status_code == 200 and r.get_json()["data"]["admin"] is True
    r = client.patch("/user/" + admin["username"], json={"admin": False}, headers=_h(admin))
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "cannot_demote_self"
    assert client.get("/user", headers=_h(admin)).status_code == 200
    # the second admin can be demoted by the first (actor still admin; not self)
    r = client.patch("/user/" + username, json={"admin": False}, headers=_h(admin))
    assert r.status_code == 200 and r.get_json()["data"]["admin"] is False
    # promoting/demoting to the same value for self is a harmless 200 (no bump)
    r = client.patch("/user/" + admin["username"], json={"admin": True}, headers=_h(admin))
    assert r.status_code == 200 and r.get_json()["data"]["admin"] is True
    assert client.get("/user", headers=_h(admin)).status_code == 200


def _create_login(client, username, password):
    login = client.post("/login", json={"username": username, "password": password})
    assert login.status_code == 200, (login.status_code, login.get_data(as_text=True)[:300])
    return login.get_json()["data"]


# ===========================================================================
# Login throttling
# ===========================================================================
def test_login_throttle_after_five_failures(client, app, admin):
    _create_and_login(client, admin, "throttleuser", "ThrottlePass1")
    _create_and_login(client, admin, "otheruser", "OtherPass123")
    bad = {"username": "throttleuser", "password": "wrong-password"}
    good = {"username": "throttleuser", "password": "ThrottlePass1"}

    # first five failures are generic 401 invalid_credentials
    for i in range(5):
        r = client.post("/login", json=bad)
        assert r.status_code == 401, (i, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "invalid_credentials"
        assert "Retry-After" not in r.headers

    # 6th attempt is locked with 429 + Retry-After, even with the right password
    for attempt in range(2):
        r = client.post("/login", json=good)
        assert r.status_code == 429, (attempt, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "too_many_attempts"
        assert isinstance(body["data"]["retry_after"], int) and body["data"]["retry_after"] >= 1
        retry_after = r.headers.get("Retry-After")
        assert retry_after is not None and int(retry_after) >= 1
        assert int(retry_after) == body["data"]["retry_after"]
    # failure window: audit throttled attempts, no password leaked
    rows = audit_rows(app, "auth.login")
    assert any(row["result"] == "throttled" and row["target"] == "throttleuser" for row in rows)
    assert any(row["result"] == "failure" and row["target"] == "throttleuser" for row in rows)
    failures = [row for row in rows if row["result"] == "failure" and row["target"] == "throttleuser"]
    assert len(failures) == 5
    for row in failures + [row for row in rows if row["result"] == "throttled"]:
        assert "wrong-password" not in json.dumps(row)
        assert "ThrottlePass1" not in json.dumps(row)
        assert row["actor"] == "throttleuser"
        detail = json.loads(row["detail"] or "{}")
        assert "ip" in detail

    # other usernames from the same IP, and the same username from another IP, are unaffected
    assert client.post("/login", json={"username": "otheruser", "password": "OtherPass123"}).status_code == 200
    r = client.post("/login", json=good, environ_base={"REMOTE_ADDR": "10.9.8.7"})
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True)[:200])
    assert r.get_json()["data"]["username"] == "throttleuser"

    # the original (IP, username) pair remains locked
    assert client.post("/login", json=good).status_code == 429

    # after the lock expires a correct login succeeds and clears the counter
    with models.db.session_context():
        rows_rs = models.RuntimeState.query.filter(models.RuntimeState.key.like("login_fail:%")).all()
        assert rows_rs, "throttle state missing"
        for row in rows_rs:
            entry = json.loads(row.value)
            entry["locked_until"] = time.time() - 1
            entry["first_ts"] = time.time() - 1000
            models.set_runtime(row.key, entry)
    r = client.post("/login", json=good)
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True)[:200])
    # success cleared the pair's counter: four more failures are plain 401s, the
    # fifth still 401, and only the 6th is 429 again (i.e. no leftover failures).
    for i in range(5):
        r = client.post("/login", json=bad)
        assert r.status_code == 401, (i, r.status_code, r.get_data(as_text=True)[:200])
    r = client.post("/login", json=bad)
    assert r.status_code == 429


def test_successful_login_clears_failure_counter(client, admin):
    _create_and_login(client, admin, "clearme", "ClearMePass1")
    bad = {"username": "clearme", "password": "wrong-password"}
    good = {"username": "clearme", "password": "ClearMePass1"}
    for _ in range(4):
        assert client.post("/login", json=bad).status_code == 401
    assert client.post("/login", json=good).status_code == 200
    # if the counter had not been cleared, the next failure would be #5 (401)
    # and the one after that would already be a 429; with a cleared counter all
    # four are plain 401s and only the 5th failure locks.
    for _ in range(4):
        r = client.post("/login", json=bad)
        assert r.status_code == 401, r.get_data(as_text=True)[:200]
    assert client.post("/login", json=bad).status_code == 401
    assert client.post("/login", json=good).status_code == 429


# ===========================================================================
# Logout revocation
# ===========================================================================
def test_logout_revokes_only_the_presented_token(client, app, admin, regular):
    token = regular["token"]
    admin_token = admin["token"]
    assert client.get("/me", headers=_h(token)).status_code == 200
    with models.db.session_context():
        from vms.security import decode_token

        jti = decode_token(token)["jti"]
        assert jti

    # logout with a valid bearer -> 200 and the token is revoked
    r = client.post("/logout", headers=_h(token))
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok"}
    for path in ("/me", "/rtsps", "/stats", "/engine-instances", "/scans", "/settings"):
        rr = client.get(path, headers=_h(token))
        assert rr.status_code == 401, (path, rr.status_code)
        assert rr.get_json()["code"] == "token_revoked", (path, rr.get_json())
    # revoked_jti:<jti> persisted in RuntimeState; other tokens unaffected
    assert ("revoked_jti:" + jti) in _runtime_keys(app, "revoked_jti:")
    assert client.get("/me", headers=_h(admin_token)).status_code == 200
    fresh = _create_login(client, regular["username"], regular["password"])
    assert client.get("/me", headers=_h(fresh["token"])).status_code == 200
    # second logout is still 200
    assert client.post("/logout", headers=_h(fresh["token"])).status_code == 200
    assert client.get("/me", headers=_h(fresh["token"])).status_code == 401
    # admin token still fine after other users log out
    assert client.get("/me", headers=_h(admin_token)).status_code == 200
    # audit rows for logout (subject only, no token material)
    rows = audit_rows(app, "auth.logout")
    assert len(rows) >= 2
    assert rows[-1]["target"] == regular["username"]
    assert token not in json.dumps(rows[-1]) and fresh["token"] not in json.dumps(rows[-1])
    # the audit detail records a (truncated) jti hint, never the bearer token
    assert token not in json.dumps(rows[-1])


def test_logout_without_or_with_invalid_token_is_a_200_noop(client, admin):
    # no token
    r = client.post("/logout")
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}
    # invalid token
    r = client.post("/logout", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}
    # still-valid admin token is not affected by those calls
    assert client.get("/me", headers=_h(admin)).status_code == 200
    assert _runtime_keys(client.application, "revoked_jti:") == []
    # malformed json / wrong content type on logout is still a 200 no-op
    r = client.post("/logout", data="nope", content_type="application/json")
    assert r.status_code == 200


def test_purge_expired_revocations_and_token_revoked_code(client, app, admin, regular):
    from datetime import timedelta

    from vms.security import create_access_token, decode_token

    token = regular["token"]
    assert client.post("/logout", headers=_h(token)).status_code == 200
    assert client.get("/me", headers=_h(token)).status_code == 401
    keys = _runtime_keys(app, "revoked_jti:")
    assert len(keys) == 1
    with models.db.session_context():
        jti = decode_token(token)["jti"]
    assert keys == ["revoked_jti:" + jti]
    # purging in the past removes nothing; the live revocation stays effective
    with models.db.session_context():
        assert security.purge_expired_revocations(now=time.time() - 60) == 0
        # an already-expired revocation entry (e.g. a stale logout) is pruned
        models.set_runtime("revoked_jti:stale-entry", {"ts": time.time() - 100, "exp": time.time() - 10})
        assert security.purge_expired_revocations(now=time.time()) >= 1
    assert _runtime_keys(app, "revoked_jti:") == ["revoked_jti:" + jti]
    assert client.get("/me", headers=_h(token)).status_code == 401
    assert client.get("/me", headers=_h(token)).get_json()["code"] == "token_revoked"
    assert client.get("/me", headers=_h(admin)).status_code == 200
    # is_token_revoked helper contract
    with models.db.session_context():
        assert security.is_token_revoked({}) is False
        assert security.is_token_revoked({"jti": "no-such-jti"}) is False
        assert security.is_token_revoked({"jti": jti}) is True
        # an entry whose exp is 0/unknown is treated as revoked
        models.set_runtime("revoked_jti:no-exp", {"ts": time.time(), "exp": 0})
        assert security.is_token_revoked({"jti": "no-exp"}) is True
    # an expired token is rejected as token_expired (even without a revocation entry)
    with models.db.session_context():
        user = models.User.query.filter_by(name=regular["username"]).one()
        expired = create_access_token(
            identity=user.name,
            additional_claims={"uid": user.id, "admin": bool(user.admin), "ver": user.token_version or 0},
            expires_delta=timedelta(seconds=-10),
        )
    r = client.get("/me", headers=_h(expired))
    assert r.status_code == 401
    assert r.get_json()["code"] == "token_expired"


# ===========================================================================
# Audit endpoint
# ===========================================================================
def test_audit_endpoint_auth_and_shape(client, app, admin, regular):
    assert client.get("/audit").status_code == 401
    r = client.get("/audit", headers=_h(regular))
    assert r.status_code == 403
    # generate a few audit events via real API calls
    client.put("/settings", json={"values": {"engines.max_instances": 4}}, headers=_h(admin))
    client.post("/scans/start", headers=_h(admin))
    client.post("/logout", headers=_h(regular))

    r = client.get("/audit", headers=_h(admin))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    rows = body["data"]
    assert isinstance(rows, list) and rows
    for row in rows:
        assert set(row) == {"id", "created_at", "actor", "action", "target", "result", "detail"}
        assert isinstance(row["id"], int)
        assert isinstance(row["created_at"], str) and row["created_at"].endswith("Z")
        assert isinstance(row["action"], str) and row["action"]
        assert isinstance(row["detail"], (dict, str))
    # newest first
    assert [row["id"] for row in rows] == sorted([row["id"] for row in rows], reverse=True)
    actions = [row["action"] for row in rows]
    assert "settings.update" in actions and "scan.start" in actions and "auth.logout" in actions
    settings_row = next(row for row in rows if row["action"] == "settings.update")
    assert isinstance(settings_row["detail"], dict)
    assert settings_row["detail"]["fields"] == ["engines.max_instances"]
    assert settings_row["actor"] == "admin"
    # default limit 100
    assert len(rows) <= 100


def test_audit_filters_limit_and_wildcard_escaping(client, app, admin, regular):
    # start from an empty audit table so prefix/actor assertions are deterministic
    with models.db.session_context():
        models.AuditLog.query.delete()
        models.db.session.commit()
        models.AuditLog.write("promo.start", target="alice", actor="admin", detail={"admin": True})
        models.AuditLog.write("promo.end", target="bob", actor="admin", detail={"admin": False})
        models.AuditLog.write("upload.create", target="u1", actor="alice", detail={"size": 10})
        models.AuditLog.write("odd%action", target="t", actor="admin", detail="not-json")
        models.AuditLog.write("odd_action", target="t", actor="admin", detail="not-json")
        models.AuditLog.write("x", target="t", actor="nobody", detail="")
        # raw, non-JSON detail text (e.g. a legacy row) is returned as a string
        models.db.session.add(models.AuditLog(action="rawdetail", actor="admin", target="t",
                                              result="ok", detail="{broken"))
        models.db.session.commit()

    def get(**params):
        r = client.get("/audit", query_string=params, headers=_h(admin))
        return r

    # action prefix match (exact included)
    rows = get(action="promo.").get_json()["data"]
    assert {row["action"] for row in rows} == {"promo.start", "promo.end"}
    rows = get(action="promo.start").get_json()["data"]
    assert len(rows) == 1 and rows[0]["target"] == "alice"
    rows = get(action="upload").get_json()["data"]
    assert [row["action"] for row in rows] == ["upload.create"]
    # LIKE wildcards in the action filter are literal, not patterns
    rows = get(action="odd%").get_json()["data"]
    assert [row["action"] for row in rows] == ["odd%action"]
    rows = get(action="odd_").get_json()["data"]
    assert [row["action"] for row in rows] == ["odd_action"]
    assert get(action="%").get_json()["data"] == []
    assert get(action="nonexistent").get_json()["data"] == []
    # actor exact match; combined filters
    rows = get(actor="alice").get_json()["data"]
    assert [row["action"] for row in rows] == ["upload.create"]
    rows = get(actor="admin", action="promo.").get_json()["data"]
    assert {row["action"] for row in rows} == {"promo.start", "promo.end"}
    assert get(actor="ali").get_json()["data"] == []
    rows = get(actor="nobody").get_json()["data"]
    assert [row["action"] for row in rows] == ["x"]
    # detail is JSON-decoded when possible, left as raw string otherwise
    row = get(action="odd%").get_json()["data"][0]
    assert row["detail"] == "not-json"
    row = get(action="upload.create").get_json()["data"][0]
    assert row["detail"] == {"size": 10}
    row = get(action="x").get_json()["data"][0]
    assert row["detail"] == {}
    row = get(action="rawdetail").get_json()["data"][0]
    assert row["detail"] == "{broken"
    # limit (1..500, default 100)
    assert len(get(limit="1").get_json()["data"]) == 1
    assert len(get(limit="2").get_json()["data"]) == 2
    for bad in ("0", "-1", "501", "abc", "1.5"):
        r = get(limit=bad)
        assert r.status_code == 400, (bad, r.status_code)
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "invalid_request"
    # newest first even when filtering
    rows = get(action="promo.").get_json()["data"]
    assert [row["id"] for row in rows] == sorted([row["id"] for row in rows], reverse=True)


# ===========================================================================
# New endpoints participate in the auth matrix
# ===========================================================================
def test_new_endpoints_require_auth(client, admin, regular):
    # unauthenticated -> 401
    for method, path, body in (
        ("POST", "/me/password", {"current_password": "x", "new_password": "BrandNewPass9"}),
        ("PATCH", "/user/viewer", {"admin": True}),
        ("GET", "/audit", None),
        ("POST", "/uploads", {"filename": "a.mp4", "size": 10}),
        ("GET", "/uploads", None),
        ("GET", "/uploads/abc", None),
        ("PATCH", "/uploads/abc", None),
        ("POST", "/uploads/abc/complete", {}),
        ("DELETE", "/uploads/abc", None),
        ("GET", "/scans/schedule", None),
    ):
        r = client.open(path, method=method, json=body)
        assert r.status_code == 401, (method, path, r.status_code)
        assert r.get_json()["status"] == "fail"
    # viewer (non-admin) -> 403 for admin-only; /scans/schedule is readable
    for method, path, body in (
        ("POST", "/me/password", {"current_password": "x", "new_password": "BrandNewPass9"}),
        ("PATCH", "/user/viewer", {"admin": True}),
        ("GET", "/audit", None),
        ("POST", "/uploads", {"filename": "a.mp4", "size": 10}),
        ("GET", "/uploads", None),
        ("GET", "/uploads/abc", None),
        ("PATCH", "/uploads/abc", None),
        ("POST", "/uploads/abc/complete", {}),
        ("DELETE", "/uploads/abc", None),
    ):
        # /me/password with a bad current password is 403 invalid_password, not
        # an admin check: verify the code separately from authz.
        r = client.open(path, method=method, json=body, headers=_h(regular))
        assert r.status_code == 403, (method, path, r.status_code, r.get_data(as_text=True)[:150])
        body_json = r.get_json()
        assert body_json["status"] == "fail"
        if path == "/me/password":
            assert body_json["code"] == "invalid_password"
        else:
            assert body_json["code"] == "forbidden", (path, body_json)
    # schedule is readable by any authenticated user
    r = client.get("/scans/schedule", headers=_h(regular))
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"
