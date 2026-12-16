"""Library/media API tests: videos, tags, search, media auth, deletion, markdown."""
from __future__ import annotations

import os
from urllib.parse import quote

from helpers import audit_rows, db_count, get_row, make_instance, make_rtsp
from vms import config, models

FAKE_VIDEO = b"FAKE-MP4-CONTENT-0123456789"


def _h(token_or_user):
    token = token_or_user["token"] if isinstance(token_or_user, dict) else token_or_user
    return {"Authorization": "Bearer " + token}


def _write(path, data=FAKE_VIDEO):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _video_row(app, video_root, name="clip.mp4", subdir="", **kw):
    """Create a real media file under the video root and a matching RTSP row."""
    directory = video_root / subdir if subdir else video_root
    file_path = _write(directory / name)
    kw.setdefault("path", str(directory))
    kw.setdefault("file", name)
    kw.setdefault("md5", "md5-" + name)
    kw.setdefault("tags", "")
    kw.setdefault("comments", "")
    kw.setdefault("info", "info for " + name)
    rid = make_rtsp(app, **kw)
    return rid, file_path


# ===========================================================================
# /rtsps, /rtsp/<id>
# ===========================================================================
def test_rtsps_list_serialization_and_pagination(client, app, admin, regular):
    inst = make_instance(app, 9100, observed="running", desired="running")
    pending_id = make_rtsp(app, rtsp="", file="pending.mp4", path="/videos",
                           md5="m-pending", tags="t", comments="c", info="i")
    active_id = make_rtsp(app, rtsp="rtsp://192.168.1.5:9100/%d" % 2, file="active.mp4",
                          path="/videos", instance_id=inst, assignment_state="active",
                          ff_conf="9100.yml", md5="m-active")
    for n in range(33):
        make_rtsp(app, rtsp="", file="f%02d.mp4" % n, path="/videos")
    total = 35

    r = client.get("/rtsps", headers=_h(regular))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    items = body["data"]
    assert isinstance(items, list) and len(items) == total
    ids = [item["id"] for item in items]
    assert ids == sorted(ids, reverse=True)  # newest first
    required = {
        "id", "md5", "rtsp", "file", "path", "ff_conf", "thumbnail", "tags",
        "info", "comments", "status", "scan_id", "date_added", "instance_id",
        "assignment_state", "state",
    }
    for item in items:
        assert required <= set(item)

    by_id = {item["id"]: item for item in items}
    pending = by_id[pending_id]
    assert pending["state"] == "pending" and pending["assignment_state"] == "pending"
    assert pending["rtsp"] == "" and pending["instance_id"] is None
    assert pending["tags"] == "t" and pending["comments"] == "c" and pending["info"] == "i"
    active = by_id[active_id]
    assert active["state"] == "active" and active["assignment_state"] == "active"
    assert active["rtsp"] == "rtsp://192.168.1.5:9100/2"
    assert active["instance_id"] == inst and active["ff_conf"] == "9100.yml"
    assert active["file"] == "active.mp4" and active["path"] == "/videos"
    assert isinstance(active["date_added"], str)

    # paginated view: 30 per page, newest first
    r = client.get("/rtsps/1", headers=_h(regular))
    assert r.status_code == 200
    page = r.get_json()["data"]
    assert page["total"] == total
    assert len(page["items"]) == 30
    assert [x["id"] for x in page["items"]] == ids[:30]
    r = client.get("/rtsps/2", headers=_h(regular))
    page2 = r.get_json()["data"]
    assert page2["total"] == total and len(page2["items"]) == 5
    assert [x["id"] for x in page2["items"]] == ids[30:]
    # out-of-range and non-positive pages are empty, not errors
    for bad_page in (0, 3, 99):
        r = client.get("/rtsps/%d" % bad_page, headers=_h(regular))
        assert r.status_code == 200
        assert r.get_json()["data"] == {"items": [], "total": total}
    assert client.get("/rtsps").status_code == 401


def test_rtsp_get_and_update_tags_comments(client, app, admin, regular):
    rid = make_rtsp(app, rtsp="", file="clip.mp4", path="/videos", md5="m1", tags="old",
                    comments="old comment", info="ffprobe info")
    r = client.get("/rtsp/%d" % rid, headers=_h(regular))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["data"]["id"] == rid and body["data"]["tags"] == "old"
    assert body["info"] == "ffprobe info"

    # any authenticated user may edit tags/comments
    r = client.put("/rtsp/%d" % rid, json={"tags": "a, b", "comments": "hello 世界"}, headers=_h(regular))
    assert r.status_code == 200 and r.get_json()["status"] == "ok"
    data = client.get("/rtsp/%d" % rid, headers=_h(regular)).get_json()["data"]
    assert data["tags"] == "a, b" and data["comments"] == "hello 世界"
    # "form" wrapper is accepted as well; partial updates leave the other field alone
    r = client.put("/rtsp/%d" % rid, json={"form": {"tags": "only-tag"}}, headers=_h(regular))
    assert r.status_code == 200
    data = client.get("/rtsp/%d" % rid, headers=_h(regular)).get_json()["data"]
    assert data["tags"] == "only-tag" and data["comments"] == "hello 世界"
    r = client.put("/rtsp/%d" % rid, json={"comments": None}, headers=_h(regular))
    assert r.status_code == 200
    assert client.get("/rtsp/%d" % rid, headers=_h(regular)).get_json()["data"]["comments"] == ""
    # validation
    for payload in ({"tags": 123}, {"tags": ["a"]}, {"comments": {"x": 1}}, {}, {"form": "x"}, {"form": {}}):
        r = client.put("/rtsp/%d" % rid, json=payload, headers=_h(regular))
        assert r.status_code == 422, (payload, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "validation_error"
    # malformed / missing
    r = client.put("/rtsp/%d" % rid, data="x", content_type="application/json", headers=_h(regular))
    assert r.status_code == 400
    assert client.put("/rtsp/9999", json={"tags": "x"}, headers=_h(regular)).status_code == 404
    assert client.get("/rtsp/9999", headers=_h(regular)).status_code == 404
    assert client.put("/rtsp/%d" % rid, json={"tags": "x"}).status_code == 401


def test_rtsps_batch_update(client, app, admin, regular):
    ids = [
        make_rtsp(app, rtsp="", file="a.mp4", path="/videos", tags="x"),
        make_rtsp(app, rtsp="", file="b.mp4", path="/videos", tags="x"),
        make_rtsp(app, rtsp="", file="c.mp4", path="/videos", tags="x"),
    ]
    r = client.put("/rtsps", json={"ids": ids[:2], "form": {"tags": "batch", "comments": "bc"}}, headers=_h(regular))
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()["data"]
    assert {item["id"] for item in data} == set(ids[:2])
    for row_id in ids[:2]:
        row = client.get("/rtsp/%d" % row_id, headers=_h(regular)).get_json()["data"]
        assert row["tags"] == "batch" and row["comments"] == "bc"
    # untouched third row
    row = client.get("/rtsp/%d" % ids[2], headers=_h(regular)).get_json()["data"]
    assert row["tags"] == "x" and row["comments"] == ""
    # top-level (non-form) payload is also accepted
    r = client.put("/rtsps", json={"ids": ids[2:], "tags": "solo"}, headers=_h(regular))
    assert r.status_code == 200
    assert client.get("/rtsp/%d" % ids[2], headers=_h(regular)).get_json()["data"]["tags"] == "solo"
    # ids as numeric strings are accepted
    r = client.put("/rtsps", json={"ids": [str(ids[0])], "form": {"comments": "str-id"}}, headers=_h(regular))
    assert r.status_code == 200
    # unknown ids are ignored, empty ids is a no-op
    r = client.put("/rtsps", json={"ids": [9999], "form": {"tags": "x"}}, headers=_h(regular))
    assert r.status_code == 200 and r.get_json()["data"] == []
    r = client.put("/rtsps", json={"ids": [], "form": {"tags": "x"}}, headers=_h(regular))
    assert r.status_code == 200 and r.get_json()["data"] == []
    # validation
    for payload in (
        {},
        {"ids": None},
        {"ids": "1"},
        {"ids": [True]},
        {"ids": [0]},
        {"ids": ["abc"]},
        {"ids": ids},
        {"ids": ids, "form": {}},
        {"ids": ids, "form": {"tags": 1}},
    ):
        r = client.put("/rtsps", json=payload, headers=_h(regular))
        assert r.status_code in (400, 422), (payload, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["status"] == "fail"
    assert client.put("/rtsps", json={"ids": ids, "form": {"tags": "z"}}).status_code == 401


# ===========================================================================
# Tags / search / md5
# ===========================================================================
def test_tags_endpoints(client, app, admin, regular):
    a = make_rtsp(app, file="a.mp4", path="/v", tags="alpha,beta")
    b = make_rtsp(app, file="b.mp4", path="/v", tags="alpha，中文")
    c = make_rtsp(app, file="c.mp4", path="/v", tags="beta", status=-1)
    d = make_rtsp(app, file="d.mp4", path="/v", tags=" alpha , gamma ")
    r = client.get("/tags", headers=_h(regular))
    assert r.status_code == 200
    data = r.get_json()["data"]
    by_tag = {entry["tags"]: entry for entry in data}
    assert set(by_tag) == {"alpha", "beta", "gamma", "中文"}
    assert by_tag["alpha"]["count"] == 3
    assert {x["id"] for x in by_tag["alpha"]["obj"]} == {a, b, d}
    assert by_tag["beta"]["count"] == 1
    assert {x["id"] for x in by_tag["beta"]["obj"]} == {a}   # status=-1 row excluded
    assert by_tag["gamma"]["count"] == 1
    assert by_tag["中文"]["count"] == 1
    # sorted by count desc then tag name
    assert data[0]["tags"] == "alpha"
    assert [entry["count"] for entry in data] == sorted([entry["count"] for entry in data], reverse=True)

    r = client.get("/tag/alpha", headers=_h(regular))
    assert r.status_code == 200
    assert {x["id"] for x in r.get_json()["data"]} == {a, b, d}
    r = client.get("/tag/beta", headers=_h(regular))
    assert {x["id"] for x in r.get_json()["data"]} == {a}
    r = client.get("/tag/" + quote("中文"), headers=_h(regular))
    assert [x["id"] for x in r.get_json()["data"]] == [b]
    r = client.get("/tag/nope", headers=_h(regular))
    assert r.get_json()["data"] == []
    assert client.get("/tags").status_code == 401
    assert client.get("/tag/alpha").status_code == 401


def test_search_matches_fields_and_escapes_wildcards(client, app, admin, regular):
    a = make_rtsp(app, file="100%_test.mp4", path="/videos", rtsp="rtsp://1.2.3.4:9100/1",
                  ff_conf="9100.yml", tags="pow", comments="100 percent", info="h264 720p")
    b = make_rtsp(app, file="normal.mp4", path="/videos", rtsp="rtsp://1.2.3.4:9100/2",
                  ff_conf="9100.yml", tags="other", comments="nothing", info="aac")
    c = make_rtsp(app, file="hundred.mp4", path="/videos", rtsp="rtsp://1.2.3.4:9101/3",
                  ff_conf="9101.yml", tags="", comments="100 percent", info="")

    def ids_for(q, **extra):
        r = client.get("/search", query_string={"q": q, **extra}, headers=_h(regular))
        assert r.status_code == 200, (q, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "ok"
        return body["data"]

    data = ids_for("100%")
    assert data["total"] == 1 and [x["id"] for x in data["items"]] == [a]
    data = ids_for("100%_")
    assert data["total"] == 1 and [x["id"] for x in data["items"]] == [a]
    data = ids_for("_")
    assert [x["id"] for x in data["items"]] == [a]      # underscore matched literally
    data = ids_for("%")
    assert [x["id"] for x in data["items"]] == [a]      # percent matched literally
    # "100_" is not a substring of any file name.  If _ were treated as a SQL
    # wildcard this would match "100%" in a; escaping must return nothing.
    assert ids_for("100_")["total"] == 0
    assert ids_for("0_")["total"] == 0
    data = ids_for("percent")
    assert {x["id"] for x in data["items"]} == {a, c}
    assert [x["id"] for x in ids_for("pow")["items"]] == [a]
    assert [x["id"] for x in ids_for("normal")["items"]] == [b]
    assert [x["id"] for x in ids_for("9100/2")["items"]] == [b]
    assert {x["id"] for x in ids_for("rtsp://1.2.3.4:9100")["items"]} == {a, b}
    assert [x["id"] for x in ids_for("h264")["items"]] == [a]
    # empty query returns everything, newest first
    data = ids_for("")
    assert data["total"] == 3
    assert [x["id"] for x in data["items"]] == [c, b, a]
    assert ids_for("   ")["total"] == 3
    # pagination
    data = ids_for("", page="1")
    assert data["total"] == 3 and len(data["items"]) == 3
    data = ids_for("", page="2")
    assert data == {"items": [], "total": 3}
    for bad in ("0", "-1", "abc"):
        r = client.get("/search", query_string={"q": "", "page": bad}, headers=_h(regular))
        assert r.status_code == 400, bad
        assert r.get_json()["code"] == "invalid_request"
    assert client.get("/search", query_string={"q": "x"}).status_code == 401


def test_md5_lookup(client, app, admin, regular):
    a = make_rtsp(app, file="a.mp4", path="/v", md5="abc123")
    b = make_rtsp(app, file="b.mp4", path="/v", md5="abc123")
    make_rtsp(app, file="c.mp4", path="/v", md5="zzz")
    r = client.get("/md5/abc123", headers=_h(regular))
    assert r.status_code == 200
    assert [x["id"] for x in r.get_json()["data"]] == [a, b]
    assert [x["id"] for x in client.get("/md5/zzz", headers=_h(regular)).get_json()["data"]] == [3]
    assert client.get("/md5/none", headers=_h(regular)).get_json()["data"] == []
    assert client.get("/md5/abc123").status_code == 401


# ===========================================================================
# Media auth: /video/<id>, /thumbnail/<name>
# ===========================================================================
def test_media_requires_auth_and_serves_with_query_jwt(client, app, admin, regular, video_root):
    thumb = _write(config.THUMBNAIL_DIR / "thumb-one.png", b"PNG-DATA")
    rid, file_path = _video_row(app, video_root, name="clip one.mp4", subdir="sub dir",
                                rtsp="", tags="")

    # ---- video ----
    r = client.get("/video/%d" % rid)
    assert r.status_code == 401 and r.is_json
    r = client.get("/video/%d" % rid, headers=_h(regular))
    assert r.status_code == 200, r.get_data(as_text=True)[:200]
    assert r.data == FAKE_VIDEO
    r = client.get("/video/%d" % rid, headers=_h(admin))
    assert r.status_code == 200 and r.data == FAKE_VIDEO
    # media URLs accept ?jwt= (for <video>/<img> tags)
    r = client.get("/video/%d?jwt=%s" % (rid, regular["token"]))
    assert r.status_code == 200 and r.data == FAKE_VIDEO
    r = client.get("/video/%d?jwt=not-a-token" % rid)
    assert r.status_code == 401 and r.is_json
    r = client.get("/video/%d" % rid, headers={"Authorization": "Bearer bad"})
    assert r.status_code == 401
    # query JWT is only accepted on media routes, not general APIs
    r = client.get("/me?jwt=%s" % regular["token"])
    assert r.status_code == 401
    # Range / conditional requests work through send_from_directory
    r = client.get("/video/%d" % rid, headers={**_h(regular), "Range": "bytes=0-3"})
    assert r.status_code in (206, 200)
    assert r.data[:4] == b"FAKE"

    # ---- thumbnail ----
    r = client.get("/thumbnail/thumb-one.png")
    assert r.status_code == 401 and r.is_json
    r = client.get("/thumbnail/thumb-one.png", headers=_h(regular))
    assert r.status_code == 200 and r.data == b"PNG-DATA"
    r = client.get("/thumbnail/thumb-one.png?jwt=%s" % regular["token"])
    assert r.status_code == 200 and r.data == b"PNG-DATA"
    r = client.get("/thumbnail/thumb-one.png?jwt=bad")
    assert r.status_code == 401
    r = client.get("/thumbnail/missing.png", headers=_h(regular))
    assert r.status_code == 404 and r.is_json

    # ---- traversal / invalid names: never serve files outside THUMBNAIL_DIR ----
    secret = _write(config.DATA_DIR / "secret.txt", b"TOP-SECRET-DATA")
    for path in (
        "/thumbnail/..%2Fsecret.txt",
        "/thumbnail/%2e%2e%2fsecret.txt",
        "/thumbnail/..%2F..%2Fvms%2Fconfig.py",
        "/thumbnail/%2e%2e%2f%2e%2e%2fvms%2fconfig.py",
        "/thumbnail/sub%2Fdir%2Ffile.png",
        "/thumbnail/%2Fetc%2Fpasswd",
        "/thumbnail/..%5Csecret.txt",
    ):
        r = client.get(path, headers=_h(regular))
        body = r.get_data()
        assert r.status_code == 404, (path, r.status_code)
        assert b"TOP-SECRET" not in body and b"JWT_SECRET" not in body, path
        assert r.is_json, (path, r.headers.get("Content-Type"))
    # ensure the secret itself is still there (we only proved it is not served)
    assert secret.read_bytes() == b"TOP-SECRET-DATA"
    assert thumb.exists()

    # nonexistent / incomplete records -> JSON 404 (not HTML)
    r = client.get("/video/9999", headers=_h(regular))
    assert r.status_code == 404 and r.is_json
    pending = make_rtsp(app, rtsp="", file="", path="")
    r = client.get("/video/%d" % pending, headers=_h(regular))
    assert r.status_code == 404 and r.is_json
    missing_file = make_rtsp(app, rtsp="", file="gone.mp4", path=str(video_root))
    r = client.get("/video/%d" % missing_file, headers=_h(regular))
    assert r.status_code == 404 and r.is_json
    assert client.get("/video/9999").status_code == 401


# ===========================================================================
# Deletion safety
# ===========================================================================
def test_delete_video_moves_file_to_trash_and_removes_row(client, app, admin, regular, video_root):
    thumb = _write(config.THUMBNAIL_DIR / "del-thumb.png", b"PNG")
    rid, file_path = _video_row(app, video_root, name="clip.mp4", subdir="sub",
                                thumbnail="del-thumb.png", tags="keep")
    assert file_path.exists()
    # only admins may delete, and only with a token
    r = client.delete("/rtsp/%d" % rid, headers=_h(regular))
    assert r.status_code == 403
    assert client.delete("/rtsp/%d" % rid).status_code == 401
    assert file_path.exists() and db_count(client.application, models.RTSP) == 1

    r = client.delete("/rtsp/%d" % rid, headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["data"] == {"id": rid, "deleted": True}
    # row and thumbnail are gone; the media file was moved (not deleted) into trash
    assert get_row(client.application, models.RTSP, rid) is None
    assert not file_path.exists()
    assert not thumb.exists()
    trash = video_root / config.TRASH_DIR_NAME
    entries = sorted(os.listdir(trash))
    assert len(entries) == 1, entries
    name = entries[0]
    assert name.startswith("%d-" % rid) and name.endswith("-clip.mp4"), name
    assert (trash / name).read_bytes() == FAKE_VIDEO
    # follow-up GET is a JSON 404
    assert client.get("/rtsp/%d" % rid, headers=_h(regular)).status_code == 404
    # audit written
    rows = audit_rows(app, "video.delete")
    assert rows and rows[-1]["target"] == str(rid)


def test_delete_video_missing_file_still_removes_row(client, app, admin, video_root):
    rid = make_rtsp(app, rtsp="", file="missing.mp4", path=str(video_root / "gone"), md5="m")
    r = client.delete("/rtsp/%d" % rid, headers=_h(admin))
    assert r.status_code == 200
    assert get_row(client.application, models.RTSP, rid) is None
    trash = video_root / config.TRASH_DIR_NAME
    assert not trash.exists() or os.listdir(trash) == []


def test_delete_video_refuses_files_outside_root_or_directories(client, app, admin, tmp_path, video_root):
    # 1. file outside the configured video root -> refused, row + file intact
    outside = _write(tmp_path / "outside.mp4", b"OUTSIDE")
    rid_out = make_rtsp(app, rtsp="", file="outside.mp4", path=str(tmp_path), md5="m1")
    r = client.delete("/rtsp/%d" % rid_out, headers=_h(admin))
    assert r.status_code == 500, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "fail" and body["code"] == "delete_failed"
    assert rid_out and get_row(client.application, models.RTSP, rid_out) is not None
    assert outside.read_bytes() == b"OUTSIDE"

    # 2. path traversal in the record's file name -> refused, outside file intact
    rid_trav = make_rtsp(app, rtsp="", file="../outside.mp4", path=str(video_root), md5="m2")
    r = client.delete("/rtsp/%d" % rid_trav, headers=_h(admin))
    assert r.status_code == 500
    assert get_row(client.application, models.RTSP, rid_trav) is not None
    assert outside.read_bytes() == b"OUTSIDE"

    # 3. record pointing at a directory -> refused, row intact
    directory = video_root / "adir"
    directory.mkdir(parents=True)
    rid_dir = make_rtsp(app, rtsp="", file="adir", path=str(video_root), md5="m3")
    r = client.delete("/rtsp/%d" % rid_dir, headers=_h(admin))
    assert r.status_code == 500
    assert get_row(client.application, models.RTSP, rid_dir) is not None
    assert directory.is_dir()

    # 4. missing record -> 404
    assert client.delete("/rtsp/9999", headers=_h(admin)).status_code == 404
    # all rows still present
    assert db_count(client.application, models.RTSP) == 3


def test_batch_delete_reports_partial_results(client, app, admin, regular, tmp_path, video_root):
    good_id, good_file = _video_row(app, video_root, name="good.mp4", subdir="batch")
    outside = _write(tmp_path / "outside.mp4", b"OUTSIDE")
    outside_id = make_rtsp(app, rtsp="", file="outside.mp4", path=str(tmp_path), md5="m-out")
    # auth
    r = client.post("/rtsps", json={"ids": [good_id]}, headers=_h(regular))
    assert r.status_code == 403
    r = client.post("/rtsps", json={"ids": [good_id]})
    assert r.status_code == 401
    # malformed
    for payload in ({}, {"ids": None}, {"ids": "1"}, {"ids": [True]}, {"ids": [0]}, {"ids": ["x"]}):
        r = client.post("/rtsps", json=payload, headers=_h(admin))
        assert r.status_code == 400, (payload, r.status_code, r.get_data(as_text=True)[:200])
        assert r.get_json()["code"] == "invalid_request"
    r = client.post("/rtsps", data="x", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400
    # mixed batch: good, outside-root failure, missing id, all in one request
    r = client.post("/rtsps", json={"ids": [good_id, outside_id, 9999]}, headers=_h(admin))
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["deleted"] == [good_id]
    assert {item["id"] for item in data["failed"]} == {outside_id, 9999}
    by_id = {item["id"]: item for item in data["results"]}
    assert by_id[good_id]["ok"] is True
    assert by_id[outside_id]["ok"] is False and by_id[outside_id]["code"] == "delete_failed"
    assert by_id[9999]["ok"] is False and by_id[9999]["code"] == "not_found"
    # good row/file deleted; outside row and file remain
    assert get_row(client.application, models.RTSP, good_id) is None
    assert not good_file.exists()
    assert get_row(client.application, models.RTSP, outside_id) is not None
    assert outside.read_bytes() == b"OUTSIDE"
    trash = video_root / config.TRASH_DIR_NAME
    assert any(name.endswith("-good.mp4") for name in os.listdir(trash))
    # empty batch is a no-op
    r = client.post("/rtsps", json={"ids": []}, headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json()["data"] == {"deleted": [], "failed": [], "results": []}


# ===========================================================================
# Markdown pages
# ===========================================================================
def test_markdown_crud_and_permissions(client, app, admin, regular):
    # missing page returns empty document (legacy editor create flow), not stored
    r = client.get("/md/getting-started", headers=_h(regular))
    assert r.status_code == 200
    assert r.get_json()["data"] == {"name": "getting-started", "content": ""}
    assert db_count(client.application, models.Markdown) == 0
    assert client.get("/mds", headers=_h(regular)).get_json()["data"] == []

    # only admin can create/update
    r = client.post("/md/getting-started", json={"content": "# Hello"}, headers=_h(regular))
    assert r.status_code == 403
    assert client.post("/md/getting-started", json={"content": "# Hello"}).status_code == 401
    r = client.post("/md/getting-started", json={"content": "# Hello"}, headers=_h(admin))
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"

    r = client.get("/md/getting-started", headers=_h(regular))
    data = r.get_json()["data"]
    assert data["name"] == "getting-started" and data["content"] == "# Hello"
    assert data["created_user"] == "admin" and data["updated_user"] == "admin"
    assert data["created_by"] == admin["id"] and data["updated_by"] == admin["id"]
    assert data["created_date"] and data["updated_date"]
    listing = client.get("/mds", headers=_h(regular)).get_json()["data"]
    assert [entry["name"] for entry in listing] == ["getting-started"]

    # update: content changes, created_by stays, editing user recorded
    r = client.post(
        "/user", json={"username": "writer", "password": "writerpass1", "admin": True}, headers=_h(admin)
    )
    assert r.status_code == 200
    login = client.post("/login", json={"username": "writer", "password": "writerpass1"})
    writer = login.get_json()["data"]
    r = client.post("/md/getting-started", json={"content": "# Updated"}, headers=_h(writer["token"]))
    assert r.status_code == 200
    data = client.get("/md/getting-started", headers=_h(regular)).get_json()["data"]
    assert data["content"] == "# Updated"
    assert data["created_user"] == "admin"
    assert data["updated_user"] == "writer" and data["updated_by"] == writer["id"]

    # validation
    for payload in ({}, {"content": None}, {"content": 123}, {"content": ["x"]}):
        r = client.post("/md/getting-started", json=payload, headers=_h(admin))
        assert r.status_code == 422, (payload, r.status_code, r.get_data(as_text=True)[:200])
        body = r.get_json()
        assert body["status"] == "fail" and body["code"] == "validation_error"
        assert any(e["field"] == "content" for e in body["errors"])
    r = client.post("/md/getting-started", data="x", content_type="application/json", headers=_h(admin))
    assert r.status_code == 400

    # a second page can be created; names are unique
    r = client.post("/md/second", json={"content": "two"}, headers=_h(admin))
    assert r.status_code == 200
    r = client.post("/md/second", json={"content": "two-updated"}, headers=_h(admin))
    assert r.status_code == 200
    assert db_count(client.application, models.Markdown) == 2

    # delete: admin only, 404 when missing, GET falls back to empty afterwards
    assert client.delete("/md/second", headers=_h(regular)).status_code == 403
    assert client.delete("/md/second").status_code == 401
    r = client.delete("/md/second", headers=_h(admin))
    assert r.status_code == 200
    assert client.get("/md/second", headers=_h(regular)).get_json()["data"]["content"] == ""
    assert client.delete("/md/second", headers=_h(admin)).status_code == 404
    assert db_count(client.application, models.Markdown) == 1
    # audit trail for mutations
    for action in ("markdown.create", "markdown.update", "markdown.delete"):
        assert audit_rows(app, action), action
