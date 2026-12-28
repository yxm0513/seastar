"""Tests for vms.scanner.ScannerWorker (DB-backed scans, pending rows, pruning, pause/cancel).

All external tools are replaced with tiny shell scripts; no MediaMTX/agent is
started here.  Settings are tuned per test so scans run fast and are not
blocked by the host's small free-disk reserve.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time

import pytest

from helpers import governance_snapshot, make_rtsp, make_scan
from vms import config, ingest, library, models, scanner, settings
from vms.scanner import ScannerWorker


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def configure(video_root, **overrides):
    values = {
        "storage.video_root": str(video_root),
        "storage.min_free_gb": 0.0,
        "governance.mode": "observe",
        "governance.scan_probe_budget_per_min": 10000,
        "governance.scan_yield_ms": 0,
        "governance.sustain_s": 0,
        "governance.recover_s": 0,
    }
    values.update(overrides)
    settings.update(values)


def _write_exec(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(str(path), 0o755)
    return str(path)


def _install_fake_tools(tmp_path, monkeypatch, *, ffprobe_ok=True, ffmpeg_ok=True):
    """Create argv-safe fake ffprobe/ffmpeg scripts; return call-log path."""
    tools = tmp_path / "fake-tools"
    tools.mkdir(exist_ok=True)
    call_log = tmp_path / "tool-calls.log"

    probe_body = (
        "#!/bin/sh\n"
        "if [ -n \"$FAKE_LOG\" ]; then printf 'ffprobe\\n' >> \"$FAKE_LOG\"; fi\n"
        "if [ \"$FAKE_PROBE_OK\" = \"0\" ]; then echo 'probe failed' >&2; exit 2; fi\n"
        "printf '%s' '{\"format\":{\"bit_rate\":\"1200000\"},\"streams\":[{\"codec_name\":\"h264\"}]}'\n"
    )
    thumb_body = (
        "#!/bin/sh\n"
        "if [ -n \"$FAKE_LOG\" ]; then printf 'ffmpeg\\n' >> \"$FAKE_LOG\"; fi\n"
        "if [ \"$FAKE_FFMPEG_OK\" = \"0\" ]; then echo 'thumb failed' >&2; exit 3; fi\n"
        "for last; do :; done\n"
        "printf 'PNGDATA' > \"$last\"\n"
    )
    ffprobe = _write_exec(tools / "ffprobe", probe_body)
    ffmpeg = _write_exec(tools / "ffmpeg", thumb_body)

    monkeypatch.setenv("SEASTART_FFPROBE_BIN", ffprobe)
    monkeypatch.setenv("SEASTART_FFMPEG_BIN", ffmpeg)
    monkeypatch.setenv("FAKE_LOG", str(call_log))
    monkeypatch.setenv("FAKE_PROBE_OK", "1" if ffprobe_ok else "0")
    monkeypatch.setenv("FAKE_FFMPEG_OK", "1" if ffmpeg_ok else "0")
    return call_log


def _scan_row(app, scan_id):
    with models.db.session_context():
        row = models.db.session.get(models.Scan, scan_id)
        empty = models.db.session.get(models.Scan, -1)
        assert empty is None
    with models.db.session_context():
        row = models.db.session.get(models.Scan, scan_id)
        if row is None:
            return None
        return {
            "id": row.id,
            "state": row.state,
            "status": row.status,
            "percentage": row.percentage,
            "phase": row.phase,
            "processed_files": row.processed_files,
            "total_files": row.total_files,
            "paused_reason": row.paused_reason,
            "cancel_requested": row.cancel_requested,
            "error": row.error or "",
            "log": row.log or "",
            "started_at": row.started_at,
            "finished_at": row.finished_at,
        }


def _rtsp_rows(app):
    with models.db.session_context():
        rows = models.RTSP.query.order_by(models.RTSP.id.asc()).all()
        return [
            {
                "id": row.id,
                "md5": row.md5,
                "rtsp": row.rtsp or "",
                "file": row.file,
                "path": row.path,
                "ff_conf": row.ff_conf or "",
                "thumbnail": row.thumbnail or "",
                "info": row.info or "",
                "status": row.status,
                "scan_id": row.scan_id,
                "instance_id": row.instance_id,
                "assignment_state": row.assignment_state,
            }
            for row in rows
        ]


def _wait_for(predicate, timeout=10.0, interval=0.05):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    return last


# ---------------------------------------------------------------------------
# Core scan behaviour
# ---------------------------------------------------------------------------
def test_scan_creates_pending_rows_and_metadata(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch)
    (video_root / "sub").mkdir(parents=True, exist_ok=True)
    (video_root / "deleted").mkdir(parents=True, exist_ok=True)
    (video_root / "a.mp4").write_bytes(b"fake-video-a")
    (video_root / "sub" / "b.mkv").write_bytes(b"fake-video-b")
    (video_root / ".hidden.mp4").write_bytes(b"hidden")
    (video_root / "deleted" / "trash.mp4").write_bytes(b"trash")
    (video_root / "notes.txt").write_text("not a video", encoding="utf-8")

    scan_id = make_scan(app, state="queued")
    worker = ScannerWorker(app)
    assert worker.scan_once(scan_id) is True

    scan = _scan_row(app, scan_id)
    assert scan["state"] == "success"
    assert scan["status"] == 1
    assert scan["percentage"] == 100
    assert scan["phase"] == "scanning"
    assert scan["total_files"] == 2
    assert scan["processed_files"] == 2
    assert scan["started_at"] is not None
    assert scan["finished_at"] is not None
    assert scan["error"] == ""
    assert "Scan started" in scan["log"]
    assert "ADDED" in scan["log"]

    rows = _rtsp_rows(app)
    assert len(rows) == 2
    by_file = {row["file"]: row for row in rows}
    assert set(by_file) == {"a.mp4", "b.mkv"}
    for name, row in by_file.items():
        assert row["assignment_state"] == "pending"
        assert row["rtsp"] == ""
        assert row["ff_conf"] == ""
        assert row["instance_id"] is None
        assert row["status"] is None
        assert row["scan_id"] == scan_id
        assert len(row["md5"]) == 32
        assert "h264" in row["info"]
        assert row["thumbnail"].endswith(".png")
        thumb = config.THUMBNAIL_DIR / row["thumbnail"]
        assert thumb.is_file() and thumb.stat().st_size > 0
    assert by_file["a.mp4"]["path"] == str(video_root)
    assert by_file["b.mkv"]["path"] == str(video_root / "sub")
    # Same bytes -> same md5 -> same thumbnail name.
    assert by_file["a.mp4"]["md5"] != by_file["b.mkv"]["md5"]


def test_scan_reuses_md5_metadata_and_does_not_reprobe_duplicates(app, video_root, tmp_path, monkeypatch,):
    configure(video_root)
    call_log = _install_fake_tools(tmp_path, monkeypatch)
    payload = b"identical-video-bytes"
    (video_root / "one.mp4").write_bytes(payload)
    (video_root / "two.mp4").write_bytes(payload)

    scan_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(scan_id) is True
    scan = _scan_row(app, scan_id)
    assert scan["state"] == "success"
    rows = _rtsp_rows(app)
    assert len(rows) == 2
    assert rows[0]["md5"] == rows[1]["md5"]
    assert rows[0]["thumbnail"] == rows[1]["thumbnail"]
    assert rows[0]["info"] == rows[1]["info"]
    # One md5+ffprobe+thumbnail pass, reused for the duplicate.
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert calls.count("ffprobe") == 1
    assert calls.count("ffmpeg") == 1


def test_second_scan_is_idempotent(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch)
    (video_root / "only.mp4").write_bytes(b"video")
    first_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(first_id) is True
    before = _rtsp_rows(app)
    assert len(before) == 1

    second_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(second_id) is True
    scan = _scan_row(app, second_id)
    assert scan["state"] == "success"
    after = _rtsp_rows(app)
    assert len(after) == 1
    assert after[0]["id"] == before[0]["id"]
    assert after[0]["scan_id"] == first_id  # existing row is not re-linked


def test_prunes_missing_files_only_under_current_root(app, video_root, tmp_path, monkeypatch):
    # Legacy immediate-prune behavior: with missing_grace_seconds=0 a record that
    # disappears is removed on the next scan.  The default grace (3600s) and
    # mark/recover/remove semantics are covered in test_scan_phase2.py.
    configure(video_root, **{"scan.missing_grace_seconds": 0})
    _install_fake_tools(tmp_path, monkeypatch)
    # The test pre-creates an RTSP row, so the root must already be marked:
    # manual auto-bootstrap only applies to an empty library (zero RTSP rows).
    assert library.ensure_root_marker(str(video_root)) is True
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_file = outside / "outside.mp4"
    outside_file.write_bytes(b"outside video")
    outside_id = make_rtsp(
        app, md5="e" * 32, rtsp="", file="outside.mp4", path=str(outside),
        ff_conf="", assignment_state="pending", instance_id=None, status=None,
    )
    (video_root / "keep.mp4").write_bytes(b"keep")
    (video_root / "gone.mp4").write_bytes(b"gone")

    first_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(first_id) is True
    rows = _rtsp_rows(app)
    assert {r["file"] for r in rows} == {"keep.mp4", "gone.mp4", "outside.mp4"}

    (video_root / "gone.mp4").unlink()
    second_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(second_id) is True
    scan = _scan_row(app, second_id)
    assert scan["state"] == "success"
    rows = _rtsp_rows(app)
    assert {r["file"] for r in rows} == {"keep.mp4", "outside.mp4"}
    assert outside_file.is_file()
    assert any(r["id"] == outside_id for r in rows)
    assert "Removed 1 missing-file record(s)" in scan["log"]


def test_missing_video_root_fails_scan(app, tmp_path, monkeypatch):
    configure(tmp_path)  # temporary valid root so settings validation passes
    _install_fake_tools(tmp_path, monkeypatch)
    missing = tmp_path / "no-such-root"
    settings.update({"storage.video_root": str(missing)})
    scan_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(scan_id) is True

    scan = _scan_row(app, scan_id)
    assert scan["state"] == "failed"
    assert scan["status"] == -1
    assert scan["finished_at"] is not None
    assert "missing or unreadable" in scan["error"]
    assert scan["error"] in scan["log"]
    assert _rtsp_rows(app) == []


def test_thumbnail_failure_still_adds_file(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch, ffmpeg_ok=False)
    (video_root / "no-thumb.mp4").write_bytes(b"video")
    scan_id = make_scan(app, state="queued")
    assert ScannerWorker(app).scan_once(scan_id) is True

    scan = _scan_row(app, scan_id)
    assert scan["state"] == "success"
    assert scan["status"] == 1
    rows = _rtsp_rows(app)
    assert len(rows) == 1
    assert rows[0]["thumbnail"] == ""
    assert "thumbnail failed" in scan["log"]


# ---------------------------------------------------------------------------
# Cancel / stop handling
# ---------------------------------------------------------------------------
def test_cancel_before_start_marks_scan_stopped(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch)
    (video_root / "a.mp4").write_bytes(b"video")
    scan_id = make_scan(app, state="queued", cancel_requested=True)
    assert ScannerWorker(app).scan_once(scan_id) is True

    scan = _scan_row(app, scan_id)
    assert scan["state"] == "stopped"
    assert scan["status"] == 2
    assert scan["finished_at"] is not None
    assert _rtsp_rows(app) == []


def test_cancel_requested_mid_scan_stops_at_boundary(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch)
    (video_root / "a.mp4").write_bytes(b"video-a")
    (video_root / "b.mp4").write_bytes(b"video-b")
    scan_id = make_scan(app, state="queued")

    real_md5 = ingest.md5_file
    calls = {"n": 0}

    def md5_then_request_cancel(path):
        digest = real_md5(path)
        if calls["n"] == 0:
            row = models.db.session.get(models.Scan, scan_id)
            row.cancel_requested = True
            row.state = "stopping"
            models.db.session.commit()
        calls["n"] += 1
        return digest

    monkeypatch.setattr(ingest, "md5_file", md5_then_request_cancel)
    assert ScannerWorker(app).scan_once(scan_id) is True
    assert calls["n"] >= 1
    scan = _scan_row(app, scan_id)
    assert scan["state"] == "stopped"
    assert scan["status"] == 2
    assert scan["cancel_requested"] is True
    assert len(_rtsp_rows(app)) <= 1  # cancellation is honored before the next add


# ---------------------------------------------------------------------------
# Pause / resume driven by a governance snapshot
# ---------------------------------------------------------------------------
def test_scan_pauses_on_admission_block_and_resumes(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch)
    (video_root / "a.mp4").write_bytes(b"video")
    governance_snapshot(
        app, ts=time.time(), mode="manual",
        admission={"block_scans": True},
    )
    scan_id = make_scan(app, state="queued")
    stop_event = threading.Event()
    worker = ScannerWorker(app, stop_event=stop_event, poll_interval=0.05)
    worker.start()
    try:
        paused = _wait_for(
            lambda: (_scan_row(app, scan_id) or {}).get("state") == "paused", timeout=10.0
        )
        assert paused, "scan did not pause: %r" % (_scan_row(app, scan_id),)
        mid = _scan_row(app, scan_id)
        assert "governance" in mid["paused_reason"]
        assert mid["status"] is None
        assert _rtsp_rows(app) == []

        # Unblock via a fresh snapshot; the paused worker should resume.
        governance_snapshot(
            app, ts=time.time(), mode="observe",
            admission={"block_scans": False},
        )
        finished = _wait_for(
            lambda: (_scan_row(app, scan_id) or {}).get("state") == "success", timeout=10.0
        )
        assert finished, "scan did not resume: %r" % (_scan_row(app, scan_id),)
        done = _scan_row(app, scan_id)
        assert done["status"] == 1
        assert done["percentage"] == 100
        rows = _rtsp_rows(app)
        assert len(rows) == 1 and rows[0]["assignment_state"] == "pending"
    finally:
        stop_event.set()
        worker.join(timeout=5.0)
    assert not worker.is_alive()


def test_blocked_helper_reports_disk_reserve_without_snapshot(app, video_root):
    configure(video_root)
    flat = dict(settings.get_flat())
    flat["storage.min_free_gb"] = 1_000_000.0
    blocked, reason, snap = ScannerWorker(app)._blocked(flat)
    assert blocked is True
    assert "disk free below reserve" in reason
    assert snap is None


# ---------------------------------------------------------------------------
# Subprocess safety / throttling primitives
# ---------------------------------------------------------------------------
def test_run_argv_uses_no_shell_and_times_out_killing_child(tmp_path):
    rc, out, err = ingest.run_argv(["/bin/echo", "a b; echo pwned"], timeout=5)
    assert rc == 0
    assert out.strip() == b"a b; echo pwned"

    slow = _write_exec(
        tmp_path / "slow-tool",
        "#!/bin/sh\nsleep 30 &\nwait\n",
    )
    started = time.time()
    rc, out, err = ingest.run_argv([slow], timeout=0.3)
    elapsed = time.time() - started
    assert rc == -9
    assert elapsed < 5.0  # did not wait 30 s


def test_probe_pacing_uses_scan_probe_budget(app, video_root, tmp_path, monkeypatch):
    configure(video_root)
    _install_fake_tools(tmp_path, monkeypatch)
    scan_id = make_scan(app, state="running")
    worker = ScannerWorker(app)
    monkeypatch.setattr(scanner, "_now", lambda: 100.0)
    worker._pace_probe(scan_id, {"governance.scan_probe_budget_per_min": 60})
    assert worker._probe_next_at == pytest.approx(101.0)
    worker._probe_next_at = 0.0
    worker._pace_probe(scan_id, {"governance.scan_probe_budget_per_min": 600})
    assert worker._probe_next_at == pytest.approx(100.1)


def test_log_tail_is_bounded():
    assert scanner._tail(["short"]) == "short"
    text = scanner._tail(["x" * 40, "y" * 40], limit=10)
    assert len(text) == 10
    assert text.endswith("y" * 10)
    assert "short" in scanner._tail([]) or scanner._tail([]) == ""


def test_compat_seams_delegate_to_ingest(tmp_path):
    # scanner._md5_file / scanner._run_argv are kept as patchable compatibility
    # seams (used by cancel tests and external hooks); they must delegate to
    # vms.ingest (the shared analysis module) rather than duplicate logic.
    path = tmp_path / "compat.bin"
    path.write_bytes(b"compat-seam-bytes")
    expected = hashlib.md5(b"compat-seam-bytes").hexdigest()
    assert scanner._md5_file(str(path)) == expected
    assert scanner._md5_file(str(path)) == ingest.md5_file(str(path))
    rc, out, err = scanner._run_argv(["/bin/echo", "via-seam"], timeout=5)
    assert rc == 0 and out.strip() == b"via-seam"
    # _now is the patchable clock seam used by _pace_probe tests
    assert callable(scanner._now)
