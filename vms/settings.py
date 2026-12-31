"""Typed, hot-readable settings stored in site_config (prefix setting.<key>).

Settings are deliberately independent from process environment (except defaults
for storage paths and public IP).  Both the web process and the agent read them
on each use, so changes made through PUT /settings apply without restarting the
application.  Some values naturally only affect new scans/instances; those are
marked in the schema metadata (apply = new_scans / new_instances).
"""
from __future__ import annotations

import json
import logging
import os
import re
from urllib.parse import urlsplit, urlunsplit

from vms import config, models

log = logging.getLogger(__name__)

PREFIX = "setting."
REVISION_KEY = "settings_revision"

GROUPS = ["network", "ffserver", "storage", "scan", "upload", "alerts", "governance", "security"]

# key, type, default, min, max, options, group, apply, advanced
FIELDS = [
    ("network.public_ip", "str", config.DEFAULT_PUBLIC_IP, None, None, None, "network", "live", False),
    ("network.rtsp_port_start", "int", 9100, 1024, 65000, None, "network", "new_instances", False),
    ("network.status_port_start", "int", 10100, 1024, 65000, None, "network", "new_instances", True),
    ("network.egress_budget_mbps", "float", 100.0, 1.0, 100000.0, None, "network", "live", False),

    ("ffserver.max_instances", "int", 10, 1, 64, None, "ffserver", "live", False),
    ("ffserver.max_streams_per_instance", "int", 10, 1, 100, None, "ffserver", "live", False),
    ("ffserver.max_readers_per_stream", "int", 16, 1, 10000, None, "ffserver", "live", False),
    ("ffserver.max_active_streams", "int", 12, 1, 1000, None, "ffserver", "live", False),
    ("ffserver.drain_timeout_seconds", "int", 10, 0, 600, None, "ffserver", "live", False),

    ("storage.video_root", "str", config.DEFAULT_VIDEO_ROOT, None, None, None, "storage", "new_scans", False),
    ("storage.min_free_gb", "float", 5.0, 0.0, 1000000.0, None, "storage", "live", False),
    ("storage.trash_retention_days", "int", 7, 0, 3650, None, "storage", "live", True),

    ("scan.auto_enabled", "bool", False, None, None, None, "scan", "live", False),
    ("scan.interval_seconds", "int", 600, 30, 86400, None, "scan", "live", False),
    ("scan.on_startup", "bool", True, None, None, None, "scan", "live", True),
    ("scan.require_root_marker", "bool", True, None, None, None, "scan", "live", True),
    ("scan.missing_grace_seconds", "int", 3600, 0, 604800, None, "scan", "live", False),

    ("upload.enabled", "bool", True, None, None, None, "upload", "live", False),
    ("upload.max_file_size_gb", "int", 20, 1, 1024, None, "upload", "live", False),
    ("upload.session_retention_hours", "int", 24, 1, 168, None, "upload", "live", True),

    ("alerts.cpu_warn_pct", "int", 80, 1, 99, None, "alerts", "live", False),
    ("alerts.cpu_crit_pct", "int", 90, 2, 99, None, "alerts", "live", False),
    ("alerts.mem_warn_pct", "int", 80, 1, 99, None, "alerts", "live", False),
    ("alerts.mem_crit_pct", "int", 90, 2, 99, None, "alerts", "live", False),
    ("alerts.disk_warn_pct", "int", 80, 1, 99, None, "alerts", "live", False),
    ("alerts.disk_crit_pct", "int", 90, 2, 99, None, "alerts", "live", False),
    ("alerts.bw_warn_pct", "int", 80, 1, 99, None, "alerts", "live", False),
    ("alerts.bw_crit_pct", "int", 90, 2, 99, None, "alerts", "live", False),
    ("alerts.clients_warn_pct", "int", 80, 1, 99, None, "alerts", "live", False),
    ("alerts.clients_crit_pct", "int", 90, 2, 99, None, "alerts", "live", False),
    ("alerts.capacity_warn_pct", "int", 80, 1, 99, None, "alerts", "live", False),
    ("alerts.capacity_crit_pct", "int", 95, 2, 99, None, "alerts", "live", False),

    ("governance.mode", "enum", "observe", None, None, ["observe", "manual", "auto"], "governance", "live", False),
    ("governance.sample_interval_s", "int", 5, 2, 60, None, "governance", "live", True),
    ("governance.sustain_s", "int", 30, 0, 3600, None, "governance", "live", False),
    ("governance.recover_s", "int", 300, 0, 86400, None, "governance", "live", False),
    ("governance.cooldown_s", "int", 60, 0, 3600, None, "governance", "live", True),
    ("governance.hysteresis_pct", "int", 5, 0, 20, None, "governance", "live", True),
    ("governance.scan_pause_at", "enum", "warn", None, None, ["never", "warn", "crit"], "governance", "live", False),
    ("governance.scan_probe_budget_per_min", "int", 60, 1, 10000, None, "governance", "live", True),
    ("governance.scan_yield_ms", "int", 500, 0, 60000, None, "governance", "live", True),
    ("governance.evict_at", "enum", "never", None, None, ["never", "crit"], "governance", "live", True),
    ("governance.evict_high_priority", "bool", False, None, None, None, "governance", "live", True),
    ("governance.auto_shrink_empty", "bool", True, None, None, None, "governance", "live", True),

    ("security.registration_enabled", "bool", False, None, None, None, "security", "live", False),
]

_SPEC = {f[0]: f for f in FIELDS}
_ORDER = [f[0] for f in FIELDS]


class SettingsValidationError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("invalid settings")


def _field_meta(spec):
    key, typ, default, vmin, vmax, options, group, apply, advanced = spec
    return {
        "key": key, "type": typ, "default": default, "min": vmin, "max": vmax,
        "options": options, "group": group, "apply": apply, "advanced": advanced,
    }


def get_schema():
    return [_field_meta(f) for f in FIELDS]


def get_defaults():
    defaults = {}
    for spec in FIELDS:
        defaults[spec[0]] = spec[2]
    return defaults


def _coerce(key, value, spec):
    _, typ, _, vmin, vmax, options, _, _, _ = spec
    if typ == "int":
        if isinstance(value, bool):
            raise ValueError("must be an integer")
        if isinstance(value, int):
            out = value
        elif isinstance(value, float) and value.is_integer():
            out = int(value)
        elif isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
            out = int(value.strip())
        else:
            raise ValueError("must be an integer")
    elif typ == "float":
        if isinstance(value, bool):
            raise ValueError("must be a number")
        if isinstance(value, (int, float)):
            out = float(value)
        elif isinstance(value, str):
            try:
                out = float(value.strip())
            except ValueError:
                raise ValueError("must be a number")
        else:
            raise ValueError("must be a number")
        if out != out or out in (float("inf"), float("-inf")):
            raise ValueError("must be a finite number")
    elif typ == "bool":
        if isinstance(value, bool):
            out = value
        else:
            raise ValueError("must be a boolean")
    elif typ == "enum":
        if not isinstance(value, str) or value not in (options or []):
            raise ValueError("must be one of: " + ", ".join(options or []))
        out = value
    else:  # str
        if not isinstance(value, str):
            raise ValueError("must be a string")
        out = value.strip() if key in ("network.public_ip",) else value
        if key == "network.public_ip" and not out:
            raise ValueError("must not be empty")
    if typ in ("int", "float"):
        if vmin is not None and out < vmin:
            raise ValueError("must be >= " + str(vmin))
        if vmax is not None and out > vmax:
            raise ValueError("must be <= " + str(vmax))
    if key == "network.public_ip":
        if len(out) > 253 or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", out):
            raise ValueError("must be an IP address or hostname (no scheme, path or spaces)")
    if key == "storage.video_root":
        if not out or "\x00" in out or not os.path.isabs(out):
            raise ValueError("must be an absolute path")
        norm = os.path.normpath(out)
        if norm == "/":
            raise ValueError("must not be the filesystem root")
        out = norm
    return out


def _validate_flat(flat):
    errors = []
    normalized = {}
    for key in _ORDER:
        if key not in flat:
            continue
        spec = _SPEC[key]
        try:
            normalized[key] = _coerce(key, flat[key], spec)
        except (ValueError, TypeError) as exc:
            errors.append({"field": key, "code": "invalid_value", "msg": str(exc)})
    # thresholds: warn < crit
    for res in ("cpu", "mem", "disk", "bw", "clients", "capacity"):
        wk = "alerts.%s_warn_pct" % res
        ck = "alerts.%s_crit_pct" % res
        if wk in normalized and ck in normalized and normalized[wk] >= normalized[ck]:
            errors.append({"field": ck, "code": "must_be_greater",
                           "msg": "must be greater than " + wk})
    if "alerts.capacity_crit_pct" in normalized and normalized["alerts.capacity_crit_pct"] >= 100:
        errors.append({"field": "alerts.capacity_crit_pct", "code": "must_be_lt_100",
                       "msg": "must be less than 100"})
    # ports
    if "network.rtsp_port_start" in normalized and "ffserver.max_instances" in normalized:
        start = normalized["network.rtsp_port_start"]
        last = start + normalized["ffserver.max_instances"] - 1
        if last > 65535:
            errors.append({"field": "ffserver.max_instances", "code": "port_range_overflow",
                           "msg": "rtsp port range exceeds 65535"})
        if "network.status_port_start" in normalized:
            sstart = normalized["network.status_port_start"]
            slast = sstart + normalized["ffserver.max_instances"] - 1
            if slast > 65535:
                errors.append({"field": "ffserver.max_instances", "code": "port_range_overflow",
                               "msg": "status/api port range exceeds 65535"})
            if not (last < sstart or slast < start):
                errors.append({"field": "network.status_port_start", "code": "port_range_overlap",
                               "msg": "status port range overlaps the RTSP port range"})
            if start <= config.BE_PORT <= last:
                errors.append({"field": "network.rtsp_port_start", "code": "port_conflict",
                               "msg": "RTSP port range contains the backend web port"})
            if sstart <= config.BE_PORT <= slast:
                errors.append({"field": "network.status_port_start", "code": "port_conflict",
                               "msg": "status port range contains the backend web port"})
    # storage.trash_retention_days etc are range checked in _coerce
    if errors:
        raise SettingsValidationError(errors)
    return normalized


def _stored_rows():
    rows = models.SiteConfig.query.filter(models.SiteConfig.key.like(PREFIX + "%")).all()
    out = {}
    for row in rows:
        key = row.key[len(PREFIX):]
        if key not in _SPEC:
            continue
        try:
            out[key] = json.loads(row.value)
        except (TypeError, ValueError):
            log.warning("ignoring malformed stored setting %s", key)
    return out


def get_flat():
    """Return all current settings, falling back to defaults for missing/bad values."""
    defaults = get_defaults()
    flat = dict(defaults)
    flat.update(_stored_rows())
    clean = {}
    for key in _ORDER:
        spec = _SPEC[key]
        try:
            clean[key] = _coerce(key, flat[key], spec)
        except (ValueError, TypeError):
            log.warning("invalid stored setting %s; using default", key)
            clean[key] = defaults[key]
    return clean


def get_settings():
    """Nested view for convenience: {'ffserver': {'max_instances': 10, ...}, ...}."""
    nested = {}
    for key, value in get_flat().items():
        group, name = key.split(".", 1)
        nested.setdefault(group, {})[name] = value
    return nested


def get_value(key, default=None):
    if key not in _SPEC:
        raise KeyError(key)
    return get_flat().get(key, default)


def revision():
    value = models.get_runtime(REVISION_KEY, 0)
    try:
        return int(value) if value is not None else 0
    except (TypeError, ValueError):
        return 0


def get_bundle():
    flat = get_flat()
    return {
        "values": flat,
        "defaults": get_defaults(),
        "schema": get_schema(),
        "revision": revision(),
        "groups": GROUPS,
    }


def _request_actor():
    """Admin username for request-scoped settings updates, else "system"."""
    try:
        from vms.http import g
        user = getattr(g, "current_user", None)
        name = getattr(user, "name", None) if user is not None else None
        if name:
            return name
    except Exception:
        pass
    return "system"


def rewrite_rtsp_host(url, new_host):
    """Return url with its rtsp:// host replaced, keeping userinfo, port and path."""
    text = url or ""
    parts = urlsplit(text)
    if parts.scheme != "rtsp" or not parts.netloc:
        return text
    netloc = parts.netloc
    if "@" in netloc:
        netloc = netloc.rsplit("@", 1)[1]
    port = ""
    if ":" in netloc:
        netloc, port = netloc.rsplit(":", 1)
    if netloc == new_host and not port:
        return text
    rebuilt = new_host + (":" + port if port else "")
    if "@" in parts.netloc:
        rebuilt = parts.netloc.rsplit("@", 1)[0] + "@" + rebuilt
    return urlunsplit(("rtsp", rebuilt, parts.path, parts.query, parts.fragment))


def rewrite_public_ip_urls(new_host):
    """Rewrite the host part of every stored rtsp:// URL. Returns rows changed."""
    changed = 0
    for row in models.RTSP.query.all():
        current = row.rtsp or ""
        updated = rewrite_rtsp_host(current, new_host)
        if updated and updated != current:
            row.rtsp = updated
            changed += 1
    return changed


def update(patch, expected_revision=None):
    """Persist a partial or full settings update.

    Returns the updated get_bundle() result. Raises SettingsValidationError or
    RevisionConflict.
    """
    if not isinstance(patch, dict) or not patch:
        raise SettingsValidationError([{"field": "values", "code": "required", "msg": "no values supplied"}])
    unknown = sorted(set(patch) - set(_SPEC))
    if unknown:
        raise SettingsValidationError([{"field": k, "code": "unknown_setting", "msg": "unknown setting"} for k in unknown])
    current = get_flat()
    candidate = dict(current)
    candidate.update(patch)
    # validate all fields because cross-field rules may involve untouched values
    validated = _validate_flat(candidate)
    # only persist normalized values for keys present in patch (and any changed)
    to_write = {key: validated[key] for key in validated if key in patch or validated[key] != current.get(key)}
    if expected_revision is not None:
        try:
            expected_revision = int(expected_revision)
        except (TypeError, ValueError):
            raise SettingsValidationError([{"field": "revision", "code": "invalid", "msg": "invalid revision"}])
        if expected_revision != revision():
            raise RevisionConflict()
    try:
        for key, value in to_write.items():
            row = models.SiteConfig.query.filter_by(key=PREFIX + key).first()
            encoded = json.dumps(value, ensure_ascii=False)
            if row is None:
                row = models.SiteConfig(PREFIX + key, encoded)
                models.db.session.add(row)
            else:
                row.value = encoded
        rev_row = models.db.session.get(models.RuntimeState, REVISION_KEY)
        new_rev = revision() + 1
        if rev_row is None:
            rev_row = models.RuntimeState(key=REVISION_KEY, value=str(new_rev), updated_at=models.utcnow())
            models.db.session.add(rev_row)
        else:
            rev_row.value = str(new_rev)
            rev_row.updated_at = models.utcnow()
        old_public_ip = current.get("network.public_ip")
        new_public_ip = validated.get("network.public_ip")
        if new_public_ip and new_public_ip != old_public_ip:
            changed = rewrite_public_ip_urls(new_public_ip)
            models.db.session.add(models.AuditLog(
                action="settings.public_ip_changed",
                target="network.public_ip",
                actor=_request_actor(),
                result="ok",
                detail=json.dumps(
                    {"old": old_public_ip, "new": new_public_ip, "updated": changed},
                    ensure_ascii=False,
                ),
            ))
        models.db.session.commit()
    except Exception:
        models.db.session.rollback()
        raise
    return get_bundle()


class RevisionConflict(Exception):
    pass
