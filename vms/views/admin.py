"""Legacy /sysinfo compatibility endpoints (admin only).

The canonical settings API lives in settings_api.py.  /sysinfo remains as a
thin, authenticated compatibility alias used by the install/legacy UI; it
never accepts "installed" or arbitrary keys.
"""
from __future__ import annotations

import json

from flask import Blueprint, jsonify, request

from vms import models, security, settings
from vms.views._helpers import audit, control_lock, json_body, parse_int, validation_error

admin_mod = Blueprint("admin", __name__)


def _installed():
    row = models.SiteConfig.query.filter_by(key="installed").first()
    return "OK" if (row and row.value == "OK") else ""


def _config_payload(flat=None):
    flat = flat or settings.get_flat()
    return {
        "installed": _installed(),
        "ip_address": flat.get("network.public_ip", ""),
        "ff_port": flat.get("network.rtsp_port_start", 9100),
    }


@admin_mod.route("/sysinfo", methods=["GET"])
@security.admin_required
def sysinfo_get():
    return jsonify({"status": "ok", "config": _config_payload()})


@admin_mod.route("/sysinfo", methods=["POST"])
@security.admin_required
def sysinfo_post():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    patch = {}
    if "ip_address" in data:
        patch["network.public_ip"] = data["ip_address"]
    if "ff_port" in data:
        patch["network.rtsp_port_start"] = data["ff_port"]
    # "installed" and unknown legacy keys are deliberately ignored here.
    if not patch:
        return jsonify({"status": "ok", "config": _config_payload()})
    try:
        with control_lock("settings"):
            bundle = settings.update(patch)
    except settings.SettingsValidationError as exc:
        return validation_error(exc.errors, "invalid network settings", status=422)
    except settings.RevisionConflict:
        return security.json_error("revision_conflict", "settings changed concurrently", 409)
    audit("settings.sysinfo", target="settings", detail={"fields": sorted(patch)})
    cfg = _config_payload(bundle.get("values"))
    return jsonify({"status": "ok", "config": cfg, "data": cfg})


@admin_mod.route("/init_db", methods=["GET", "POST"])
def legacy_init_db():
    """Legacy destructive database reset was removed from the API."""
    return security.json_error("not_found", "/init_db has been removed", 404, data={"replacement": "python -m vms.migrate_legacy"})


def _decode_detail(raw):
    if raw is None or raw == "":
        return {}
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


@admin_mod.route("/audit", methods=["GET"])
@security.admin_required
def audit_list():
    limit = 100
    limit_raw = request.args.get("limit")
    if limit_raw not in (None, ""):
        try:
            limit = parse_int(limit_raw, 1, 500)
        except ValueError:
            return security.json_error("invalid_request", "limit must be an integer in 1..500", 400)
    query = models.AuditLog.query
    action = (request.args.get("action") or "").strip()
    if action:
        escaped = action.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.filter(models.AuditLog.action.like(escaped + "%", escape="\\"))
    actor = (request.args.get("actor") or "").strip()
    if actor:
        query = query.filter(models.AuditLog.actor == actor)
    rows = query.order_by(models.AuditLog.id.desc()).limit(limit).all()
    data = [
        {
            "id": row.id,
            "created_at": models.iso(row.created_at),
            "actor": row.actor or "",
            "action": row.action or "",
            "target": row.target or "",
            "result": row.result or "",
            "detail": _decode_detail(row.detail),
        }
        for row in rows
    ]
    return jsonify({"status": "ok", "data": data})
