"""Round-2 tests for the supervised scan/upload worker child process.

Covers:
  * Scan.heartbeat_at + schema upgrade + Read-only in-process heartbeat exposure
    is covered in test_scan_phase2.py;
  * agent watchdog decisions (_find_stalled_work / _mark_stalled_work /
    _supervise_scan_worker) using a real long-running fake child process;
  * child-exit requeue + restart backoff, graceful stop requeue;
  * real `python -m vms.agent` subprocesses: scan worker starts with the agent,
    --no-scan / --once start no worker, crash restart, graceful shutdown requeue,
    and the real watchdog killing a stalled scan / stalled upload-ingestion
    worker (oldest heartbeat, fake slow ffprobe) and restarting it.

No MediaMTX engine is needed here: tests never create EngineInstance rows and
the agent runs with --no-governance.  Fake ffprobe/ffmpeg scripts are used where
a scan actually probes files.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import types
from contextlib import contextmanager
from datetime import timedelta

import psutil
import pytest

from helpers import (
    audit_rows,
    configure_scan,
    make_scan,
    scan_dict,
    write_exec,
)
from vms import config, models
from vms.agent import Agent

REPO_ROOT = str(config.BASE_DIR)
FAKE_CHILD = "import time; time.sleep(120)"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _agent(app, **kwargs):
    kwargs.setdefault("keep_running", True)
    kwargs.setdefault("enable_scan", False)
    kwargs.setdefault("enable_governance", False)
    return Agent(app, **kwargs)


def _spawn_fake_child(script=FAKE_CHILD):
    return subprocess.Popen(
        [sys.executable, "-c", script], start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _reap(proc):
    """Make sure a fake child used by a unit test is gone even on failure."""
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _procs_matching(*needles):
    """Processes whose joined command line contains all needles (excluding self)."""
    me = os.getpid()
    found = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            if proc.info["pid"] == me:
                continue
            joined = " ".join(proc.info.get("cmdline") or [])
            if joined and all(n in joined for n in needles):
                found.append((proc.info["pid"], joined))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found


def _scan_workers(data_dir):
    """Real vms.scan_worker processes whose --data-dir is this test's data dir."""
    return _procs_matching("vms.scan_worker", str(data_dir))


def _wait_for(predicate, timeout=15.0, interval=0.05):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    return last


def _wait_until(predicate, timeout=15.0, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def _wait_worker(data_dir, exclude_pid=None, timeout=20.0):
    def find():
        for pid, cmdline in _scan_workers(data_dir):
            if pid != exclude_pid:
                return (pid, cmdline)
        return None

    return _wait_for(find, timeout=timeout, interval=0.1)


def _kill_pid(pid):
    try:
        psutil.Process(pid).kill()
    except psutil.Error:
        pass


class _AgentProc:
    """A real `python -m vms.agent` subprocess on the shared test env."""

    def __init__(self, data_dir, args=("--no-governance",), env_extra=None):
        self.data_dir = data_dir
        self.args = list(args)
        self.env_extra = dict(env_extra or {})
        self.proc = None
        self.log_path = data_dir / "logs" / "agent-test.log"
        self._log = None

    def start(self):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "ab")
        env = os.environ.copy()
        env.update(self.env_extra)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "vms.agent", *self.args],
            cwd=REPO_ROOT, env=env, stdin=subprocess.DEVNULL,
            stdout=self._log, stderr=subprocess.STDOUT, start_new_session=True,
        )
        return self.proc

    def stop(self, timeout=25.0):
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def log_tail(self, limit=4000):
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        try:
            agent_log = (self.data_dir / "logs" / "agent.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            agent_log = ""
        return (text + "\n--- agent.log ---\n" + agent_log)[-limit:]


def _reap_workers(data_dir, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline and _scan_workers(data_dir):
        time.sleep(0.1)
    for pid, _cmdline in _scan_workers(data_dir):
        _kill_pid(pid)


@contextmanager
def _agent_running(data_dir, args=("--no-governance",), env_extra=None):
    agent_proc = _AgentProc(data_dir, args=args, env_extra=env_extra)
    agent_proc.start()
    try:
        yield agent_proc
    finally:
        agent_proc.stop()
        _reap_workers(data_dir)


def _agent_logged_start(data_dir, timeout=15.0):
    def started():
        try:
            text = (data_dir / "logs" / "agent.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        return "SeaStar agent starting" in text

    return _wait_until(started, timeout=timeout, interval=0.1)


# ===========================================================================
# Config / schema / model
# ===========================================================================
def test_scan_stall_timeout_env_and_constructor(app, monkeypatch):
    monkeypatch.delenv("SEASTART_SCAN_STALL_TIMEOUT", raising=False)
    assert config.scan_stall_timeout() == 600.0
    monkeypatch.setenv("SEASTART_SCAN_STALL_TIMEOUT", "12.5")
    assert config.scan_stall_timeout() == 12.5
    monkeypatch.setenv("SEASTART_SCAN_STALL_TIMEOUT", "0")
    assert config.scan_stall_timeout() == 0.0
    monkeypatch.setenv("SEASTART_SCAN_STALL_TIMEOUT", "-5")
    assert config.scan_stall_timeout() == 0.0
    monkeypatch.setenv("SEASTART_SCAN_STALL_TIMEOUT", "not-a-number")
    assert config.scan_stall_timeout() == 600.0
    # explicit constructor argument wins over the environment; 0 is preserved
    monkeypatch.setenv("SEASTART_SCAN_STALL_TIMEOUT", "42")
    assert _agent(app, scan_stall_timeout=None).scan_stall_timeout == 42.0
    assert _agent(app, scan_stall_timeout=3.5).scan_stall_timeout == 3.5
    assert _agent(app, scan_stall_timeout=0).scan_stall_timeout == 0.0


def test_scan_heartbeat_schema_upgrade_and_model(app):
    from vms import schema

    assert ("heartbeat_at", "DATETIME") in schema._COLUMN_UPGRADES["scan"]
    with models.db.session_context():
        cols = {row[1] for row in models.db.session.execute(
            models.db.text('PRAGMA table_info("scan")')).fetchall()}
        assert "heartbeat_at" in cols
        row = models.Scan(state="queued", trigger="manual")
        models.db.session.add(row)
        models.db.session.commit()
        assert row.heartbeat_at is None
        assert row.to_dict()["heartbeat_at"] is None
        row.heartbeat_at = models.utcnow()
        models.db.session.commit()
        exposed = row.to_dict()["heartbeat_at"]
        assert exposed.endswith("Z")


# ===========================================================================
# Watchdog decision logic (unit; real fake child process)
# ===========================================================================
def test_find_stalled_work_scan_and_upload(app):
    agent = _agent(app, scan_stall_timeout=10)
    with models.db.session_context():
        assert agent._find_stalled_work() is None
        old = models.utcnow() - timedelta(seconds=30)
        fresh = models.utcnow()
        scan = models.Scan(state="running", trigger="manual", heartbeat_at=old,
                           started_at=old, created_at=old)
        models.db.session.add(scan)
        models.db.session.commit()
        sid = scan.id
        stalled = agent._find_stalled_work()
        assert stalled is not None and stalled[0] == "scan" and stalled[1] == sid
        assert "scan id=%s" % sid in stalled[2] and "10.0s" in stalled[2]

        # fresh heartbeat: not stalled
        scan.heartbeat_at = fresh
        models.db.session.commit()
        assert agent._find_stalled_work() is None

        # no heartbeat yet: falls back to started_at (old) -> stalled
        scan.heartbeat_at = None
        scan.started_at = old
        models.db.session.commit()
        stalled = agent._find_stalled_work()
        assert stalled is not None and stalled[0] == "scan" and stalled[1] == sid

        # all beats fresh -> not stalled
        scan.heartbeat_at = fresh
        scan.started_at = fresh
        scan.created_at = fresh
        models.db.session.commit()
        assert agent._find_stalled_work() is None

        # stalled upload ingestion (no running scan)
        up = models.UploadSession(
            id="u" * 32, filename="stall.mp4", target_name="stall.mp4", size=1, offset=1,
            chunk_size=4194304, state="ingesting", error="", video_id=None,
            created_at=old, updated_at=old,
        )
        models.db.session.add(up)
        models.db.session.commit()
        stalled = agent._find_stalled_work()
        assert stalled is not None and stalled[0] == "upload" and stalled[1] == "u" * 32
        assert "upload id=%s" % ("u" * 32) in stalled[2]

        # fresh updated_at -> not stalled
        up.updated_at = fresh
        models.db.session.commit()
        assert agent._find_stalled_work() is None

        # watchdog disabled (timeout 0) never reports stalled work
        old_up = models.UploadSession(
            id="q" * 32, filename="q.mp4", target_name="q.mp4", size=1, offset=1,
            chunk_size=4194304, state="ingesting", error="", video_id=None,
            created_at=old, updated_at=old,
        )
        models.db.session.add(old_up)
        scan.state = "running"
        scan.heartbeat_at = old
        models.db.session.commit()
        assert _agent(app, scan_stall_timeout=0)._find_stalled_work() is None

        # non-running / non-ingesting rows are ignored
        scan.state = "queued"
        old_up.state = "queued"
        models.db.session.commit()
        assert _agent(app, scan_stall_timeout=10)._find_stalled_work() is None


def test_mark_stalled_work_scan_and_upload(app):
    agent = _agent(app, scan_stall_timeout=7)
    with models.db.session_context():
        old = models.utcnow() - timedelta(seconds=30)
        scan = models.Scan(state="running", trigger="manual", log="Scan started", heartbeat_at=old)
        models.db.session.add(scan)
        models.db.session.commit()
        sid = scan.id
        up = models.UploadSession(
            id="v" * 32, filename="v.mp4", target_name="v.mp4", size=1, offset=1,
            chunk_size=4194304, state="ingesting", error="", video_id=None,
            created_at=old, updated_at=old,
        )
        models.db.session.add(up)
        models.db.session.commit()
        done_scan = models.Scan(state="success", status=1, error="", trigger="manual")
        models.db.session.add(done_scan)
        models.db.session.commit()
        done_sid = done_scan.id

    agent._mark_stalled_work("scan", sid, "scan id=%s (no progress for >7s)" % sid)
    agent._mark_stalled_work("upload", "v" * 32, "upload id=%s (no progress for >7s)" % ("v" * 32))
    # second call on already-failed rows is a no-op
    agent._mark_stalled_work("scan", sid, "again")

    with models.db.session_context():
        models.db.session.expire_all()
        row = models.db.session.get(models.Scan, sid)
        assert row.state == "failed" and row.status == -1
        assert row.finished_at is not None and row.paused_reason == ""
        assert row.error.startswith("scan worker stalled: no progress for more than 7.0s")
        assert "killed and restarted" in row.error
        assert "ERROR: " + row.error in row.log
        up_row = models.db.session.get(models.UploadSession, "v" * 32)
        assert up_row.state == "failed" and up_row.video_id is None
        assert up_row.error.startswith("upload ingestion stalled: no progress for more than 7.0s")
        assert "worker killed and restarted" in up_row.error
        # terminal rows are not touched
        done = models.db.session.get(models.Scan, done_sid)
        assert done.state == "success" and done.status == 1 and (done.error or "") == ""

    scan_audit = audit_rows(app, "scan.stalled")
    assert scan_audit and scan_audit[-1]["target"] == str(sid)
    assert scan_audit[-1]["actor"] == "agent" and scan_audit[-1]["result"] == "failed"
    up_audit = audit_rows(app, "upload.ingest_failed")
    assert up_audit and up_audit[-1]["target"] == "v" * 32
    assert up_audit[-1]["actor"] == "agent" and up_audit[-1]["result"] == "failed"


def test_supervise_kills_stalled_scan_child_and_restarts_after_backoff(app, monkeypatch):
    agent = _agent(app, enable_scan=True, scan_stall_timeout=10)
    spawned = []
    monkeypatch.setattr(agent, "_spawn_scan_worker", lambda now=None: spawned.append(now) or None)
    child = _spawn_fake_child()
    try:
        agent._scan_proc = child
        agent._scan_started_at = time.time()
        with models.db.session_context():
            old = models.utcnow() - timedelta(seconds=60)
            scan = models.Scan(state="running", trigger="manual", heartbeat_at=old,
                               started_at=old, created_at=old)
            models.db.session.add(scan)
            models.db.session.commit()
            sid = scan.id
        now = time.time()
        agent._supervise_scan_worker(now=now)
        # the stalled child was SIGKILLed, the scan marked failed, restart in 2s
        assert child.poll() is not None, "stalled scan worker child should be killed"
        assert agent._scan_proc is None
        assert agent._scan_backoff == 1.0
        assert agent._scan_restart_at == pytest.approx(now + 2.0, abs=1e-6)
        with models.db.session_context():
            models.db.session.expire_all()
            row = models.db.session.get(models.Scan, sid)
            assert row.state == "failed" and row.status == -1
            assert row.error.startswith("scan worker stalled: no progress for more than 10.0s")
            assert row.finished_at is not None
        assert audit_rows(app, "scan.stalled")[-1]["target"] == str(sid)
        # not restarted before the 2s delay; restart is attempted after it
        agent._supervise_scan_worker(now=now + 0.5)
        assert spawned == []
        agent._supervise_scan_worker(now=now + 2.1)
        assert spawned == [now + 2.1]
    finally:
        _reap(child)


def test_supervise_kills_stalled_upload_ingestion_child(app, monkeypatch):
    agent = _agent(app, enable_scan=True, scan_stall_timeout=10)
    spawned = []
    monkeypatch.setattr(agent, "_spawn_scan_worker", lambda now=None: spawned.append(now) or None)
    child = _spawn_fake_child()
    try:
        agent._scan_proc = child
        agent._scan_started_at = time.time()
        with models.db.session_context():
            old = models.utcnow() - timedelta(seconds=60)
            up = models.UploadSession(
                id="s" * 32, filename="stall.mp4", target_name="stall.mp4", size=1, offset=1,
                chunk_size=4194304, state="ingesting", error="", video_id=None,
                created_at=old, updated_at=old,
            )
            models.db.session.add(up)
            models.db.session.commit()
            # a queued scan must NOT be mistaken for stalled work
            models.db.session.add(models.Scan(state="queued", trigger="manual"))
            models.db.session.commit()
        now = time.time()
        agent._supervise_scan_worker(now=now)
        assert child.poll() is not None, "stalled upload-ingestion worker should be killed"
        assert agent._scan_proc is None
        assert agent._scan_restart_at == pytest.approx(now + 2.0, abs=1e-6)
        with models.db.session_context():
            models.db.session.expire_all()
            row = models.db.session.get(models.UploadSession, "s" * 32)
            assert row.state == "failed" and row.video_id is None
            assert row.error.startswith("upload ingestion stalled: no progress for more than 10.0s")
            assert models.db.session.get(models.Scan, 1).state == "queued"
        assert audit_rows(app, "upload.ingest_failed")[-1]["target"] == "s" * 32
        assert spawned == []
    finally:
        _reap(child)


def test_supervise_requeues_on_child_exit_and_backs_off(app, monkeypatch):
    agent = _agent(app, enable_scan=True, scan_stall_timeout=10)
    spawned = []
    monkeypatch.setattr(agent, "_spawn_scan_worker", lambda now=None: spawned.append(now) or None)
    with models.db.session_context():
        scan = models.Scan(state="running", trigger="manual")
        models.db.session.add(scan)
        models.db.session.add(models.UploadSession(
            id="r" * 32, filename="r.mp4", target_name="r.mp4", size=1, offset=1,
            chunk_size=4194304, state="ingesting", error="", video_id=None,
        ))
        models.db.session.commit()
        sid = scan.id

    # child that exited quickly (lived < 15s): backoff doubles 1 -> 2
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    agent._scan_proc = child
    agent._scan_started_at = time.time() - 2.0
    now = time.time()
    agent._supervise_scan_worker(now=now)
    assert agent._scan_proc is None
    assert agent._scan_backoff == 2.0
    assert agent._scan_restart_at == pytest.approx(now + 2.0, abs=1e-6)
    # interrupted work was requeued for the fresh worker
    with models.db.session_context():
        models.db.session.expire_all()
        assert models.db.session.get(models.Scan, sid).state == "queued"
        assert models.db.session.get(models.Scan, sid).paused_reason == "scan worker exited unexpectedly"
        up = models.db.session.get(models.UploadSession, "r" * 32)
        assert up.state == "queued" and up.error == ""
    assert spawned == []
    agent._supervise_scan_worker(now=now + 1.0)
    assert spawned == []
    agent._supervise_scan_worker(now=now + 2.01)
    assert spawned == [now + 2.01]

    # stable child (lived >= 15s): backoff resets to 1s
    stable = subprocess.Popen([sys.executable, "-c", "pass"])
    stable.wait()
    agent._scan_proc = stable
    agent._scan_started_at = now - 20.0
    agent._scan_backoff = 8.0
    agent._supervise_scan_worker(now=now)
    assert agent._scan_backoff == 1.0
    assert agent._scan_restart_at == pytest.approx(now + 1.0, abs=1e-6)
    assert agent._scan_proc is None


def test_graceful_stop_requeues_running_scan_and_ingesting_upload(app):
    agent = _agent(app, enable_scan=True, scan_stall_timeout=10)
    child = _spawn_fake_child()
    try:
        agent._scan_proc = child
        agent._scan_started_at = time.time()
        with models.db.session_context():
            scan = models.Scan(state="running", trigger="manual")
            models.db.session.add(scan)
            models.db.session.add(models.UploadSession(
                id="g" * 32, filename="g.mp4", target_name="g.mp4", size=1, offset=1,
                chunk_size=4194304, state="ingesting", error="", video_id=None,
            ))
            models.db.session.commit()
            sid = scan.id
        agent._stop_scan_worker("agent stopping")
        assert child.poll() is not None, "graceful stop should terminate the child"
        assert agent._scan_proc is None
        with models.db.session_context():
            models.db.session.expire_all()
            row = models.db.session.get(models.Scan, sid)
            assert row.state == "queued" and row.paused_reason == "agent stopping"
            up = models.db.session.get(models.UploadSession, "g" * 32)
            assert up.state == "queued" and up.error == ""
    finally:
        _reap(child)


# ===========================================================================
# Real `python -m vms.agent` subprocesses
# ===========================================================================
def test_real_agent_starts_and_stops_scan_worker(app, data_dir):
    with _agent_running(data_dir) as ap:
        workers = _wait_worker(data_dir, timeout=20.0)
        assert workers, "scan worker child did not start:\n" + ap.log_tail()
        pid, cmdline = workers
        assert "vms.scan_worker" in cmdline
        assert "--data-dir" in cmdline and str(data_dir) in cmdline
        worker_log = data_dir / "logs" / "scan_worker.log"
        assert _wait_until(
            lambda: worker_log.is_file() and "scan worker starting" in worker_log.read_text(encoding="utf-8", errors="replace"),
            timeout=15.0,
        ), "scan_worker.log missing startup line:\n" + ap.log_tail()
        assert ap.proc.poll() is None
    # after graceful agent shutdown the worker must be gone
    assert ap.proc.poll() is not None
    assert _scan_workers(data_dir) == []


def test_real_agent_no_scan_and_once_start_no_worker(app, data_dir):
    # --no-scan: agent runs but never spawns the scan worker
    with _agent_running(data_dir, args=("--no-governance", "--no-scan")) as ap:
        assert _agent_logged_start(data_dir), "agent did not start:\n" + ap.log_tail()
        time.sleep(1.5)
        assert _scan_workers(data_dir) == []
        assert not (data_dir / "logs" / "scan_worker.log").exists()
        assert ap.proc.poll() is None
    assert _scan_workers(data_dir) == []

    # --once: runs one reconcile and exits without starting a worker
    env = os.environ.copy()
    env.pop("SEASTART_SCAN_STALL_TIMEOUT", None)
    result = subprocess.run(
        [sys.executable, "-m", "vms.agent", "--once", "--no-governance"],
        cwd=REPO_ROOT, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60,
    )
    assert result.returncode == 0, result.stdout.decode("utf-8", "replace")[-2000:]
    assert _scan_workers(data_dir) == []
    assert not (data_dir / "logs" / "scan_worker.log").exists()


def test_real_agent_restarts_scan_worker_after_crash(app, data_dir):
    with _agent_running(data_dir) as ap:
        first = _wait_worker(data_dir, timeout=20.0)
        assert first, "scan worker child did not start:\n" + ap.log_tail()
        first_pid = first[0]
        _kill_pid(first_pid)                      # simulate the child crashing
        assert _wait_until(lambda: not any(pid == first_pid for pid, _ in _scan_workers(data_dir)), timeout=8.0)
        second = _wait_worker(data_dir, exclude_pid=first_pid, timeout=25.0)
        assert second, "agent did not restart the crashed scan worker:\n" + ap.log_tail()
        assert second[0] != first_pid
        assert ap.proc.poll() is None             # agent itself stayed alive
    assert _scan_workers(data_dir) == []


def _fake_tools(tmp_path, *, probe_sleep=0.0):
    """Fake ffprobe/ffmpeg executables; optionally sleep (for stall tests)."""
    probe_body = "#!/bin/sh\n"
    if probe_sleep:
        probe_body += "sleep %s\n" % probe_sleep
    probe_body += (
        "printf '%s' '{\"format\":{\"bit_rate\":\"1200000\"},\"streams\":[{\"codec_name\":\"h264\"}]}'\n"
    )
    thumb_body = (
        "#!/bin/sh\n"
        "for last; do :; done\n"
        "printf 'PNGDATA' > \"$last\"\n"
    )
    return (
        write_exec(tmp_path / "fake-ffprobe", probe_body),
        write_exec(tmp_path / "fake-ffmpeg", thumb_body),
    )


def test_real_agent_graceful_shutdown_requeues_running_scan(app, data_dir, video_root, tmp_path):
    probe, ffmpeg = _fake_tools(tmp_path, probe_sleep=1.2)
    env_extra = {"SEASTART_FFPROBE_BIN": probe, "SEASTART_FFMPEG_BIN": ffmpeg,
                 "SEASTART_SCAN_STALL_TIMEOUT": "15"}
    configure_scan(video_root)
    (video_root / "a.mp4").write_bytes(b"graceful-a")
    (video_root / "b.mp4").write_bytes(b"graceful-b")
    scan_id = make_scan(app, state="queued", trigger="manual")

    with _agent_running(data_dir, env_extra=env_extra) as ap:
        running = _wait_for(lambda: (scan_dict(app, scan_id) or {}).get("state") == "running", timeout=20.0, interval=0.05)
        assert running, "scan did not start:\n" + ap.log_tail()
        scan = scan_dict(app, scan_id)
        assert scan["heartbeat_at"] is not None
        worker = _wait_worker(data_dir, timeout=10.0)
        assert worker
        # SIGTERM the agent while the scan is mid-probe: child is stopped and
        # the interrupted scan is requeued (not failed)
        ap.stop()
        assert _scan_workers(data_dir) == []
    scan = scan_dict(app, scan_id)
    assert scan["state"] == "queued", scan
    assert scan["status"] is None
    assert scan["paused_reason"] in ("agent stopping", "scan worker exited unexpectedly")

    # a fresh agent picks the requeued scan up and completes it
    with _agent_running(data_dir, env_extra=env_extra) as ap:
        done = _wait_for(lambda: (scan_dict(app, scan_id) or {}).get("state") in ("success", "failed", "stopped"), timeout=30.0, interval=0.1)
        assert done, "requeued scan did not finish:\n" + ap.log_tail()
        scan = scan_dict(app, scan_id)
        assert scan["state"] == "success" and scan["status"] == 1, scan
        assert scan["total_files"] == 2 and scan["processed_files"] == 2
        assert scan["added_count"] >= 1 and scan["added_count"] <= 2
        with models.db.session_context():
            assert models.RTSP.query.count() == 2
    assert _scan_workers(data_dir) == []


def test_real_agent_watchdog_kills_stalled_scan_and_restarts(app, data_dir, video_root, tmp_path):
    probe, ffmpeg = _fake_tools(tmp_path, probe_sleep=30)
    env_extra = {"SEASTART_FFPROBE_BIN": probe, "SEASTART_FFMPEG_BIN": ffmpeg,
                 "SEASTART_SCAN_STALL_TIMEOUT": "2"}
    configure_scan(video_root)
    (video_root / "stall.mp4").write_bytes(b"stall-scan")
    scan_id = make_scan(app, state="queued", trigger="manual")

    with _agent_running(data_dir, env_extra=env_extra) as ap:
        first = _wait_worker(data_dir, timeout=20.0)
        assert first, "scan worker child did not start:\n" + ap.log_tail()
        first_pid = first[0]
        started = _wait_for(lambda: (scan_dict(app, scan_id) or {}).get("state") == "running", timeout=20.0, interval=0.05)
        assert started, "scan did not start:\n" + ap.log_tail()
        # the fake ffprobe sleeps 30s: no heartbeat progress -> watchdog kills the
        # worker, marks the scan failed and restarts the worker after ~2s
        failed = _wait_for(
            lambda: (scan_dict(app, scan_id) or {}).get("state") == "failed", timeout=25.0, interval=0.1,
        )
        assert failed, "stalled scan was not marked failed:\n" + ap.log_tail()
        scan = scan_dict(app, scan_id)
        assert scan["status"] == -1
        assert scan["error"].startswith("scan worker stalled: no progress for more than 2.0s"), scan["error"]
        assert scan["finished_at"] is not None and scan["heartbeat_at"] is not None
        stalled_audits = _wait_for(lambda: audit_rows(app, "scan.stalled") or None, timeout=5.0)
        assert stalled_audits and stalled_audits[-1]["target"] == str(scan_id)
        assert stalled_audits[-1]["result"] == "failed"
        assert _wait_until(lambda: not any(pid == first_pid for pid, _ in _scan_workers(data_dir)), timeout=8.0)
        second = _wait_worker(data_dir, exclude_pid=first_pid, timeout=25.0)
        assert second, "agent did not restart the stalled scan worker:\n" + ap.log_tail()
        assert second[0] != first_pid
    assert _scan_workers(data_dir) == []
    # the killed worker's slow ffprobe child must not linger either
    assert _wait_until(lambda: not _procs_matching(str(tmp_path), "fake-ffprobe"), timeout=8.0)


def test_real_agent_watchdog_fails_stalled_upload_ingestion(app, data_dir, video_root, tmp_path):
    probe, ffmpeg = _fake_tools(tmp_path, probe_sleep=30)
    env_extra = {"SEASTART_FFPROBE_BIN": probe, "SEASTART_FFMPEG_BIN": ffmpeg,
                 "SEASTART_SCAN_STALL_TIMEOUT": "2"}
    configure_scan(video_root)      # sets storage.video_root + no disk reserve
    target = video_root / "stall-upload.mp4"
    target.write_bytes(b"stall-upload-bytes")
    uid = "a" * 32
    with models.db.session_context():
        models.db.session.add(models.UploadSession(
            id=uid, filename="stall-upload.mp4", target_name="stall-upload.mp4",
            size=len(b"stall-upload-bytes"), offset=len(b"stall-upload-bytes"),
            chunk_size=4194304, state="queued", error="", video_id=None,
            created_by="admin",
        ))
        models.db.session.commit()

    with _agent_running(data_dir, env_extra=env_extra) as ap:
        first = _wait_worker(data_dir, timeout=20.0)
        assert first, "scan worker child did not start:\n" + ap.log_tail()
        first_pid = first[0]

        failed = _wait_for(
            lambda: (lambda r: r if r is not None and r.state == "failed" else None)(_upload_row(app, uid)),
            timeout=25.0, interval=0.1,
        )
        assert failed is not None, "stalled upload ingestion was not marked failed:\n" + ap.log_tail()
        assert failed.error.startswith("upload ingestion stalled: no progress for more than 2.0s"), failed.error
        assert failed.video_id is None
        audits = _wait_for(
            lambda: [a for a in audit_rows(app, "upload.ingest_failed") if a["target"] == uid] or None,
            timeout=5.0,
        )
        assert audits and audits[-1]["result"] == "failed"
        # no RTSP row was created for the stalled upload
        with models.db.session_context():
            assert models.RTSP.query.count() == 0
        assert _wait_until(lambda: not any(pid == first_pid for pid, _ in _scan_workers(data_dir)), timeout=8.0)
        second = _wait_worker(data_dir, exclude_pid=first_pid, timeout=25.0)
        assert second, "agent did not restart the scan worker after stalled ingestion:\n" + ap.log_tail()
        assert second[0] != first_pid
    assert _scan_workers(data_dir) == []
    assert _wait_until(lambda: not _procs_matching(str(tmp_path), "fake-ffprobe"), timeout=8.0)


def _upload_row(app, uid):
    with models.db.session_context():
        row = models.db.session.get(models.UploadSession, uid)
        if row is None:
            return None
        return types.SimpleNamespace(state=row.state, error=row.error or "", video_id=row.video_id)
