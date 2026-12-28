"""DB-backed scan queue API and legacy /action compatibility.

The API only creates/stops Scan rows; vms.scanner.ScannerWorker in the agent
process owns the actual filesystem scan.  This replaces the old in-memory
config.task_id state (which broke across requests/process restarts).
"""
from __future__ import annotations

from vms.http import Router, jsonify, request
from sqlalchemy import update

from vms import models, security, settings
from vms.governance import fresh_admission
from vms.views._helpers import (
    active_scan,
    audit,
    control_lock,
    lookup_op,
    normalize_request_id,
    optional_body as _optional_body,
    parse_int,
    payload_fingerprint,
    replay_cached,
    scan_detail as scan_full,
    scan_summary as scan_brief,
    store_op,
)

scans_mod = Router()


def _error(code, msg, status, data=None):
    body = {"status": "fail", "code": code, "msg": msg}
    if data is not None:
        body["data"] = data
    return body, status


def _start_core():
    existing = active_scan()
    if existing is not None:
        return _error(
            "scan_already_running",
            "A scan is already running.",
            409,
            data={"active": scan_brief(existing)},
        )
    admission = fresh_admission()
    if admission and admission.get("block_scans"):
        return _error(
            "resource_critical",
            "scan start blocked by resource governance",
            409,
            data={"admission": admission},
        )
    scan = models.Scan(
        percentage=0,
        status=None,
        state="queued",
        phase="",
        trigger="manual",
        cancel_requested=False,
        paused_reason="",
        md5="",
        log="",
        total_files=0,
        processed_files=0,
        added_count=0,
        updated_count=0,
        missing_count=0,
        removed_count=0,
        unchanged_count=0,
    )
    models.db.session.add(scan)
    models.db.session.commit()
    body = {"status": "ok", "data": scan_full(scan)}
    audit("scan.start", target=str(scan.id), detail={"scan_id": scan.id, "state": scan.state, "trigger": "manual"})
    return body, 202


def _stop_core():
    active = active_scan()
    if active is None:
        return _error("no_active_scan", "No scan is currently running.", 409)
    if active.state == "stopping":
        return {"status": "ok", "data": scan_full(active)}, 202
    # Conditional UPDATE: never overwrite a state the scanner already moved to
    # a terminal value (success/failed/stopped) between our SELECT and UPDATE.
    result = models.db.session.execute(
        update(models.Scan)
        .where(
            models.Scan.id == active.id,
            models.Scan.state.in_(("queued", "running", "paused")),
        )
        .values(cancel_requested=True, state="stopping")
        .execution_options(synchronize_session=False)
    )
    models.db.session.commit()
    models.db.session.expire_all()
    scan = models.db.session.get(models.Scan, active.id)
    if scan is None:
        return _error("no_active_scan", "No scan is currently running.", 409)
    if result.rowcount and scan.state == "stopping":
        body = {"status": "ok", "data": scan_full(scan)}
        audit("scan.stop", target=str(scan.id), detail={"scan_id": scan.id, "state": scan.state})
        return body, 202
    if scan.state == "stopping":
        return {"status": "ok", "data": scan_full(scan)}, 202
    return _error(
        "no_active_scan",
        "The scan already finished.",
        409,
        data={"scan": scan_full(scan)},
    )


def _start_request(data):
    request_id, rid_error = normalize_request_id(data)
    if rid_error:
        return security.json_error("invalid_request", rid_error, 400)
    fingerprint = payload_fingerprint("scans.start", {})
    with control_lock("scans"):
        if request_id:
            cached = lookup_op(request_id, "scans.start")
            if cached is not None:
                replayed = replay_cached(cached, fingerprint)
                if replayed is not None:
                    return replayed
        body, status = _start_core()
        if status == 202 and request_id:
            store_op(request_id, "scans.start", fingerprint, status, body)
        return jsonify(body), status


def _stop_request(data):
    request_id, rid_error = normalize_request_id(data)
    if rid_error:
        return security.json_error("invalid_request", rid_error, 400)
    fingerprint = payload_fingerprint("scans.stop", {})
    with control_lock("scans"):
        if request_id:
            cached = lookup_op(request_id, "scans.stop")
            if cached is not None:
                replayed = replay_cached(cached, fingerprint)
                if replayed is not None:
                    return replayed
        body, status = _stop_core()
        if status == 202 and request_id:
            store_op(request_id, "scans.stop", fingerprint, status, body)
        return jsonify(body), status


@scans_mod.route("/scans", methods=["GET"])
@security.login_required
def list_scans():
    limit = 10
    limit_raw = request.args.get("limit")
    if limit_raw not in (None, ""):
        try:
            limit = parse_int(limit_raw, 1, 50)
        except ValueError:
            return security.json_error("invalid_request", "limit must be an integer in 1..50", 400)
    rows = (
        models.Scan.query.order_by(models.Scan.id.desc())
        .limit(limit)
        .all()
    )
    return jsonify({"status": "ok", "data": [scan_brief(row) for row in rows]})


@scans_mod.route("/scans/active", methods=["GET"])
@security.login_required
def scan_active():
    scan = active_scan()
    return jsonify({"status": "ok", "data": scan_brief(scan) if scan is not None else None})


@scans_mod.route("/scans/schedule", methods=["GET"])
@security.login_required
def scan_schedule():
    flat = settings.get_flat()
    try:
        schedule = models.get_runtime("scan_schedule", None)
    except Exception:
        schedule = None
    if not isinstance(schedule, dict):
        schedule = {}
    return jsonify({
        "status": "ok",
        "data": {
            "auto_enabled": bool(flat.get("scan.auto_enabled", False)),
            "interval_seconds": int(flat.get("scan.interval_seconds", 600) or 600),
            "on_startup": bool(flat.get("scan.on_startup", True)),
            "require_root_marker": bool(flat.get("scan.require_root_marker", True)),
            "next_auto_at": schedule.get("next_auto_at"),
            "last_auto_scan_at": schedule.get("last_auto_scan_at"),
        },
    })


@scans_mod.route("/scans/start", methods=["POST"])
@security.admin_required
def scans_start():
    data = _optional_body()
    if data is None:
        return security.json_error("invalid_request", "malformed JSON body", 400)
    return _start_request(data)


@scans_mod.route("/scans/stop", methods=["POST"])
@security.admin_required
def scans_stop():
    data = _optional_body()
    if data is None:
        return security.json_error("invalid_request", "malformed JSON body", 400)
    return _stop_request(data)


@scans_mod.route("/scans/<int:scan_id>", methods=["GET"])
@scans_mod.route("/scan/<int:scan_id>", methods=["GET"])
@security.login_required
def scan_detail(scan_id):
    scan = models.db.session.get(models.Scan, scan_id)
    if scan is None:
        return security.json_error("not_found", "scan not found", 404)
    return jsonify({"status": "ok", "data": scan_full(scan)})


@scans_mod.route("/action", methods=["POST"])
@security.admin_required
def action():
    """Deprecated compatibility alias; all state now lives in the DB."""
    data = _optional_body()
    if data is None:
        return security.json_error("invalid_request", "malformed JSON body", 400)
    if "event_id" not in data:
        return security.json_error("invalid_event", "event_id is required (1, 2 or 3)", 400)
    try:
        event_id = parse_int(data.get("event_id"), 1, 3)
    except ValueError:
        return security.json_error("invalid_event", "event_id must be 1, 2 or 3", 400)
    if event_id == 1:
        return _start_request(data)
    if event_id == 3:
        return _stop_request(data)
    active = active_scan()
    return jsonify({"status": "ok", "data": "Running" if active is not None else "Stopped"})
