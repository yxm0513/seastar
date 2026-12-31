"""SeaStar lifecycle agent.

Run with: python -m vms.agent [--once] [--keep-running] [--no-scan] [--no-governance]

Owns:
  * MediaMTX engine instances (config rendering, start/stop/restart/drain,
    health checks, backoff, startup/crash reconciliation, orphan cleanup)
  * assignment of pending RTSP rows to running instances
  * background Governor (metrics + admission snapshot)
  * a supervised child process running ScannerWorker (DB-backed scans and upload
    ingestion), with a stall watchdog so a hung filesystem cannot wedge the agent

The FastAPI web process only writes desired state / records; this process is the
only one that mutates engine configs and starts/stops MediaMTX.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

import psutil
from vms import config, library, models, settings, utils
from vms.engine import mediamtx as engine
from vms.governance import Governor, fresh_admission, read_snapshot, snapshot_freshness

log = logging.getLogger("seastar.agent")

BACKOFF_SECONDS = [1, 2, 4, 8, 16, 30, 60]
START_TIMEOUT_SECONDS = 15.0
STOP_GRACE_SECONDS = 6.0
HEALTH_FAIL_LIMIT = 3
AGENT_LOOP_SECONDS = 1.0
BLOCK_RETRY_SECONDS = 3.0


def _epoch(dt):
    if dt is None:
        return None
    if isinstance(dt, (int, float)):
        return float(dt)
    # model datetimes are naive UTC
    if getattr(dt, "tzinfo", None) is not None:
        return dt.timestamp()
    return (dt - datetime(1970, 1, 1)).total_seconds()


def _utcnow():
    return models.utcnow()


def _tail_file(path, limit=2000):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - limit))
            return fh.read().decode("utf-8", "replace").strip()
    except OSError:
        return ""


class Agent:
    def __init__(self, app=None, keep_running=False, enable_scan=True, enable_governance=True, scan_stall_timeout=None):
        self.app = app
        self.keep_running = keep_running
        self.enable_scan = enable_scan
        self.enable_governance = enable_governance
        self.stop_event = threading.Event()
        self.scan_stall_timeout = (
            config.scan_stall_timeout() if scan_stall_timeout is None else max(0.0, float(scan_stall_timeout))
        )
        self._scan_proc = None
        self._scan_backoff = 1.0
        self._scan_restart_at = 0.0
        self._scan_started_at = 0.0
        self._health_fail = {}
        self._psprocs = {}
        self._threads = []
        self._last_evict_ts = 0.0
        self._last_restore_ts = 0.0
        self._last_trash_ts = 0.0

    # -- logging/heartbeat --------------------------------------------------
    def _heartbeat(self):
        models.set_runtime("agent_heartbeat", {"ts": time.time(), "pid": os.getpid(), "state": "ok"})

    def _audit(self, action, target="", result="ok", detail=None):
        try:
            models.AuditLog.write(action, target=target, actor="agent", result=result, detail=detail or {})
        except Exception:
            log.debug("audit failed", exc_info=True)

    # -- process helpers ----------------------------------------------------
    def _cmd_has_conf(self, cmdline, conf_real):
        if not cmdline:
            return False
        for arg in cmdline:
            try:
                if os.path.realpath(arg) == conf_real:
                    return True
            except (OSError, ValueError):
                continue
        return False

    def _psproc(self, pid):
        pid = int(pid)
        cached = self._psprocs.get(pid)
        if cached is not None:
            try:
                if cached.is_running() and cached.create_time() == cached._seastar_ct:
                    return cached
            except (psutil.Error, AttributeError):
                pass
        try:
            proc = psutil.Process(pid)
            proc._seastar_ct = proc.create_time()
            self._psprocs[pid] = proc
            return proc
        except (psutil.Error, OSError):
            self._psprocs.pop(pid, None)
            return None

    def _find_engine_processes(self):
        """All MediaMTX-like processes whose argv references our engine conf dir."""
        out = []
        conf_dir = os.path.realpath(str(config.ENGINE_CONF_DIR))
        for proc in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
            try:
                cmd = proc.info.get("cmdline") or []
                if not cmd:
                    continue
                name = (proc.info.get("name") or "").lower()
                base = os.path.basename(cmd[0] or "").lower()
                if "mediamtx" not in name and "mediamtx" not in base:
                    continue
                for arg in cmd:
                    try:
                        rp = os.path.realpath(arg)
                    except (OSError, ValueError):
                        continue
                    if rp.startswith(conf_dir + os.sep) and rp.endswith(".yml") and ".validate-" not in rp:
                        out.append((proc, rp))
                        break
            except (psutil.Error, OSError):
                continue
        return out

    def _owned_proc(self, inst, allow_discover=True):
        conf_real = os.path.realpath(str(engine.conf_path(inst.port)))
        if inst.pid:
            proc = self._psproc(inst.pid)
            if proc is not None:
                try:
                    ct = proc.create_time()
                    ok_ct = inst.process_started_at is None or abs(ct - float(inst.process_started_at)) < 1.5
                    cmd = proc.cmdline() or []
                    if ok_ct and proc.status() != psutil.STATUS_ZOMBIE and self._cmd_has_conf(cmd, conf_real):
                        return proc
                except (psutil.Error, OSError, ValueError):
                    pass
            # stale pid; clear cache
            self._psprocs.pop(int(inst.pid), None)
        if allow_discover:
            matches = [p for (p, rp) in self._find_engine_processes() if rp == conf_real]
            if len(matches) == 1:
                proc = matches[0]
                try:
                    inst.pid = proc.pid
                    inst.process_started_at = proc.create_time()
                    models.db.session.commit()
                    return proc
                except (psutil.Error, OSError):
                    return None
        return None

    def _stop_proc(self, proc, port=None):
        """Gracefully stop a MediaMTX process group; force kill after grace. Returns True if gone."""
        if proc is None:
            return True
        pid = proc.pid
        try:
            os.killpg(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.terminate()
            except (psutil.Error, OSError):
                pass
        try:
            proc.wait(timeout=STOP_GRACE_SECONDS)
        except psutil.TimeoutExpired:
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except (psutil.Error, OSError):
                    pass
            try:
                proc.wait(timeout=3)
            except (psutil.Error, OSError):
                pass
        except (psutil.Error, OSError):
            pass
        self._psprocs.pop(pid, None)
        # Kill leftover publishers that target this instance's loopback RTSP URL.
        if port is not None:
            target = "rtsp://127.0.0.1:%s/" % int(port)
            for child in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    cmd = " ".join(child.info.get("cmdline") or [])
                    if target in cmd and "ffmpeg" in ((child.info.get("name") or "") + " " + cmd).lower():
                        child.kill()
                except (psutil.Error, OSError):
                    continue
        try:
            return not proc.is_running()
        except (psutil.Error, OSError):
            return True

    def _kill_orphans(self, rows):
        """Stop MediaMTX processes/configs under our engine dir not owned by any row."""
        owned = {os.path.realpath(str(engine.conf_path(r.port))) for r in rows}
        for proc, conf in self._find_engine_processes():
            if conf not in owned:
                log.warning("stopping orphan MediaMTX pid=%s conf=%s", proc.pid, conf)
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (OSError, ProcessLookupError, PermissionError):
                    try:
                        proc.terminate()
                    except psutil.Error:
                        pass
                try:
                    proc.wait(timeout=3)
                except (psutil.Error, OSError):
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except OSError:
                        try:
                            proc.kill()
                        except psutil.Error:
                            pass
                self._psprocs.pop(proc.pid, None)
        try:
            for name in engine.list_config_files():
                path = engine.conf_path(name[:-4] if name.endswith(".yml") else name)
                if os.path.realpath(str(path)) not in owned:
                    log.info("removing orphan engine config %s", path)
                    engine.remove_instance_config(path.stem)
        except OSError:
            log.debug("config orphan cleanup failed", exc_info=True)

    # -- config -------------------------------------------------------------
    def _render(self, inst, flat):
        rows = models.RTSP.query.filter_by(instance_id=inst.id).order_by(models.RTSP.id.asc()).all()
        text = engine.render_config(inst.port, inst.api_port, rows, flat)
        return text, hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _sync_config(self, inst, flat, validate=True):
        """Render + validate + atomically write config if the hash changed. Returns (ok, err)."""
        try:
            text, digest = self._render(inst, flat)
        except Exception as exc:
            return False, "render failed: %s" % exc
        path = engine.conf_path(inst.port)
        if inst.config_hash == digest and path.is_file():
            return True, None
        ok, info = engine.write_instance_config(inst.port, text, validate=validate, binary=config.mediamtx_bin())
        if not ok:
            return False, info or "config validation failed"
        inst.config_hash = digest
        return True, None

    def _set_metrics(self, inst, proc):
        try:
            proc = proc or self._psproc(inst.pid or 0)
            if proc is None:
                return
            rss = 0
            cpu = 0.0
            try:
                rss += int(proc.memory_info().rss)
                cpu += float(proc.cpu_percent(interval=None))
                for child in proc.children(recursive=True):
                    try:
                        rss += int(child.memory_info().rss)
                        cpu += float(child.cpu_percent(interval=None))
                    except (psutil.Error, OSError):
                        continue
            except (psutil.Error, OSError):
                return
            inst.rss_bytes = rss
            inst.cpu_pct = round(cpu, 1)
        except Exception:
            log.debug("metrics failed", exc_info=True)

    # -- instance state transitions ----------------------------------------
    def _backoff(self, count):
        idx = min(max(0, int(count) - 1), len(BACKOFF_SECONDS) - 1)
        return BACKOFF_SECONDS[idx]

    def _set_failed(self, inst, message, proc=None, increment=True, delay=None):
        if proc is not None:
            self._stop_proc(proc, port=inst.port)
        inst.pid = None
        inst.process_started_at = None
        inst.observed_state = "failed"
        inst.active_readers = 0
        inst.last_error = (message or "engine failure")[:1000]
        self._health_fail.pop(inst.port, None)
        if increment:
            inst.restart_count = int(inst.restart_count or 0) + 1
            wait = self._backoff(inst.restart_count) if delay is None else delay
        else:
            wait = BLOCK_RETRY_SECONDS if delay is None else delay
        inst.next_retry_at = _utcnow() + timedelta(seconds=float(wait))
        models.db.session.commit()
        self._audit("engine.failed", target=inst.conf_name, result="failed",
                    detail={"error": inst.last_error, "retry_in": wait, "restart_count": inst.restart_count})

    def _mark_blocked(self, inst, admission):
        # Don't count admission blocks as crash restarts.
        inst.pid = None
        inst.process_started_at = None
        inst.observed_state = "failed"
        inst.active_readers = 0
        inst.last_error = "start blocked by resource governance"
        inst.next_retry_at = _utcnow() + timedelta(seconds=BLOCK_RETRY_SECONDS)
        models.db.session.commit()

    def _start_instance(self, inst, flat, adm):
        """Ensure config is valid, spawn MediaMTX, observe starting."""
        if inst.auto_evicted:
            return
        ok, err = self._sync_config(inst, flat, validate=True)
        if not ok:
            self._set_failed(inst, "config error: %s" % err, increment=True, delay=30)
            return
        binary = config.mediamtx_bin()
        conf = str(engine.conf_path(inst.port))
        log_path = config.LOG_DIR / ("engine-%s.log" % inst.port)
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        proc = None
        try:
            with open(log_path, "ab") as lf:
                proc = subprocess.Popen(
                    [binary, conf], stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT,
                    start_new_session=True, close_fds=True, cwd=str(config.LOG_DIR),
                )
        except (OSError, ValueError) as exc:
            tail = _tail_file(str(log_path), 800)
            self._set_failed(inst, "could not start MediaMTX (%s): %s" % (exc, tail), increment=True)
            return
        try:
            ps = psutil.Process(proc.pid)
            ctime = ps.create_time()
        except (psutil.Error, OSError):
            ctime = time.time()
        inst.pid = proc.pid
        inst.process_started_at = float(ctime)
        inst.started_at = _utcnow()
        inst.observed_state = "starting"
        inst.observed_generation = int(inst.generation or 0)
        inst.next_retry_at = None
        inst.restart_count = 0
        inst.last_error = ""
        inst.active_readers = 0
        self._health_fail.pop(inst.port, None)
        models.db.session.commit()
        self._audit("engine.start", target=inst.conf_name, detail={"pid": proc.pid, "generation": inst.generation})

    def _stop_instance(self, inst, proc, mark_stopped=True):
        self._stop_proc(proc, port=inst.port)
        inst.pid = None
        inst.process_started_at = None
        inst.active_readers = 0
        inst.drain_deadline = None
        inst.drain_started_at = None
        if mark_stopped:
            inst.observed_state = "stopped"
        self._health_fail.pop(inst.port, None)
        inst.last_health_at = None
        models.db.session.commit()

    def _reconcile_instance(self, inst, flat, adm, now):
        proc = self._owned_proc(inst)
        desired = inst.desired_state
        api_items = None
        if proc is not None:
            api_items = engine.api_paths(inst.api_port, timeout=1.0)

        if desired == "stopped":
            if proc is not None:
                self._stop_instance(inst, proc)
                self._audit("engine.stop", target=inst.conf_name, detail={"mode": "api"})
            else:
                changed = False
                if inst.pid is not None:
                    inst.pid = None
                    inst.process_started_at = None
                    changed = True
                if inst.observed_state != "stopped":
                    inst.observed_state = "stopped"
                    changed = True
                if inst.active_readers:
                    inst.active_readers = 0
                    changed = True
                if changed:
                    models.db.session.commit()
            return

        if desired == "draining":
            if proc is None:
                inst.pid = None
                inst.process_started_at = None
                inst.observed_state = "stopped"
                inst.desired_state = "stopped"
                inst.active_readers = 0
                inst.drain_deadline = None
                inst.drain_started_at = None
                models.db.session.commit()
                return
            readers = inst.active_readers or 0
            if api_items is not None:
                readers = engine.readers_from_items(api_items)
                self._health_fail[inst.port] = 0
                inst.last_health_at = _utcnow()
            deadline = _epoch(inst.drain_deadline)
            if readers == 0 or (deadline is not None and now >= deadline):
                self._stop_instance(inst, proc)
                inst.desired_state = "stopped"
                inst.observed_state = "stopped"
                models.db.session.commit()
                self._audit("engine.drain.complete", target=inst.conf_name, detail={"readers": readers})
                return
            inst.observed_state = "draining"
            inst.active_readers = readers
            self._set_metrics(inst, proc)
            models.db.session.commit()
            return

        # ---- desired running ----
        if proc is not None:
            if int(inst.generation or 0) > int(inst.observed_generation or 0):
                # API requested restart -> stop then start below
                self._stop_instance(inst, proc, mark_stopped=True)
                proc = None
                inst.pid = None
                inst.observed_state = "stopped"
                # fall through to start
            else:
                age = now - float(inst.process_started_at or now)
                if api_items is not None:
                    self._health_fail[inst.port] = 0
                    inst.active_readers = engine.readers_from_items(api_items)
                    inst.observed_state = "running"
                    inst.started_at = inst.started_at or _utcnow()
                    inst.last_health_at = _utcnow()
                    inst.last_error = ""
                    inst.restart_count = 0
                    inst.next_retry_at = None
                    inst.pid = proc.pid
                    inst.process_started_at = float(proc.create_time())
                    self._set_metrics(inst, proc)
                    models.db.session.commit()
                    return
                # API not answering yet / failed
                fails = int(self._health_fail.get(inst.port, 0)) + 1
                self._health_fail[inst.port] = fails
                if inst.observed_state == "running" and fails < HEALTH_FAIL_LIMIT:
                    self._set_metrics(inst, proc)
                    models.db.session.commit()
                    return
                if inst.observed_state not in ("running",) and age < START_TIMEOUT_SECONDS:
                    inst.observed_state = "starting"
                    self._set_metrics(inst, proc)
                    models.db.session.commit()
                    return
                tail = _tail_file(str(config.LOG_DIR / ("engine-%s.log" % inst.port)), 800)
                self._set_failed(inst, "MediaMTX health check failed: " + (tail or "API unreachable"), proc=proc)
                return

        # No live process. Did it die unexpectedly?
        if inst.observed_state in ("running", "starting", "stopping", "draining"):
            # A generation bump that we just stopped was set to 'stopped' above.
            if inst.pid or inst.observed_state in ("running", "starting", "draining"):
                tail = _tail_file(str(config.LOG_DIR / ("engine-%s.log" % inst.port)), 800)
                self._set_failed(inst, "MediaMTX process exited unexpectedly: " + (tail or "no log"), increment=True)
                return

        # desired running, process absent (stopped/failed)
        if inst.auto_evicted:
            return
        retry_at = _epoch(inst.next_retry_at)
        if retry_at is not None and now < retry_at:
            return
        if adm.get("block_starts"):
            self._mark_blocked(inst, adm)
            return
        self._start_instance(inst, flat, adm)

    # -- assignment/creation ------------------------------------------------
    def _free_port(self, start, count, used):
        for p in range(int(start), int(start) + int(count)):
            if p in used:
                continue
            if not engine.port_available(p):
                continue
            return p
        return None

    def _assign_and_create(self, flat, adm):
        # Assign pending rows to running instances with free stream slots.
        if not adm.get("block_new_streams"):
            pending = models.RTSP.query.filter(models.RTSP.instance_id.is_(None)).order_by(models.RTSP.id.asc()).all()
            if pending:
                rows = models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()
                running = [r for r in rows if r.observed_state == "running"]
                max_streams = int(flat["ffserver.max_streams_per_instance"])
                pub = flat.get("network.public_ip", "127.0.0.1")
                counts = {r.id: models.RTSP.query.filter_by(instance_id=r.id).count() for r in rows}
                changed_ids = set()
                assigned_count = 0
                for row in pending:
                    target = None
                    for r in running:
                        if counts.get(r.id, 0) < max_streams:
                            target = r
                            break
                    if target is None:
                        break
                    row.instance_id = target.id
                    row.assignment_state = "active"
                    row.ff_conf = target.conf_name
                    row.rtsp = library.build_rtsp_url(pub, target.port, row.id)
                    counts[target.id] = counts.get(target.id, 0) + 1
                    target.stream_count = counts[target.id]
                    changed_ids.add(target.id)
                    assigned_count += 1
                if changed_ids:
                    models.db.session.commit()
                    self._audit("streams.assigned", target="%d rows" % assigned_count,
                                detail={"instances": sorted(changed_ids)})

        # Create new instances for remaining pending rows when allowed.
        pending_remaining = models.RTSP.query.filter(models.RTSP.instance_id.is_(None)).count()
        if pending_remaining <= 0:
            return
        if adm.get("block_starts") or adm.get("block_new_instances") or adm.get("block_new_streams"):
            return
        flat = settings.get_flat()
        max_instances = int(flat["ffserver.max_instances"])
        max_streams = max(1, int(flat["ffserver.max_streams_per_instance"]))
        rows = models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()
        # Planned capacity: rows that are (or are about to become) running can
        # absorb pending rows.  Without this, one pending row creates a new
        # instance on every cycle while the previous instance is still starting.
        planned_free = 0
        for inst in rows:
            if inst.auto_evicted:
                continue
            if inst.desired_state == "running":
                assigned = models.RTSP.query.filter_by(instance_id=inst.id).count()
                planned_free += max(0, max_streams - assigned)
        need = max(0, pending_remaining - planned_free)
        need = (need + max_streams - 1) // max_streams
        used_ports = {r.port for r in rows}
        used_api = {r.api_port for r in rows}
        start = int(flat["network.rtsp_port_start"])
        status_start = int(flat["network.status_port_start"])
        created = 0
        while len(rows) < max_instances and created < need:
            port = self._free_port(start, max_instances, used_ports)
            if port is None:
                break
            api_port = self._free_port(status_start, max_instances, used_api)
            if api_port is None:
                break
            inst = models.EngineInstance(
                port=port, api_port=api_port, conf_name=engine.conf_name(port),
                desired_state="running", observed_state="stopped",
                generation=0, observed_generation=0, restart_count=0, auto_evicted=False,
            )
            models.db.session.add(inst)
            try:
                models.db.session.commit()
            except Exception:
                models.db.session.rollback()
                log.exception("could not create EngineInstance for port %s", port)
                break
            rows.append(inst)
            used_ports.add(port)
            used_api.add(api_port)
            created += 1
            self._audit("engine.create", target=inst.conf_name, detail={"port": port})

    def _sync_all_configs(self, flat):
        """Hot-update configs for running/draining instances and refresh counts."""
        rows = models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()
        for inst in rows:
            # refresh stream count
            inst.stream_count = models.RTSP.query.filter_by(instance_id=inst.id).count()
            proc = self._owned_proc(inst, allow_discover=False)
            if proc is not None and inst.observed_state in ("running", "starting", "draining") and inst.desired_state in ("running", "draining"):
                ok, err = self._sync_config(inst, flat, validate=True)
                if not ok:
                    inst.last_error = "config error: %s" % (err or "validation failed")[:900]
                    log.error("config sync failed for %s: %s", inst.conf_name, err)
                    try:
                        inst.config_hash = inst.config_hash  # keep existing hash
                    except Exception:
                        pass
        models.db.session.commit()

    def _housekeeping(self, flat, now):
        """Periodic non-critical work: trash retention, expired uploads, JWT revocations."""
        if now - self._last_trash_ts < 60.0:
            return
        self._last_trash_ts = now
        try:
            root = flat.get("storage.video_root")
            days = int(flat.get("storage.trash_retention_days", 7) or 0)
            removed = library.purge_trash(root, retention_days=days, now=now)
            if removed:
                log.info("purged %s expired trash file(s) in %s (retention %s days)", removed, root, days)
                self._audit("trash.purge", target=str(root), detail={"removed": removed, "retention_days": days})
        except Exception:
            log.debug("trash purge failed", exc_info=True)
        # Expire stale resumable uploads (staging file + session) and prune old
        # upload history rows that are terminal.
        try:
            retention_h = float(flat.get("upload.session_retention_hours", 24) or 24)
            cutoff = _utcnow() - timedelta(hours=retention_h)
            stale = models.UploadSession.query.filter(
                models.UploadSession.state == "uploading",
                models.UploadSession.updated_at < cutoff,
            ).all()
            for up in stale:
                try:
                    part = library.staging_file_path(up.id, root)
                    if os.path.isfile(part):
                        os.unlink(part)
                except OSError:
                    log.debug("could not remove expired upload part", exc_info=True)
                up.state = "expired"
                up.error = "upload session expired after %s hour(s)" % retention_h
                log.info("upload %s expired", up.id)
            if stale:
                models.db.session.commit()
            rev_cutoff = _utcnow() - timedelta(days=7)
            old_upl = models.UploadSession.query.filter(
                models.UploadSession.state.in_(("ingested", "failed", "cancelled", "expired")),
                models.UploadSession.updated_at < rev_cutoff,
            ).limit(50).all()
            for up in old_upl:
                models.db.session.delete(up)
            if old_upl:
                models.db.session.commit()
        except Exception:
            models.db.session.rollback()
            log.debug("upload housekeeping failed", exc_info=True)
        try:
            from vms import security
            purged = security.purge_expired_revocations(now=now)
            if purged:
                log.info("purged %s expired JWT revocation(s)", purged)
        except Exception:
            log.debug("jwt revocation purge failed", exc_info=True)

    # -- auto eviction / recovery ------------------------------------------
    def _maybe_auto_scale(self, flat, adm):
        mode = flat.get("governance.mode")
        evict_at = flat.get("governance.evict_at", "never")
        cooldown = float(flat.get("governance.cooldown_s", 60) or 0)
        now = time.time()
        snap = read_snapshot()
        fresh = False
        level = "ok"
        if snap:
            fresh, _age = snapshot_freshness(snap)
            level = snap.get("level", "ok") if fresh else "ok"
        if mode == "auto" and evict_at == "crit" and fresh and level == "critical" and adm.get("block_starts"):
            if now - self._last_evict_ts >= cooldown:
                candidates = [r for r in models.EngineInstance.query.filter_by(observed_state="running", desired_state="running", auto_evicted=False).all()
                              if int(r.active_readers or 0) == 0]
                if candidates:
                    target = min(candidates, key=lambda r: (int(r.stream_count or 0), int(r.id)))
                    target.desired_state = "stopped"
                    target.auto_evicted = True
                    models.db.session.commit()
                    self._last_evict_ts = now
                    log.warning("auto-evicting idle engine %s (level=critical)", target.conf_name)
                    self._audit("engine.auto_evict", target=target.conf_name, detail={"level": level})
        elif fresh and level == "ok":
            if now - self._last_restore_ts >= cooldown:
                target = models.EngineInstance.query.filter_by(auto_evicted=True, desired_state="stopped").order_by(models.EngineInstance.id.asc()).first()
                if target is not None:
                    target.desired_state = "running"
                    target.auto_evicted = False
                    target.restart_count = 0
                    target.next_retry_at = None
                    models.db.session.commit()
                    self._last_restore_ts = now
                    log.info("restoring auto-evicted engine %s", target.conf_name)
                    self._audit("engine.auto_restore", target=target.conf_name)

    def _shrink_empty_instances(self, flat):
        """Stop idle empty instances so capacity is reclaimed after deletions.

        Keeps at least one running instance and waits a startup grace period so
        fresh instances awaiting assignment are not stopped.  The instance row
        is kept for reuse or manual deletion.
        """
        if not bool(flat.get("governance.auto_shrink_empty", True)):
            return
        running = models.EngineInstance.query.filter_by(
            observed_state="running", desired_state="running"
        ).order_by(models.EngineInstance.port.desc()).all()
        if len(running) <= 1:
            return
        now = time.time()
        for inst in running:
            count = models.RTSP.query.filter_by(instance_id=inst.id).count()
            inst.stream_count = count
            if count or int(inst.active_readers or 0):
                continue
            started = _epoch(inst.process_started_at)
            if started is not None and now - started < 60.0:
                continue
            inst.desired_state = "stopped"
            inst.auto_evicted = False
            models.db.session.commit()
            log.info("shrinking empty engine %s", inst.conf_name)
            self._audit("engine.shrink_empty", target=inst.conf_name)
            break

    # -- reconcile ----------------------------------------------------------
    def reconcile_once(self):
        flat = settings.get_flat()
        try:
            adm = fresh_admission() or {}
        except Exception:
            adm = {}
        try:
            engine.write_max_publishers(flat.get("ffserver.max_active_streams", 12))
        except Exception:
            log.debug("could not write publisher max", exc_info=True)
        rows = models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()
        try:
            self._kill_orphans(rows)
        except Exception:
            log.exception("orphan cleanup failed")
        now = time.time()
        for inst in rows:
            # re-read each row after any commits done inside
            try:
                self._reconcile_instance(inst, flat, adm, now)
            except Exception:
                models.db.session.rollback()
                log.exception("reconcile failed for %s", inst.conf_name)
        try:
            self._assign_and_create(flat, adm)
            self._sync_all_configs(flat)
            self._maybe_auto_scale(flat, adm)
            self._shrink_empty_instances(flat)
            self._housekeeping(flat, now)
        except Exception:
            models.db.session.rollback()
            log.exception("assignment/config sync failed")
        # metrics + stream counts latest
        try:
            for inst in models.EngineInstance.query.all():
                inst.stream_count = models.RTSP.query.filter_by(instance_id=inst.id).count()
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()
        self._heartbeat()

    # -- scan / upload-ingestion worker process + watchdog ---------------------
    def _scan_worker_alive(self):
        return self._scan_proc is not None and self._scan_proc.poll() is None

    def _scan_worker_env(self):
        env = os.environ.copy()
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = repo_root + (os.pathsep + existing if existing else "")
        return env, repo_root

    def _spawn_scan_worker(self, now=None):
        now = time.time() if now is None else float(now)
        if not self.enable_scan or self.stop_event.is_set():
            return None
        env, repo_root = self._scan_worker_env()
        try:
            config.ensure_dirs()
            proc = subprocess.Popen(
                [sys.executable, "-m", "vms.scan_worker", "--data-dir", str(config.DATA_DIR)],
                cwd=repo_root, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except Exception:
            log.exception("could not start scan worker; will retry")
            self._scan_restart_at = now + min(30.0, max(1.0, self._scan_backoff))
            self._scan_backoff = min(30.0, self._scan_backoff * 2.0)
            return None
        self._scan_proc = proc
        self._scan_started_at = now
        log.info("scan worker started pid=%s (log: %s)", proc.pid, config.LOG_DIR / "scan_worker.log")
        return proc

    def _kill_scan_worker(self, graceful=True, reason=""):
        proc = self._scan_proc
        self._scan_proc = None
        if proc is None:
            return None
        if proc.poll() is None:
            if graceful:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    pass
                try:
                    proc.wait(timeout=STOP_GRACE_SECONDS)
                except subprocess.TimeoutExpired:
                    log.warning("scan worker pid=%s did not stop within %ss; killing", proc.pid, STOP_GRACE_SECONDS)
            if proc.poll() is None:
                # Kill the worker and any descendants (ffprobe/ffmpeg) it spawned;
                # each subprocess starts its own session, so walk the tree too.
                try:
                    kids = psutil.Process(proc.pid).children(recursive=True)
                except psutil.Error:
                    kids = []
                for child in kids:
                    try:
                        child.kill()
                    except psutil.Error:
                        pass
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    try:
                        proc.kill()
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        log.info("scan worker pid=%s stopped (%s)", proc.pid, reason or "shutdown")
        return proc

    def _requeue_interrupted_work(self, reason="agent restarting"):
        """Put running/paused scans and ingesting uploads back in queue for a fresh worker."""
        with models.db.session_context():
            try:
                scans = models.Scan.query.filter(models.Scan.state.in_(("running", "paused"))).all()
                for row in scans:
                    row.state = "queued"
                    row.paused_reason = reason
                uploads = models.UploadSession.query.filter_by(state="ingesting").all()
                for row in uploads:
                    row.state = "queued"
                    row.error = ""
                if scans or uploads:
                    models.db.session.commit()
                    log.info("requeued %d scan(s) and %d upload ingestion(s): %s", len(scans), len(uploads), reason)
            except Exception:
                models.db.session.rollback()
                log.exception("could not requeue interrupted scan/upload work")
            finally:
                models.db.session.remove()

    def _find_stalled_work(self):
        """Return (kind, id, description) for a running scan/ingest with stale progress."""
        if self.scan_stall_timeout <= 0:
            return None
        cutoff = models.utcnow() - timedelta(seconds=self.scan_stall_timeout)
        scan = models.Scan.query.filter(models.Scan.state == "running").order_by(models.Scan.id.asc()).first()
        if scan is not None:
            beat = scan.heartbeat_at or scan.started_at or scan.created_at
            if beat is not None and beat < cutoff:
                return ("scan", scan.id, "scan id=%s (no progress for >%ss)" % (scan.id, self.scan_stall_timeout))
        upload = models.UploadSession.query.filter_by(state="ingesting").order_by(models.UploadSession.created_at.asc()).first()
        if upload is not None:
            beat = upload.updated_at or upload.created_at
            if beat is not None and beat < cutoff:
                return ("upload", upload.id, "upload id=%s (no progress for >%ss)" % (upload.id, self.scan_stall_timeout))
        return None

    def _mark_stalled_work(self, kind, work_id, desc):
        timeout = self.scan_stall_timeout
        with models.db.session_context():
            try:
                if kind == "scan":
                    row = models.db.session.get(models.Scan, work_id)
                    if row is not None and row.state == "running":
                        row.state = "failed"
                        row.status = -1
                        row.finished_at = models.utcnow()
                        row.paused_reason = ""
                        row.error = ("scan worker stalled: no progress for more than %ss; killed and restarted "
                                     "(possible unresponsive filesystem/mount)" % timeout)
                        row.log = ((row.log or "") + "\nERROR: " + row.error).strip()[-32768:]
                        models.db.session.commit()
                        models.AuditLog.write("scan.stalled", target=str(work_id), actor="agent",
                                              result="failed", detail={"reason": desc, "timeout_s": timeout})
                else:
                    row = models.db.session.get(models.UploadSession, work_id)
                    if row is not None and row.state == "ingesting":
                        row.state = "failed"
                        row.error = ("upload ingestion stalled: no progress for more than %ss; worker killed and "
                                     "restarted; upload the file again or delete the session" % timeout)
                        models.db.session.commit()
                        models.AuditLog.write("upload.ingest_failed", target=str(work_id), actor="agent",
                                              result="failed", detail={"reason": desc, "error": row.error})
            except Exception:
                models.db.session.rollback()
                log.exception("could not mark stalled work as failed")
            finally:
                models.db.session.remove()

    def _supervise_scan_worker(self, now=None):
        """Start/restart the scan worker and kill it if a scan/ingest makes no progress."""
        if not self.enable_scan or self.stop_event.is_set():
            return
        now = time.time() if now is None else float(now)
        proc = self._scan_proc
        if proc is not None and proc.poll() is not None:
            code = proc.returncode
            log.warning("scan worker pid=%s exited unexpectedly code=%s; restarting", proc.pid, code)
            self._scan_proc = None
            lived = now - (self._scan_started_at or now)
            if lived < 15.0:
                self._scan_backoff = min(30.0, max(1.0, self._scan_backoff * 2.0))
            else:
                self._scan_backoff = 1.0
            self._scan_restart_at = now + self._scan_backoff
            self._requeue_interrupted_work("scan worker exited unexpectedly")
        if self._scan_proc is None:
            if now >= self._scan_restart_at:
                self._spawn_scan_worker(now)
            return
        if self.scan_stall_timeout <= 0:
            return
        stalled = None
        with models.db.session_context():
            try:
                stalled = self._find_stalled_work()
            except Exception:
                models.db.session.rollback()
                log.exception("scan worker watchdog query failed")
            finally:
                models.db.session.remove()
        if stalled is not None:
            kind, work_id, desc = stalled
            log.error("scan worker stalled on %s; killing and restarting", desc)
            self._kill_scan_worker(graceful=False, reason="stalled: " + desc)
            self._mark_stalled_work(kind, work_id, desc)
            self._scan_backoff = 1.0
            self._scan_restart_at = now + 2.0

    def _stop_scan_worker(self, reason="agent stopping"):
        if self._scan_proc is not None:
            self._kill_scan_worker(graceful=True, reason=reason)
        self._requeue_interrupted_work(reason)

    # -- shutdown -----------------------------------------------------------
    def _shutdown_engines(self):
        for inst in models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all():
            try:
                proc = self._owned_proc(inst, allow_discover=True)
                if proc is not None:
                    self._stop_proc(proc, port=inst.port)
                    inst.pid = None
                    inst.process_started_at = None
                    inst.observed_state = "stopped"
                    inst.active_readers = 0
                    models.db.session.commit()
            except Exception:
                models.db.session.rollback()
                log.exception("error stopping %s during shutdown", inst.conf_name)
        # Clean only unowned configs/processes; owned rows keep their configs so
        # the next agent can restart them (config is re-rendered if needed).
        try:
            self._kill_orphans(models.EngineInstance.query.all())
        except Exception:
            log.exception("orphan cleanup during shutdown failed")

    def _sig(self, signum, _frame):
        log.info("received signal %s; stopping", signum)
        self.stop_event.set()

    def run(self, once=False):
        signal.signal(signal.SIGTERM, self._sig)
        signal.signal(signal.SIGINT, self._sig)
        self._threads = []
        if not once:
            if self.enable_governance:
                gov = Governor(self.app, self.stop_event)
                gov.start()
                self._threads.append(gov)
        try:
            with models.db.session_context():
                if once:
                    if self.enable_governance:
                        try:
                            Governor(self.app, self.stop_event).sample_once()
                        except Exception:
                            models.db.session.rollback()
                            log.exception("initial governance sample failed")
                    self._heartbeat()
                    self.reconcile_once()
                    return
                self._heartbeat()
                self._supervise_scan_worker()
                while not self.stop_event.is_set():
                    try:
                        self.reconcile_once()
                    except Exception:
                        models.db.session.rollback()
                        log.exception("agent cycle failed")
                    finally:
                        try:
                            models.db.session.remove()
                        except Exception:
                            pass
                    try:
                        self._supervise_scan_worker()
                    except Exception:
                        log.exception("scan worker supervision failed")
                    if self.stop_event.wait(AGENT_LOOP_SECONDS):
                        break
        finally:
            self.stop_event.set()
            if not once and self.enable_scan:
                try:
                    self._stop_scan_worker("agent stopping")
                except Exception:
                    log.exception("scan worker shutdown failed")
            for t in self._threads:
                t.join(timeout=6)
            if not once and not self.keep_running:
                with models.db.session_context():
                    try:
                        self._shutdown_engines()
                    except Exception:
                        log.exception("engine shutdown failed")
                    finally:
                        try:
                            models.db.session.remove()
                        except Exception:
                            pass
            self._audit("agent.stop", target="agent", detail={"pid": os.getpid()})


def _acquire_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    os.fsync(handle.fileno())
    return handle


def main(argv=None):
    parser = argparse.ArgumentParser(description="SeaStar lifecycle agent")
    parser.add_argument("--once", action="store_true", help="run one reconcile (and one governance sample) then exit, leaving engines running")
    parser.add_argument("--keep-running", action="store_true", help="do not stop MediaMTX engines on graceful agent shutdown")
    parser.add_argument("--no-scan", action="store_true", help="do not start the scanner worker thread")
    parser.add_argument("--no-governance", action="store_true", help="do not start the governance sampler thread")
    args = parser.parse_args(argv)
    utils.setup_logging("agent")
    lock = _acquire_lock(config.DATA_DIR / "agent.lock")
    if lock is None:
        log.error("another SeaStar agent is already running (lock %s)", config.DATA_DIR / "agent.lock")
        return 1
    try:
        models.db.init_engine()
        agent = Agent(keep_running=args.keep_running,
                      enable_scan=not args.no_scan, enable_governance=not args.no_governance)
        log.info("SeaStar agent starting (pid=%s, once=%s)", os.getpid(), args.once)
        agent.run(once=args.once)
        return 0
    finally:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            lock.close()
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
