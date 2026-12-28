"""DB-backed media scanner + upload ingestion worker (runs in the agent process).

ScannerWorker is a single thread that:
  * ingests queued UploadSessions (resumable uploads) first,
  * executes queued Scan rows (manual or automatic) serially,
  * schedules automatic incremental scans from settings,
  * uses vms.ingest for the expensive md5/ffprobe/thumbnail work.

Safety rails: managed-root marker (.seastart-root), missing-file grace period,
file fingerprints (size + mtime_ns), incremental updates that keep record ids and
URLs stable, and no pruning when the root/mount is unavailable.
"""
from __future__ import annotations

import logging
import os
import stat
import threading
import time

from vms import config, ingest, library, models, settings
from vms.governance import fresh_admission, read_snapshot


def _md5_file(path):  # compatibility seam; delegates to vms.ingest
    return ingest.md5_file(path)


def _run_argv(argv, timeout, stop_event=None):  # compatibility seam
    return ingest.run_argv(argv, timeout, stop_event=stop_event)

log = logging.getLogger(__name__)

ACTIVE_STATES = ("queued", "running", "paused", "stopping")
TERMINAL_STATES = ("success", "failed", "stopped")
MAX_LOG_CHARS = 32768
POLL_SECONDS = 0.5
SCHEDULE_KEY = "scan_schedule"
_now = time.time  # patchable clock for tests


class _Cancelled(Exception):
    pass


class _Shutdown(Exception):
    pass


def _tail(lines, limit=MAX_LOG_CHARS):
    text = "\n".join(lines)
    if len(text) > limit:
        text = text[-limit:]
    return text


def _thumb_path(name):
    return os.path.join(str(config.THUMBNAIL_DIR), os.path.basename(name or ""))


def _touch_heartbeat(scan_id):
    """Record scan progress for the agent watchdog (no-op unless still running)."""
    try:
        row = models.db.session.get(models.Scan, scan_id)
        if row is not None and row.state == "running":
            row.heartbeat_at = models.utcnow()
            models.db.session.commit()
    except Exception:
        try:
            models.db.session.rollback()
        except Exception:
            pass


def _drop_thumbnail(name):
    if not name:
        return
    path = _thumb_path(name)
    try:
        if os.path.isfile(path) and models.RTSP.query.filter_by(thumbnail=name).count() == 0:
            os.remove(path)
    except OSError:
        log.debug("could not remove thumbnail %s", path, exc_info=True)


class ScannerWorker(threading.Thread):
    """Single background worker for upload ingestion, scans and auto-scheduling."""

    def __init__(self, app, stop_event=None, poll_interval=POLL_SECONDS, now_fn=None):
        super().__init__(name="seastar-scanner", daemon=True)
        self.app = app
        self.stop_event = stop_event or threading.Event()
        self.poll_interval = poll_interval
        self.now_fn = now_fn or time.time
        self._probe_next_at = 0.0
        self._running_scan_id = None

    # -- thread loop --------------------------------------------------------
    def run(self):
        # Any session left in "ingesting" at startup belongs to a previous agent
        # process that died mid-ingest; make it eligible again (idempotent ingest).
        with models.db.session_context():
            try:
                stuck = models.UploadSession.query.filter_by(state="ingesting").all()
                for up in stuck:
                    up.state = "queued"
                    up.error = ""
                if stuck:
                    models.db.session.commit()
                    log.info("requeued %d interrupted upload ingestion(s)", len(stuck))
            except Exception:
                models.db.session.rollback()
                log.debug("could not requeue interrupted uploads", exc_info=True)
            finally:
                models.db.session.remove()
        while not self.stop_event.is_set():
            handled = False
            with models.db.session_context():
                try:
                    if self._ingest_upload_once():
                        handled = True
                    else:
                        scan = models.Scan.query.filter(models.Scan.state.in_(list(ACTIVE_STATES))).order_by(models.Scan.id.asc()).first()
                        if scan is not None:
                            handled = True
                            self._process(scan)
                        elif self.maybe_schedule_auto(now=self.now_fn()) is not None:
                            handled = True
                except Exception:
                    log.exception("scanner cycle failed")
                    models.db.session.rollback()
                finally:
                    models.db.session.remove()
            if not handled and self.stop_event.wait(self.poll_interval):
                break
            if handled and self.stop_event.is_set():
                break

    def scan_once(self, scan_id=None):
        """Process one queued/active scan inside the current app context."""
        scan = models.db.session.get(models.Scan, scan_id) if scan_id else (
            models.Scan.query.filter(models.Scan.state.in_(list(ACTIVE_STATES))).order_by(models.Scan.id.asc()).first()
        )
        if scan is None:
            return False
        self._process(scan)
        return True

    # -- auto scheduling ----------------------------------------------------
    def maybe_schedule_auto(self, now=None):
        """Create a queued automatic scan if one is due. Returns the new Scan or None."""
        now = self.now_fn() if now is None else float(now)
        flat = settings.get_flat()
        if not flat.get("scan.auto_enabled", False):
            return None
        if self.stop_event.is_set():
            return None
        active = models.Scan.query.filter(models.Scan.state.in_(list(ACTIVE_STATES))).first()
        if active is not None:
            return None
        try:
            interval = int(flat.get("scan.interval_seconds", 600))
        except (TypeError, ValueError):
            interval = 600
        interval = max(1, interval)
        sched = models.get_runtime(SCHEDULE_KEY, None)
        if not isinstance(sched, dict):
            sched = {}
        next_at = sched.get("next_auto_at")
        last_at = sched.get("last_auto_scan_at")
        if next_at is None:
            if flat.get("scan.on_startup", True):
                next_at = now
            else:
                models.set_runtime(SCHEDULE_KEY, {"next_auto_at": now + interval, "last_auto_scan_at": last_at})
                return None
        try:
            due = float(next_at) <= now
        except (TypeError, ValueError):
            due = True
        if not due:
            return None
        scan = models.Scan(state="queued", trigger="auto", percentage=0, status=None)
        models.db.session.add(scan)
        try:
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()
            raise
        models.set_runtime(SCHEDULE_KEY, {"next_auto_at": now + interval, "last_auto_scan_at": now})
        log.info("auto scan queued: id=%s interval=%ss", scan.id, interval)
        return scan

    # -- upload ingestion ---------------------------------------------------
    def _ingest_upload_once(self):
        upload = models.UploadSession.query.filter_by(state="queued").order_by(models.UploadSession.created_at.asc()).first()
        if upload is None:
            return False
        self._ingest_upload(upload)
        return True

    def _ingest_upload(self, upload):
        upload_id = upload.id
        upload.state = "ingesting"
        upload.error = ""
        models.db.session.commit()
        flat = settings.get_flat()
        root = os.path.abspath(os.path.expanduser(flat.get("storage.video_root") or ""))
        full = os.path.join(root, upload.target_name or "")
        video_id = None
        try:
            if not upload.target_name or not library.is_within(root, os.path.dirname(full)):
                raise RuntimeError("invalid upload target path")
            if not os.path.isfile(full):
                raise RuntimeError("uploaded file is missing: %s" % full)
            st = os.stat(full)
            existing = models.RTSP.query.filter_by(path=root, file=upload.target_name).first()
            if existing is None:
                md5, info, thumbnail, _warnings = ingest.analyze_video(full, flat, pace=None)
                row = models.RTSP(
                    md5=md5, rtsp="", file=upload.target_name, path=root, ff_conf="",
                    thumbnail=thumbnail, tags="", info=info, comments="", status=None,
                    scan_id=None, assignment_state="pending", instance_id=None,
                    file_size=st.st_size, mtime_ns=st.st_mtime_ns,
                )
                models.db.session.add(row)
                models.db.session.commit()
                video_id = row.id
            else:
                existing.file_size = st.st_size
                existing.mtime_ns = st.st_mtime_ns
                existing.missing_since = None
                models.db.session.commit()
                video_id = existing.id
            upload.state = "ingested"
            upload.video_id = video_id
            upload.error = ""
            upload.completed_at = models.utcnow()
            models.db.session.commit()
            log.info("upload %s ingested as video id=%s (%s)", upload_id, video_id, upload.target_name)
            try:
                models.AuditLog.write("upload.ingest", target=upload_id, actor="agent",
                                      detail={"video_id": video_id, "file": upload.target_name})
            except Exception:
                pass
        except Exception as exc:
            log.exception("upload %s ingestion failed", upload_id)
            models.db.session.rollback()
            fresh = models.db.session.get(models.UploadSession, upload_id)
            if fresh is not None:
                fresh.state = "failed"
                fresh.error = str(exc)[:2000]
                models.db.session.commit()
            try:
                models.AuditLog.write("upload.ingest_failed", target=upload_id, actor="agent",
                                      result="failed", detail={"error": str(exc)[:500]})
            except Exception:
                pass

    # -- control helpers ----------------------------------------------------
    def _reload(self, scan_id):
        models.db.session.expire_all()
        return models.db.session.get(models.Scan, scan_id)

    def _check_control(self, scan_id):
        fresh = self._reload(scan_id)
        if fresh is None:
            raise _Cancelled()
        if fresh.cancel_requested or fresh.state == "stopping":
            raise _Cancelled()
        if self.stop_event.is_set():
            raise _Shutdown()
        return fresh

    def _blocked(self, flat):
        snap = read_snapshot()
        admission = fresh_admission()
        blocked = False
        reasons = []
        if admission and admission.get("block_scans"):
            blocked = True
            reasons.append("resource governance blocks scans")
        try:
            st = os.statvfs(flat.get("storage.video_root") or "")
            free = st.f_bavail * st.f_frsize
            min_free = float(flat.get("storage.min_free_gb", 0)) * (1024 ** 3)
            if free < min_free:
                blocked = True
                reasons.append("disk free below reserve")
        except OSError:
            pass
        return blocked, "; ".join(reasons), snap

    def _pace_probe(self, scan_id, flat):
        """Throttle external invocations by governance.scan_probe_budget_per_min."""
        while True:
            fresh = self._check_control(scan_id)
            try:
                budget = max(1, int(flat.get("governance.scan_probe_budget_per_min", 60)))
            except (TypeError, ValueError):
                budget = 60
            interval = 60.0 / budget
            now = _now()
            if now >= self._probe_next_at:
                self._probe_next_at = now + interval
                return
            if self.stop_event.wait(min(0.25, self._probe_next_at - now)):
                raise _Shutdown()
            if fresh.cancel_requested or fresh.state == "stopping":
                raise _Cancelled()

    def _pause_until_allowed(self, scan_id, reason, logs, phase="paused"):
        scan = self._check_control(scan_id)
        scan.state = "paused"
        scan.paused_reason = reason[:128]
        scan.phase = phase
        scan.log = _tail(logs)
        models.db.session.commit()
        logs.append("PAUSED: " + reason)
        while True:
            if self.stop_event.wait(0.5):
                scan = self._reload(scan_id)
                if scan is not None and scan.state in ("paused", "running"):
                    scan.state = "queued"
                    scan.paused_reason = "agent stopping"
                    scan.log = _tail(logs)
                    models.db.session.commit()
                raise _Shutdown()
            fresh = self._reload(scan_id)
            if fresh is None:
                raise _Cancelled()
            if fresh.cancel_requested or fresh.state == "stopping":
                raise _Cancelled()
            flat = settings.get_flat()
            blocked, _why, _snap = self._blocked(flat)
            if not blocked:
                fresh.state = "running"
                fresh.paused_reason = ""
                fresh.phase = phase
                fresh.heartbeat_at = models.utcnow()
                fresh.log = _tail(logs)
                models.db.session.commit()
                logs.append("RESUMED")
                return flat

    # -- scan root / marker guard ------------------------------------------
    def _guard_root(self, root, trigger, logs, flat):
        if not root or not os.path.isdir(root) or not os.access(root, os.R_OK | os.X_OK):
            raise RuntimeError("video root is missing or unreadable: %s" % root)
        if not flat.get("scan.require_root_marker", True):
            return
        if library.has_root_marker(root):
            return
        if trigger == "manual" and library.marker_bootstrap_allowed():
            if not library.ensure_root_marker(root):
                raise RuntimeError("video root marker (.seastart-root) is missing and could not be created")
            logs.append("Created managed-root marker .seastart-root")
            return
        if trigger == "manual":
            raise RuntimeError(
                "video root marker (%s) is missing while library records exist; create it on the "
                "healthy mount (touch <video_root>/%s) and retry. Manual auto-bootstrap only applies "
                "to an empty library." % (library.ROOT_MARKER_NAME, library.ROOT_MARKER_NAME)
            )
        raise RuntimeError(
            "video root is not marked as a managed library (missing %s). Run a manual scan "
            "or create the marker while the mount is healthy." % library.ROOT_MARKER_NAME
        )

    # -- scan execution -----------------------------------------------------
    def _process(self, scan):
        scan_id = scan.id
        if scan.state in TERMINAL_STATES:
            return
        self._running_scan_id = scan_id
        logs = []
        try:
            if scan.cancel_requested or scan.state == "stopping":
                self._finish(scan_id, "stopped", 2, logs)
                return
            flat = settings.get_flat()
            root = os.path.abspath(os.path.expanduser(flat.get("storage.video_root") or ""))
            trigger = scan.trigger or "manual"
            scan.state = "running"
            scan.phase = "walking"
            scan.status = None
            if scan.started_at is None:
                scan.started_at = models.utcnow()
            scan.heartbeat_at = models.utcnow()
            scan.error = ""
            scan.paused_reason = ""
            models.db.session.commit()

            self._guard_root(root, trigger, logs, flat)

            candidates = []
            walk_beat = time.monotonic()
            for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if d not in ("deleted",) and not d.startswith("."))
                for name in sorted(filenames):
                    if name.startswith("."):
                        continue
                    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                    if ext not in config.AVAILABLE_VIDEO_FORMATS:
                        continue
                    full = os.path.join(dirpath, name)
                    try:
                        st = os.lstat(full)
                    except OSError:
                        continue
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    if not library.is_within(root, dirpath):
                        continue
                    candidates.append((dirpath, name, full, st.st_size, st.st_mtime_ns))
                if time.monotonic() - walk_beat >= 1.0:
                    _touch_heartbeat(scan_id)
                    walk_beat = time.monotonic()

            total = len(candidates)
            scan.total_files = total
            scan.processed_files = 0
            scan.phase = "scanning"
            scan.heartbeat_at = models.utcnow()
            scan.log = _tail(logs)
            models.db.session.commit()
            logs.append("Scan started: root=%s trigger=%s candidates=%d" % (root, trigger, total))
            log.info("scan %s: root=%s trigger=%s candidates=%d", scan_id, root, trigger, total)

            counts = {"added": 0, "updated": 0, "missing": 0, "removed": 0, "unchanged": 0}
            seen_ids = set()
            processed = 0
            try:
                grace = int(flat.get("scan.missing_grace_seconds", 3600) or 0)
            except (TypeError, ValueError):
                grace = 3600

            for dirpath, name, full, size, mtime_ns in candidates:
                self._check_control(scan_id)
                flat_now = settings.get_flat()
                if not library.has_root_marker(root) and flat_now.get("scan.require_root_marker", True) and trigger == "auto":
                    raise RuntimeError("managed-root marker disappeared during scan; aborting without pruning")
                blocked, reason, _snap = self._blocked(flat_now)
                if blocked:
                    flat_now = self._pause_until_allowed(scan_id, reason, logs)
                existing = models.RTSP.query.filter_by(path=dirpath, file=name).first()
                if existing is not None:
                    seen_ids.add(existing.id)
                    recovered = existing.missing_since is not None
                    if recovered:
                        existing.missing_since = None
                    fp_known = existing.file_size is not None and existing.mtime_ns is not None
                    if fp_known and existing.file_size == size and existing.mtime_ns == mtime_ns:
                        if recovered:
                            models.db.session.commit()
                            logs.append("RECOVERED %s" % full)
                        counts["unchanged"] += 1
                    elif not fp_known and existing.info and existing.thumbnail and os.path.isfile(_thumb_path(existing.thumbnail)):
                        existing.file_size = size
                        existing.mtime_ns = mtime_ns
                        models.db.session.commit()
                        counts["unchanged"] += 1
                    else:
                        md5, info, thumbnail, _warnings = ingest.analyze_video(
                            full, flat_now, pace=lambda: self._pace_probe(scan_id, flat_now), logs=logs, md5_fn=_md5_file)
                        old_thumb = existing.thumbnail
                        existing.md5 = md5
                        existing.info = info
                        existing.thumbnail = thumbnail
                        existing.file_size = size
                        existing.mtime_ns = mtime_ns
                        existing.missing_since = None
                        existing.updated_at = models.utcnow()
                        models.db.session.commit()
                        if old_thumb and old_thumb != thumbnail:
                            _drop_thumbnail(old_thumb)
                        counts["updated"] += 1
                        logs.append("UPDATED %s" % full)
                        log.info("scan %s: updated %s", scan_id, full)
                else:
                    md5, info, thumbnail, _warnings = ingest.analyze_video(
                        full, flat_now, pace=lambda: self._pace_probe(scan_id, flat_now), logs=logs, md5_fn=_md5_file)
                    row = models.RTSP(
                        md5=md5, rtsp="", file=name, path=dirpath, ff_conf="", thumbnail=thumbnail,
                        tags="", info=info, comments="", status=None, scan_id=scan_id,
                        assignment_state="pending", instance_id=None,
                        file_size=size, mtime_ns=mtime_ns,
                    )
                    models.db.session.add(row)
                    models.db.session.commit()
                    seen_ids.add(row.id)
                    counts["added"] += 1
                    logs.append("ADDED %s (id=%s)" % (full, row.id))
                    log.info("scan %s: added %s id=%s", scan_id, full, row.id)

                processed += 1
                fresh = self._reload(scan_id)
                if fresh is not None:
                    fresh.processed_files = processed
                    fresh.percentage = min(95, int(95 * processed / max(total, 1)))
                    fresh.phase = "scanning"
                    fresh.added_count = counts["added"]
                    fresh.updated_count = counts["updated"]
                    fresh.unchanged_count = counts["unchanged"]
                    fresh.missing_count = counts["missing"]
                    fresh.removed_count = counts["removed"]
                    fresh.heartbeat_at = models.utcnow()
                    fresh.log = _tail(logs)
                    models.db.session.commit()
                yield_ms = int(flat_now.get("governance.scan_yield_ms", 0) or 0)
                if yield_ms > 0 and self.stop_event.wait(yield_ms / 1000.0):
                    raise _Shutdown()

            # ---- reconcile missing files under the current root ----
            # Never interpret a vanished mount as mass deletion: the marker must
            # still be present (when the marker guard is enabled) right before
            # any missing/removal reconciliation.
            if flat.get("scan.require_root_marker", True) and not library.has_root_marker(root):
                raise RuntimeError("managed-root marker disappeared during scan; aborting without pruning")
            now_utc = models.utcnow()
            removed_logs = 0
            reconcile_beat = time.monotonic()
            rows = models.RTSP.query.all()
            for row in rows:
                if time.monotonic() - reconcile_beat >= 1.0:
                    _touch_heartbeat(scan_id)
                    reconcile_beat = time.monotonic()
                if row.id in seen_ids or row.status == -1:
                    continue
                if not row.path or not library.is_within(root, row.path):
                    continue
                full = os.path.join(row.path or "", row.file or "")
                if os.path.isfile(full):
                    continue
                if grace <= 0:
                    old_thumb = row.thumbnail
                    models.db.session.delete(row)
                    models.db.session.commit()
                    _drop_thumbnail(old_thumb)
                    counts["removed"] += 1
                    removed_logs += 1
                    continue
                if row.missing_since is None:
                    row.missing_since = now_utc
                    models.db.session.commit()
                    counts["missing"] += 1
                    logs.append("MISSING %s (grace %ss)" % (full, grace))
                    log.warning("scan %s: missing %s (grace %ss)", scan_id, full, grace)
                else:
                    age = (now_utc - row.missing_since).total_seconds()
                    if age >= grace:
                        old_thumb = row.thumbnail
                        models.db.session.delete(row)
                        models.db.session.commit()
                        _drop_thumbnail(old_thumb)
                        counts["removed"] += 1
                        removed_logs += 1
                    else:
                        counts["missing"] += 1
            if removed_logs:
                logs.append("Removed %d missing-file record(s)" % removed_logs)

            scan = self._reload(scan_id)
            if scan is not None:
                scan.added_count = counts["added"]
                scan.updated_count = counts["updated"]
                scan.unchanged_count = counts["unchanged"]
                scan.missing_count = counts["missing"]
                scan.removed_count = counts["removed"]
                models.db.session.commit()
            self._check_control(scan_id)
            self._finish(scan_id, "success", 1, logs, percentage=100, counts=counts)
        except _Cancelled:
            logs.append("Scan cancelled by request")
            self._finish(scan_id, "stopped", 2, logs)
        except _Shutdown:
            log.info("scan %s: agent stopping; leaving scan queued", scan_id)
            try:
                fresh = self._reload(scan_id)
                if fresh is not None and fresh.state in ("running", "paused"):
                    fresh.state = "queued"
                    fresh.paused_reason = "agent stopping"
                    fresh.log = _tail(logs)
                    models.db.session.commit()
            except Exception:
                models.db.session.rollback()
        except Exception as exc:
            log.exception("scan %s failed", scan_id)
            logs.append("ERROR: %s" % exc)
            try:
                models.db.session.rollback()
                self._finish(scan_id, "failed", -1, logs, error=str(exc))
            except Exception:
                log.exception("could not mark scan failed")
        finally:
            self._running_scan_id = None
            self._probe_next_at = 0.0

    def _finish(self, scan_id, state, status, logs, percentage=None, error=None, counts=None):
        models.db.session.rollback()
        models.db.session.expire_all()
        scan = models.db.session.get(models.Scan, scan_id)
        if scan is None:
            return
        scan.state = state
        scan.status = status
        if percentage is not None:
            scan.percentage = percentage
        elif state == "success":
            scan.percentage = 100
        scan.finished_at = models.utcnow()
        scan.paused_reason = ""
        if error:
            scan.error = str(error)[:2000]
        if counts:
            scan.added_count = int(counts.get("added", 0))
            scan.updated_count = int(counts.get("updated", 0))
            scan.missing_count = int(counts.get("missing", 0))
            scan.removed_count = int(counts.get("removed", 0))
            scan.unchanged_count = int(counts.get("unchanged", 0))
        scan.log = _tail(logs)
        models.db.session.commit()
