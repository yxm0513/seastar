"""Engine-instance control API, cached system stats and legacy ffserver stub."""
from __future__ import annotations

import time
from datetime import timedelta

from vms.http import Router, jsonify
from sqlalchemy import or_

from vms import alerts as alert_service, library, models, security, settings
from vms.db import write_epoch
from vms.governance import fresh_admission, governance_status
from vms.views._helpers import (
    active_scan,
    agent_status,
    audit,
    control_lock,
    json_body,
    lookup_op,
    normalize_request_id,
    parse_int,
    parse_target_ids,
    payload_fingerprint,
    replay_cached,
    store_op,
)

stat_mod = Router()

# Short-lived read cache for the dashboard polling endpoints.  Entries are
# invalidated immediately by any local DB commit (write_epoch) and otherwise
# expire after 1s, which bounds cross-process agent updates.
_STATS_CACHE = {}
_STATS_TTL = 1.0
_STATS_CACHE_LIMIT = 8


def _cache_key(kind):
    return (kind, write_epoch(), int(time.time() / _STATS_TTL))


def _cache_get(key):
    value = _STATS_CACHE.get(key)
    return value if value is not None else None


def _cache_set(key, value):
    if len(_STATS_CACHE) >= _STATS_CACHE_LIMIT:
        _STATS_CACHE.clear()
    _STATS_CACHE[key] = value
    return value


ACTION_VALUES = ("start", "stop", "restart", "drain", "cancel_drain", "merge")
STATE_VALUES = ("stopped", "starting", "running", "draining", "stopping", "failed", "unknown")
# Capacity accounting: these observed states own a process/port slot.  The
# agent enforces the hard limit from its own view; the API only reports it.
LIVE_STATES = ("starting", "running", "draining")


def _pct_text(value):
    if value is None:
        return "0%"
    return "%s%%" % value


def _gb(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    return "%.2fGB" % (number / (1024 ** 3))


def _level_for(value, warn, crit):
    if value >= crit:
        return "critical"
    if value >= warn:
        return "warning"
    return "ok"


def _int_setting(flat, key, default):
    try:
        return int(flat.get(key, default))
    except (TypeError, ValueError):
        return default


def _engine_counts(flat):
    rows = models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()
    items = [row.to_dict() for row in rows]
    live = sum(1 for row in rows if row.observed_state in LIVE_STATES)
    instance_rows = len(rows)
    visible = or_(models.RTSP.status.is_(None), models.RTSP.status != -1)
    total_rtsp = models.RTSP.query.filter(visible).count()
    pending = models.RTSP.query.filter(visible, models.RTSP.instance_id.is_(None)).count()
    active = max(total_rtsp - pending, 0)
    max_instances = _int_setting(flat, "ffserver.max_instances", 10)
    max_streams = _int_setting(flat, "ffserver.max_streams_per_instance", 10)
    streams_max = max_instances * max_streams
    full = (live >= max_instances) or (active >= streams_max)
    return {
        "rows": rows,
        "items": items,
        "live": live,
        "instance_rows": instance_rows,
        "active_streams": active,
        "pending_streams": pending,
        "max_instances": max_instances,
        "max_streams_per_instance": max_streams,
        "streams_max": streams_max,
        "full": full,
        "rtsp_total": total_rtsp,
    }


def _engines_payload():
    key = _cache_key("ffservers")
    cached = _cache_get(key)
    if cached is not None:
        return cached
    flat = settings.get_flat()
    counts = _engine_counts(flat)
    online, _hb = agent_status()
    capacity = {
        "max_instances": counts["max_instances"],
        "instance_rows": counts["instance_rows"],
        "live_instances": counts["live"],
        "streams": counts["active_streams"],
        "streams_max": counts["streams_max"],
        "pending_streams": counts["pending_streams"],
        "full": bool(counts["full"]),
    }
    return _cache_set(key, {
        "status": "ok",
        "revision": settings.revision(),
        "agent_online": bool(online),
        "capacity": capacity,
        "items": counts["items"],
    })


def _distinct_tag_count():
    rows = models.RTSP.query.filter(
        or_(models.RTSP.status.is_(None), models.RTSP.status != -1)
    ).with_entities(models.RTSP.tags).all()
    seen = set()
    for (text,) in rows:
        for piece in (text or "").replace("，", ",").split(","):
            piece = piece.strip()
            if piece:
                seen.add(piece)
    return len(seen)


def _scan_active_summary():
    scan = active_scan()
    if scan is None:
        return {
            "active": False,
            "id": None,
            "percentage": 0,
            "state": None,
            "phase": "",
            "paused_reason": "",
        }
    return {
        "active": True,
        "id": scan.id,
        "percentage": scan.percentage or 0,
        "state": scan.state,
        "phase": scan.phase or "",
        "paused_reason": scan.paused_reason or "",
    }


def _stats_payload():
    key = _cache_key("stats")
    cached = _cache_get(key)
    if cached is not None:
        return cached
    now = time.time()
    flat = settings.get_flat()
    snapshot, stale, age = governance_status(now=now, flat=flat)
    agent_online, _hb = agent_status(now=now)
    counts = _engine_counts(flat)
    live = counts["live"]
    active = counts["active_streams"]
    pending = counts["pending_streams"]
    max_instances = counts["max_instances"]
    streams_max = counts["streams_max"]
    max_readers = _int_setting(flat, "ffserver.max_readers_per_stream", 16)

    cap_warn = _int_setting(flat, "alerts.capacity_warn_pct", 80)
    cap_crit = _int_setting(flat, "alerts.capacity_crit_pct", 95)
    used_pct = round(active / streams_max * 100.0, 1) if streams_max else 0.0
    full = bool(counts["full"])
    cap_level = _level_for(used_pct, cap_warn, cap_crit)
    if full:
        cap_level = "critical"
    capacity_default = {
        "used": active,
        "max": streams_max,
        "pending": pending,
        "used_pct": used_pct,
        "level": cap_level,
        "warn_pct": cap_warn,
        "crit_pct": cap_crit,
        "full": full,
        "live_instances": live,
        "max_instances": max_instances,
    }

    cpu_warn = _int_setting(flat, "alerts.cpu_warn_pct", 80)
    cpu_crit = _int_setting(flat, "alerts.cpu_crit_pct", 90)
    cpu_default = {
        "usage_pct": 0.0, "level": "ok", "warn_pct": cpu_warn, "crit_pct": cpu_crit,
    }
    mem_warn = _int_setting(flat, "alerts.mem_warn_pct", 80)
    mem_crit = _int_setting(flat, "alerts.mem_crit_pct", 90)
    mem_default = {
        "usage_pct": 0.0, "used_bytes": 0, "total_bytes": 0, "level": "ok",
        "warn_pct": mem_warn, "crit_pct": mem_crit,
    }
    disk_warn = _int_setting(flat, "alerts.disk_warn_pct", 80)
    disk_crit = _int_setting(flat, "alerts.disk_crit_pct", 90)
    disk_default = {
        "usage_pct": 0.0, "used_bytes": 0, "total_bytes": 0, "free_bytes": 0,
        "level": "ok", "warn_pct": disk_warn, "crit_pct": disk_crit,
        "mount": flat.get("storage.video_root", ""),
    }
    bw_warn = _int_setting(flat, "alerts.bw_warn_pct", 80)
    bw_crit = _int_setting(flat, "alerts.bw_crit_pct", 90)
    bw_default = {
        "usage_pct": 0.0, "egress_mbps": 0.0,
        "budget_mbps": float(flat.get("network.egress_budget_mbps", 100.0)),
        "level": "ok", "warn_pct": bw_warn, "crit_pct": bw_crit,
    }
    clients_warn = _int_setting(flat, "alerts.clients_warn_pct", 80)
    clients_crit = _int_setting(flat, "alerts.clients_crit_pct", 90)
    readers = sum(int(row.active_readers or 0) for row in counts["rows"])
    client_capacity = max(active * max_readers, 1)
    clients_pct = round(readers / client_capacity * 100.0, 1) if client_capacity else 0.0
    clients_default = {
        "usage_pct": clients_pct, "connections": readers, "capacity": client_capacity,
        "level": _level_for(clients_pct, clients_warn, clients_crit),
        "warn_pct": clients_warn, "crit_pct": clients_crit,
    }

    def merged(key, default):
        if snapshot and isinstance(snapshot.get(key), dict):
            out = dict(default)
            out.update(snapshot[key])
            return out
        return default

    mode_value = flat.get("governance.mode", "observe")
    if snapshot and isinstance(snapshot.get("mode"), str) and snapshot.get("mode"):
        mode_value = snapshot["mode"]
    default_admission = {
        "enforced": False,
        "mode": mode_value,
        "block_starts": False,
        "block_scans": False,
        "block_new_streams": False,
        "would_block_starts": False,
        "would_block_scans": False,
        "would_block_new_streams": False,
        "reasons": [],
    }
    if snapshot and not stale and isinstance(snapshot.get("admission"), dict):
        admission = dict(default_admission)
        admission.update(snapshot["admission"])
    else:
        # Missing or stale governance data: never block on stale state.
        admission = dict(default_admission)

    default_governor = {
        "last_action": None,
        "last_action_ts": None,
        "next_allowed_action_ts": None,
        "eviction_candidate": None,
    }
    governor = default_governor
    if snapshot and isinstance(snapshot.get("governor"), dict):
        governor = dict(default_governor)
        governor.update(snapshot["governor"])
    elif snapshot and isinstance(snapshot.get("governance"), dict):
        governor = dict(default_governor)
        governor.update(snapshot["governance"])

    alerts = []
    if snapshot and isinstance(snapshot.get("alerts"), list):
        alerts = snapshot["alerts"]
    try:
        alert_service.sync(
            now=now, snapshot=snapshot, stale=stale, age=age,
            agent_online=bool(agent_online), flat=flat,
        )
        alert_summary = alert_service.summary()
    except Exception:
        alert_summary = {"active": 0, "unhandled": 0, "handled": 0, "critical": 0}
    ffserver_diag = []
    if snapshot and isinstance(snapshot.get("ffservers"), list):
        ffserver_diag = snapshot["ffservers"]

    ts_value = (now - age) if age is not None else now
    sample_age = round(age, 1) if age is not None else None

    data = {
        "ts": ts_value,
        "stale": bool(stale),
        "sample_age_s": sample_age,
        "scope": (snapshot.get("scope") if snapshot and isinstance(snapshot.get("scope"), str) else "host"),
        "mode": mode_value,
        "level": (snapshot.get("level") if snapshot and isinstance(snapshot.get("level"), str) else "ok"),
        "agent_online": bool(agent_online),
        "cpu": merged("cpu", cpu_default),
        "mem": merged("mem", mem_default),
        "disk": merged("disk", disk_default),
        "capacity": merged("capacity", capacity_default),
        "bw": merged("bw", bw_default),
        "clients": merged("clients", clients_default),
        "alerts": alerts,
        "alert_summary": alert_summary,
        "admission": admission,
        "ffservers": ffserver_diag,
        "governor": governor,
        "governance": governor,
        "scan": _scan_active_summary(),
    }
    # Preserve any additional snapshot fields (forward-compatible additive data).
    if snapshot:
        computed = {
            "ts", "stale", "sample_age_s", "scope", "mode", "level", "cpu", "mem",
            "disk", "capacity", "bw", "clients", "alerts", "alert_summary", "admission", "ffservers",
            "governor", "governance", "scan",
        }
        for key, value in snapshot.items():
            if key not in computed:
                data[key] = value

    # Legacy string/count keys kept for older UI components.
    cpu = data["cpu"]
    mem = data["mem"]
    disk = data["disk"]
    data["cpu_usage"] = _pct_text(cpu.get("usage_pct"))
    data["mem_usage"] = _pct_text(mem.get("usage_pct"))
    data["disk_usage"] = _pct_text(disk.get("usage_pct"))
    mem_total = mem.get("total_bytes") or 0
    mem_used = mem.get("used_bytes") or 0
    data["mem_total"] = _gb(mem_total)
    data["mem_used"] = _gb(mem_used)
    data["mem_avail"] = _gb(max(mem_total - mem_used, 0) if mem_total else 0)
    disk_total = disk.get("total_bytes") or 0
    disk_used = disk.get("used_bytes") or 0
    disk_avail = disk.get("free_bytes")
    if disk_avail is None:
        disk_avail = max(disk_total - disk_used, 0) if disk_total else 0
    data["disk_total"] = _gb(disk_total)
    data["dis_total"] = data["disk_total"]
    data["disk_used"] = _gb(disk_used)
    data["disk_avail"] = _gb(disk_avail)
    data["engines_live"] = live
    data["engines_all"] = counts["instance_rows"]
    data["ffserver_live"] = live
    data["ffserver_all"] = counts["instance_rows"]
    data["rtsp"] = counts["rtsp_total"]
    data["tags"] = _distinct_tag_count()
    return _cache_set(key, data)


@stat_mod.route("/stats", methods=["GET"])
@security.login_required
def stats():
    return jsonify({"status": "ok", "data": _stats_payload()})


@stat_mod.route("/engine-instances", methods=["GET"])
@stat_mod.route("/ffservers", methods=["GET"])
@security.login_required
def engines():
    return jsonify(_engines_payload())


@stat_mod.route("/ffserver", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def legacy_ffserver():
    return security.json_error(
        "gone",
        "/ffserver has been removed; use /engine-instances (or /ffservers)",
        410,
    )


def _parse_from_state(raw, target_ids):
    """Return {id: expected_state} or raise ValueError."""
    expected = {}
    if raw is None:
        return expected
    if isinstance(raw, str):
        if raw not in STATE_VALUES:
            raise ValueError("from_state is not a known state")
        return {tid: raw for tid in target_ids}
    if isinstance(raw, dict):
        for key, value in raw.items():
            if isinstance(key, bool):
                raise ValueError("from_state keys must be instance ids")
            try:
                tid = int(key)
            except (TypeError, ValueError):
                raise ValueError("from_state keys must be instance ids")
            if not isinstance(value, str) or value not in STATE_VALUES:
                raise ValueError("from_state values must be known states")
            expected[tid] = value
        return expected
    raise ValueError("from_state must be a state string or a map of instance id to state")


def _merge_instances(target_ids, flat):
    """Move streams off source instances onto running instances with free slots."""
    sources = models.EngineInstance.query.filter(
        models.EngineInstance.id.in_(target_ids)
    ).order_by(models.EngineInstance.port.asc()).all()
    if len(sources) != len(set(target_ids)):
        return security.json_error("not_found", "unknown engine instance id(s)", 404)
    source_ids = {r.id for r in sources}
    max_streams = _int_setting(flat, "ffserver.max_streams_per_instance", 10)
    public_ip = flat.get("network.public_ip") or "127.0.0.1"
    targets = models.EngineInstance.query.filter(
        models.EngineInstance.desired_state == "running",
        models.EngineInstance.observed_state == "running",
        ~models.EngineInstance.id.in_(source_ids),
    ).order_by(models.EngineInstance.port.asc()).all()
    counts = {r.id: models.RTSP.query.filter_by(instance_id=r.id).count() for r in targets}
    conflicts = []
    plans = []
    for src in sorted(sources, key=lambda x: -x.port):
        if int(src.active_readers or 0) > 0:
            conflicts.append({"id": src.id, "reason": "merge requires zero active readers"})
            continue
        for row in models.RTSP.query.filter_by(instance_id=src.id).all():
            dest = next((t for t in targets if counts[t.id] < max_streams), None)
            if dest is None:
                conflicts.append({"id": src.id, "reason": "no target instance with free stream slots"})
                break
            plans.append((row, dest))
            counts[dest.id] += 1
    if conflicts:
        return security.json_error(
            "merge_conflict",
            conflicts[0]["reason"],
            409,
            data={"conflicts": conflicts},
        )
    for row, dest in plans:
        row.instance_id = dest.id
        row.ff_conf = dest.conf_name
        row.rtsp = library.build_rtsp_url(public_ip, dest.port, row.id)
        row.assignment_state = "active"
    for src in sources:
        src.desired_state = "stopped"
        src.stream_count = 0
        src.auto_evicted = False
    for target in targets:
        target.stream_count = counts[target.id]
    models.db.session.commit()
    audit("engine.merge", target=",".join(str(s.id) for s in sources), detail={"moved": len(plans)})
    return jsonify({
        "status": "ok", "action": "merge", "merged": len(sources),
        "reassigned": len(plans), "revision": settings.revision(),
    })


@stat_mod.route("/engine-instances/actions", methods=["POST"])
@stat_mod.route("/ffservers/actions", methods=["POST"])
@security.admin_required
def engine_actions():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    action = data.get("action")
    if action not in ACTION_VALUES:
        return security.json_error(
            "invalid_action",
            "action must be one of: " + ", ".join(ACTION_VALUES),
            400,
        )
    request_id, rid_error = normalize_request_id(data)
    if rid_error:
        return security.json_error("invalid_request", rid_error, 400)
    fingerprint = payload_fingerprint("ffservers.actions", {
        "action": action,
        "targets": data.get("targets"),
        "from_state": data.get("from_state"),
        "drain_timeout": data.get("drain_timeout"),
    })
    try:
        target_ids = parse_target_ids(data.get("targets"))
    except ValueError as exc:
        return security.json_error("invalid_request", str(exc), 400)
    try:
        expected = _parse_from_state(data.get("from_state"), target_ids)
    except ValueError as exc:
        return security.json_error("invalid_request", str(exc), 400)
    flat = settings.get_flat()
    if data.get("drain_timeout") is not None:
        try:
            drain_timeout = parse_int(data["drain_timeout"], 0, 600)
        except ValueError:
            return security.json_error("invalid_request", "drain_timeout must be an integer in 0..600", 400)
    else:
        drain_timeout = _int_setting(flat, "ffserver.drain_timeout_seconds", 10)

    with control_lock("ffservers"):
        if action == "merge":
            if not target_ids:
                return security.json_error("invalid_request", "targets must not be empty", 400)
            return _merge_instances(target_ids, flat)
        if request_id:
            cached = lookup_op(request_id, "ffservers.actions")
            if cached is not None:
                replayed = replay_cached(cached, fingerprint)
                if replayed is not None:
                    return replayed

        rows = models.EngineInstance.query.filter(
            models.EngineInstance.id.in_(target_ids)
        ).order_by(models.EngineInstance.id.asc()).all()
        by_id = {row.id: row for row in rows}
        missing = [tid for tid in target_ids if tid not in by_id]
        if missing:
            return security.json_error(
                "not_found",
                "unknown engine instance id(s): " + ", ".join(str(x) for x in missing),
                404,
                data={"missing": missing},
            )

        conflicts = []
        for tid in target_ids:
            expected_state = expected.get(tid)
            actual = by_id[tid].observed_state
            if expected_state is not None and actual != expected_state:
                conflicts.append({
                    "id": tid,
                    "expected": expected_state,
                    "actual": actual,
                    "reason": "from_state_mismatch",
                })
        if conflicts:
            return security.json_error(
                "state_conflict",
                "one or more engine instances changed state; refresh and retry",
                409,
                data={"conflicts": conflicts},
            )

        now = models.utcnow()
        plans = []
        needs_start = False
        for tid in target_ids:
            inst = by_id[tid]
            observed = inst.observed_state
            desired = inst.desired_state
            updates = None
            if action == "start":
                if desired == "draining" or observed in ("draining", "stopping"):
                    # A drain request is pending (observed may still be running
                    # until the agent acts): start is a conflict, use cancel_drain.
                    conflicts.append({
                        "id": tid, "action": action, "state": observed,
                        "desired": desired, "reason": "use cancel_drain or wait for stop",
                    })
                    continue
                if observed in ("running", "starting"):
                    updates = None  # no-op, already running/starting
                else:
                    updates = {
                        "desired_state": "running",
                        "drain_started_at": None,
                        "drain_deadline": None,
                        "auto_evicted": False,
                        "restart_count": 0,
                        "next_retry_at": None,
                    }
                    needs_start = True
            elif action == "restart":
                if desired == "draining" or observed in ("draining", "stopping"):
                    conflicts.append({
                        "id": tid, "action": action, "state": observed,
                        "desired": desired,
                        "reason": "cannot restart while draining/stopping",
                    })
                    continue
                updates = {
                    "desired_state": "running",
                    "generation": (inst.generation or 0) + 1,
                    "drain_started_at": None,
                    "drain_deadline": None,
                    "auto_evicted": False,
                    "restart_count": 0,
                    "next_retry_at": None,
                }
                needs_start = True
            elif action == "stop":
                updates = {
                    "desired_state": "stopped",
                    "drain_started_at": None,
                    "drain_deadline": None,
                    "auto_evicted": False,
                }
            elif action == "drain":
                if observed not in ("running", "starting"):
                    conflicts.append({
                        "id": tid, "action": action, "state": observed,
                        "desired": desired, "reason": "drain requires running/starting",
                    })
                    continue
                updates = {
                    "desired_state": "draining",
                    "drain_started_at": now,
                    "drain_deadline": now + timedelta(seconds=drain_timeout),
                }
            elif action == "cancel_drain":
                if desired != "draining" or observed == "stopping":
                    conflicts.append({
                        "id": tid, "action": action, "state": observed,
                        "desired": desired,
                        "reason": "cancel_drain requires desired draining and not stopping",
                    })
                    continue
                updates = {
                    "desired_state": "running",
                    "drain_started_at": None,
                    "drain_deadline": None,
                }
            if updates is not None:
                plans.append((inst, updates))

        if conflicts:
            return security.json_error(
                "state_conflict",
                "action %s is not valid for the current state of %d server(s)" % (action, len(conflicts)),
                409,
                data={"conflicts": conflicts},
            )

        if needs_start:
            admission = fresh_admission()
            if admission and admission.get("block_starts"):
                return security.json_error(
                    "resource_critical",
                    "server start is blocked by resource governance",
                    409,
                    data={"admission": admission},
                )

        for inst, updates in plans:
            for field, value in updates.items():
                setattr(inst, field, value)
        if plans:
            models.db.session.commit()

        results = []
        for tid in target_ids:
            inst = by_id[tid]
            results.append({
                "id": inst.id,
                "ok": True,
                "state": inst.observed_state,
                "desired": inst.desired_state,
            })
        body = {
            "status": "ok",
            "revision": settings.revision(),
            "results": results,
        }
        if request_id:
            store_op(request_id, "ffservers.actions", fingerprint, 202, body)
        if plans:
            audit(
                "engine." + action,
                target=",".join(str(tid) for tid in target_ids),
                detail={"action": action, "targets": target_ids, "results": results},
            )
        return jsonify(body, status_code=202)


@stat_mod.route("/engine-instances/<int:instance_id>", methods=["DELETE"])
@stat_mod.route("/ffservers/<int:instance_id>", methods=["DELETE"])
@security.admin_required
def engine_delete(instance_id):
    with control_lock("ffservers"):
        inst = models.db.session.get(models.EngineInstance, instance_id)
        if inst is None:
            return security.json_error("not_found", "engine instance not found", 404)
        db_streams = models.RTSP.query.filter_by(instance_id=instance_id).count()
        streams = max(int(inst.stream_count or 0), db_streams)
        if inst.observed_state != "stopped":
            return security.json_error(
                "state_conflict",
                "only a stopped engine instance can be deleted",
                409,
                data={"id": instance_id, "state": inst.observed_state, "streams": streams},
            )
        if streams > 0:
            return security.json_error(
                "state_conflict",
                "engine instance still has streams assigned; delete or reassign them first",
                409,
                data={"id": instance_id, "state": inst.observed_state, "streams": streams},
            )
        models.db.session.delete(inst)
        models.db.session.commit()
    audit("engine.delete", target=str(instance_id), detail={"id": instance_id})
    return jsonify({
        "status": "ok",
        "id": instance_id,
        "deleted": True,
        "revision": settings.revision(),
    })
