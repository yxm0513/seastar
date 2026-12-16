"""Shared helpers for API tests.

They open a fresh application context for each DB operation so that changes are
committed and visible to the next HTTP request (never keep an app context open
across test-client calls; see tests/conftest.py).
"""
from __future__ import annotations

import time

from vms import models
from vms.models import db


def add_row(app, obj):
    with app.app_context():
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
    with app.app_context():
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
    with app.app_context():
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
    with app.app_context():
        return model.query.count()


def get_row(app, model, row_id):
    with app.app_context():
        row = db.session.get(model, row_id)
        if row is None:
            return None
        return {c.name: getattr(row, c.name) for c in model.__table__.columns}
