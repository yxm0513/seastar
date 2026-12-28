"""Shared helpers for API tests.

They open a fresh application context for each DB operation so that changes are
committed and visible to the next HTTP request (never keep an app context open
across test-client calls; see tests/conftest.py).
"""
from __future__ import annotations

import os
import time

from vms import models, settings
from vms.models import db


def add_row(app, obj):
    with models.db.session_context():
        db.session.add(obj)
        db.session.commit()
        return obj.id


def make_instance(app, port, observed="running", desired="running", api_port=None, **kw):
    inst = models.EngineInstance(
        port=port,
        api_port=api_port if api_port is not None else 10100 + (port - 9100),
        conf_name="%s.yml" % port,
        desired_state=desired,
        observed_state=observed,
    )
    for key, value in kw.items():
        setattr(inst, key, value)
    return add_row(app, inst)


def make_rtsp(app, **kw):
    """Create a video row.  Pass instance_id + rtsp to make it active."""
    row = models.RTSP(**kw)
    return add_row(app, row)


def make_scan(app, **kw):
    kw.setdefault("percentage", 0)
    kw.setdefault("state", "queued")
    row = models.Scan(**kw)
    return add_row(app, row)


def set_runtime(app, key, value):
    with models.db.session_context():
        models.set_runtime(key, value)


def set_heartbeat(app, ts=None, state="ok"):
    set_runtime(app, "agent_heartbeat", {
        "ts": time.time() if ts is None else ts,
        "state": state,
    })


def governance_snapshot(app, ts=None, mode="manual", level="ok", admission=None,
                        alerts=None, **extra):
    adm = {
        "enforced": mode != "observe",
        "mode": mode,
        "block_starts": False,
        "block_scans": False,
        "block_new_streams": False,
        "would_block_starts": False,
        "would_block_scans": False,
        "would_block_new_streams": False,
        "reasons": [],
    }
    if admission:
        adm.update(admission)
    snapshot = {
        "ts": time.time() if ts is None else ts,
        "scope": "host",
        "mode": mode,
        "level": level,
        "admission": adm,
        "alerts": list(alerts or []),
    }
    snapshot.update(extra)
    set_runtime(app, "governance_snapshot", snapshot)
    return snapshot


def audit_rows(app, action=None):
    with models.db.session_context():
        query = models.AuditLog.query
        if action is not None:
            query = query.filter_by(action=action)
        return [
            {
                "action": row.action,
                "actor": row.actor,
                "target": row.target,
                "result": row.result,
                "detail": row.detail,
            }
            for row in query.order_by(models.AuditLog.id.asc()).all()
        ]


def db_count(app, model):
    with models.db.session_context():
        return model.query.count()


def get_row(app, model, row_id):
    with models.db.session_context():
        row = db.session.get(model, row_id)
        if row is None:
            return None
        return {c.name: getattr(row, c.name) for c in model.__table__.columns}


# ---------------------------------------------------------------------------
# Scanner / upload test helpers (fake ffprobe/ffmpeg; no real media needed)
# ---------------------------------------------------------------------------
def write_exec(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(str(path), 0o755)
    return str(path)


def install_fake_media_tools(tmp_path, monkeypatch, *, ffprobe_ok=True, ffmpeg_ok=True):
    """Create argv-safe fake ffprobe/ffmpeg scripts; return the call-log path."""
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
    ffprobe = write_exec(tools / "ffprobe", probe_body)
    ffmpeg = write_exec(tools / "ffmpeg", thumb_body)
    monkeypatch.setenv("SEASTART_FFPROBE_BIN", ffprobe)
    monkeypatch.setenv("SEASTART_FFMPEG_BIN", ffmpeg)
    monkeypatch.setenv("FAKE_LOG", str(call_log))
    monkeypatch.setenv("FAKE_PROBE_OK", "1" if ffprobe_ok else "0")
    monkeypatch.setenv("FAKE_FFMPEG_OK", "1" if ffmpeg_ok else "0")
    return call_log


def configure_scan(video_root, **overrides):
    """Settings tuned for fast deterministic scans (disk reserve off, observe)."""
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


def scan_dict(app, scan_id):
    with models.db.session_context():
        row = db.session.get(models.Scan, scan_id)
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
            "heartbeat_at": row.heartbeat_at,
            "trigger": row.trigger or "manual",
            "added_count": int(row.added_count or 0),
            "updated_count": int(row.updated_count or 0),
            "missing_count": int(row.missing_count or 0),
            "removed_count": int(row.removed_count or 0),
            "unchanged_count": int(row.unchanged_count or 0),
        }


def rtsp_dicts(app):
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
                "tags": row.tags or "",
                "comments": row.comments or "",
                "status": row.status,
                "scan_id": row.scan_id,
                "instance_id": row.instance_id,
                "assignment_state": row.assignment_state,
                "state": row.state,
                "file_size": row.file_size,
                "mtime_ns": row.mtime_ns,
                "missing_since": row.missing_since,
                "updated_at": row.updated_at,
            }
            for row in rows
        ]


def scan_schedule(app):
    with models.db.session_context():
        return models.get_runtime("scan_schedule", None)
