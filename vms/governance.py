"""Resource governance: host metric sampling, hysteresis levels, alerts, admission.

The agent runs one Governor thread.  It samples at governance.sample_interval_s,
computes a snapshot (metrics + levels + alerts + admission + `ffservers` diagnostics)
and stores it in RuntimeState["governance_snapshot"].  Web reads it for /stats
and for its own admission checks; the agent reads fresh admission for start /
assignment gates.  All decisions are advisory/soft except structural limits
which the lifecycle layer enforces (capacity, disk reserve).
"""
from __future__ import annotations

import logging
import os
import threading
import time

import psutil
from sqlalchemy import or_

from vms import models, settings

log = logging.getLogger(__name__)

SNAPSHOT_KEY = "governance_snapshot"
SAMPLE_FRESH_SECONDS = 15.0
RESOURCE_GAUGES = ("cpu", "mem", "disk", "bw", "clients")


def _rank(level):
    if level == "critical":
        return 2
    if level == "warning":
        return 1
    return 0


def _level_name(rank):
    return ("ok", "warning", "critical")[max(0, min(2, int(rank)))]


def raw_level(value, warn, crit):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0
    if value >= crit:
        return 2
    if value >= warn:
        return 1
    return 0


def _gauge(value, warn, crit, extra=None):
    data = {
        "usage_pct": round(float(value), 1) if value is not None else 0.0,
        "level": _level_name(raw_level(value, warn, crit)),
        "warn_pct": int(warn),
        "crit_pct": int(crit),
    }
    if extra:
        data.update(extra)
    return data


def _fmt_alert(code, scope, severity, value_pct, threshold_pct, message_key, params=None):
    return {
        "code": code,
        "scope": scope,
        "severity": severity,
        "value_pct": round(float(value_pct), 1),
        "threshold_pct": threshold_pct,
        "message_key": message_key,
        "params": params or {"pct": round(float(value_pct), 1), "threshold": threshold_pct},
    }


class Governor(threading.Thread):
    """Background sampler / admission evaluator (one per agent process)."""

    def __init__(self, app, stop_event=None, now_fn=None):
        super().__init__(name="seastar-governor", daemon=True)
        self.app = app
        self.stop_event = stop_event or threading.Event()
        self.now_fn = now_fn or time.time
        self.interval = 5.0
        self._last_net = None
        self._last_net_ts = None
        self._cpu_primed = False
        # hysteresis state
        self.resource_rank = 0
        self._candidate_rank = None
        self._candidate_since = None
        self._recover_since = None

    # -- public helpers -----------------------------------------------------
    def run(self):
        while not self.stop_event.is_set():
            started = self.now_fn()
            with models.db.session_context():
                try:
                    self.sample_once(now=started)
                except Exception:
                    log.exception("governance sample failed")
                    models.db.session.rollback()
                finally:
                    models.db.session.remove()
            wait = max(0.2, float(self.interval) - (self.now_fn() - started))
            if self.stop_event.wait(wait):
                break

    def sample_once(self, now=None):
        now = self.now_fn() if now is None else float(now)
        flat = settings.get_flat()
        try:
            self.interval = float(flat["governance.sample_interval_s"])
        except (TypeError, ValueError):
            self.interval = 5.0
        snapshot = self.build_snapshot(flat, now)
        models.set_runtime(SNAPSHOT_KEY, snapshot)
        return snapshot

    def build_snapshot(self, flat, now):
        rows = models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()
        live_instances = sum(1 for row in rows if row.observed_state in ("starting", "running", "draining"))
        # Legacy soft-deleted rows (status == -1) are excluded so capacity matches
        # the API (/ffservers, /stats), which applies the same filter.
        live_rows = models.RTSP.query.filter(
            or_(models.RTSP.status.is_(None), models.RTSP.status != -1)
        )
        active = live_rows.filter(models.RTSP.instance_id.isnot(None)).count()
        pending = live_rows.filter(models.RTSP.instance_id.is_(None)).count()
        max_instances = int(flat["ffserver.max_instances"])
        max_streams = int(flat["ffserver.max_streams_per_instance"])
        streams_max = max(1, max_instances * max_streams)
        capacity_used_pct = min(100.0 * active / streams_max, 100.0) if streams_max else 0.0
        capacity_full = active >= streams_max

        # ---- host metrics ----
        if not self._cpu_primed:
            psutil.cpu_percent(interval=None)
            self._cpu_primed = True
            cpu_pct = psutil.cpu_percent(interval=None)
        else:
            cpu_pct = psutil.cpu_percent(interval=None)
        cpu_pct = max(0.0, min(100.0, float(cpu_pct)))

        mem = psutil.virtual_memory()
        mem_pct = max(0.0, min(100.0, float(mem.percent)))
        mem_used = int(getattr(mem, "used", 0) or 0)
        mem_total = int(getattr(mem, "total", 0) or 0)

        video_root = flat.get("storage.video_root") or ""
        disk_total = disk_used = disk_free = 0
        disk_pct = 0.0
        try:
            st = os.statvfs(video_root)
            disk_total = st.f_blocks * st.f_frsize
            disk_used = (st.f_blocks - st.f_bfree) * st.f_frsize
            disk_free = st.f_bavail * st.f_frsize
            disk_pct = (100.0 * disk_used / disk_total) if disk_total else 0.0
            disk_pct = max(0.0, min(100.0, disk_pct))
        except OSError:
            pass
        min_free_bytes = float(flat["storage.min_free_gb"]) * (1024 ** 3)
        disk_low = disk_free < min_free_bytes

        # ---- egress Mbps since previous sample ----
        egress_mbps = 0.0
        try:
            counters = psutil.net_io_counters(pernic=True) or {}
            total_sent = sum(int(getattr(v, "bytes_sent", 0) or 0)
                             for k, v in counters.items() if k != "lo" and not str(k).startswith("lo"))
            if self._last_net is not None and self._last_net_ts is not None:
                elapsed = max(0.001, now - self._last_net_ts)
                deltas = total_sent - self._last_net
                if deltas >= 0:
                    egress_mbps = deltas * 8.0 / elapsed / 1_000_000.0
            self._last_net = total_sent
            self._last_net_ts = now
        except Exception:
            log.debug("net counters unavailable", exc_info=True)
        budget_mbps = max(0.001, float(flat["network.egress_budget_mbps"]))
        bw_pct = max(0.0, min(100.0, 100.0 * egress_mbps / budget_mbps))

        readers = sum(int(row.active_readers or 0) for row in rows)
        max_readers = int(flat["ffserver.max_readers_per_stream"])
        client_capacity = max(1, active * max_readers)
        clients_pct = max(0.0, min(100.0, 100.0 * readers / client_capacity))

        # ---- gauge thresholds ----
        g = {}
        for name, value in (("cpu", cpu_pct), ("mem", mem_pct), ("disk", disk_pct),
                            ("bw", bw_pct), ("clients", clients_pct)):
            g[name] = {
                "value": value,
                "warn": int(flat["alerts.%s_warn_pct" % name]),
                "crit": int(flat["alerts.%s_crit_pct" % name]),
            }
        cap_warn = int(flat["alerts.capacity_warn_pct"])
        cap_crit = int(flat["alerts.capacity_crit_pct"])
        cap_raw = raw_level(capacity_used_pct, cap_warn, cap_crit)
        if capacity_full:
            cap_raw = 2

        resource_raw = max(raw_level(g[n]["value"], g[n]["warn"], g[n]["crit"]) for n in RESOURCE_GAUGES)
        if disk_low:
            resource_raw = 2
        self._update_resource_level(resource_raw, g, flat, now)
        capacity_level = _level_name(cap_raw)
        overall_rank = max(self.resource_rank, cap_raw)
        overall_level = _level_name(overall_rank)

        # ---- alerts ----
        alerts = []
        for name in RESOURCE_GAUGES:
            gg = g[name]
            raw = raw_level(gg["value"], gg["warn"], gg["crit"])
            if name == "disk" and disk_low:
                raw = 2
            if raw:
                threshold = gg["crit"] if raw == 2 else gg["warn"]
                alerts.append(_fmt_alert(name, name, "critical" if raw == 2 else "warning",
                                         gg["value"], threshold, "alert.%s_%s" % (name, "crit" if raw == 2 else "warn")))
        if disk_low:
            alerts.append({
                "code": "disk_reserve", "scope": "disk", "severity": "critical",
                "value_pct": round(disk_pct, 1), "threshold_pct": None,
                "message_key": "alert.disk_reserve",
                "params": {"min_free_gb": float(flat["storage.min_free_gb"]),
                           "free_gb": round(disk_free / (1024 ** 3), 2)},
            })
        if cap_raw:
            alerts.append(_fmt_alert("capacity", "capacity", "critical" if cap_raw == 2 else "warning",
                                     capacity_used_pct, cap_crit if cap_raw == 2 else cap_warn,
                                     "alert.capacity_%s" % ("crit" if cap_raw == 2 else "warn")))

        # ---- admission ----
        mode = flat.get("governance.mode", "observe")
        enforced = mode in ("manual", "auto")
        pause_at = flat.get("governance.scan_pause_at", "warn")
        pause_rank = {"never": 99, "warn": 1, "crit": 2}.get(pause_at, 1)
        policy_blocks_starts = self.resource_rank >= 2
        policy_blocks_scans = self.resource_rank >= pause_rank
        policy_blocks_new_instances = self.resource_rank >= 1
        policy_blocks_new_streams = self.resource_rank >= 2
        block_starts = enforced and policy_blocks_starts
        block_scans = disk_low or (enforced and policy_blocks_scans)
        block_new_instances = enforced and policy_blocks_new_instances
        block_new_streams = capacity_full or disk_low or (enforced and policy_blocks_new_streams)
        reasons = []
        if block_starts:
            reasons.append({"code": "resource_critical", "scope": "resource",
                            "message_key": "admission.resource_critical"})
        if block_scans:
            reasons.append({"code": "disk_reserve" if disk_low else "scan_paused",
                            "scope": "scan", "message_key": "admission.scan_paused"})
        if capacity_full:
            reasons.append({"code": "capacity_full", "scope": "capacity",
                            "message_key": "admission.capacity_full"})
        elif block_new_streams:
            reasons.append({"code": "resource_critical", "scope": "streams",
                            "message_key": "admission.new_streams_blocked"})
        admission = {
            "mode": mode,
            "enforced": bool(enforced),
            "block_starts": bool(block_starts),
            "block_restarts": bool(block_starts),
            "block_scans": bool(block_scans),
            "block_new_streams": bool(block_new_streams),
            "block_new_instances": bool(block_new_instances),
            "would_block_starts": bool(policy_blocks_starts),
            "would_block_restarts": bool(policy_blocks_starts),
            "would_block_scans": bool(disk_low or policy_blocks_scans),
            "would_block_new_streams": bool(capacity_full or disk_low or policy_blocks_new_streams),
            "would_block_new_instances": bool(policy_blocks_new_instances),
            "reasons": reasons,
            "level": overall_level,
            "capacity_full": bool(capacity_full),
            "disk_low": bool(disk_low),
        }

        snapshot = {
            "ts": now,
            "scope": "host",
            "mode": mode,
            "level": overall_level,
            "cpu": _gauge(cpu_pct, g["cpu"]["warn"], g["cpu"]["crit"]),
            "mem": _gauge(mem_pct, g["mem"]["warn"], g["mem"]["crit"],
                          {"used_bytes": mem_used, "total_bytes": mem_total}),
            "disk": _gauge(disk_pct, g["disk"]["warn"], g["disk"]["crit"],
                           {"used_bytes": disk_used, "total_bytes": disk_total,
                            "free_bytes": disk_free, "mount": video_root,
                            "min_free_bytes": int(min_free_bytes)}),
            "capacity": {
                "used": active, "max": streams_max, "pending": pending,
                "used_pct": round(capacity_used_pct, 1),
                "level": capacity_level,
                "warn_pct": cap_warn, "crit_pct": cap_crit, "full": bool(capacity_full),
                "live_instances": live_instances, "max_instances": max_instances,
                "instance_rows": len(rows),
            },
            "bw": _gauge(bw_pct, g["bw"]["warn"], g["bw"]["crit"],
                         {"egress_mbps": round(egress_mbps, 2), "budget_mbps": round(budget_mbps, 2)}),
            "clients": _gauge(clients_pct, g["clients"]["warn"], g["clients"]["crit"],
                              {"connections": readers, "capacity": client_capacity,
                               "active_paths": active, "max_readers_per_stream": max_readers}),
            "alerts": alerts,
            "admission": admission,
            "ffservers": [row.to_dict() for row in rows],
            "governor": {
                "last_action": None, "last_action_ts": None,
                "next_allowed_action_ts": None, "eviction_candidate": None,
            },
        }
        return snapshot

    # -- hysteresis ---------------------------------------------------------
    def _update_resource_level(self, raw, gauges, flat, now):
        sustain = float(flat.get("governance.sustain_s", 30))
        recover = float(flat.get("governance.recover_s", 300))
        hyst = float(flat.get("governance.hysteresis_pct", 5))
        active = self.resource_rank
        saturation = any(
            (g["value"] >= 100.0) for g in gauges.values()
        )
        if raw > active:
            if raw == 2 and saturation:
                self.resource_rank = 2
                self._candidate_rank = None
                self._candidate_since = None
                self._recover_since = None
            else:
                if self._candidate_rank != raw:
                    self._candidate_rank = raw
                    self._candidate_since = now
                if self._candidate_since is not None and (now - self._candidate_since) >= sustain:
                    self.resource_rank = raw
                    self._candidate_rank = None
                    self._candidate_since = None
                    self._recover_since = None
        elif raw < active:
            self._candidate_rank = None
            self._candidate_since = None
            # exit band: every gauges value must be below (threshold - hysteresis)
            exit_ok = True
            for name in RESOURCE_GAUGES:
                gg = gauges[name]
                threshold = gg["crit"] if active >= 2 else gg["warn"]
                if gg["value"] >= (threshold - hyst):
                    exit_ok = False
                    break
            if exit_ok:
                if self._recover_since is None:
                    self._recover_since = now
                if (now - self._recover_since) >= recover:
                    self.resource_rank = raw
                    self._recover_since = None
            else:
                self._recover_since = None
        else:
            self._candidate_rank = None
            self._candidate_since = None
            self._recover_since = None


# ---------------------------------------------------------------------------
# Snapshot freshness helpers shared by views and the agent
# ---------------------------------------------------------------------------
AGENT_FRESH_SECONDS = 15.0


def coerce_epoch(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            pass
        try:
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            from datetime import datetime
            return datetime.fromisoformat(text).timestamp()
        except (TypeError, ValueError):
            return None
    return None


def epoch_of(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        from datetime import timezone
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def governance_status(now=None, flat=None):
    """Return (snapshot, stale, age_seconds) from RuntimeState governance_snapshot.

    Views and tests use this; a missing/unparseable snapshot timestamp marks the
    snapshot stale so admission is never enforced from malformed data.
    """
    now = time.time() if now is None else now
    try:
        row = models.db.session.get(models.RuntimeState, SNAPSHOT_KEY)
    except Exception:
        return None, True, None
    if row is None:
        return None, True, None
    try:
        import json
        snapshot = json.loads(row.value)
    except (TypeError, ValueError):
        return None, True, None
    if not isinstance(snapshot, dict):
        return None, True, None
    ts = coerce_epoch(snapshot.get("ts"))
    valid_ts = ts is not None
    if ts is None:
        ts = epoch_of(row.updated_at)
    age = None if ts is None else max(0.0, now - ts)
    if flat is None:
        try:
            flat = settings.get_flat()
        except Exception:
            flat = {}
    try:
        interval = float(flat.get("governance.sample_interval_s", 5))
    except (TypeError, ValueError):
        interval = 5.0
    stale = (not valid_ts) or ts is None or age is None or age > max(AGENT_FRESH_SECONDS, 3.0 * interval)
    if snapshot.get("stale") is True:
        stale = True
    return snapshot, bool(stale), age


def view_fresh_admission():
    """Admission dict only when the snapshot is fresh (None otherwise)."""
    snapshot, stale, _age = governance_status()
    if snapshot is None or stale:
        return None
    admission = snapshot.get("admission")
    return admission if isinstance(admission, dict) else None


# ---------------------------------------------------------------------------
# Helpers for API/agent readers
# ---------------------------------------------------------------------------
def read_snapshot():
    try:
        snap = models.get_runtime(SNAPSHOT_KEY)
    except Exception:
        return None
    return snap if isinstance(snap, dict) else None


def snapshot_freshness(snapshot, flat=None, now=None):
    now = time.time() if now is None else now
    if not isinstance(snapshot, dict):
        return False, None
    ts = snapshot.get("ts")
    try:
        ts = float(ts)
    except (TypeError, ValueError):
        return False, None
    if flat is None:
        try:
            flat = settings.get_flat()
        except Exception:
            flat = {}
    try:
        interval = float(flat.get("governance.sample_interval_s", 5))
    except (TypeError, ValueError):
        interval = 5.0
    max_age = max(SAMPLE_FRESH_SECONDS, 3.0 * interval)
    age = max(0.0, now - ts)
    return age <= max_age, age


def admission_from_snapshot(snapshot=None, now=None, require_fresh=True):
    """Return the admission dict from a fresh snapshot, or None if unavailable/stale."""
    if snapshot is None:
        snapshot = read_snapshot()
    if not isinstance(snapshot, dict):
        return None
    fresh, _age = snapshot_freshness(snapshot, now=now)
    if require_fresh and not fresh:
        return None
    admission = snapshot.get("admission")
    return dict(admission) if isinstance(admission, dict) else None


def fresh_admission(now=None):
    return admission_from_snapshot(now=now, require_fresh=True)


def level_from_snapshot(snapshot=None):
    if snapshot is None:
        snapshot = read_snapshot()
    if isinstance(snapshot, dict):
        return snapshot.get("level", "ok")
    return "ok"
