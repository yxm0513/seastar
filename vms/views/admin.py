"""Legacy /sysinfo compatibility endpoints (admin only).

The canonical settings API lives in settings_api.py.  /sysinfo remains as a
thin, authenticated compatibility alias used by the install/legacy UI; it
never accepts "installed" or arbitrary keys.
"""
from __future__ import annotations

from flask import Blueprint, jsonify

from vms import models, security, settings
from vms.views._helpers import audit, control_lock, json_body, validation_error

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
