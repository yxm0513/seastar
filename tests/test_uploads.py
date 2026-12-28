"""Resumable uploads API + queue ingestion tests.

No agent process or real media tool is used: queued sessions are ingested by
calling the ScannerWorker ingestion method in-process with fake ffprobe/ffmpeg
scripts (see helpers.install_fake_media_tools).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import timedelta

from helpers import (
    audit_rows,
    install_fake_media_tools,
    make_rtsp,
)
from vms import config, library, models, settings
from vms.agent import Agent
from vms.scanner import ScannerWorker

CHUNK = library.CHUNK_SIZE_BYTES


def _h(token_or_user):
    token = token_or_user["token"] if isinstance(token_or_user, dict) else token_or_user
    return {"Authorization": "Bearer " + token}


def _set(client, admin, values):
    r = client.put("/settings", json={"values": values}, headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)[:400]
    return r.get_json()


def _configure(client, admin, video_root, **overrides):
    values = {
        "storage.video_root": str(video_root),
        "storage.min_free_gb": 0.0,
        "upload.enabled": True,
        "upload.max_file_size_gb": 20,
        "upload.session_retention_hours": 24,
    }
    values.update(overrides)
    _set(client, admin, values)


def _create(client, admin, filename="clip.mp4", size=8, sha256=None, headers=None):
    body = {"filename": filename, "size": size}
    if sha256 is not None:
        body["sha256"] = sha256
    return client.post("/uploads", json=body, headers=headers or _h(admin))


def _patch(client, admin, uid, offset, data, *, content_type="application/octet-stream", raw_header=None):
    headers = dict(_h(admin))
    value = raw_header if raw_header is not None else str(offset)
    if value is not False:
        headers["Upload-Offset"] = value
    kwargs = {"data": data, "headers": headers}
    if content_type is not None:
        kwargs["content_type"] = content_type
    return client.patch("/uploads/" + uid, **kwargs)


def _patch_all(client, admin, uid, payload):
    r = _patch(client, admin, uid, 0, payload)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["data"]["offset"] == len(payload)
    return r


def _complete(client, admin, uid, body=None):
    if body is None:
        return client.post("/uploads/%s/complete" % uid, headers=_h(admin))
    return client.post("/uploads/%s/complete" % uid, json=body, headers=_h(admin))


def _session(client, admin, uid, expect=200):
    r = client.get("/uploads/" + uid, headers=_h(admin))
    assert r.status_code == expect, (r.status_code, r.get_data(as_text=True)[:300])
    return r.get_json()


def _part(video_root, uid):
    return video_root / library.UPLOAD_STAGING_DIR / ("%s.part" % uid)


def _ingest(app, count=1):
    """Run the worker's upload-ingestion step count times inside an app context."""
    results = []
    with models.db.session_context():
        worker = ScannerWorker(app)
        for _ in range(count):
            results.append(worker._ingest_upload_once())
    return results


def _seed_upload(client, admin, tmp_path, monkeypatch, video_root, filename, payload, sha256=None):
    """Create + upload + complete a session; return its id."""
    r = _create(client, admin, filename=filename, size=len(payload), sha256=sha256)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    uid = r.get_json()["data"]["id"]
    _patch_all(client, admin, uid, payload)
    r = _complete(client, admin, uid)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert r.get_json()["data"]["state"] == "queued"
    return uid


# ===========================================================================
# Create: validation and error paths
# ===========================================================================
def test_create_upload_validation_errors(client, app, admin, video_root):
    _configure(client, admin, video_root)
    # malformed / non-object bodies
    for raw in ("nope", "[]", "123"):
        r = client.post("/uploads", data=raw, content_type="application/json", headers=_h(admin))
        assert r.status_code == 400, (raw, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["code"] == "invalid_request"
    # missing required keys
    for body in ({}, {"filename": "a.mp4"}, {"size": 5}):
        r = client.post("/uploads", json=body, headers=_h(admin))
        assert r.status_code == 400, (body, r.status_code)
        assert r.get_json()["code"] == "invalid_request"
    # bad filenames: path separators, hidden, control chars, unsupported ext, too long
    bad_names = [
        "/etc/passwd.mp4", "../evil.mp4", "sub/dir.mp4", "sub\\dir.mp4", "..", ".",
        ".hidden.mp4", ".mp4", "clip.txt", "clip", "clip.mp4.part", "a\x01b.mp4",
        "x" * 201 + ".mp4", 123, None, "", "   ", "bad name\x00.mp4",
    ]
    for bad in bad_names:
        r = client.post("/uploads", json={"filename": bad, "size": 8}, headers=_h(admin))
        assert r.status_code == 422, (bad, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "unsupported_format", (bad, body)
        assert any(e["field"] == "filename" for e in body["errors"]), (bad, body)
    # invalid sizes (key present but not a positive integer)
    for size in (0, -1, -100, "8", 8.5, True, False, None, [], {}):
        r = client.post("/uploads", json={"filename": "clip.mp4", "size": size}, headers=_h(admin))
        assert r.status_code == 422, (size, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["code"] == "invalid_size", (size, body)
        assert any(e["field"] == "size" for e in body["errors"]), (size, body)
    # invalid sha256
    for sha in ("xyz", "a" * 63, "g" * 64, 123, []):
        r = _create(client, admin, sha256=sha)
        assert r.status_code == 422, (sha, r.status_code)
        body = r.get_json()
        assert body["code"] == "validation_error"
        assert any(e["field"] == "sha256" for e in body["errors"]), (sha, body)
    # over the per-file limit
    _set(client, admin, {"upload.max_file_size_gb": 1})
    r = _create(client, admin, size=1024 ** 3 + 1)
    assert r.status_code == 413
    body = r.get_json()
    assert body["code"] == "file_too_large"
    assert body["data"] == {"size": 1024 ** 3 + 1, "max_bytes": 1024 ** 3}
    _set(client, admin, {"upload.max_file_size_gb": 20})
    # pure validation failures created nothing: no session, no staging dir, no marker
    assert client.get("/uploads", headers=_h(admin)).get_json()["data"] == []
    assert not (video_root / library.UPLOAD_STAGING_DIR).exists()
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    with models.db.session_context():
        assert models.UploadSession.query.count() == 0
    # uploads disabled
    _set(client, admin, {"upload.enabled": False})
    r = _create(client, admin)
    assert r.status_code == 409 and r.get_json()["code"] == "uploads_disabled"
    _set(client, admin, {"upload.enabled": True})
    # missing root
    _set(client, admin, {"storage.video_root": str(video_root / "does-not-exist")})
    r = _create(client, admin)
    assert r.status_code == 409 and r.get_json()["code"] == "root_unavailable"
    _set(client, admin, {"storage.video_root": str(video_root)})
    # insufficient space (size + storage.min_free_gb reserve exceeds free bytes)
    _set(client, admin, {"storage.min_free_gb": 1_000_000.0})
    r = _create(client, admin, size=8)
    assert r.status_code == 507, r.get_data(as_text=True)[:200]
    body = r.get_json()
    assert body["code"] == "insufficient_space"
    assert body["data"]["required_bytes"] == 8 + 1_000_000 * 1024 ** 3
    assert "free_bytes" in body["data"]
    _set(client, admin, {"storage.min_free_gb": 0.0})
    # nothing was created by the root/space/disabled failures either: the root
    # marker is only created after all validation and free-space checks pass,
    # and no session/part is written for a failed create.
    assert client.get("/uploads", headers=_h(admin)).get_json()["data"] == []
    assert not (video_root / library.UPLOAD_STAGING_DIR).exists()
    assert not any((video_root / library.UPLOAD_STAGING_DIR).glob("*"))
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    with models.db.session_context():
        assert models.UploadSession.query.count() == 0


# ===========================================================================
# Create: success, marker, unique target names, audit
# ===========================================================================
def test_create_upload_success_marker_and_unique_targets(client, app, admin, video_root):
    _configure(client, admin, video_root)
    payload = b"12345678"
    sha = hashlib.sha256(payload).hexdigest()
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    assert not (video_root / library.UPLOAD_STAGING_DIR).exists()

    r = _create(client, admin, filename="clip.mp4", size=8, sha256=sha.upper())
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert set(data) == {
        "id", "filename", "target_name", "size", "offset", "chunk_size", "state",
        "error", "video_id", "sha256", "created_by", "created_at", "updated_at",
        "completed_at",
    }
    uid = data["id"]
    assert len(uid) == 32 and all(c in "0123456789abcdef" for c in uid)
    assert data["filename"] == "clip.mp4" and data["target_name"] == "clip.mp4"
    assert data["size"] == 8 and data["offset"] == 0
    assert data["chunk_size"] == CHUNK
    assert data["state"] == "uploading" and data["error"] == ""
    assert data["video_id"] is None and data["completed_at"] is None
    assert data["sha256"] == sha                      # normalized lowercase
    assert data["created_by"] == "admin"
    assert data["created_at"] and data["updated_at"]
    # staging file exists (empty) and the root marker was asserted/created
    assert (video_root / library.ROOT_MARKER_NAME).is_file()
    part = _part(video_root, uid)
    assert part.is_file() and part.stat().st_size == 0
    assert _session(client, admin, uid)["data"] == data
    # audit
    rows = audit_rows(app, "upload.create")
    assert rows and rows[-1]["target"] == uid and rows[-1]["actor"] == "admin"
    assert "clip.mp4" in rows[-1]["detail"]

    # a second concurrent upload with the same name gets a unique target_name
    r2 = _create(client, admin, filename="clip.mp4", size=4)
    assert r2.status_code == 200
    d2 = r2.get_json()["data"]
    assert d2["target_name"] == "clip-1.mp4"
    # collision with an existing final library file is also suffixed
    (video_root / "existing.mp4").write_bytes(b"old")
    r3 = _create(client, admin, filename="existing.mp4", size=3)
    d3 = r3.get_json()["data"]
    assert d3["target_name"] == "existing-1.mp4"
    # a valid unusual basename (spaces, brackets, uppercase extension) is kept
    r4 = _create(client, admin, filename="My Clip (final) [v2].MP4", size=1)
    assert r4.status_code == 200, r4.get_data(as_text=True)[:200]
    d4 = r4.get_json()["data"]
    assert d4["filename"] == "My Clip (final) [v2].MP4"
    assert d4["target_name"] == d4["filename"]
    # all four sessions are listed newest first
    listed = client.get("/uploads", headers=_h(admin)).get_json()["data"]
    assert {row["id"] for row in listed} == {uid, d2["id"], d3["id"], d4["id"]}
    # unauthenticated / non-admin
    assert client.get("/uploads").status_code == 401
    assert client.get("/uploads", headers=_h("bad")).status_code == 401


# ===========================================================================
# Marker bootstrap policy (round 2)
# ===========================================================================
def test_create_upload_with_existing_records_and_missing_marker_fails(client, app, admin, video_root):
    _configure(client, admin, video_root)
    # existing library records: a missing marker may NOT be auto-created for them
    make_rtsp(app, file="existing.mp4", path=str(video_root), md5="e" * 32, info="info", thumbnail="t.png")
    make_rtsp(app, file="failed.mp4", path=str(video_root), md5="f" * 32, status=-1)
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    r = _create(client, admin, filename="new.mp4", size=8)
    assert r.status_code == 409, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "root_unavailable"
    assert ".seastart-root" in body["msg"] and "records exist" in body["msg"]
    # no side effects: marker, session, staging dir/part all absent
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    assert client.get("/uploads", headers=_h(admin)).get_json()["data"] == []
    assert not (video_root / library.UPLOAD_STAGING_DIR).exists()
    with models.db.session_context():
        assert models.UploadSession.query.count() == 0
        assert models.RTSP.query.count() == 2
    # removing every record makes it a fresh library again: bootstrap is allowed
    with models.db.session_context():
        for row in models.RTSP.query.all():
            models.db.session.delete(row)
        models.db.session.commit()
    r = _create(client, admin, filename="new.mp4", size=8)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert (video_root / library.ROOT_MARKER_NAME).is_file()
    assert (video_root / library.UPLOAD_STAGING_DIR).is_dir()
    assert _session(client, admin, r.get_json()["data"]["id"])["data"]["state"] == "uploading"


def test_create_upload_existing_records_allowed_after_marker_created(client, app, admin, video_root):
    _configure(client, admin, video_root)
    make_rtsp(app, file="existing.mp4", path=str(video_root), md5="e" * 32, info="info", thumbnail="t.png")
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    assert _create(client, admin, filename="blocked.mp4", size=8).status_code == 409
    # the admin creates the marker on the healthy mount (touch <root>/.seastart-root)
    assert library.ensure_root_marker(str(video_root)) is True
    r = _create(client, admin, filename="allowed.mp4", size=8)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert (video_root / library.ROOT_MARKER_NAME).is_file()
    assert client.get("/uploads", headers=_h(admin)).get_json()["data"][0]["filename"] == "allowed.mp4"


def test_create_upload_require_root_marker_false_bypasses_marker_policy(client, app, admin, video_root):
    _configure(client, admin, video_root, **{"scan.require_root_marker": False})
    make_rtsp(app, file="existing.mp4", path=str(video_root), md5="e" * 32, info="info", thumbnail="t.png")
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    r = _create(client, admin, filename="bypass.mp4", size=8)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    # bypass means no marker requirement AND no marker creation
    assert not (video_root / library.ROOT_MARKER_NAME).exists()
    uid = r.get_json()["data"]["id"]
    assert _part(video_root, uid).is_file()
    assert _session(client, admin, uid)["data"]["state"] == "uploading"


# ===========================================================================
# Chunk upload, pause/resume, complete
# ===========================================================================
def test_chunk_upload_pause_resume_and_complete(client, app, admin, video_root):
    _configure(client, admin, video_root)
    payload = b"0123456789"
    r = _create(client, admin, filename="resume me.mp4", size=len(payload))
    assert r.status_code == 200
    uid = r.get_json()["data"]["id"]

    # first chunk
    r = _patch(client, admin, uid, 0, payload[:4])
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == {
        "status": "ok",
        "data": {"id": uid, "offset": 4, "size": 10, "state": "uploading"},
    }
    assert _part(video_root, uid).read_bytes() == payload[:4]
    # "pause": the client re-reads the session / list and sees the server offset
    assert _session(client, admin, uid)["data"]["offset"] == 4
    listed = client.get("/uploads", headers=_h(admin)).get_json()["data"]
    assert next(row for row in listed if row["id"] == uid)["offset"] == 4
    # a stale offset is rejected, with the authoritative offset and size
    r = _patch(client, admin, uid, 0, payload[4:7])
    assert r.status_code == 409
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "invalid_offset"
    assert body["data"] == {"offset": 4, "size": 10}
    assert _part(video_root, uid).read_bytes() == payload[:4]
    # resume from the reported offset with the remaining chunks
    r = _patch(client, admin, uid, 4, payload[4:7])
    assert r.status_code == 200 and r.get_json()["data"]["offset"] == 7
    r = _patch(client, admin, uid, 7, payload[7:])
    assert r.status_code == 200
    assert r.get_json()["data"] == {"id": uid, "offset": 10, "size": 10, "state": "uploading"}
    assert _part(video_root, uid).read_bytes() == payload

    # complete without a body -> queued, part atomically renamed to the final file
    r = _complete(client, admin, uid)
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()["data"]
    assert data["state"] == "queued" and data["offset"] == 10 and data["size"] == 10
    assert data["completed_at"] is not None
    assert data["target_name"] == "resume me.mp4"
    assert not _part(video_root, uid).exists()
    final = video_root / "resume me.mp4"
    assert final.is_file() and final.read_bytes() == payload
    # list/detail show the completed session
    assert _session(client, admin, uid)["data"]["state"] == "queued"
    # audit completion
    rows = audit_rows(app, "upload.complete")
    assert rows and rows[-1]["target"] == uid
    detail = json.loads(rows[-1]["detail"])
    assert detail["sha256"] == ""  # no checksum was requested
    assert detail["target_name"] == "resume me.mp4" and detail["size"] == 10
    # a queued session cannot accept more chunks or be completed again
    r = _patch(client, admin, uid, 10, b"x")
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "invalid_state" and body["data"] == {"state": "queued"}
    r = _complete(client, admin, uid)
    assert r.status_code == 409 and r.get_json()["code"] == "invalid_state"


def test_chunk_validation_and_size_limits(client, app, admin, video_root):
    _configure(client, admin, video_root)
    r = _create(client, admin, filename="chunks.mp4", size=5)
    uid = r.get_json()["data"]["id"]

    # missing / wrong Content-Type -> 415
    r = client.patch("/uploads/" + uid, data=b"abcd", headers={**_h(admin), "Upload-Offset": "0"})
    assert r.status_code == 415, r.get_data(as_text=True)[:200]
    assert r.get_json()["code"] == "unsupported_media_type"
    r = client.patch("/uploads/" + uid, data=b"abcd", content_type="application/json",
                     headers={**_h(admin), "Upload-Offset": "0"})
    assert r.status_code == 415
    # missing / malformed Upload-Offset -> 400 (False means omit the header)
    for hdr in (False, "", "abc", "-1", "1.5", "0.0", " 1x"):
        r = _patch(client, admin, uid, 0, b"abcd", raw_header=hdr)
        assert r.status_code == 400, (hdr, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["code"] == "invalid_request"
    # unknown session (valid headers) -> 404
    r = _patch(client, admin, "0" * 32, 0, b"x")
    assert r.status_code == 404 and r.get_json()["code"] == "not_found"
    # empty chunk -> 400
    r = _patch(client, admin, uid, 0, b"")
    assert r.status_code == 400 and r.get_json()["code"] == "invalid_request"
    # chunk would exceed the declared total size -> 413
    r = _patch(client, admin, uid, 0, b"123456")
    assert r.status_code == 413
    body = r.get_json()
    assert body["code"] == "file_too_large"
    assert body["data"] == {"offset": 0, "size": 5, "received": 6}
    assert _part(video_root, uid).read_bytes() == b""
    # chunk larger than chunk_size -> 413 (separate session with a large declared size)
    r = _create(client, admin, filename="big.mp4", size=CHUNK + 100)
    big_id = r.get_json()["data"]["id"]
    r = _patch(client, admin, big_id, 0, b"x" * (CHUNK + 1))
    assert r.status_code == 413
    body = r.get_json()
    assert body["code"] == "file_too_large"
    assert body["data"]["received"] == CHUNK + 1 and body["data"]["chunk_size"] == CHUNK
    assert _part(video_root, big_id).stat().st_size == 0
    # partial upload then stale offset -> 409, correct offset works
    r = _patch(client, admin, uid, 0, b"12")
    assert r.status_code == 200 and r.get_json()["data"]["offset"] == 2
    r = _patch(client, admin, uid, 0, b"34")
    assert r.status_code == 409
    assert r.get_json()["data"] == {"offset": 2, "size": 5}
    r = _patch(client, admin, uid, 2, b"345")
    assert r.status_code == 200 and r.get_json()["data"]["offset"] == 5
    assert _complete(client, admin, uid).status_code == 200


def test_resume_reconciles_stored_offset_with_part_file(client, app, admin, video_root):
    _configure(client, admin, video_root)
    payload = b"0123456789"
    r = _create(client, admin, filename="reconcile.mp4", size=10)
    uid = r.get_json()["data"]["id"]
    assert _patch(client, admin, uid, 0, payload[:4]).status_code == 200
    # simulate a crash after the bytes hit the part file but before the DB commit:
    # the part file has 6 bytes while the stored offset is still 4.
    _part(video_root, uid).write_bytes(payload[:6])
    with models.db.session_context():
        row = models.db.session.get(models.UploadSession, uid)
        assert row.offset == 4
    # GET reconciles the offset from the actual part size and persists it
    assert _session(client, admin, uid)["data"]["offset"] == 6
    with models.db.session_context():
        row = models.db.session.get(models.UploadSession, uid)
        assert row.offset == 6
    # a client using the stale offset is told the authoritative one
    r = _patch(client, admin, uid, 4, payload[6:8])
    assert r.status_code == 409
    assert r.get_json()["data"] == {"offset": 6, "size": 10}
    # continue from the reconciled offset
    r = _patch(client, admin, uid, 6, payload[6:])
    assert r.status_code == 200 and r.get_json()["data"]["offset"] == 10
    assert _complete(client, admin, uid).status_code == 200
    assert (video_root / "reconcile.mp4").read_bytes() == payload

    # GET /uploads also reconciles every uploading session in the list
    r = _create(client, admin, filename="list-reconcile.mp4", size=5)
    uid2 = r.get_json()["data"]["id"]
    _part(video_root, uid2).write_bytes(b"ab")
    listed = client.get("/uploads", headers=_h(admin)).get_json()["data"]
    assert next(row for row in listed if row["id"] == uid2)["offset"] == 2
    with models.db.session_context():
        assert models.db.session.get(models.UploadSession, uid2).offset == 2


# ===========================================================================
# Complete: checksum handling
# ===========================================================================
def test_complete_with_sha256_success_mismatch_and_retry(client, app, admin, video_root):
    _configure(client, admin, video_root)
    payload = b"checksum-payload"
    good = hashlib.sha256(payload).hexdigest()
    bad = hashlib.sha256(b"something-else").hexdigest()

    # (a) sha256 recorded at creation; complete with no body verifies it
    uid = _seed_upload(client, admin, None, None, video_root, "a.mp4", payload, sha256=good)
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "queued" and sess["sha256"] == good
    assert (video_root / "a.mp4").read_bytes() == payload

    # (b) sha256 supplied only on complete
    r = _create(client, admin, filename="b.mp4", size=len(payload))
    uid = r.get_json()["data"]["id"]
    _patch_all(client, admin, uid, payload)
    r = _complete(client, admin, uid, {"sha256": good})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["data"]["state"] == "queued"
    assert r.get_json()["data"]["sha256"] == good
    assert (video_root / "b.mp4").read_bytes() == payload

    # (c) wrong sha256 -> 422 checksum_mismatch, state failed, part kept, no final
    r = _create(client, admin, filename="c.mp4", size=len(payload))
    uid = r.get_json()["data"]["id"]
    _patch_all(client, admin, uid, payload)
    r = _complete(client, admin, uid, {"sha256": bad})
    assert r.status_code == 422, r.get_data(as_text=True)[:300]
    body = r.get_json()
    assert body["code"] == "checksum_mismatch"
    assert body["data"] == {"expected": bad, "actual": good}
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "failed" and "sha256" in sess["error"].lower()
    assert _part(video_root, uid).is_file()                  # part kept for inspection
    assert not (video_root / "c.mp4").exists()              # no final file
    # a failed session accepts no chunks and cannot be completed
    r = _patch(client, admin, uid, len(payload), b"x")
    assert r.status_code == 409 and r.get_json()["code"] == "invalid_state"
    r = _complete(client, admin, uid, {"sha256": good})
    assert r.status_code == 409 and r.get_json()["code"] == "invalid_state"
    # deleting it cleans up the kept part and the session
    assert client.delete("/uploads/" + uid, headers=_h(admin)).status_code == 200
    assert not _part(video_root, uid).exists()

    # (d) body sha256 disagrees with the value recorded at creation -> 422 validation_error
    r = _create(client, admin, filename="d.mp4", size=len(payload), sha256=good)
    uid = r.get_json()["data"]["id"]
    _patch_all(client, admin, uid, payload)
    r = _complete(client, admin, uid, {"sha256": bad})
    assert r.status_code == 422
    body = r.get_json()
    assert body["code"] == "validation_error"
    assert any(e["field"] == "sha256" for e in body["errors"])
    # still uploading and completable with the correct checksum
    assert _session(client, admin, uid)["data"]["state"] == "uploading"
    r = _complete(client, admin, uid, {"sha256": good})
    assert r.status_code == 200 and r.get_json()["data"]["state"] == "queued"
    assert not (video_root / "d.mp4").exists() or (video_root / "d.mp4").read_bytes() == payload

    # (e) malformed sha256 in the complete body -> 422 validation_error
    r = _create(client, admin, filename="e.mp4", size=len(payload))
    uid = r.get_json()["data"]["id"]
    _patch_all(client, admin, uid, payload)
    for bad_body in ({"sha256": "xyz"}, {"sha256": "a" * 63}, {"sha256": 123}):
        r = _complete(client, admin, uid, bad_body)
        assert r.status_code == 422, (bad_body, r.status_code)
        body = r.get_json()
        assert body["code"] == "validation_error"
        assert any(e["field"] == "sha256" for e in body["errors"])
    assert _session(client, admin, uid)["data"]["state"] == "uploading"

    # (f) incomplete upload cannot be completed
    r = _create(client, admin, filename="f.mp4", size=10)
    uid = r.get_json()["data"]["id"]
    _patch(client, admin, uid, 0, b"1234")
    r = _complete(client, admin, uid)
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "invalid_offset" and body["data"] == {"offset": 4, "size": 10}
    assert _session(client, admin, uid)["data"]["state"] == "uploading"


# ===========================================================================
# List / detail
# ===========================================================================
def test_list_and_get_uploads_order_and_shape(client, app, admin, video_root):
    _configure(client, admin, video_root)
    r1 = _create(client, admin, filename="first.mp4", size=4)
    s1 = r1.get_json()["data"]["id"]
    r2 = _create(client, admin, filename="second.mp4", size=4)
    s2 = r2.get_json()["data"]["id"]
    # deterministic created_at ordering: s1 older, s2 newer
    with models.db.session_context():
        row1 = models.db.session.get(models.UploadSession, s1)
        row2 = models.db.session.get(models.UploadSession, s2)
        assert row1 is not None and row2 is not None
        row1.created_at = models.utcnow() - timedelta(minutes=5)
        row2.created_at = models.utcnow()
        models.db.session.commit()
    _patch(client, admin, s1, 0, b"ab")   # offset 2
    r = client.get("/uploads", headers=_h(admin))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    rows = body["data"]
    assert [row["id"] for row in rows] == [s2, s1]      # newest first
    row = next(x for x in rows if x["id"] == s1)
    assert row["offset"] == 2 and row["state"] == "uploading"
    for key in ("id", "filename", "target_name", "size", "offset", "chunk_size", "state",
                "error", "video_id", "sha256", "created_by", "created_at", "updated_at",
                "completed_at"):
        assert key in row, key
    # detail endpoint; unknown id -> 404; non-admin -> 403; anonymous -> 401
    assert _session(client, admin, s1)["data"]["offset"] == 2
    assert client.get("/uploads/" + "0" * 32, headers=_h(admin)).status_code == 404
    assert client.get("/uploads/" + s1, headers=_h("bogus")).status_code == 401


# ===========================================================================
# Delete / cancel by state
# ===========================================================================
def test_delete_upload_by_state(client, app, admin, video_root, tmp_path, monkeypatch):
    _configure(client, admin, video_root)
    install_fake_media_tools(tmp_path, monkeypatch)

    # uploading: part removed, session removed, audited
    uid = _create(client, admin, filename="up.mp4", size=4).get_json()["data"]["id"]
    _patch(client, admin, uid, 0, b"ab")
    assert _part(video_root, uid).is_file()
    r = client.delete("/uploads/" + uid, headers=_h(admin))
    assert r.status_code == 200 and r.get_json() == {"status": "ok", "data": {"id": uid, "deleted": True}}
    assert not _part(video_root, uid).exists()
    assert _session(client, admin, uid, expect=404)["code"] == "not_found"
    rows = audit_rows(app, "upload.cancel")
    assert rows and rows[-1]["target"] == uid
    assert json.loads(rows[-1]["detail"])["state"] == "uploading"

    # queued: final file and session removed; the target name becomes free again
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "queued.mp4", b"queued-data")
    final = video_root / "queued.mp4"
    assert final.is_file()
    r = client.delete("/uploads/" + uid, headers=_h(admin))
    assert r.status_code == 200
    assert not final.exists()
    assert _session(client, admin, uid, expect=404)["code"] == "not_found"
    r = _create(client, admin, filename="queued.mp4", size=4)
    assert r.status_code == 200
    assert r.get_json()["data"]["target_name"] == "queued.mp4"   # no stale reservation
    assert client.delete("/uploads/" + r.get_json()["data"]["id"], headers=_h(admin)).status_code == 200

    # ingested: history row dropped, final file + video record kept
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "ing.mp4", b"ingested-data")
    assert _ingest(app) == [True]
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "ingested" and sess["video_id"]
    final = video_root / "ing.mp4"
    row_before = client.get("/rtsps", headers=_h(admin)).get_json()["data"]
    r = client.delete("/uploads/" + uid, headers=_h(admin))
    assert r.status_code == 200
    assert final.is_file() and final.read_bytes() == b"ingested-data"
    rows = client.get("/rtsps", headers=_h(admin)).get_json()["data"]
    assert [x["id"] for x in rows] == [x["id"] for x in row_before]
    assert _session(client, admin, uid, expect=404)["code"] == "not_found"

    # ingesting: cancel is refused
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "busy.mp4", b"busy-data")
    with models.db.session_context():
        row = models.db.session.get(models.UploadSession, uid)
        row.state = "ingesting"
        models.db.session.commit()
    r = client.delete("/uploads/" + uid, headers=_h(admin))
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "invalid_state" and body["data"] == {"state": "ingesting"}
    assert (video_root / "busy.mp4").is_file()
    assert _session(client, admin, uid)["data"]["state"] == "ingesting"

    # missing id -> 404
    r = client.delete("/uploads/" + "0" * 32, headers=_h(admin))
    assert r.status_code == 404 and r.get_json()["code"] == "not_found"


# ===========================================================================
# Ingestion (queued -> ingesting -> ingested / failed)
# ===========================================================================
def test_upload_ingestion_creates_pending_video(client, app, admin, video_root, tmp_path, monkeypatch):
    _configure(client, admin, video_root)
    call_log = install_fake_media_tools(tmp_path, monkeypatch)
    payload = b"uploaded-video-bytes"
    md5 = hashlib.md5(payload).hexdigest()
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "Ingest Me.mp4", payload)
    # nothing is ingested until the worker runs; no scan is involved
    assert _session(client, admin, uid)["data"]["state"] == "queued"
    assert client.get("/rtsps", headers=_h(admin)).get_json()["data"] == []
    assert client.get("/scans", headers=_h(admin)).get_json()["data"] == []

    assert _ingest(app) == [True]
    assert _ingest(app) == [False]     # nothing left queued
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "ingested"
    assert sess["video_id"] is not None
    assert sess["error"] == "" and sess["offset"] == len(payload)
    assert sess["completed_at"] is not None

    rows = client.get("/rtsps", headers=_h(admin)).get_json()["data"]
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == sess["video_id"]
    assert row["file"] == "Ingest Me.mp4" and row["path"] == str(video_root)
    assert row["md5"] == md5
    assert "h264" in row["info"]
    assert row["thumbnail"] == md5 + ".png"
    assert (config.THUMBNAIL_DIR / row["thumbnail"]).is_file()
    assert row["state"] == "pending" and row["assignment_state"] == "pending"
    assert row["rtsp"] == "" and row["ff_conf"] == "" and row["instance_id"] is None
    assert row["scan_id"] is None                     # ingestion does not create/link a Scan
    assert row["status"] is None
    assert row["file_size"] == len(payload)
    assert row["mtime_ns"] == os.stat(video_root / "Ingest Me.mp4").st_mtime_ns
    assert row["missing_since"] is None
    # no Scan rows were created by ingestion
    assert client.get("/scans", headers=_h(admin)).get_json()["data"] == []
    with models.db.session_context():
        assert models.Scan.query.count() == 0
    # one ffprobe + one ffmpeg call for the ingested file
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert calls.count("ffprobe") == 1 and calls.count("ffmpeg") == 1
    # ingestion audited as the agent
    rows_audit = audit_rows(app, "upload.ingest")
    assert rows_audit and rows_audit[-1]["actor"] == "agent"
    assert rows_audit[-1]["result"] == "ok"
    assert json.loads(rows_audit[-1]["detail"])["video_id"] == sess["video_id"]


def test_upload_ingestion_reuses_duplicate_md5(client, app, admin, video_root, tmp_path, monkeypatch):
    _configure(client, admin, video_root)
    call_log = install_fake_media_tools(tmp_path, monkeypatch)
    payload = b"identical-upload-bytes"
    md5 = hashlib.md5(payload).hexdigest()
    u1 = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "copy-one.mp4", payload)
    assert _ingest(app) == [True]
    u2 = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "copy-two.mp4", payload)
    assert _ingest(app) == [True]
    s1, s2 = _session(client, admin, u1)["data"], _session(client, admin, u2)["data"]
    assert s1["state"] == s2["state"] == "ingested"
    assert s1["video_id"] != s2["video_id"]
    rows = {r["file"]: r for r in client.get("/rtsps", headers=_h(admin)).get_json()["data"]}
    assert set(rows) == {"copy-one.mp4", "copy-two.mp4"}
    assert rows["copy-two.mp4"]["md5"] == md5
    assert rows["copy-two.mp4"]["thumbnail"] == rows["copy-one.mp4"]["thumbnail"]
    assert rows["copy-two.mp4"]["info"] == rows["copy-one.mp4"]["info"]
    assert rows["copy-two.mp4"]["scan_id"] is None
    # second upload reused metadata and thumbnail: only one probe/thumbnail pass
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert calls.count("ffprobe") == 1 and calls.count("ffmpeg") == 1


def test_upload_ingestion_links_existing_row(client, app, admin, video_root, tmp_path, monkeypatch):
    _configure(client, admin, video_root)
    install_fake_media_tools(tmp_path, monkeypatch)
    payload = b"already-indexed-bytes"
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "linked.mp4", payload)
    # an auto-scan already indexed the same path/file while the upload was in flight
    existing_id = make_rtsp(
        app, file="linked.mp4", path=str(video_root), md5="", info="", thumbnail="",
        status=None, assignment_state="pending", instance_id=None, rtsp="", ff_conf="",
        missing_since=models.utcnow() - timedelta(hours=2), file_size=None, mtime_ns=None,
    )
    assert _ingest(app) == [True]
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "ingested" and sess["video_id"] == existing_id
    rows = client.get("/rtsps", headers=_h(admin)).get_json()["data"]
    assert len(rows) == 1 and rows[0]["id"] == existing_id
    assert rows[0]["missing_since"] is None           # file is back
    assert rows[0]["file_size"] == len(payload)
    assert rows[0]["mtime_ns"] == os.stat(video_root / "linked.mp4").st_mtime_ns
    assert rows[0]["state"] == "pending"
    assert rows[0]["md5"] == "" and rows[0]["info"] == ""   # linked, not re-analyzed


def test_upload_ingestion_failure_and_interrupted_requeue(client, app, admin, video_root, tmp_path, monkeypatch):
    _configure(client, admin, video_root)
    install_fake_media_tools(tmp_path, monkeypatch)

    # final file disappears before ingestion -> failed, no video row, audit failure
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "missing-final.mp4", b"final-data")
    (video_root / "missing-final.mp4").unlink()
    assert _ingest(app) == [True]
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "failed" and sess["video_id"] is None
    assert "missing" in sess["error"].lower()
    assert client.get("/rtsps", headers=_h(admin)).get_json()["data"] == []
    rows = audit_rows(app, "upload.ingest_failed")
    assert rows and rows[-1]["target"] == uid
    assert rows[-1]["actor"] == "agent" and rows[-1]["result"] == "failed"
    assert "missing" in json.loads(rows[-1]["detail"])["error"].lower()
    # failed session can be deleted and its (empty) part cleaned up
    assert client.delete("/uploads/" + uid, headers=_h(admin)).status_code == 200

    # an "ingesting" session left behind by a crashed worker is requeued on
    # worker startup and then ingested successfully
    uid = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "requeue.mp4", b"requeue-data")
    with models.db.session_context():
        row = models.db.session.get(models.UploadSession, uid)
        row.state = "ingesting"
        models.db.session.commit()
    stop = threading.Event()
    stop.set()
    ScannerWorker(app, stop_event=stop).run()     # startup requeue pass only (stop set)
    assert _session(client, admin, uid)["data"]["state"] == "queued"
    assert _ingest(app) == [True]
    sess = _session(client, admin, uid)["data"]
    assert sess["state"] == "ingested" and sess["video_id"]
    rows = client.get("/rtsps", headers=_h(admin)).get_json()["data"]
    assert [r["file"] for r in rows] == ["requeue.mp4"]


# ===========================================================================
# Agent housekeeping: expired uploads / old history / JWT revocations
# ===========================================================================
def test_agent_housekeeping_expires_stale_uploads_and_purges_revocations(client, app, admin, video_root, tmp_path, monkeypatch):
    _configure(client, admin, video_root)
    install_fake_media_tools(tmp_path, monkeypatch)
    stale = _create(client, admin, filename="stale.mp4", size=4).get_json()["data"]["id"]
    _patch(client, admin, stale, 0, b"ab")
    fresh = _create(client, admin, filename="fresh.mp4", size=4).get_json()["data"]["id"]
    _patch(client, admin, fresh, 0, b"ab")
    queued = _seed_upload(client, admin, tmp_path, monkeypatch, video_root, "queued-keep.mp4", b"queued-keep")
    with models.db.session_context():
        now_utc = models.utcnow()
        row = models.db.session.get(models.UploadSession, stale)
        row.updated_at = now_utc - timedelta(hours=48)
        row2 = models.db.session.get(models.UploadSession, fresh)
        row2.updated_at = now_utc
        # an old terminal history row is purged after 7 days
        old_term = models.UploadSession(
            id="oldterminal0000000000000000000000", filename="old.mp4", target_name="old.mp4",
            size=1, offset=1, chunk_size=CHUNK, state="ingested", error="", video_id=None,
            created_by="admin", created_at=now_utc - timedelta(days=9),
            updated_at=now_utc - timedelta(days=9),
        )
        models.db.session.add(old_term)
        # expired and live JWT revocations
        models.set_runtime("revoked_jti:expired-one", {"ts": time.time() - 100, "exp": time.time() - 10})
        models.set_runtime("revoked_jti:live-one", {"ts": time.time(), "exp": time.time() + 3600})
        models.db.session.commit()

    agent = Agent(app, keep_running=True, enable_scan=False, enable_governance=False)
    with models.db.session_context():
        agent._housekeeping(settings.get_flat(), time.time())

    s_stale = _session(client, admin, stale)["data"]
    assert s_stale["state"] == "expired"
    assert "expired" in s_stale["error"]
    assert not _part(video_root, stale).exists()
    s_fresh = _session(client, admin, fresh)["data"]
    assert s_fresh["state"] == "uploading" and _part(video_root, fresh).is_file()
    s_queued = _session(client, admin, queued)["data"]
    assert s_queued["state"] == "queued" and (video_root / "queued-keep.mp4").is_file()
    # old terminal session row purged; queued (not terminal) kept
    with models.db.session_context():
        assert models.db.session.get(models.UploadSession, "oldterminal0000000000000000000000") is None
        assert models.db.session.get(models.UploadSession, queued) is not None
        # expired revocation removed, live one kept
        assert models.get_runtime("revoked_jti:expired-one") is None
        assert models.get_runtime("revoked_jti:live-one") is not None
