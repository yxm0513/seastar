"""DB-backed media scanner worker (runs in the agent process).

Replaces the old Celery/QueueOnce task + loose worker; scanning is serialized by
a single ScannerWorker thread and its state lives in the scan table.  Files are
added as pending RTSP rows; the lifecycle agent assigns them to a running
MediaMTX instance and only then writes an rtsp URL.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import signal
import subprocess
import threading
import time

from vms import config, library, models, settings
from vms.governance import fresh_admission, read_snapshot

log = logging.getLogger(__name__)

ACTIVE_STATES = ("queued", "running", "paused", "stopping")
TERMINAL_STATES = ("success", "failed", "stopped")
MAX_LOG_CHARS = 32768
PROBE_TIMEOUT = 20
THUMB_TIMEOUT = 30
POLL_SECONDS = 0.5


class _Cancelled(Exception):
    pass


class _Shutdown(Exception):
    pass


def _now():
    return time.time()


def _tail(lines, limit=MAX_LOG_CHARS):
    text = "\n".join(lines)
    if len(text) > limit:
        text = text[-limit:]
    return text


def _run_argv(argv, timeout, stop_event=None):
    """Run a child with an argv list, bounded timeout and process-group kill."""
    proc = subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out or b"", err or b""
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.kill()
        except OSError:
            pass
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out, err = b"", b""
        return -9, out, err


def _md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _human(err):
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    text = (err or "").strip().replace("\n", " | ")
    return text[-300:]


class ScannerWorker(threading.Thread):
    """Single background worker that executes queued scans serially."""

    def __init__(self, app, stop_event=None, poll_interval=POLL_SECONDS):
        super().__init__(name="seastar-scanner", daemon=True)
        self.app = app
        self.stop_event = stop_event or threading.Event()
        self.poll_interval = poll_interval
        self._probe_next_at = 0.0
        self._running_scan_id = None

    # -- thread loop --------------------------------------------------------
    def run(self):
        while not self.stop_event.is_set():
            handled = False
            with self.app.app_context():
                try:
                    scan = models.Scan.query.filter(models.Scan.state.in_(list(ACTIVE_STATES))).order_by(models.Scan.id.asc()).first()
                    if scan is not None:
                        handled = True
                        self._process(scan)
                except Exception:
                    log.exception("scanner cycle failed")
                    models.db.session.rollback()
                finally:
                    models.db.session.remove()
            if not handled and self.stop_event.wait(self.poll_interval):
                break
            if handled and self.stop_event.is_set():
                break

    # -- public helpers (tests/CLI) -----------------------------------------
    def scan_once(self, scan_id=None):
        """Run one queued/active scan inside the current app context. Returns bool."""
        scan = models.db.session.get(models.Scan, scan_id) if scan_id else (
            models.Scan.query.filter(models.Scan.state.in_(list(ACTIVE_STATES))).order_by(models.Scan.id.asc()).first()
        )
        if scan is None:
            return False
        self._process(scan)
        return True

    # -- control helpers ----------------------------------------------------
    def _reload(self, scan_id):
        models.db.session.expire_all()
        return models.db.session.get(models.Scan, scan_id)

    def _check_control(self, scan_id):
        """Raise _Cancelled/_Shutdown if requested; return fresh scan row."""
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
        """Throttle external ffprobe/ffmpeg invocations by probe budget setting."""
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
                # leave a resumable marker: queued so the next agent picks it up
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
                fresh.log = _tail(logs)
                models.db.session.commit()
                logs.append("RESUMED")
                return flat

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
            scan.state = "running"
            scan.phase = "walking"
            scan.status = None
            if scan.started_at is None:
                scan.started_at = models.utcnow()
            scan.error = ""
            scan.paused_reason = ""
            models.db.session.commit()

            if not root or not os.path.isdir(root) or not os.access(root, os.R_OK | os.X_OK):
                raise RuntimeError("video root is missing or unreadable: %s" % root)

            candidates = []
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
                        is_file = os.path.isfile(full)
                    except OSError:
                        is_file = False
                    if not is_file or os.path.islink(full):
                        continue
                    if not library.is_within(root, dirpath):
                        continue
                    candidates.append((dirpath, name, full))
            total = len(candidates)
            scan.total_files = total
            scan.processed_files = 0
            scan.phase = "scanning"
            scan.log = _tail(logs)
            models.db.session.commit()
            logs.append("Scan started: root=%s candidates=%d" % (root, total))
            log.info("scan %s: root=%s candidates=%d", scan_id, root, total)

            processed = 0
            for dirpath, name, full in candidates:
                self._check_control(scan_id)
                flat = settings.get_flat()
                blocked, reason, _snap = self._blocked(flat)
                if blocked:
                    flat = self._pause_until_allowed(scan_id, reason, logs)
                existing = models.RTSP.query.filter_by(path=dirpath, file=name).first()
                if existing is not None:
                    log.info("scan %s: already indexed %s", scan_id, full)
                    processed += 1
                    continue

                # md5 + optional duplicate reuse
                try:
                    md5 = _md5_file(full)
                except OSError as exc:
                    logs.append("SKIP (md5 failed) %s: %s" % (full, exc))
                    processed += 1
                    continue
                info = ""
                thumbnail = ""
                reuse = None
                for row in models.RTSP.query.filter_by(md5=md5).order_by(models.RTSP.id.asc()).all():
                    if row.info and row.thumbnail and os.path.isfile(os.path.join(str(config.THUMBNAIL_DIR), os.path.basename(row.thumbnail))):
                        reuse = row
                        break
                if reuse is not None:
                    info = reuse.info or ""
                    thumbnail = reuse.thumbnail or ""
                else:
                    self._pace_probe(scan_id, flat)
                    try:
                        rc, out, err = _run_argv(
                            [config.ffprobe_bin(), "-v", "error", "-print_format", "json",
                             "-show_format", "-show_streams", full],
                            timeout=PROBE_TIMEOUT, stop_event=self.stop_event,
                        )
                        if rc == 0 and out:
                            info = out.decode("utf-8", "replace")[:65536]
                        else:
                            logs.append("ffprobe failed for %s: rc=%s %s" % (full, rc, _human(err)))
                    except Exception as exc:
                        logs.append("ffprobe exception for %s: %s" % (full, exc))

                    thumb_name = "%s.png" % md5
                    thumb_path = os.path.join(str(config.THUMBNAIL_DIR), thumb_name)
                    if os.path.isfile(thumb_path):
                        thumbnail = thumb_name
                    else:
                        self._pace_probe(scan_id, flat)
                        try:
                            os.makedirs(str(config.THUMBNAIL_DIR), exist_ok=True)
                            rc, out, err = _run_argv(
                                [config.ffmpeg_bin(), "-nostdin", "-hide_banner", "-loglevel", "error",
                                 "-y", "-ss", "1", "-i", full, "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
                                 "-frames:v", "1", "-threads", "1", thumb_path],
                                timeout=THUMB_TIMEOUT, stop_event=self.stop_event,
                            )
                            if rc == 0 and os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0:
                                thumbnail = thumb_name
                            else:
                                # short files may not have a frame at 1s; retry at 0
                                rc2, out2, err2 = _run_argv(
                                    [config.ffmpeg_bin(), "-nostdin", "-hide_banner", "-loglevel", "error",
                                     "-y", "-ss", "0", "-i", full, "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
                                     "-frames:v", "1", "-threads", "1", thumb_path],
                                    timeout=THUMB_TIMEOUT, stop_event=self.stop_event,
                                )
                                if rc2 == 0 and os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0:
                                    thumbnail = thumb_name
                                else:
                                    logs.append("thumbnail failed for %s: rc=%s %s" % (full, rc, _human(err)))
                        except Exception as exc:
                            logs.append("thumbnail exception for %s: %s" % (full, exc))

                self._check_control(scan_id)
                row = models.RTSP(
                    md5=md5, rtsp="", file=name, path=dirpath, ff_conf="", thumbnail=thumbnail,
                    tags="", info=info, comments="", status=None, scan_id=scan_id,
                    assignment_state="pending", instance_id=None,
                )
                models.db.session.add(row)
                try:
                    models.db.session.commit()
                except Exception:
                    models.db.session.rollback()
                    raise
                processed += 1
                fresh = self._reload(scan_id)
                if fresh is not None:
                    fresh.processed_files = processed
                    fresh.percentage = min(95, int(95 * processed / max(total, 1)))
                    fresh.phase = "scanning"
                    fresh.log = _tail(logs)
                    models.db.session.commit()
                logs.append("ADDED %s (id=%s)" % (full, row.id))
                log.info("scan %s: added %s id=%s", scan_id, full, row.id)

                # prune missing rows under this root after finishing? done below
                yield_ms = int(flat.get("governance.scan_yield_ms", 0) or 0)
                if yield_ms > 0 and self.stop_event.wait(yield_ms / 1000.0):
                    raise _Shutdown()

            # prune rows whose files disappeared under the current root only
            pruned = 0
            try:
                rows = models.RTSP.query.all()
                for row in rows:
                    if not row.path or not library.is_within(root, row.path):
                        continue
                    full = os.path.join(row.path or "", row.file or "")
                    if not os.path.isfile(full):
                        models.db.session.delete(row)
                        pruned += 1
                if pruned:
                    models.db.session.commit()
            except Exception:
                models.db.session.rollback()
                log.exception("scan %s: prune failed", scan_id)
            if pruned:
                logs.append("Removed %d missing-file record(s)" % pruned)

            self._check_control(scan_id)
            self._finish(scan_id, "success", 1, logs, percentage=100)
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

    def _finish(self, scan_id, state, status, logs, percentage=None, error=None):
        models.db.session.rollback()
        models.db.session.expire_all()
        scan = models.db.session.get(models.Scan, scan_id)
        if scan is None:
            return
        scan.state = state
        scan.status = status
        if percentage is not None:
            scan.percentage = percentage
        elif state in ("success",):
            scan.percentage = 100
        scan.finished_at = models.utcnow()
        scan.paused_reason = ""
        if error:
            scan.error = str(error)[:2000]
        scan.log = _tail(logs)
        models.db.session.commit()
