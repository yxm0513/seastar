"""Typed settings API (admin only).  Hot-readable; no restart required."""
from __future__ import annotations

from vms.http import Router, jsonify

from vms import network, security, settings
from vms.views._helpers import audit, control_lock, json_body, validation_error

settings_mod = Router()


def _bundle_response(bundle):
    body = {"status": "ok"}
    body.update(bundle)
    return jsonify(body)


@settings_mod.route("/settings/interfaces", methods=["GET"])
@security.admin_required
def settings_interfaces():
    flat = settings.get_flat()
    return jsonify({
        "status": "ok",
        "data": network.payload(flat.get("network.public_ip", "")),
    })


@settings_mod.route("/settings", methods=["GET"])
@security.admin_required
def settings_get():
    return _bundle_response(settings.get_bundle())


@settings_mod.route("/settings", methods=["PUT"])
@security.admin_required
def settings_put():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    values = data.get("values")
    if values is None and "changes" in data:
        values = data.get("changes")
    if values is None:
        return validation_error(
            [{"field": "values", "code": "required", "msg": "values object is required"}],
            "Some settings are invalid.",
        )
    if not isinstance(values, dict):
        return validation_error(
            [{"field": "values", "code": "invalid", "msg": "values must be an object"}],
            "Some settings are invalid.",
        )
    revision = data.get("revision")
    with control_lock("settings"):
        try:
            bundle = settings.update(values, expected_revision=revision)
        except settings.SettingsValidationError as exc:
            return validation_error(exc.errors, "Some settings are invalid.")
        except settings.RevisionConflict:
            return security.json_error(
                "revision_conflict",
                "Settings were changed in another session; reload and retry.",
                409,
                data={"current_revision": settings.revision()},
            )
    audit(
        "settings.update",
        target="settings",
        detail={"fields": sorted(values.keys()), "revision": bundle.get("revision")},
    )
    return _bundle_response(bundle)
