"""Tests for the alert centre (lifecycle, acknowledgement, stats summary)."""
from __future__ import annotations

import time

from helpers import audit_rows, governance_snapshot, set_heartbeat
from vms import models


def _cpu_alert(severity="warning", value=85.0, threshold=80):
    return {
        "code": "cpu",
        "scope": "cpu",
        "severity": severity,
        "value_pct": value,
        "threshold_pct": threshold,
        "message_key": "alert.cpu_%s" % ("crit" if severity == "critical" else "warn"),
        "params": {"pct": value, "threshold": threshold},
    }


def _fresh(app, alerts=None):
    set_heartbeat(app)
    return governance_snapshot(app, alerts=alerts or [])


def _alert_rows(app):
    with models.db.session_context():
        return [
            {
                "id": row.id,
                "code": row.code,
                "severity": row.severity,
                "acked_at": row.acked_at,
                "resolved_at": row.resolved_at,
            }
            for row in models.Alert.query.order_by(models.Alert.id.asc()).all()
        ]


def test_alerts_require_auth_and_admin_for_ack(client, app, admin, regular):
    _fresh(app)
    assert client.get("/alerts").status_code == 401
    assert client.post("/alerts/1/ack", json={}).status_code == 401

    governance_snapshot(app, alerts=[_cpu_alert()])
    listing = client.get("/alerts", headers=regular["headers"])
    assert listing.status_code == 200
    body = listing.get_json()
    alert_id = body["data"]["open"][0]["id"]

    denied = client.post("/alerts/%s/ack" % alert_id, json={}, headers=regular["headers"])
    assert denied.status_code == 403
    denied_unack = client.post("/alerts/%s/unack" % alert_id, json={}, headers=regular["headers"])
    assert denied_unack.status_code == 403


def test_alert_lifecycle_ack_resolve_and_reopen(client, app, admin):
    _fresh(app, alerts=[_cpu_alert()])
    headers = admin["headers"]

    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert len(body["open"]) == 1
    alert = body["open"][0]
    assert alert["code"] == "cpu"
    assert alert["severity"] == "warning"
    assert alert["status"] == "unhandled"
    assert alert["value_pct"] == 85.0
    assert alert["threshold_pct"] == 80
    assert alert["acked_by"] is None
    assert body["summary"] == {"active": 1, "unhandled": 1, "handled": 0, "critical": 0}
    alert_id = alert["id"]

    acked = client.post("/alerts/%s/ack" % alert_id, json={"note": "checked metrics"}, headers=headers)
    assert acked.status_code == 200
    data = acked.get_json()["data"]
    assert data["status"] == "handled"
    assert data["acked_by"] == "admin"
    assert data["ack_note"] == "checked metrics"
    assert data["acked_at"]

    again = client.post("/alerts/%s/ack" % alert_id, json={}, headers=headers)
    assert again.status_code == 409
    assert again.get_json()["code"] == "alert_already_handled"

    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert body["summary"] == {"active": 1, "unhandled": 0, "handled": 1, "critical": 0}

    unacked = client.post("/alerts/%s/unack" % alert_id, json={}, headers=headers)
    assert unacked.status_code == 200
    assert unacked.get_json()["data"]["status"] == "unhandled"
    assert client.post("/alerts/%s/unack" % alert_id, headers=headers).status_code == 409

    client.post("/alerts/%s/ack" % alert_id, json={}, headers=headers)

    # Condition clears -> record resolves, open list empties, history keeps ack info.
    _fresh(app, alerts=[])
    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert body["open"] == []
    assert body["summary"] == {"active": 0, "unhandled": 0, "handled": 0, "critical": 0}
    assert len(body["resolved"]) == 1
    resolved = body["resolved"][0]
    assert resolved["id"] == alert_id
    assert resolved["status"] == "resolved"
    assert resolved["resolved_at"]
    assert resolved["acked_by"] == "admin"

    late_ack = client.post("/alerts/%s/ack" % alert_id, json={}, headers=headers)
    assert late_ack.status_code == 409
    assert late_ack.get_json()["code"] == "alert_resolved"
    late_unack = client.post("/alerts/%s/unack" % alert_id, json={}, headers=headers)
    assert late_unack.status_code == 409

    # Recurrence opens a new unhandled record while history keeps the old one.
    _fresh(app, alerts=[_cpu_alert(severity="critical", value=95.0, threshold=90)])
    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert len(body["open"]) == 1
    assert body["open"][0]["id"] != alert_id
    assert body["open"][0]["severity"] == "critical"
    assert body["summary"]["critical"] == 1
    assert len(body["resolved"]) == 1

    actions = [row["action"] for row in audit_rows(app)]
    assert actions.count("alert.ack") == 2
    assert actions.count("alert.unack") == 1


def test_agent_offline_and_stale_snapshot_alerts(client, app, admin):
    headers = admin["headers"]
    # No heartbeat and no snapshot -> agent offline critical alert.
    body = client.get("/alerts", headers=headers).get_json()["data"]
    codes = [a["code"] for a in body["open"]]
    assert codes == ["agent_offline"]
    assert body["open"][0]["severity"] == "critical"
    assert body["summary"]["critical"] == 1

    # Agent online but snapshot is old -> agent alert resolves, stale alert opens.
    set_heartbeat(app)
    governance_snapshot(app, ts=time.time() - 120)
    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert [a["code"] for a in body["open"]] == ["metrics_stale"]
    assert body["open"][0]["severity"] == "warning"
    resolved_codes = {a["code"] for a in body["resolved"]}
    assert "agent_offline" in resolved_codes

    # Fresh empty snapshot clears everything.
    _fresh(app, alerts=[])
    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert body["open"] == []
    resolved_codes = {a["code"] for a in body["resolved"]}
    assert {"agent_offline", "metrics_stale"} <= resolved_codes


def test_alert_escalation_updates_same_record(client, app, admin):
    headers = admin["headers"]
    _fresh(app, alerts=[_cpu_alert()])
    first = client.get("/alerts", headers=headers).get_json()["data"]["open"][0]

    _fresh(app, alerts=[_cpu_alert(severity="critical", value=95.0, threshold=90)])
    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert len(body["open"]) == 1
    row = body["open"][0]
    assert row["id"] == first["id"]
    assert row["severity"] == "critical"
    assert row["value_pct"] == 95.0
    assert row["threshold_pct"] == 90
    assert row["first_seen_at"] == first["first_seen_at"]


def test_ack_validation_and_not_found(client, app, admin):
    headers = admin["headers"]
    _fresh(app, alerts=[_cpu_alert()])
    alert_id = client.get("/alerts", headers=headers).get_json()["data"]["open"][0]["id"]

    assert client.post("/alerts/999999/ack", json={}, headers=headers).status_code == 404
    bad = client.post("/alerts/%s/ack" % alert_id, json={"note": 123}, headers=headers)
    assert bad.status_code == 400
    long_note = client.post(
        "/alerts/%s/ack" % alert_id,
        json={"note": "x" * 501},
        headers=headers,
    )
    assert long_note.status_code == 422
    ok = client.post("/alerts/%s/ack" % alert_id, json={"note": "x" * 500}, headers=headers)
    assert ok.status_code == 200


def test_stats_carries_alert_summary_and_syncs(client, app, admin):
    headers = admin["headers"]
    mem_alert = dict(_cpu_alert(), code="mem", scope="mem", message_key="alert.mem_warn")
    _fresh(app, alerts=[_cpu_alert(), mem_alert])
    stats = client.get("/stats", headers=headers).get_json()
    data = stats.get("data") or stats
    assert data["alert_summary"]["unhandled"] == 2
    rows = _alert_rows(app)
    assert len(rows) == 2
    cpu_row = next(row for row in rows if row["code"] == "cpu")

    client.post("/alerts/%s/ack" % cpu_row["id"], json={}, headers=headers)
    data2 = client.get("/stats", headers=headers).get_json().get("data")
    assert data2["alert_summary"] == {"active": 2, "unhandled": 1, "handled": 1, "critical": 0}


def test_resolved_history_is_pruned(client, app, admin, monkeypatch):
    from vms import alerts

    headers = admin["headers"]
    monkeypatch.setattr(alerts, "HISTORY_LIMIT", 2)
    with models.db.session_context():
        for index in range(4):
            models.db.session.add(models.Alert(
                code="old%s" % index,
                scope="cpu",
                severity="warning",
                message_key="alert.cpu_warn",
                params="{}",
                first_seen_at=models.utcnow(),
                last_seen_at=models.utcnow(),
                resolved_at=models.utcnow(),
            ))
        models.db.session.commit()

    _fresh(app, alerts=[_cpu_alert()])
    body = client.get("/alerts", headers=headers).get_json()["data"]
    assert len(body["resolved"]) == 2
    assert {row["code"] for row in body["resolved"]} == {"old2", "old3"}
