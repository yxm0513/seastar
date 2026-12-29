"""Alert centre API: active/handled/history alerts and acknowledge actions."""
from __future__ import annotations

import time

from vms.http import Router, jsonify

from vms import alerts, governance, security, settings
from vms.views._helpers import agent_status, audit, current_actor, json_body

alerts_mod = Router()


def _admission_view(snapshot, stale, flat):
    default = {
        "enforced": False,
        "mode": flat.get("governance.mode", "observe"),
        "block_starts": False,
        "block_scans": False,
        "block_new_streams": False,
        "would_block_starts": False,
        "would_block_scans": False,
        "would_block_new_streams": False,
    }
    if snapshot and not stale and isinstance(snapshot.get("admission"), dict):
        merged = dict(default)
        merged.update(snapshot["admission"])
        return merged
    return default


@alerts_mod.route("/alerts", methods=["GET"])
@security.login_required
def alerts_list():
    now = time.time()
    flat = settings.get_flat()
    snapshot, stale, age = governance.governance_status(now=now, flat=flat)
    online, _hb = agent_status(now=now)
    data = alerts.listing(
        now=now,
        snapshot=snapshot,
        stale=stale,
        age=age,
        agent_online=bool(online),
        flat=flat,
    )
    data["admission"] = _admission_view(snapshot, stale, flat)
    data["server_time"] = now
    return jsonify({"status": "ok", "data": data})


@alerts_mod.route("/alerts/<int:alert_id>/ack", methods=["POST"])
@security.admin_required
def alerts_ack(alert_id):
    data = json_body()
    if data is None:
        data = {}
    note = data.get("note", "")
    if note is None:
        note = ""
    if not isinstance(note, str):
        return security.json_error("invalid_request", "note must be a string", 400)
    actor = current_actor()
    try:
        row = alerts.acknowledge(alert_id, actor, note)
    except alerts.AlertError as exc:
        return security.json_error(exc.code, exc.message, exc.status)
    audit("alert.ack", target=row.code, detail={
        "alert_id": row.id,
        "severity": row.severity,
        "note": row.ack_note or "",
    })
    return jsonify({"status": "ok", "data": row.to_dict()})


@alerts_mod.route("/alerts/<int:alert_id>/unack", methods=["POST"])
@security.admin_required
def alerts_unack(alert_id):
    try:
        row = alerts.unacknowledge(alert_id)
    except alerts.AlertError as exc:
        return security.json_error(exc.code, exc.message, exc.status)
    audit("alert.unack", target=row.code, detail={
        "alert_id": row.id,
        "severity": row.severity,
    })
    return jsonify({"status": "ok", "data": row.to_dict()})
