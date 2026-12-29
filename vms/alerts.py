"""System alert feed, lifecycle persistence and manual acknowledgement.

Active alerts are derived from the latest governance snapshot plus agent
liveness (agent offline / metrics stale).  ``sync`` reconciles that live view
with the ``alert`` table: opening records on first occurrence, refreshing them
while active, resolving them when the condition clears, and keeping
acknowledgement state untouched.  The alert centre API and the dashboard stats
both call ``sync`` so history is recorded continuously while the UI polls.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from vms import governance, models, settings

AGENT_OFFLINE = "agent_offline"
METRICS_STALE = "metrics_stale"
AGENT_HEARTBEAT_KEY = "agent_heartbeat"
AGENT_FRESH_SECONDS = 15.0
LAST_SEEN_THROTTLE_SECONDS = 15.0
HISTORY_LIMIT = 100
ACK_NOTE_MAX = 500


class AlertError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _to_datetime(epoch):
    return datetime.fromtimestamp(float(epoch), timezone.utc).replace(tzinfo=None)


def _agent_heartbeat(now=None):
    """Return (online, last_seen_epoch) from RuntimeState['agent_heartbeat']."""
    now = time.time() if now is None else now
    try:
        row = models.db.session.get(models.RuntimeState, AGENT_HEARTBEAT_KEY)
    except Exception:
        return False, None
    if row is None:
        return False, None
    raw = None
    try:
        raw = json.loads(row.value)
    except (TypeError, ValueError):
        raw = None
    state = None
    if isinstance(raw, dict):
        state = raw.get("state")
        ts = governance.coerce_epoch(raw.get("ts"))
        if ts is None:
            ts = governance.coerce_epoch(raw.get("last_seen"))
    else:
        ts = governance.coerce_epoch(raw)
    if ts is None:
        ts = governance.epoch_of(row.updated_at)
    if ts is None:
        return False, None
    online = (now - ts) <= AGENT_FRESH_SECONDS
    if state is not None and state != "ok":
        online = False
    return bool(online), ts


def _snapshot_age(snapshot, now):
    if not isinstance(snapshot, dict):
        return None
    ts = governance.coerce_epoch(snapshot.get("ts"))
    if ts is None:
        return None
    return max(0.0, float(now) - ts)


def collect(now=None, snapshot=None, stale=None, agent_online=False, heartbeat_ts=None, flat=None):
    """Return the currently active alert dicts (warning / critical only)."""
    now = time.time() if now is None else float(now)
    if flat is None:
        try:
            flat = settings.get_flat()
        except Exception:
            flat = {}
    if snapshot is None and stale is None:
        snapshot, stale, _age = governance.governance_status(now=now, flat=flat)
    active = []

    raw_alerts = snapshot.get("alerts") if isinstance(snapshot, dict) else None
    if isinstance(raw_alerts, list):
        for item in raw_alerts:
            if not isinstance(item, dict):
                continue
            if item.get("severity") not in ("warning", "critical"):
                continue
            code = str(item.get("code") or "resource")
            active.append({
                "code": code,
                "scope": str(item.get("scope") or code),
                "severity": item["severity"],
                "message_key": str(item.get("message_key") or ("alert." + code)),
                "params": item.get("params") if isinstance(item.get("params"), dict) else {},
                "value_pct": item.get("value_pct") if isinstance(item.get("value_pct"), (int, float)) else None,
                "threshold_pct": item.get("threshold_pct") if isinstance(item.get("threshold_pct"), (int, float)) else None,
            })

    codes = {item["code"] for item in active}
    if not agent_online:
        if AGENT_OFFLINE not in codes:
            active.append({
                "code": AGENT_OFFLINE,
                "scope": "agent",
                "severity": "critical",
                "message_key": "alert.agent_offline",
                "params": {"last_seen": heartbeat_ts},
                "value_pct": None,
                "threshold_pct": None,
            })
    elif stale and METRICS_STALE not in codes:
        age = _snapshot_age(snapshot, now)
        active.append({
            "code": METRICS_STALE,
            "scope": "metrics",
            "severity": "warning",
            "message_key": "alert.metrics_stale",
            "params": {"age_s": round(age, 1) if age is not None else None},
            "value_pct": None,
            "threshold_pct": None,
        })
    return active


def _normalize_params(value):
    if not isinstance(value, dict):
        return {}
    try:
        return json.loads(json.dumps(value, sort_keys=True))
    except (TypeError, ValueError):
        return {}


def _prune_resolved():
    try:
        stale_ids = [
            row.id
            for row in models.Alert.query.filter(models.Alert.resolved_at.isnot(None))
            .order_by(models.Alert.resolved_at.desc(), models.Alert.id.desc())
            .offset(HISTORY_LIMIT)
            .limit(200)
            .all()
        ]
        if not stale_ids:
            return False
        models.Alert.query.filter(models.Alert.id.in_(stale_ids)).delete(synchronize_session=False)
        return True
    except Exception:
        return False


def sync(now=None, snapshot=None, stale=None, age=None, agent_online=None, flat=None):
    """Reconcile active alerts with the ``alert`` table; return open rows."""
    now = time.time() if now is None else float(now)
    if flat is None:
        try:
            flat = settings.get_flat()
        except Exception:
            flat = {}
    if snapshot is None and stale is None:
        snapshot, stale, age = governance.governance_status(now=now, flat=flat)
    if agent_online is None:
        agent_online, heartbeat_ts = _agent_heartbeat(now=now)
    else:
        heartbeat_ts = None
    active = collect(now=now, snapshot=snapshot, stale=stale,
                     agent_online=agent_online, heartbeat_ts=heartbeat_ts, flat=flat)

    now_dt = _to_datetime(now)
    open_rows = models.Alert.query.filter(models.Alert.resolved_at.is_(None)).all()
    by_code = {row.code: row for row in open_rows}
    changed = False

    for item in active:
        row = by_code.get(item["code"])
        params = _normalize_params(item["params"])
        if row is None:
            row = models.Alert(
                code=item["code"],
                scope=item["scope"],
                severity=item["severity"],
                message_key=item["message_key"],
                params=json.dumps(params, ensure_ascii=False, sort_keys=True),
                value_pct=item["value_pct"],
                threshold_pct=item["threshold_pct"],
                first_seen_at=now_dt,
                last_seen_at=now_dt,
            )
            models.db.session.add(row)
            by_code[row.code] = row
            changed = True
            continue
        old_params = row.params_dict()
        fields_changed = (
            row.scope != item["scope"]
            or row.severity != item["severity"]
            or row.message_key != item["message_key"]
            or old_params != params
            or row.value_pct != item["value_pct"]
            or row.threshold_pct != item["threshold_pct"]
        )
        if fields_changed:
            row.scope = item["scope"]
            row.severity = item["severity"]
            row.message_key = item["message_key"]
            row.params = json.dumps(params, ensure_ascii=False, sort_keys=True)
            row.value_pct = item["value_pct"]
            row.threshold_pct = item["threshold_pct"]
            changed = True
        last = row.last_seen_at
        if last is None or (now_dt - last).total_seconds() >= LAST_SEEN_THROTTLE_SECONDS or fields_changed:
            row.last_seen_at = now_dt
            changed = True

    active_codes = {item["code"] for item in active}
    for row in open_rows:
        if row.code not in active_codes:
            row.resolved_at = now_dt
            changed = True

    if changed:
        models.db.session.commit()
        if _prune_resolved():
            models.db.session.commit()
    return list(by_code.get(code) for code in [item["code"] for item in active] if by_code.get(code))


def summary(open_rows=None):
    if open_rows is None:
        open_rows = models.Alert.query.filter(models.Alert.resolved_at.is_(None)).all()
    unhandled = sum(1 for row in open_rows if row.acked_at is None)
    handled = len(open_rows) - unhandled
    critical = sum(1 for row in open_rows if row.acked_at is None and row.severity == "critical")
    return {
        "active": len(open_rows),
        "unhandled": unhandled,
        "handled": handled,
        "critical": critical,
    }


def _sort_open(rows):
    rank = {"critical": 0, "warning": 1}
    return sorted(
        rows,
        key=lambda row: (
            0 if row.acked_at is None else 1,
            rank.get(row.severity, 2),
            -(governance.epoch_of(row.last_seen_at) or 0.0),
            -row.id,
        ),
    )


def listing(now=None, snapshot=None, stale=None, age=None, agent_online=None, flat=None):
    """Sync and return the alert-centre payload."""
    open_rows = sync(now=now, snapshot=snapshot, stale=stale, age=age,
                     agent_online=agent_online, flat=flat)
    resolved = (
        models.Alert.query.filter(models.Alert.resolved_at.isnot(None))
        .order_by(models.Alert.resolved_at.desc(), models.Alert.id.desc())
        .limit(HISTORY_LIMIT)
        .all()
    )
    return {
        "open": [row.to_dict() for row in _sort_open(open_rows)],
        "resolved": [row.to_dict() for row in resolved],
        "summary": summary(open_rows),
    }


def get_alert(alert_id):
    row = models.db.session.get(models.Alert, int(alert_id))
    if row is None:
        raise AlertError("alert_not_found", "alert not found", 404)
    return row


def acknowledge(alert_id, actor, note=""):
    row = get_alert(alert_id)
    if row.resolved_at is not None:
        raise AlertError("alert_resolved", "alert has already resolved", 409)
    if row.acked_at is not None:
        raise AlertError("alert_already_handled", "alert is already marked as handled", 409)
    note = (note or "").strip() if isinstance(note, str) else ""
    if len(note) > ACK_NOTE_MAX:
        raise AlertError("note_too_long", "note must be at most %s characters" % ACK_NOTE_MAX, 422)
    row.acked_at = models.utcnow()
    row.acked_by = (actor or "system")[:128]
    row.ack_note = note or None
    models.db.session.commit()
    return row


def unacknowledge(alert_id):
    row = get_alert(alert_id)
    if row.resolved_at is not None:
        raise AlertError("alert_resolved", "alert has already resolved", 409)
    if row.acked_at is None:
        raise AlertError("alert_not_handled", "alert is not marked as handled", 409)
    row.acked_at = None
    row.acked_by = None
    row.ack_note = None
    models.db.session.commit()
    return row
