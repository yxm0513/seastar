"""Shared helpers for the API blueprints (views only).

Small, side-effect-free utilities used by several blueprints: cross-process
locking for check-then-write sections, RuntimeState readers (agent heartbeat /
governance snapshot), scan serialization and idempotency helpers.  No shell,
no legacy worker/ffconf imports.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import logging
import re
import threading
import time
from datetime import datetime, timezone

from flask import g, jsonify, request

from vms import config, models, security, settings

log = logging.getLogger(__name__)

AGENT_FRESH_SECONDS = 15.0
OP_TTL_SECONDS = 600
SCAN_LOG_TAIL_CHARS = 4000

_LOCK_GUARD = threading.Lock()
_THREAD_LOCKS = {}

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


def _thread_lock(name):
    with _LOCK_GUARD:
        lock = _THREAD_LOCKS.get(name)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[name] = lock
        return lock


@contextlib.contextmanager
def control_lock(name="control"):
    """Serialize check-then-write sections across threads and gunicorn workers.

    The agent is a separate process with its own reconcile loop; it does not
    take this lock.  The lock only prevents two API requests from racing each
    other (duplicate scans, lost settings updates, idempotency checks).
    """
    lock = _thread_lock(name)
    with lock:
        handle = None
        try:
            path = config.DATA_DIR / (".%s.lock" % name)
            path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(path, "a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except OSError:
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
                handle = None
        try:
            yield
        finally:
            if handle is not None:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                finally:
                    handle.close()


# ---------------------------------------------------------------------------
# Time / RuntimeState helpers
# ---------------------------------------------------------------------------
def _coerce_epoch(value):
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
            return datetime.fromisoformat(text).timestamp()
        except (TypeError, ValueError):
            return None
    return None


def epoch_of(dt):
    """Convert a naive-UTC (models.utcnow) or aware datetime to epoch seconds."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def agent_status(now=None):
    """Return (online, last_seen_epoch) for the agent heartbeat."""
    now = time.time() if now is None else now
    try:
        row = models.db.session.get(models.RuntimeState, "agent_heartbeat")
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
        ts = _coerce_epoch(raw.get("ts"))
        if ts is None:
            ts = _coerce_epoch(raw.get("last_seen"))
    else:
        ts = _coerce_epoch(raw)
    if ts is None:
        ts = epoch_of(row.updated_at)
    if ts is None:
        return False, None
    online = (now - ts) <= AGENT_FRESH_SECONDS
    if state is not None and state != "ok":
        online = False
    return bool(online), ts


def governance_status(now=None, flat=None):
    """Return (snapshot, stale, age_seconds) from RuntimeState governance_snapshot."""
    now = time.time() if now is None else now
    try:
        row = models.db.session.get(models.RuntimeState, "governance_snapshot")
    except Exception:
        return None, True, None
    if row is None:
        return None, True, None
    try:
        snapshot = json.loads(row.value)
    except (TypeError, ValueError):
        return None, True, None
    if not isinstance(snapshot, dict):
        return None, True, None
    raw_ts = snapshot.get("ts")
    ts = _coerce_epoch(raw_ts)
    valid_ts = ts is not None
    if ts is None:
        # Use the row timestamp only to report an age; a missing/unparseable
        # snapshot timestamp is itself a stale (malformed) snapshot.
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


def fresh_admission():
    """Return the current admission dict only when the snapshot is fresh.

    A missing or stale snapshot means the agent is not producing fresh
    governance data: gates are not enforced from stale data (the agent will
    pause/cancel scans at boundaries itself, and requests are accepted).
    """
    snapshot, stale, _age = governance_status()
    if snapshot is None or stale:
        return None
    admission = snapshot.get("admission")
    if not isinstance(admission, dict):
        return None
    return admission


# ---------------------------------------------------------------------------
# Scans
# ---------------------------------------------------------------------------
def active_scan():
    # Oldest first: ScannerWorker picks the earliest active row, so /scans/active
    # and stop/start conflict checks must agree with the worker's notion of
    # "the active scan".
    return (
        models.Scan.query.filter(models.Scan.state.in_(list(models.Scan.ACTIVE_STATES)))
        .order_by(models.Scan.id.asc())
        .first()
    )


def scan_log_tail(scan, limit=SCAN_LOG_TAIL_CHARS):
    text = scan.log or ""
    if limit is None or len(text) <= limit:
        return text, False
    return text[-limit:], True


def scan_summary(scan):
    """Scan dict for list/active polling: include a bounded log tail."""
    data = scan.to_dict(include_log=False)
    text, truncated = scan_log_tail(scan, SCAN_LOG_TAIL_CHARS)
    data["log"] = text
    data["log_truncated"] = truncated
    return data


def scan_detail(scan):
    """Full scan dict for /scans/<id>, /scan/<id> and start/stop responses."""
    data = scan.to_dict(include_log=True)
    data["log_truncated"] = False
    return data


# ---------------------------------------------------------------------------
# JSON / errors / audit
# ---------------------------------------------------------------------------
def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def validation_error(errors, msg="validation failed", status=422, code="validation_error"):
    errors = list(errors or [])
    return (
        jsonify(
            {
                "status": "fail",
                "code": code,
                "msg": msg,
                "errors": errors,
                "data": {"errors": errors},
            }
        ),
        status,
    )


def current_actor():
    user = getattr(g, "current_user", None)
    if user is None:
        try:
            user = security.get_current_user()
        except Exception:
            user = None
    return getattr(user, "name", None) or "anonymous"


def audit(action, target="", actor=None, result="ok", detail=None):
    try:
        models.AuditLog.write(
            action,
            target=target,
            actor=actor or current_actor(),
            result=result,
            detail=detail or {},
        )
    except Exception:
        log.exception("audit write failed")


# ---------------------------------------------------------------------------
# Idempotency for control-plane mutations (RuntimeState op:<request_id>)
# ---------------------------------------------------------------------------
def normalize_request_id(data):
    if not isinstance(data, dict):
        return None, None
    rid = data.get("request_id")
    if rid is None:
        return None, None
    if not isinstance(rid, str) or not _REQUEST_ID_RE.match(rid):
        return None, "request_id must be a string of 1-64 safe characters"
    return rid, None


def payload_fingerprint(scope, payload):
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(scope.encode("utf-8") + b"|" + encoded).hexdigest()


def lookup_op(request_id, scope):
    if not request_id:
        return None
    try:
        row = models.db.session.get(models.RuntimeState, "op:" + request_id)
    except Exception:
        return None
    if row is None:
        return None
    try:
        cached = json.loads(row.value)
    except (TypeError, ValueError):
        return None
    if not isinstance(cached, dict) or cached.get("scope") != scope:
        return None
    ts = _coerce_epoch(cached.get("ts"))
    if ts is None:
        ts = epoch_of(row.updated_at)
    if ts is None or (time.time() - ts) > OP_TTL_SECONDS:
        return None
    return cached


def replay_cached(cached, fingerprint):
    """Return a Flask response tuple for a cached op, or an error tuple."""
    if fingerprint is not None and cached.get("fingerprint") != fingerprint:
        return security.json_error(
            "invalid_request", "request_id was already used for a different request", 400
        )
    body = cached.get("body")
    if not isinstance(body, dict):
        return None
    status = cached.get("status")
    try:
        status = int(status)
    except (TypeError, ValueError):
        status = 202
    return jsonify(body), status


def store_op(request_id, scope, fingerprint, status, body):
    if not request_id:
        return
    try:
        models.set_runtime(
            "op:" + request_id,
            {
                "ts": time.time(),
                "scope": scope,
                "fingerprint": fingerprint,
                "status": int(status),
                "body": body,
            },
        )
    except Exception:
        try:
            models.db.session.rollback()
        except Exception:
            pass
        log.warning("could not persist idempotency result for %s", request_id, exc_info=True)


# ---------------------------------------------------------------------------
# Generic parsing helpers
# ---------------------------------------------------------------------------
def parse_int(value, minimum=None, maximum=None):
    if isinstance(value, bool):
        raise ValueError("must be an integer")
    if isinstance(value, int):
        out = value
    elif isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        out = int(value.strip())
    else:
        raise ValueError("must be an integer")
    if minimum is not None and out < minimum:
        raise ValueError("must be >= %s" % minimum)
    if maximum is not None and out > maximum:
        raise ValueError("must be <= %s" % maximum)
    return out


def parse_target_ids(raw):
    """Validate and dedupe a non-empty list of instance ids."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("targets must be a non-empty list of instance ids")
    out = []
    seen = set()
    for item in raw:
        if isinstance(item, bool):
            raise ValueError("targets must be integer ids")
        if isinstance(item, int):
            value = item
        elif isinstance(item, str) and re.fullmatch(r"\d+", item.strip()):
            value = int(item.strip())
        else:
            raise ValueError("targets must be integer ids")
        if value <= 0:
            raise ValueError("targets must be positive integer ids")
        if value not in seen:
            seen.add(value)
            out.append(value)
    if not out:
        raise ValueError("targets must be a non-empty list of instance ids")
    return out
