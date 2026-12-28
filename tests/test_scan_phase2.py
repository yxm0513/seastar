"""Phase-2 scan tests: root sentinel, missing-file grace, incremental
fingerprints/updates, automatic scan scheduling, trigger/counts and API exposure.

Fake ffprobe/ffmpeg scripts are used; no MediaMTX/agent process is started.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from datetime import timedelta

from helpers import (
    configure_scan,
    install_fake_media_tools,
    make_instance,
    make_rtsp,
    make_scan,
    rtsp_dicts,
    scan_dict,
    scan_schedule,
)
from vms import config, ingest, library, models, scanner, schema, settings
from vms.scanner import ScannerWorker

MARKER = library.ROOT_MARKER_NAME
DEFAULT_TRIGGER = "manual"


def _h(token_or_user):
    token = token_or_user["token"] if isinstance(token_or_user, dict) else token_or_user
    return {"Authorization": "Bearer " + token}


def _run_scan(app, trigger=DEFAULT_TRIGGER):
    scan_id = make_scan(app, state="queued", trigger=trigger)
    assert ScannerWorker(app).scan_once(scan_id) is True
    return scan_id


def _wait_for(predicate, timeout=10.0, interval=0.05):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    return last


def _activate(app, rid, port=9100):
    """Assign a row to a running instance (so URL/instance churn can be checked)."""
    inst = make_instance(app, port, observed="running", desired="running")
    with models.db.session_context():
        row = models.db.session.get(models.RTSP, rid)
        row.instance_id = inst
        row.rtsp = "rtsp://127.0.0.1:%d/%d" % (port, rid)
        row.assignment_state = "active"
        models.db.session.commit()
    return inst


def _ff_calls(call_log):
    try:
        return call_log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


# ===========================================================================
# Root sentinel (.seastart-root)
# ===========================================================================
def test_library_marker_helpers(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    assert library.root_marker_path(str(root)) == str(root / MARKER)
    assert library.has_root_marker(str(root)) is False
    assert library.ensure_root_marker(str(root)) is True
    assert library.has_root_marker(str(root)) is True
    marker = root / MARKER
    assert marker.is_file() and marker.read_text(encoding="utf-8").strip()
    # ensure is idempotent
    assert library.ensure_root_marker(str(root)) is True
    # a symlink named like the marker is not accepted
    target = tmp_path / "elsewhere"
    target.write_text("x", encoding="utf-8")
    link_root = tmp_path / "link-root"
    link_root.mkdir()
    (link_root / MARKER).symlink_to(target)
    assert library.has_root_marker(str(link_root)) is False
    # a directory named like the marker is not accepted
    dir_root = tmp_path / "dir-root"
    dir_root.mkdir()
    (dir_root / MARKER).mkdir()
    assert library.has_root_marker(str(dir_root)) is False
    # ensure_root_marker creates a missing root directory as well
    fresh = tmp_path / "fresh-root"
    assert library.ensure_root_marker(str(fresh)) is True
    assert library.has_root_marker(str(fresh)) is True


def test_manual_scan_creates_marker_and_auto_scan_requires_it(app, video_root, tmp_path, monkeypatch):
    # zero RTSP rows: auto scans never create the marker; a manual scan may
    # bootstrap it on an empty library.
    configure_scan(video_root, **{"scan.missing_grace_seconds": 0})
    install_fake_media_tools(tmp_path, monkeypatch)
    (video_root / "a.mp4").write_bytes(b"video-a")
    assert not (video_root / MARKER).exists()

    auto_id = _run_scan(app, trigger="auto")
    scan = scan_dict(app, auto_id)
    assert scan["state"] == "failed" and scan["status"] == -1
    assert scan["trigger"] == "auto"
    assert MARKER in scan["error"] and "not marked as a managed library" in scan["error"]
    assert scan["error"] in scan["log"]
    assert scan["added_count"] == 0 and scan["removed_count"] == 0 and scan["missing_count"] == 0
    # the auto scan neither created the marker nor added anything
    assert not (video_root / MARKER).exists()
    assert rtsp_dicts(app) == []
    assert scan_dict(app, auto_id)["finished_at"] is not None

    # a manual scan on an empty library (zero RTSP rows) is the admin assertion
    # that bootstraps the marker
    manual_id = _run_scan(app)
    scan = scan_dict(app, manual_id)
    assert scan["state"] == "success" and scan["status"] == 1
    assert scan["trigger"] == "manual"
    assert (video_root / MARKER).is_file()
    assert "Created managed-root marker" in scan["log"]
    assert scan["added_count"] == 1 and scan["removed_count"] == 0
    rows = rtsp_dicts(app)
    assert [r["file"] for r in rows] == ["a.mp4"]
    assert rows[0]["scan_id"] == manual_id
    assert rows[0]["state"] == "pending"

    # now that the marker exists, an auto scan succeeds and imports new files
    (video_root / "b.mp4").write_bytes(b"video-b")
    auto2 = _run_scan(app, trigger="auto")
    scan = scan_dict(app, auto2)
    assert scan["state"] == "success" and scan["status"] == 1
    assert scan["trigger"] == "auto"
    assert scan["added_count"] == 1
    assert "trigger=auto" in scan["log"]
    assert "Created managed-root marker" not in scan["log"]
    assert {r["file"] for r in rtsp_dicts(app)} == {"a.mp4", "b.mp4"}


def test_library_marker_bootstrap_allowed_only_when_zero_rtsp_rows(app):
    assert library.marker_bootstrap_allowed() is True
    make_rtsp(app, file="pending.mp4", path="/v")
    assert library.marker_bootstrap_allowed() is False
    # even a failed (status=-1) record counts as an existing record
    make_rtsp(app, file="failed.mp4", path="/v", status=-1)
    assert library.marker_bootstrap_allowed() is False
    inst = make_instance(app, 9100, observed="running", desired="running")
    make_rtsp(app, file="active.mp4", path="/v", instance_id=inst,
              rtsp="rtsp://127.0.0.1:9100/active", assignment_state="active")
    assert library.marker_bootstrap_allowed() is False
    with models.db.session_context():
        models.db.session.execute(models.RTSP.__table__.delete())
        models.db.session.commit()
    assert library.marker_bootstrap_allowed() is True


def test_existing_records_without_marker_manual_and_auto_fail_without_pruning(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.missing_grace_seconds": 0})
    install_fake_media_tools(tmp_path, monkeypatch)
    thumb = config.THUMBNAIL_DIR / "gone-legacy.png"
    thumb.parent.mkdir(parents=True, exist_ok=True)
    thumb.write_bytes(b"PNGDATA")
    # pre-existing record whose file is gone, plus a new file a scan would import
    gone_id = make_rtsp(app, file="gone.mp4", path=str(video_root), md5="x" * 32,
                        info="legacy", thumbnail="gone-legacy.png")
    (video_root / "new.mp4").write_bytes(b"new-video")
    assert not (video_root / MARKER).exists()

    # --- auto scan: never creates the marker, never prunes/marks -----------
    auto_id = _run_scan(app, trigger="auto")
    scan = scan_dict(app, auto_id)
    assert scan["state"] == "failed" and scan["status"] == -1
    assert MARKER in scan["error"] and "not marked as a managed library" in scan["error"]
    assert scan["added_count"] == 0 and scan["missing_count"] == 0 and scan["removed_count"] == 0
    assert not (video_root / MARKER).exists()
    rows = rtsp_dicts(app)
    assert [r["id"] for r in rows] == [gone_id]
    assert rows[0]["missing_since"] is None and rows[0]["state"] == "pending"
    assert thumb.is_file()

    # --- manual scan with existing records: fails closed, no bootstrap ------
    manual_id = _run_scan(app)
    scan = scan_dict(app, manual_id)
    assert scan["state"] == "failed" and scan["status"] == -1
    assert "records exist" in scan["error"]
    assert MARKER in scan["error"]
    assert "Manual auto-bootstrap only applies to an empty library" in scan["error"]
    assert "not marked as a managed library" not in scan["error"]
    assert scan["error"] in scan["log"]
    assert scan["heartbeat_at"] is not None     # heartbeat is ignored because scan is not running
    assert scan["added_count"] == 0 and scan["missing_count"] == 0 and scan["removed_count"] == 0
    assert not (video_root / MARKER).exists(), "manual scan must not auto-create the marker when records exist"
    rows = rtsp_dicts(app)
    assert [r["id"] for r in rows] == [gone_id]
    assert rows[0]["missing_since"] is None and rows[0]["state"] == "pending"
    assert "new.mp4" not in {r["file"] for r in rows}
    assert thumb.is_file() and (video_root / "new.mp4").is_file()

    # an admin creating the marker on the healthy mount unblocks the scan
    assert library.ensure_root_marker(str(video_root)) is True
    manual2 = _run_scan(app)
    scan = scan_dict(app, manual2)
    assert scan["state"] == "success" and scan["status"] == 1
    assert "Created managed-root marker" not in scan["log"]
    assert scan["added_count"] == 1 and scan["removed_count"] == 1
    assert {r["file"] for r in rtsp_dicts(app)} == {"new.mp4"}


def test_require_root_marker_false_bypasses_with_existing_records(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.require_root_marker": False,
                                  "scan.missing_grace_seconds": 0})
    install_fake_media_tools(tmp_path, monkeypatch)
    make_rtsp(app, file="gone.mp4", path=str(video_root), md5="x" * 32,
              info="legacy", thumbnail="gone.png")
    (video_root / "new.mp4").write_bytes(b"new-video")
    assert not (video_root / MARKER).exists()

    # manual scan with the guard disabled runs even with records + no marker,
    # and never creates the marker as a side effect
    manual_id = _run_scan(app)
    scan = scan_dict(app, manual_id)
    assert scan["state"] == "success" and scan["status"] == 1
    assert "Created managed-root marker" not in scan["log"]
    assert not (video_root / MARKER).exists()
    assert scan["added_count"] == 1 and scan["removed_count"] == 1
    assert [r["file"] for r in rtsp_dicts(app)] == ["new.mp4"]

    # auto scans bypass too (records exist, marker still absent)
    (video_root / "auto-new.mp4").write_bytes(b"auto")
    auto_id = _run_scan(app, trigger="auto")
    scan = scan_dict(app, auto_id)
    assert scan["state"] == "success" and scan["status"] == 1
    assert scan["added_count"] == 1
    assert not (video_root / MARKER).exists()
    assert {r["file"] for r in rtsp_dicts(app)} == {"new.mp4", "auto-new.mp4"}


def test_scan_heartbeat_recorded_advanced_and_exposed(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)
    install_fake_media_tools(tmp_path, monkeypatch)
    (video_root / "h1.mp4").write_bytes(b"heartbeat-one")
    (video_root / "h2.mp4").write_bytes(b"heartbeat-two")
    scan_id = make_scan(app, state="queued", trigger="manual")
    seen = []
    real = ingest.analyze_video

    def wrapped(full, *args, **kwargs):
        row = models.db.session.get(models.Scan, scan_id)
        seen.append(row.heartbeat_at if row is not None else None)
        time.sleep(0.02)
        return real(full, *args, **kwargs)

    monkeypatch.setattr(ingest, "analyze_video", wrapped)
    assert ScannerWorker(app).scan_once(scan_id) is True
    scan = scan_dict(app, scan_id)
    assert scan["state"] == "success"
    assert len(seen) == 2
    # heartbeat_at is written at scan start, before any file work
    assert all(hb is not None for hb in seen), seen
    # ... and advanced between files while the scan was running
    assert seen[1] > seen[0], seen
    assert scan["heartbeat_at"] is not None
    assert scan["heartbeat_at"] >= seen[1]
    # exposed in the model serialization
    with models.db.session_context():
        row = models.db.session.get(models.Scan, scan_id)
        assert row.to_dict()["heartbeat_at"] is not None
        assert row.to_dict()["heartbeat_at"].endswith("Z")
        # and the column exists in the schema (fresh DB + upgrade list)
        cols = {r[1] for r in models.db.session.execute(models.db.text('PRAGMA table_info("scan")')).fetchall()}
        assert "heartbeat_at" in cols
    assert ("heartbeat_at", "DATETIME") in schema._COLUMN_UPGRADES["scan"]


def test_auto_scan_with_marker_succeeds(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)
    install_fake_media_tools(tmp_path, monkeypatch)
    assert library.ensure_root_marker(str(video_root)) is True
    (video_root / "auto.mp4").write_bytes(b"auto-video")
    auto_id = _run_scan(app, trigger="auto")
    scan = scan_dict(app, auto_id)
    assert scan["state"] == "success" and scan["status"] == 1
    assert scan["trigger"] == "auto"
    assert scan["added_count"] == 1 and scan["unchanged_count"] == 0
    rows = rtsp_dicts(app)
    assert [r["file"] for r in rows] == ["auto.mp4"]
    # the auto scan did not rewrite/replace the existing marker's content
    assert (video_root / MARKER).read_text(encoding="utf-8").strip() == "seastart-managed-root"


def test_require_root_marker_false_allows_auto_scan_without_marker(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.require_root_marker": False})
    install_fake_media_tools(tmp_path, monkeypatch)
    (video_root / "unmarked.mp4").write_bytes(b"unmarked")
    auto_id = _run_scan(app, trigger="auto")
    scan = scan_dict(app, auto_id)
    assert scan["state"] == "success" and scan["status"] == 1
    assert scan["added_count"] == 1
    assert not (video_root / MARKER).exists()   # disabled guard never creates the marker
    assert [r["file"] for r in rtsp_dicts(app)] == ["unmarked.mp4"]


def test_missing_or_unreadable_root_fails_without_pruning(app, video_root, tmp_path, monkeypatch):
    root = tmp_path / "videos"
    root.mkdir()
    configure_scan(root)
    install_fake_media_tools(tmp_path, monkeypatch)
    (root / "kept.mp4").write_bytes(b"kept-bytes")
    first = _run_scan(app)
    assert scan_dict(app, first)["state"] == "success"
    library.ensure_root_marker(str(root))
    row_before = rtsp_dicts(app)
    assert [r["file"] for r in row_before] == ["kept.mp4"]

    # simulate a vanished mount: root points at a directory that does not exist
    unmounted = tmp_path / "unmounted"
    settings.update({"storage.video_root": str(unmounted)})
    for trigger in ("auto", "manual"):
        scan_id = _run_scan(app, trigger=trigger)
        scan = scan_dict(app, scan_id)
        assert scan["state"] == "failed" and scan["status"] == -1
        assert "missing or unreadable" in scan["error"], scan["error"]
        assert scan["removed_count"] == 0 and scan["missing_count"] == 0
        assert not unmounted.exists()
    # the original rows are untouched (not marked missing, not removed)
    rows = rtsp_dicts(app)
    assert len(rows) == 1 and rows[0]["id"] == row_before[0]["id"]
    assert rows[0]["missing_since"] is None
    assert (root / "kept.mp4").is_file()


def test_auto_scan_aborts_without_pruning_if_marker_vanishes(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.missing_grace_seconds": 0})
    install_fake_media_tools(tmp_path, monkeypatch)
    library.ensure_root_marker(str(video_root))
    (video_root / "present.mp4").write_bytes(b"present")
    gone_id = make_rtsp(app, file="gone.mp4", path=str(video_root), md5="x" * 32,
                        info="legacy", thumbnail="gone.png")
    calls = {"n": 0}
    real = library.has_root_marker

    def flaky(root=None):
        calls["n"] += 1
        # first call is the guard before the walk; then the marker "disappears"
        return calls["n"] == 1

    monkeypatch.setattr(scanner.library, "has_root_marker", flaky)
    auto_id = make_scan(app, state="queued", trigger="auto")
    try:
        assert ScannerWorker(app).scan_once(auto_id) is True
    finally:
        monkeypatch.setattr(scanner.library, "has_root_marker", real)
    scan = scan_dict(app, auto_id)
    assert scan["state"] == "failed" and scan["status"] == -1
    assert "marker disappeared" in scan["error"]
    assert calls["n"] >= 2
    # no pruning / marking happened: the pre-existing record is untouched, and
    # the abort happened before the new file was ingested (it stays on disk and
    # will be picked up by the next successful scan).
    rows = rtsp_dicts(app)
    assert [r["id"] for r in rows] == [gone_id]
    assert sorted(r["file"] for r in rows) == ["gone.mp4"]
    assert rows[0]["missing_since"] is None and rows[0]["state"] == "pending"
    assert (video_root / "present.mp4").is_file()
    assert scan["removed_count"] == 0 and scan["missing_count"] == 0 and scan["added_count"] == 0


# ===========================================================================
# Missing-file grace
# ===========================================================================
def test_missing_marked_then_recovered_without_url_churn(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)   # default grace 3600s
    call_log = install_fake_media_tools(tmp_path, monkeypatch)
    # a pre-existing RTSP row is present before the first scan, so the root must
    # be marked explicitly (auto-bootstrap is only for an empty library)
    assert library.ensure_root_marker(str(video_root)) is True
    path = video_root / "ep.mp4"
    path.write_bytes(b"episode-bytes")
    os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    st = os.stat(path)
    thumb = config.THUMBNAIL_DIR / "legacy-thumb.png"
    thumb.parent.mkdir(parents=True, exist_ok=True)
    thumb.write_bytes(b"PNGDATA")
    rid = make_rtsp(app, file="ep.mp4", path=str(video_root), md5="legacy-md5",
                    info="legacy info", thumbnail="legacy-thumb.png",
                    tags="drama", comments="keep me")
    inst = _activate(app, rid)
    before = rtsp_dicts(app)[0]
    url = before["rtsp"]
    assert url == "rtsp://127.0.0.1:9100/%d" % rid

    # 1st scan: legacy row (no fingerprints) already has info+thumbnail -> unchanged
    s1 = _run_scan(app)
    scan = scan_dict(app, s1)
    assert scan["state"] == "success"
    assert scan["unchanged_count"] == 1 and scan["added_count"] == 0 and scan["updated_count"] == 0
    row = rtsp_dicts(app)[0]
    assert row["file_size"] == st.st_size and row["mtime_ns"] == st.st_mtime_ns
    assert row["md5"] == "legacy-md5" and row["info"] == "legacy info"
    assert _ff_calls(call_log) == []   # no ffprobe/ffmpeg for an unchanged legacy row

    # remove the file: the next scan only marks it missing (grace > 0)
    path.unlink()
    s2 = _run_scan(app)
    scan = scan_dict(app, s2)
    assert scan["state"] == "success"
    assert scan["missing_count"] == 1 and scan["removed_count"] == 0
    assert scan["added_count"] == 0 and scan["updated_count"] == 0 and scan["unchanged_count"] == 0
    assert "MISSING" in scan["log"] and "grace 3600s" in scan["log"]
    row = rtsp_dicts(app)[0]
    assert row["state"] == "missing" and row["missing_since"] is not None
    # record, URL and assignment are kept; tags/comments are not lost
    assert row["id"] == rid and row["rtsp"] == url and row["instance_id"] == inst
    assert row["assignment_state"] == "active"
    assert row["tags"] == "drama" and row["comments"] == "keep me"
    missing_at = row["missing_since"]

    # another scan inside the grace window keeps it missing and does not reset the clock
    s3 = _run_scan(app)
    scan = scan_dict(app, s3)
    assert scan["missing_count"] == 1 and scan["removed_count"] == 0
    row = rtsp_dicts(app)[0]
    assert row["missing_since"] == missing_at and row["state"] == "missing"
    assert row["rtsp"] == url

    # the file comes back with identical content and mtime: recovered, counts
    # unchanged, URL/assignment untouched, no heavy work re-run
    path.write_bytes(b"episode-bytes")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    s4 = _run_scan(app)
    scan = scan_dict(app, s4)
    assert scan["state"] == "success"
    assert scan["unchanged_count"] == 1
    assert scan["added_count"] == 0 and scan["updated_count"] == 0
    assert scan["missing_count"] == 0 and scan["removed_count"] == 0
    assert "RECOVERED" in scan["log"]
    row = rtsp_dicts(app)[0]
    assert row["missing_since"] is None and row["state"] == "active"
    assert row["id"] == rid and row["rtsp"] == url and row["instance_id"] == inst
    assert row["tags"] == "drama" and row["comments"] == "keep me"
    assert _ff_calls(call_log) == []


def test_missing_record_removed_only_after_grace_elapsed(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)   # grace 3600s
    install_fake_media_tools(tmp_path, monkeypatch)
    path = video_root / "gone.mp4"
    path.write_bytes(b"gone-bytes")
    s1 = _run_scan(app)
    assert scan_dict(app, s1)["added_count"] == 1
    row = rtsp_dicts(app)[0]
    rid = row["id"]
    thumb = config.THUMBNAIL_DIR / row["thumbnail"]
    assert thumb.is_file()
    path.unlink()

    s2 = _run_scan(app)
    scan = scan_dict(app, s2)
    assert scan["missing_count"] == 1 and scan["removed_count"] == 0
    row = rtsp_dicts(app)[0]
    assert row["state"] == "missing" and row["missing_since"] is not None
    assert thumb.is_file()

    # age missing_since beyond the grace window, then scan again -> removed
    with models.db.session_context():
        row_obj = models.db.session.get(models.RTSP, rid)
        row_obj.missing_since = models.utcnow() - timedelta(seconds=7200)
        models.db.session.commit()
    s3 = _run_scan(app)
    scan = scan_dict(app, s3)
    assert scan["state"] == "success"
    assert scan["removed_count"] == 1 and scan["missing_count"] == 0
    assert "Removed 1 missing-file record(s)" in scan["log"]
    assert rtsp_dicts(app) == []
    assert not thumb.exists()
    assert (video_root / MARKER).is_file()   # marker stays for the next scan


def test_missing_grace_zero_removes_immediately(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.missing_grace_seconds": 0})
    install_fake_media_tools(tmp_path, monkeypatch)
    path = video_root / "now-gone.mp4"
    path.write_bytes(b"bytes")
    _run_scan(app)
    row = rtsp_dicts(app)[0]
    thumb = config.THUMBNAIL_DIR / row["thumbnail"]
    assert thumb.is_file()
    path.unlink()
    s2 = _run_scan(app)
    scan = scan_dict(app, s2)
    assert scan["state"] == "success"
    assert scan["removed_count"] == 1 and scan["missing_count"] == 0
    assert "Removed 1 missing-file record(s)" in scan["log"]
    assert rtsp_dicts(app) == []
    assert not thumb.exists()


def test_missing_reconciliation_ignores_outside_root_and_failed_rows(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.missing_grace_seconds": 0})
    install_fake_media_tools(tmp_path, monkeypatch)
    library.ensure_root_marker(str(video_root))
    outside = tmp_path / "outside-root"
    outside.mkdir()
    # files do not exist: one row is outside the root, one has status=-1
    out_id = make_rtsp(app, file="out.mp4", path=str(outside), md5="o" * 32,
                       info="i", thumbnail="t.png")
    failed_id = make_rtsp(app, file="failed.mp4", path=str(video_root), md5="f" * 32,
                          info="i", thumbnail="t.png", status=-1)
    (video_root / "keep.mp4").write_bytes(b"keep")
    s = _run_scan(app)
    scan = scan_dict(app, s)
    assert scan["state"] == "success"
    assert scan["added_count"] == 1 and scan["removed_count"] == 0 and scan["missing_count"] == 0
    rows = {r["id"]: r for r in rtsp_dicts(app)}
    assert out_id in rows and rows[out_id]["missing_since"] is None
    assert failed_id in rows and rows[failed_id]["missing_since"] is None
    assert rows[failed_id]["status"] == -1
    assert len(rows) == 3


# ===========================================================================
# Incremental scans
# ===========================================================================
def test_incremental_unchanged_changed_and_update_in_place(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)
    call_log = install_fake_media_tools(tmp_path, monkeypatch)
    a = video_root / "a.mp4"
    b = video_root / "b.mp4"
    a.write_bytes(b"AAAA-version-one")
    b.write_bytes(b"BBBB-version-one")

    s1 = _run_scan(app)
    sc1 = scan_dict(app, s1)
    assert sc1["state"] == "success"
    assert sc1["total_files"] == 2 and sc1["processed_files"] == 2
    assert sc1["added_count"] == 2 and sc1["updated_count"] == 0 and sc1["unchanged_count"] == 0
    rows = {r["file"]: r for r in rtsp_dicts(app)}
    a_row, b_row = rows["a.mp4"], rows["b.mp4"]
    for row in (a_row, b_row):
        assert row["scan_id"] == s1 and row["state"] == "pending"
        assert row["file_size"] == os.path.getsize(video_root / row["file"])
        assert row["mtime_ns"] == os.stat(video_root / row["file"]).st_mtime_ns
    old_a_md5 = a_row["md5"]
    old_a_thumb = config.THUMBNAIL_DIR / a_row["thumbnail"]
    assert old_a_thumb.is_file()
    calls1 = _ff_calls(call_log)
    assert calls1.count("ffprobe") == 2 and calls1.count("ffmpeg") == 2

    # activate + annotate a: updates must keep all of this
    inst = _activate(app, a_row["id"])
    with models.db.session_context():
        obj = models.db.session.get(models.RTSP, a_row["id"])
        obj.tags = "keep-tag"
        obj.comments = "keep-comment"
        models.db.session.commit()
    url_a = "rtsp://127.0.0.1:9100/%d" % a_row["id"]

    # scan 2: nothing changed -> all unchanged, no ffprobe/ffmpeg calls, no new rows
    s2 = _run_scan(app)
    sc2 = scan_dict(app, s2)
    assert sc2["state"] == "success"
    assert sc2["added_count"] == 0 and sc2["updated_count"] == 0
    assert sc2["unchanged_count"] == 2 and sc2["missing_count"] == 0 and sc2["removed_count"] == 0
    assert "ADDED" not in sc2["log"] and "UPDATED" not in sc2["log"]
    assert _ff_calls(call_log) == calls1
    rows2 = {r["file"]: r for r in rtsp_dicts(app)}
    assert rows2["a.mp4"]["id"] == a_row["id"] and rows2["b.mp4"]["id"] == b_row["id"]
    assert rows2["a.mp4"]["scan_id"] == s1 and rows2["b.mp4"]["scan_id"] == s1
    assert rows2["a.mp4"]["md5"] == old_a_md5

    # change a's content (size and mtime change): updated in place, same id/URL
    a.write_bytes(b"AAAA-version-two-longer")
    new_a_md5 = hashlib.md5(b"AAAA-version-two-longer").hexdigest()
    assert new_a_md5 != old_a_md5
    s3 = _run_scan(app)
    sc3 = scan_dict(app, s3)
    assert sc3["state"] == "success"
    assert sc3["updated_count"] == 1 and sc3["unchanged_count"] == 1
    assert sc3["added_count"] == 0 and sc3["removed_count"] == 0
    assert "UPDATED" in sc3["log"]
    calls3 = _ff_calls(call_log)
    assert calls3.count("ffprobe") == 3 and calls3.count("ffmpeg") == 3   # only a re-probed
    rows3 = {r["file"]: r for r in rtsp_dicts(app)}
    a3, b3 = rows3["a.mp4"], rows3["b.mp4"]
    assert a3["id"] == a_row["id"]
    assert a3["scan_id"] == s1                      # not relinked to the updating scan
    assert a3["rtsp"] == url_a and a3["instance_id"] == inst and a3["assignment_state"] == "active"
    assert a3["tags"] == "keep-tag" and a3["comments"] == "keep-comment"
    assert a3["md5"] == new_a_md5
    assert a3["file_size"] == len(b"AAAA-version-two-longer")
    assert a3["mtime_ns"] == os.stat(a).st_mtime_ns
    assert a3["thumbnail"] == new_a_md5 + ".png"
    assert (config.THUMBNAIL_DIR / a3["thumbnail"]).is_file()
    assert not old_a_thumb.exists()                 # replaced thumbnail dropped
    assert b3["id"] == b_row["id"] and b3["md5"] == b_row["md5"]
    assert b3["mtime_ns"] == b_row["mtime_ns"]

    # touching b (mtime only) triggers an in-place update with the same md5;
    # a payload change is detected by fingerprint (mtime_ns) even when the
    # content would be identical.
    st_b = os.stat(b)
    os.utime(b, ns=(st_b.st_atime_ns, st_b.st_mtime_ns + 5_000_000_000))
    s4 = _run_scan(app)
    sc4 = scan_dict(app, s4)
    assert sc4["updated_count"] == 1 and sc4["unchanged_count"] == 1
    rows4 = {r["file"]: r for r in rtsp_dicts(app)}
    assert rows4["b.mp4"]["id"] == b_row["id"]
    assert rows4["b.mp4"]["md5"] == b_row["md5"]
    assert rows4["b.mp4"]["mtime_ns"] == os.stat(b).st_mtime_ns
    assert rows4["a.mp4"]["id"] == a_row["id"] and rows4["a.mp4"]["md5"] == new_a_md5


def test_legacy_rows_without_fingerprints_are_adopted_or_processed(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)
    call_log = install_fake_media_tools(tmp_path, monkeypatch)
    # pre-created legacy rows exist before the scan, so mark the root explicitly
    assert library.ensure_root_marker(str(video_root)) is True
    # c: legacy row with info + thumbnail file -> record fingerprints, skip work
    c_path = video_root / "c.mp4"
    c_path.write_bytes(b"legacy-c")
    thumb = config.THUMBNAIL_DIR / "c-legacy.png"
    thumb.parent.mkdir(parents=True, exist_ok=True)
    thumb.write_bytes(b"PNGDATA")
    c_id = make_rtsp(app, file="c.mp4", path=str(video_root), md5="c" * 32,
                     info="legacy-c-info", thumbnail="c-legacy.png")
    # d: legacy row with no info/thumbnail -> processed/updated in place
    d_path = video_root / "d.mp4"
    d_path.write_bytes(b"legacy-d")
    d_id = make_rtsp(app, file="d.mp4", path=str(video_root), md5="", info="", thumbnail="")
    # e: new file -> added
    e_path = video_root / "e.mp4"
    e_path.write_bytes(b"new-e")

    s1 = _run_scan(app)
    scan = scan_dict(app, s1)
    assert scan["state"] == "success"
    assert scan["unchanged_count"] == 1 and scan["updated_count"] == 1 and scan["added_count"] == 1
    rows = {r["id"]: r for r in rtsp_dicts(app)}
    c_row, d_row = rows[c_id], rows[d_id]
    assert c_row["md5"] == "c" * 32 and c_row["info"] == "legacy-c-info"
    assert c_row["file_size"] == len(b"legacy-c") and c_row["mtime_ns"] == os.stat(c_path).st_mtime_ns
    assert d_row["id"] == d_id and d_row["md5"] == hashlib.md5(b"legacy-d").hexdigest()
    assert d_row["info"] and d_row["thumbnail"] == d_row["md5"] + ".png"
    assert d_row["file_size"] == len(b"legacy-d")
    assert len(rows) == 3
    # c was skipped (no ffprobe/ffmpeg), d and e were probed (2 each)
    calls = _ff_calls(call_log)
    assert calls.count("ffprobe") == 2 and calls.count("ffmpeg") == 2


def test_scan_skips_upload_staging_and_marker_files(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root)
    install_fake_media_tools(tmp_path, monkeypatch)
    library.ensure_root_marker(str(video_root))
    staging = video_root / library.UPLOAD_STAGING_DIR
    staging.mkdir(parents=True, exist_ok=True)
    (staging / "abc.part").write_bytes(b"partial upload")
    (staging / "video.mp4").write_bytes(b"must be skipped (dot dir)")
    (video_root / ".hidden.mp4").write_bytes(b"hidden")
    (video_root / "real.mp4").write_bytes(b"real")
    deleted = video_root / "deleted"
    deleted.mkdir()
    (deleted / "old.mp4").write_bytes(b"trash")
    s1 = _run_scan(app)
    scan = scan_dict(app, s1)
    assert scan["state"] == "success"
    assert scan["total_files"] == 1 and scan["added_count"] == 1
    assert [r["file"] for r in rtsp_dicts(app)] == ["real.mp4"]


# ===========================================================================
# Auto-scan scheduling
# ===========================================================================
def test_maybe_schedule_auto_disabled_or_stopping(app, video_root):
    configure_scan(video_root, **{"scan.auto_enabled": False})
    worker = ScannerWorker(app, now_fn=lambda: 1000.0)
    assert worker.maybe_schedule_auto() is None
    assert scan_schedule(app) is None
    with models.db.session_context():
        assert models.Scan.query.count() == 0
    # enabled but the worker is stopping -> no new scan
    configure_scan(video_root, **{"scan.auto_enabled": True, "scan.on_startup": True})
    stop = threading.Event()
    stop.set()
    worker = ScannerWorker(app, stop_event=stop, now_fn=lambda: 1000.0)
    assert worker.maybe_schedule_auto() is None
    with models.db.session_context():
        assert models.Scan.query.count() == 0


def test_maybe_schedule_auto_runs_immediately_on_startup(app, video_root):
    configure_scan(video_root, **{"scan.auto_enabled": True, "scan.on_startup": True,
                                  "scan.interval_seconds": 600})
    worker = ScannerWorker(app, now_fn=lambda: 1000.0)
    assert scan_schedule(app) is None
    scan = worker.maybe_schedule_auto()
    assert scan is not None
    assert scan.trigger == "auto" and scan.state == "queued" and scan.status is None
    assert scan.added_count == 0 and scan.updated_count == 0 and scan.missing_count == 0
    assert scan.removed_count == 0 and scan.unchanged_count == 0
    sched = scan_schedule(app)
    assert sched == {"next_auto_at": 1600.0, "last_auto_scan_at": 1000.0}
    # not due again while the scan is active / before the interval
    assert worker.maybe_schedule_auto() is None
    with models.db.session_context():
        assert models.Scan.query.count() == 1


def test_maybe_schedule_auto_on_startup_false_waits_for_interval(app, video_root):
    configure_scan(video_root, **{"scan.auto_enabled": True, "scan.on_startup": False,
                                  "scan.interval_seconds": 600})
    worker = ScannerWorker(app, now_fn=lambda: 1000.0)
    assert worker.maybe_schedule_auto() is None
    sched = scan_schedule(app)
    assert sched["next_auto_at"] == 1600.0 and sched["last_auto_scan_at"] is None
    with models.db.session_context():
        assert models.Scan.query.count() == 0
    # not due one second before; due at exactly next_auto_at
    assert worker.maybe_schedule_auto(now=1599.0) is None
    assert worker.maybe_schedule_auto(now=1600.0) is not None
    sched = scan_schedule(app)
    assert sched["next_auto_at"] == 2200.0 and sched["last_auto_scan_at"] == 1600.0
    with models.db.session_context():
        scans = models.Scan.query.order_by(models.Scan.id.asc()).all()
        assert [(s.id, s.trigger, s.state) for s in scans] == [(1, "auto", "queued")]


def test_maybe_schedule_auto_never_overlaps_and_manual_does_not_reset_schedule(app, video_root):
    configure_scan(video_root, **{"scan.auto_enabled": True, "scan.on_startup": True,
                                  "scan.interval_seconds": 600})
    worker = ScannerWorker(app, now_fn=lambda: 2000.0)
    # an active manual scan blocks the automatic one (and leaves the schedule alone)
    manual_id = make_scan(app, state="queued", trigger="manual")
    assert worker.maybe_schedule_auto(now=2000.0) is None
    assert scan_schedule(app) is None
    with models.db.session_context():
        assert models.Scan.query.count() == 1
        row = models.db.session.get(models.Scan, manual_id)
        row.state = "success"
        row.status = 1
        models.db.session.commit()
    # now due: auto scan is created; the manual scan did not move last_auto_scan_at
    auto = worker.maybe_schedule_auto(now=2000.0)
    assert auto is not None and auto.trigger == "auto"
    assert scan_schedule(app) == {"next_auto_at": 2600.0, "last_auto_scan_at": 2000.0}
    # while that auto scan is active, even a due time does not start another one
    # and the schedule is left untouched
    assert worker.maybe_schedule_auto(now=2700.0) is None
    assert scan_schedule(app) == {"next_auto_at": 2600.0, "last_auto_scan_at": 2000.0}
    with models.db.session_context():
        row = models.db.session.get(models.Scan, auto.id)
        row.state = "success"
        row.status = 1
        models.db.session.commit()
    # a manual scan started while the schedule is due still blocks the auto scan
    # and does not move the schedule
    manual2_id = make_scan(app, state="queued", trigger="manual")
    assert worker.maybe_schedule_auto(now=2700.0) is None
    assert scan_schedule(app) == {"next_auto_at": 2600.0, "last_auto_scan_at": 2000.0}
    with models.db.session_context():
        row = models.db.session.get(models.Scan, manual2_id)
        row.state = "success"
        row.status = 1
        models.db.session.commit()
    # still scheduled for 2600 after the manual scan completed
    assert scan_schedule(app)["next_auto_at"] == 2600.0
    # now due: the next automatic scan is created and the schedule advances
    next_auto = worker.maybe_schedule_auto(now=2700.0)
    assert next_auto is not None and next_auto.trigger == "auto"
    assert scan_schedule(app) == {"next_auto_at": 3300.0, "last_auto_scan_at": 2700.0}


def test_worker_thread_runs_scheduled_auto_scan(app, video_root, tmp_path, monkeypatch):
    configure_scan(video_root, **{"scan.auto_enabled": True, "scan.on_startup": True,
                                  "scan.interval_seconds": 600,
                                  "scan.require_root_marker": True})
    install_fake_media_tools(tmp_path, monkeypatch)
    library.ensure_root_marker(str(video_root))
    (video_root / "scheduled.mp4").write_bytes(b"scheduled-video")

    stop = threading.Event()
    worker = ScannerWorker(app, stop_event=stop, poll_interval=0.05, now_fn=lambda: 1000.0)
    worker.start()
    try:
        def auto_done():
            with models.db.session_context():
                rows = models.Scan.query.filter_by(trigger="auto").all()
                for row in rows:
                    if row.state == "success":
                        return row.id
                return None

        scan_id = _wait_for(auto_done, timeout=15.0)
        assert scan_id, "auto scan did not run in the worker thread"
        scan = scan_dict(app, scan_id)
        assert scan["state"] == "success" and scan["trigger"] == "auto"
        assert scan["added_count"] == 1
        assert [r["file"] for r in rtsp_dicts(app)] == ["scheduled.mp4"]
        assert scan_schedule(app) == {"next_auto_at": 1600.0, "last_auto_scan_at": 1000.0}
    finally:
        stop.set()
        worker.join(timeout=5.0)
    assert not worker.is_alive()


# ===========================================================================
# API exposure: trigger, counts, schedule, missing state
# ===========================================================================
def test_scan_api_exposes_trigger_counts_and_missing_state(client, app, admin, video_root, tmp_path, monkeypatch):
    r = client.put(
        "/settings",
        json={"values": {
            "storage.video_root": str(video_root),
            "storage.min_free_gb": 0.0,
            "governance.mode": "observe",
            "governance.scan_probe_budget_per_min": 10000,
            "governance.scan_yield_ms": 0,
            "scan.missing_grace_seconds": 3600,
            "scan.require_root_marker": True,
        }},
        headers=_h(admin),
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    install_fake_media_tools(tmp_path, monkeypatch)
    (video_root / "api.mp4").write_bytes(b"api-video")
    assert not (video_root / MARKER).exists()

    r = client.post("/scans/start", headers=_h(admin))
    assert r.status_code == 202
    data = r.get_json()["data"]
    scan_id = data["id"]
    assert data["trigger"] == "manual"
    assert data["heartbeat_at"] is None          # queued scan has no heartbeat yet
    for key in ("added_count", "updated_count", "missing_count", "removed_count", "unchanged_count"):
        assert data[key] == 0, key
    # manual scan via API creates the marker once the worker runs it
    with models.db.session_context():
        assert ScannerWorker(app).scan_once(scan_id) is True
    scan = client.get("/scans/%d" % scan_id, headers=_h(admin)).get_json()["data"]
    assert scan["state"] == "success" and scan["trigger"] == "manual"
    assert scan["added_count"] == 1 and scan["updated_count"] == 0 and scan["unchanged_count"] == 0
    assert scan["missing_count"] == 0 and scan["removed_count"] == 0
    assert scan["total_files"] == 1 and scan["processed_files"] == 1
    assert scan["heartbeat_at"] is not None and scan["heartbeat_at"].endswith("Z")
    assert (video_root / MARKER).is_file()
    # the list summary and legacy /scan alias expose heartbeat_at too
    listed = client.get("/scans", headers=_h(admin)).get_json()["data"]
    item = next(x for x in listed if x["id"] == scan_id)
    assert item["heartbeat_at"] == scan["heartbeat_at"]

    rows = client.get("/rtsps", headers=_h(admin)).get_json()["data"]
    assert len(rows) == 1
    row = rows[0]
    assert row["file"] == "api.mp4" and row["state"] == "pending"
    assert row["file_size"] == len(b"api-video")
    assert row["mtime_ns"] == os.stat(video_root / "api.mp4").st_mtime_ns
    assert row["missing_since"] is None and row["updated_at"]

    # a second scan after the file disappears marks it missing (grace > 0)
    (video_root / "api.mp4").unlink()
    r = client.post("/scans/start", headers=_h(admin))
    scan2 = r.get_json()["data"]["id"]
    with models.db.session_context():
        assert ScannerWorker(app).scan_once(scan2) is True
    scan = client.get("/scans/%d" % scan2, headers=_h(admin)).get_json()["data"]
    assert scan["missing_count"] == 1 and scan["removed_count"] == 0
    assert scan["heartbeat_at"] is not None
    row = client.get("/rtsps", headers=_h(admin)).get_json()["data"][0]
    assert row["state"] == "missing" and row["missing_since"] is not None
    assert row["rtsp"] == "" and row["instance_id"] is None
    # the legacy /scan/<id> alias exposes the same counts
    legacy = client.get("/scan/%d" % scan2, headers=_h(admin)).get_json()["data"]
    assert legacy["missing_count"] == 1 and legacy["trigger"] == "manual"


def test_scan_schedule_endpoint(client, app, admin, regular):
    assert client.get("/scans/schedule").status_code == 401
    r = client.get("/scans/schedule", headers=_h(regular))
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data == {
        "auto_enabled": False,
        "interval_seconds": 600,
        "on_startup": True,
        "require_root_marker": True,
        "next_auto_at": None,
        "last_auto_scan_at": None,
    }
    # reflect settings + RuntimeState schedule
    r = client.put(
        "/settings",
        json={"values": {
            "scan.auto_enabled": True,
            "scan.interval_seconds": 90,
            "scan.on_startup": False,
            "scan.require_root_marker": False,
        }},
        headers=_h(admin),
    )
    assert r.status_code == 200
    with models.db.session_context():
        models.set_runtime("scan_schedule", {"next_auto_at": 1234.5, "last_auto_scan_at": 1000.0})
    data = client.get("/scans/schedule", headers=_h(admin)).get_json()["data"]
    assert data == {
        "auto_enabled": True,
        "interval_seconds": 90,
        "on_startup": False,
        "require_root_marker": False,
        "next_auto_at": 1234.5,
        "last_auto_scan_at": 1000.0,
    }
    # malformed schedule state degrades to nulls; malformed runtime entry too
    with models.db.session_context():
        models.set_runtime("scan_schedule", "not-a-dict")
    data = client.get("/scans/schedule", headers=_h(regular)).get_json()["data"]
    assert data["next_auto_at"] is None and data["last_auto_scan_at"] is None
    # schedule is read-only through the API: no mutating methods registered
    for method in ("POST", "PUT", "DELETE"):
        r = client.open("/scans/schedule", method=method, headers=_h(admin))
        assert r.status_code in (404, 405), (method, r.status_code)


def test_action_and_scans_start_create_manual_trigger(client, app, admin, regular):
    r = client.post("/action", json={"event_id": 1}, headers=_h(admin))
    assert r.status_code == 202
    data = r.get_json()["data"]
    assert data["trigger"] == "manual"
    scan_id = data["id"]
    # /scans list includes trigger/count fields for every row
    items = client.get("/scans", headers=_h(regular)).get_json()["data"]
    item = next(x for x in items if x["id"] == scan_id)
    for key in ("trigger", "added_count", "updated_count", "missing_count",
                "removed_count", "unchanged_count"):
        assert key in item
    assert item["trigger"] == "manual"
    with models.db.session_context():
        row = models.Scan.query.filter_by(trigger="auto").all()
        assert row == []
