"""End-to-end test: real agent + MediaMTX + FFmpeg + generated MP4.

Flow: install admin -> login -> settings -> start agent -> scan a generated
H.264/AAC file -> pending row -> instance assigned/running -> ffprobe the RTSP
URL -> thumbnail/video auth -> hot settings update -> stop/start instance ->
delete video (file moved to trash, path removed) -> stop agent, assert no
orphaned MediaMTX/FFmpeg processes.

Marked `e2e` (run with `make e2e`).  Skips with a clear message when ffmpeg,
ffprobe or a MediaMTX binary is unavailable.  Uses dedicated ports
(19100/19170) and a private temp data/video dir so it does not collide with a
running development instance.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import signal
import socket
import subprocess
import sys
import time

import psutil
import pytest
import yaml

from vms import config, library, models

pytestmark = pytest.mark.e2e

RTSP_PORT = 19100   # default only; each test picks free ports dynamically
STATUS_PORT = 19170
CLIP_NAME = "e2e clip.mp4"


def _is_free_port(port, host="0.0.0.0"):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _pick_ports():
    """Pick free RTSP/API port pairs in a high range.

    Randomised so concurrent test runs (or a UI fixture with its own agent) do
    not collide on fixed ports; the agent's own _free_port also requires the
    chosen ports to be genuinely free at start.
    """
    def find_pair(start, exclude=()):
        port = start
        for _ in range(2000):
            if port + 1 > 65000:
                break
            if (port not in exclude and port + 1 not in exclude
                    and _is_free_port(port) and _is_free_port(port + 1)):
                return port
            port += 1
        raise AssertionError("no free port pair found near %s" % start)

    base = random.randint(20000, 35000)
    rtsp = find_pair(base)
    status = find_pair(base + 1000, exclude=set(range(rtsp, rtsp + 2)))
    return rtsp, status
CLIP_SIZE = "320x240"


# ---------------------------------------------------------------------------
# Binary discovery
# ---------------------------------------------------------------------------
def _resolve_bin(env_name, default, fallback=None):
    value = os.environ.get(env_name) or default
    if os.path.sep in value:
        return value if os.path.isfile(value) and os.access(value, os.X_OK) else None
    found = shutil.which(value)
    if found:
        return found
    if fallback and os.path.isfile(fallback) and os.access(fallback, os.X_OK):
        return fallback
    return None


@pytest.fixture(scope="module")
def binaries():
    mediamtx = _resolve_bin("SEASTAR_MEDIAMTX_BIN", "mediamtx", str(Path(__file__).resolve().parents[1] / ".tools" / "mediamtx"))
    ffmpeg = _resolve_bin("SEASTAR_FFMPEG_BIN", "ffmpeg")
    ffprobe = _resolve_bin("SEASTAR_FFPROBE_BIN", "ffprobe")
    missing = [name for name, value in (("MediaMTX", mediamtx), ("ffmpeg", ffmpeg), ("ffprobe", ffprobe)) if not value]
    if missing:
        pytest.skip("e2e binaries missing: " + ", ".join(missing) + " (set SEASTAR_MEDIAMTX_BIN / SEASTAR_FFMPEG_BIN / SEASTAR_FFPROBE_BIN)")
    return {"mediamtx": mediamtx, "ffmpeg": ffmpeg, "ffprobe": ffprobe}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _wait(predicate, timeout=30.0, interval=0.25, what="condition"):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError("timed out after %.0fs waiting for %s (last=%r)" % (timeout, what, last))


def _get(client, admin, path):
    r = client.get(path, headers=admin["headers"])
    assert r.status_code == 200, (path, r.status_code, r.get_data(as_text=True)[:300])
    return r.get_json()


def _make_clip(ffmpeg, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=%s:rate=15:duration=3" % CLIP_SIZE,
        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "15",
        "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(dest),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        pytest.skip("ffmpeg timed out generating the test clip")
    if result.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        pytest.skip("ffmpeg cannot generate an H.264/AAC test clip: " + (result.stderr or "")[-300:])
    return dest


def _ffprobe(ffprobe, url, timeout=40):
    cmd = [
        ffprobe, "-v", "error", "-rtsp_transport", "tcp", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height", "-of", "json", url,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def _find_orphans(data_dir, video_root, extra_bins=()):
    """Processes still referencing this test's data/engine/video paths."""
    # Match only this test run's unique paths (fixture data_dir/video_root).
    # Do not use static clip-name markers: a concurrent pytest run can have its
    # own ffmpeg/thumbnail/publisher referencing the same clip filename, which
    # would make orphan detection flaky across parallel runs.
    markers = [
        str(data_dir / "engines"),
        str(data_dir),
        str(video_root),
    ]
    orphans = []
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "cmdline", "name"]):
        try:
            if proc.info["pid"] == me:
                continue
            cmdline = " ".join(proc.info.get("cmdline") or [])
            if not cmdline:
                continue
            if any(marker in cmdline for marker in markers):
                orphans.append((proc.info["pid"], proc.info.get("name"), cmdline[:200]))
            elif any(bin_path and cmdline.startswith(bin_path) for bin_path in extra_bins) and str(data_dir) in cmdline:
                orphans.append((proc.info["pid"], proc.info.get("name"), cmdline[:200]))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return orphans


def _scan_worker_procs(data_dir):
    """Real vms.scan_worker child processes started for this test's data dir."""
    me = os.getpid()
    found = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            if proc.info["pid"] == me:
                continue
            cmdline = " ".join(proc.info.get("cmdline") or [])
            if "vms.scan_worker" in cmdline and str(data_dir) in cmdline:
                found.append((proc.info["pid"], cmdline[:200]))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found


class AgentProcess:
    def __init__(self, data_dir, video_root, binaries):
        self.data_dir = data_dir
        self.video_root = video_root
        self.binaries = binaries
        self.proc = None
        self.log_path = data_dir / "logs" / "e2e-agent.log"
        self._log_file = None
        self.orphans = []

    def start(self):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_file = open(self.log_path, "ab")
        env = os.environ.copy()
        env.update({
            "PYTHONUNBUFFERED": "1",
            "SEASTAR_MEDIAMTX_BIN": self.binaries["mediamtx"],
            "SEASTAR_FFMPEG_BIN": self.binaries["ffmpeg"],
            "SEASTAR_FFPROBE_BIN": self.binaries["ffprobe"],
            "SEASTAR_LOG_DIR": str(self.data_dir / "logs"),
            "SEASTAR_ENGINE_CONF_DIR": str(self.data_dir / "engines"),
            "SEASTAR_THUMBNAIL_DIR": str(self.data_dir / "thumbnail"),
        })
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "vms.agent"],
            cwd=str(config.BASE_DIR),
            env=env,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        return self.proc

    def log_tail(self, limit=5000):
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return text[-limit:]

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
        if self._log_file is not None:
            try:
                self._log_file.close()
            except OSError:
                pass
            self._log_file = None
        # Children normally exit before the agent does; allow a short grace for
        # the last FFmpeg/MediaMTX teardown, then record and reap any survivors
        # so a failing test never leaks processes.
        deadline = time.time() + 5.0
        orphans = self._collect_orphans()
        while orphans and time.time() < deadline:
            time.sleep(0.2)
            orphans = self._collect_orphans()
        self.orphans = orphans
        for pid, _name, _cmdline in orphans:
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass

    def _collect_orphans(self):
        return _find_orphans(self.data_dir, self.video_root, (self.binaries["mediamtx"],))

    def assert_stopped(self, client=None, admin=None):
        assert self.proc is not None
        assert self.proc.poll() is not None, "agent did not exit on SIGTERM:\n" + self.log_tail()
        # orphans observed by stop() (before they were reaped) are a failure
        assert not self.orphans, "orphaned processes after agent SIGTERM: %r\n--- agent log ---\n%s" % (
            self.orphans, self.log_tail()
        )
        orphans = self._collect_orphans()
        for pid, _name, _cmdline in orphans:
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
        assert not orphans, "orphaned processes after agent SIGTERM: %r\n--- agent log ---\n%s" % (
            orphans, self.log_tail()
        )
        # the supervised scan worker child (cmdline contains --data-dir <DATA_DIR>)
        workers = _scan_worker_procs(self.data_dir)
        for pid, _cmdline in workers:
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
        assert not workers, "scan worker child still running after agent SIGTERM: %r\n--- agent log ---\n%s" % (
            workers, self.log_tail()
        )


def _configure(client, admin, video_root, rtsp_port=None, status_port=None, **extra):
    rtsp_port = RTSP_PORT if rtsp_port is None else rtsp_port
    status_port = STATUS_PORT if status_port is None else status_port
    values = {
        "network.public_ip": "127.0.0.1",
        "network.rtsp_port_start": rtsp_port,
        "network.status_port_start": status_port,
        "engines.max_instances": 2,
        "engines.max_streams_per_instance": 4,
        "engines.max_readers_per_stream": 4,
        "engines.max_active_streams": 2,
        "engines.drain_timeout_seconds": 3,
        "storage.video_root": str(video_root),
        # The test host may have little free disk space; the disk reserve is a
        # structural (always enforced) gate, so disable it for the fixture.
        "storage.min_free_gb": 0.0,
        "governance.mode": "observe",
        "governance.sample_interval_s": 2,
        "governance.sustain_s": 0,
    }
    values.update(extra)
    r = client.put("/settings", json={"values": values, "revision": 0}, headers=admin["headers"])
    assert r.status_code == 200, r.get_data(as_text=True)[:500]
    bundle = r.get_json()
    assert bundle["values"]["storage.video_root"] == str(video_root)
    assert bundle["revision"] == 1
    return bundle


def _wait_agent_online(client, admin, ctrl, timeout=30.0):
    def online():
        r = client.get("/engine-instances", headers=admin["headers"])
        if r.status_code != 200:
            return None
        body = r.get_json()
        return body if body.get("agent_online") else None
    try:
        return _wait(online, timeout=timeout, what="agent heartbeat")
    except AssertionError:
        raise AssertionError("agent did not come online. Log:\n" + ctrl.log_tail())


# ---------------------------------------------------------------------------
# The end-to-end test
# ---------------------------------------------------------------------------
def test_full_e2e_flow(client, app, admin, video_root, data_dir, binaries):
    global RTSP_PORT, STATUS_PORT
    RTSP_PORT, STATUS_PORT = _pick_ports()
    clip = _make_clip(binaries["ffmpeg"], video_root / CLIP_NAME)
    clip_bytes = clip.read_bytes()
    _configure(client, admin, video_root)

    ctrl = AgentProcess(data_dir, video_root, binaries)
    ctrl.start()
    try:
        # 1. agent is alive, publishing heartbeats, and has a supervised scan worker
        _wait_agent_online(client, admin, ctrl)
        workers = _wait(lambda: _scan_worker_procs(data_dir) or None, timeout=20, interval=0.2,
                        what="vms.scan_worker child process")
        assert workers, workers
        stats = _get(client, admin, "/stats")["data"]
        assert stats["agent_online"] is True

        # 2. start a scan via the API; the agent's scanner must discover the clip
        r = client.post("/scans/start", headers=admin["headers"])
        assert r.status_code == 202, r.get_data(as_text=True)[:300]
        scan_id = r.get_json()["data"]["id"]

        def scan_terminal():
            r = client.get("/scans/%d" % scan_id, headers=admin["headers"])
            if r.status_code != 200:
                return None
            scan = r.get_json()["data"]
            return scan if scan["state"] in ("success", "failed", "stopped") else None

        try:
            scan = _wait(scan_terminal, timeout=90, what="scan completion")
        except AssertionError:
            raise AssertionError("scan did not finish. Scan log:\n" + ctrl.log_tail())
        assert scan["state"] == "success", "scan failed: %r\n%s" % (scan, ctrl.log_tail())
        assert scan["status"] == 1
        assert scan["percentage"] == 100
        assert scan["processed_files"] >= 1
        assert scan["total_files"] >= 1
        assert scan["error"] == ""
        assert scan["finished_at"] is not None
        assert "e2e clip.mp4" in (scan.get("log") or "")
        assert client.get("/scans/active", headers=admin["headers"]).get_json()["data"] is None

        # 3. the record is created by the scanner and assigned by the agent
        def active_row():
            body = _get(client, admin, "/rtsps")
            for row in body["data"]:
                if row["file"] == CLIP_NAME and row["state"] == "active" and row["rtsp"]:
                    return row
            return None

        try:
            row = _wait(active_row, timeout=45, what="active RTSP row")
        except AssertionError:
            rows = _get(client, admin, "/rtsps")["data"]
            raise AssertionError("row was not assigned/activated: %r\n%s" % (rows, ctrl.log_tail()))
        vid = row["id"]
        inst_id = row["instance_id"]
        assert inst_id is not None
        assert row["assignment_state"] == "active"
        assert row["ff_conf"] == "%d.yml" % RTSP_PORT
        assert row["rtsp"] == "rtsp://127.0.0.1:%d/%d" % (RTSP_PORT, vid)
        assert row["path"] == str(video_root)
        assert row["thumbnail"], "scanner did not generate a thumbnail"
        assert (config.THUMBNAIL_DIR / row["thumbnail"]).is_file()
        assert row["md5"], "scanner did not compute an md5"

        # 4. the instance is running and healthy
        def running_instance():
            body = _get(client, admin, "/engine-instances")
            for item in body["items"]:
                if item["id"] == inst_id:
                    return item if item["state"] == "running" else None
            return None

        try:
            inst = _wait(running_instance, timeout=45, what="running MediaMTX instance")
        except AssertionError:
            raise AssertionError("instance never reached running:\n" + ctrl.log_tail())
        assert inst["port"] == RTSP_PORT
        assert inst["api_port"] == STATUS_PORT
        assert inst["streams"] >= 1
        assert inst["pid"] and psutil.pid_exists(inst["pid"]), inst
        main = _get(client, admin, "/stats")["data"]
        assert main["engines_live"] == 1
        assert main["rtsp"] == 1
        assert main["agent_online"] is True
        assert main["level"] in ("ok", "warning", "critical")
        # observe mode: despite a possibly full host disk, nothing is blocked
        assert main["admission"]["block_starts"] is False
        assert main["admission"]["block_scans"] is False

        # 5. ffprobe the generated RTSP URL (on-demand FFmpeg publisher)
        def probe_ok():
            if not _port_open(RTSP_PORT):
                return None
            try:
                result = _ffprobe(binaries["ffprobe"], row["rtsp"])
            except subprocess.TimeoutExpired:
                return None
            if result.returncode != 0:
                return None
            try:
                streams = json.loads(result.stdout or "{}").get("streams") or []
            except ValueError:
                return None
            if not streams:
                return None
            stream = streams[0]
            if stream.get("codec_name") == "h264" and stream.get("width") == 320 and stream.get("height") == 240:
                return stream
            return None

        try:
            stream = _wait(probe_ok, timeout=45, interval=0.5, what="ffprobe of the RTSP URL")
        except AssertionError:
            result = _ffprobe(binaries["ffprobe"], row["rtsp"])
            raise AssertionError(
                "ffprobe never returned H.264 %s; last rc=%s stderr=%r\n--- agent log ---\n%s"
                % (CLIP_SIZE, result.returncode, result.stderr[-800:], ctrl.log_tail())
            )
        assert stream["codec_name"] == "h264"

        # 6. thumbnail/video media auth (header JWT and ?jwt=)
        thumb = row["thumbnail"]
        assert client.get("/thumbnail/" + thumb).status_code == 401
        r = client.get("/thumbnail/" + thumb, headers=admin["headers"])
        assert r.status_code == 200 and r.data.startswith(b"\x89PNG"), (r.status_code, r.headers.get("Content-Type"))
        r = client.get("/thumbnail/%s?jwt=%s" % (thumb, admin["token"]))
        assert r.status_code == 200 and r.data.startswith(b"\x89PNG")
        assert client.get("/video/%d" % vid).status_code == 401
        r = client.get("/video/%d" % vid, headers=admin["headers"])
        assert r.status_code == 200 and r.data == clip.read_bytes()
        r = client.get("/video/%d?jwt=%s" % (vid, admin["token"]))
        assert r.status_code == 200 and r.data == clip.read_bytes()

        # 7. settings change is hot: update a value and read it back
        r = client.put(
            "/settings",
            json={"values": {"engines.max_readers_per_stream": 6, "alerts.cpu_warn_pct": 75}, "revision": 1},
            headers=admin["headers"],
        )
        assert r.status_code == 200, r.get_data(as_text=True)[:400]
        assert r.get_json()["revision"] == 2
        assert _get(client, admin, "/settings")["values"]["engines.max_readers_per_stream"] == 6
        # agent keeps working after the settings change
        try:
            assert _wait(probe_ok, timeout=25, interval=0.5, what="ffprobe after settings update")
        except AssertionError:
            raise AssertionError("stream stopped working after settings update:\n" + ctrl.log_tail())

        # 8. stop the instance: MediaMTX exits, RTSP port closes
        r = client.post(
            "/engine-instances/actions",
            json={"action": "stop", "targets": [inst_id], "request_id": "e2e-stop-1"},
            headers=admin["headers"],
        )
        assert r.status_code == 202, r.get_data(as_text=True)[:400]
        assert r.get_json()["results"][0]["desired"] == "stopped"

        def stopped_instance():
            body = _get(client, admin, "/engine-instances")
            for item in body["items"]:
                if item["id"] == inst_id and item["state"] == "stopped":
                    return item
            return None

        try:
            _wait(stopped_instance, timeout=30, what="instance stopped")
        except AssertionError:
            raise AssertionError("instance did not stop:\n" + ctrl.log_tail())
        _wait(lambda: not _port_open(RTSP_PORT), timeout=15, interval=0.25, what="RTSP port closed")
        assert client.get("/scans/active", headers=admin["headers"]).get_json()["data"] is None

        # 9. start it again: same URL/path works without reassignment
        r = client.post(
            "/engine-instances/actions",
            json={"action": "start", "targets": [inst_id]},
            headers=admin["headers"],
        )
        assert r.status_code == 202, r.get_data(as_text=True)[:400]
        try:
            _wait(running_instance, timeout=30, what="instance running again")
            row_after = _get(client, admin, "/rtsp/%d" % vid)["data"]
            assert row_after["state"] == "active"
            assert row_after["rtsp"] == row["rtsp"]
            assert row_after["instance_id"] == inst_id
            assert _wait(probe_ok, timeout=30, interval=0.5, what="ffprobe after restart")
        except AssertionError:
            raise AssertionError("instance did not serve RTSP after restart:\n" + ctrl.log_tail())

        # 10. delete the video: file is moved to trash, path removed, instance idle
        # wait until readers/publishers are gone before deleting (drain semantics)
        def no_readers():
            body = _get(client, admin, "/engine-instances")
            for item in body["items"]:
                if item["id"] == inst_id:
                    return item if (item["readers"] == 0 and item["state"] == "running") else None
            return None

        _wait(no_readers, timeout=25, interval=0.5, what="idle instance before delete")
        r = client.delete("/rtsp/%d" % vid, headers=admin["headers"])
        assert r.status_code == 200, r.get_data(as_text=True)[:400]
        assert r.get_json()["data"] == {"id": vid, "deleted": True}
        assert client.get("/rtsp/%d" % vid, headers=admin["headers"]).status_code == 404
        assert not clip.exists()
        trash = video_root / "deleted"
        trash_files = sorted(os.listdir(trash))
        assert any(name.startswith("%d-" % vid) and name.endswith("-" + CLIP_NAME) for name in trash_files), trash_files
        moved = next(trash / name for name in trash_files if name.startswith("%d-" % vid))
        assert moved.read_bytes() == clip_bytes, "trash file content differs from the original media"

        # agent removes the path from the MediaMTX config and the instance becomes idle
        conf_path = data_dir / "engines" / ("%d.yml" % RTSP_PORT)

        def path_removed():
            if not conf_path.exists():
                return None
            try:
                conf_data = yaml.safe_load(conf_path.read_text(encoding="utf-8"))
            except Exception:
                return None
            paths = (conf_data or {}).get("paths") or {}
            if str(vid) in {str(key) for key in paths}:
                return None
            body = _get(client, admin, "/engine-instances")
            for item in body["items"]:
                if item["id"] == inst_id and item["streams"] == 0:
                    return item
            return None

        try:
            _wait(path_removed, timeout=30, interval=0.5, what="path removed from engine config after delete")
        except AssertionError:
            raise AssertionError("path/config not cleaned up after delete:\n" + ctrl.log_tail())
        # the removed path is no longer served
        def probe_fails():
            try:
                result = _ffprobe(binaries["ffprobe"], row["rtsp"], timeout=15)
            except subprocess.TimeoutExpired:
                return None
            return result if result.returncode != 0 else None

        try:
            _wait(probe_fails, timeout=25, interval=0.5, what="deleted RTSP path to stop working")
        except AssertionError:
            raise AssertionError("deleted path still served on RTSP:\n" + ctrl.log_tail())
    finally:
        ctrl.stop()

    # 11. agent shutdown must leave no MediaMTX/FFmpeg orphans or open RTSP port
    ctrl.assert_stopped()
    assert not _port_open(RTSP_PORT), "RTSP port still open after agent shutdown"
    orphans = _find_orphans(data_dir, video_root, (binaries["mediamtx"],))
    assert not orphans, orphans


# ---------------------------------------------------------------------------
# Phase 2: resumable upload -> ingest -> RTSP, auto-scan, sentinel guard,
# missing-file grace, logout revocation and self-service password
# ---------------------------------------------------------------------------
def _login(client, username, password):
    r = client.post("/login", json={"username": username, "password": password})
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True)[:300])
    return r.get_json()["data"]


def _start_api_scan(client, admin):
    r = client.post("/scans/start", headers=admin["headers"])
    assert r.status_code == 202, r.get_data(as_text=True)[:300]
    return r.get_json()["data"]["id"]


def _wait_api_scan(client, admin, scan_id, timeout=60.0, what="scan"):
    def terminal():
        r = client.get("/scans/%d" % scan_id, headers=admin["headers"])
        if r.status_code != 200:
            return None
        scan = r.get_json()["data"]
        return scan if scan["state"] in ("success", "failed", "stopped") else None

    return _wait(terminal, timeout=timeout, interval=0.5, what=what)


def test_phase2_e2e_upload_auto_scan_missing_grace_sentinel_auth(
    client, app, admin, video_root, data_dir, tmp_path, binaries
):
    rtsp_port, status_port = _pick_ports()
    # three small H.264/AAC clips: one uploaded, two written directly into the root
    upload_src = _make_clip(binaries["ffmpeg"], tmp_path / "upload source.mp4")
    payload = upload_src.read_bytes()
    external_bytes = _make_clip(binaries["ffmpeg"], tmp_path / "external source.mp4").read_bytes()
    victim_bytes = _make_clip(binaries["ffmpeg"], tmp_path / "victim source.mp4").read_bytes()
    sha = hashlib.sha256(payload).hexdigest()
    assert len(payload) > 1000

    _configure(
        client, admin, video_root, rtsp_port=rtsp_port, status_port=status_port,
        **{
            "scan.auto_enabled": False,
            "scan.interval_seconds": 30,
            "scan.on_startup": True,
            "scan.require_root_marker": True,
            "scan.missing_grace_seconds": 3600,
            "upload.enabled": True,
            "upload.max_file_size_gb": 1,
            "upload.session_retention_hours": 24,
        },
    )
    marker = video_root / library.ROOT_MARKER_NAME
    assert not marker.exists()

    ctrl = AgentProcess(data_dir, video_root, binaries)
    ctrl.start()
    try:
        _wait_agent_online(client, admin, ctrl)
        workers = _wait(lambda: _scan_worker_procs(data_dir) or None, timeout=20, interval=0.2,
                        what="vms.scan_worker child process")
        assert workers, "scan worker child did not start for the Phase-2 E2E"

        # ---- 1. chunked upload with simulated pause/resume -------------------
        r = client.post(
            "/uploads",
            json={"filename": "uploaded clip.mp4", "size": len(payload), "sha256": sha},
            headers=admin["headers"],
        )
        assert r.status_code == 200, r.get_data(as_text=True)[:400]
        sess = r.get_json()["data"]
        uid = sess["id"]
        assert sess["state"] == "uploading" and sess["offset"] == 0
        assert sess["chunk_size"] >= len(payload)     # tiny clip, but split client-side
        assert sess["target_name"] == "uploaded clip.mp4"

        part1 = len(payload) // 3
        part2 = (2 * len(payload)) // 3
        auth = admin["headers"]

        def patch(offset, data):
            return client.patch(
                "/uploads/" + uid, data=data, content_type="application/octet-stream",
                headers={**auth, "Upload-Offset": str(offset)},
            )

        r = patch(0, payload[:part1])
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        assert r.get_json()["data"]["offset"] == part1
        # "pause": refresh the session and the list like a reloaded browser tab
        cur = _get(client, admin, "/uploads/" + uid)["data"]
        assert cur["state"] == "uploading" and cur["offset"] == part1
        listed = _get(client, admin, "/uploads")["data"]
        assert next(x for x in listed if x["id"] == uid)["offset"] == part1
        # a stale offset is rejected with the authoritative offset/size
        r = patch(0, payload[part1:part1 + 10])
        assert r.status_code == 409
        body = r.get_json()
        assert body["code"] == "invalid_offset"
        assert body["data"] == {"offset": part1, "size": len(payload)}
        # resume from the server offset
        r = patch(part1, payload[part1:part2])
        assert r.status_code == 200 and r.get_json()["data"]["offset"] == part2
        r = patch(part2, payload[part2:])
        assert r.status_code == 200 and r.get_json()["data"]["offset"] == len(payload)
        # complete with checksum
        r = client.post(
            "/uploads/%s/complete" % uid, json={"sha256": sha}, headers=admin["headers"]
        )
        assert r.status_code == 200, r.get_data(as_text=True)[:400]
        done = r.get_json()["data"]
        assert done["state"] == "queued" and done["completed_at"]
        final = video_root / "uploaded clip.mp4"
        assert final.is_file() and final.read_bytes() == payload
        assert marker.is_file(), "upload init must assert/create the managed-root marker"

        # ---- 2. agent ingests the queued upload -> pending row -> active -----
        def upload_done():
            s = _get(client, admin, "/uploads/" + uid)["data"]
            return s if s["state"] in ("ingested", "failed") else None

        try:
            sess = _wait(upload_done, timeout=60, interval=0.5, what="upload ingestion")
        except AssertionError:
            raise AssertionError("upload was not ingested:\n" + ctrl.log_tail())
        assert sess["state"] == "ingested", sess
        assert sess["error"] == ""
        vid = sess["video_id"]
        assert vid, "ingested upload has no video_id"

        def active_upload_row():
            r = client.get("/rtsp/%d" % vid, headers=admin["headers"])
            if r.status_code != 200:
                return None
            row = r.get_json()["data"]
            return row if row["state"] == "active" and row["rtsp"] else None

        try:
            row = _wait(active_upload_row, timeout=45, interval=0.5, what="uploaded video active")
        except AssertionError:
            raise AssertionError("uploaded video was not assigned/activated:\n" + ctrl.log_tail())
        assert row["file"] == "uploaded clip.mp4"
        assert row["rtsp"] == "rtsp://127.0.0.1:%d/%d" % (rtsp_port, vid)
        assert row["scan_id"] is None and row["md5"] == hashlib.md5(payload).hexdigest()
        assert row["thumbnail"] and (config.THUMBNAIL_DIR / row["thumbnail"]).is_file()
        # video/thumbnail media auth (header and ?jwt=)
        assert client.get("/thumbnail/" + row["thumbnail"]).status_code == 401
        assert client.get("/thumbnail/%s?jwt=%s" % (row["thumbnail"], admin["token"])).status_code == 200
        assert client.get("/video/%d?jwt=%s" % (vid, admin["token"])).status_code == 200

        # ffprobe the uploaded video's RTSP URL (retry briefly after activation)
        def probe_ok():
            if not _port_open(rtsp_port):
                return None
            try:
                result = _ffprobe(binaries["ffprobe"], row["rtsp"], timeout=40)
            except subprocess.TimeoutExpired:
                return None
            if result.returncode != 0:
                return None
            try:
                streams = json.loads(result.stdout or "{}").get("streams") or []
            except ValueError:
                return None
            return streams[0] if streams and streams[0].get("codec_name") == "h264" else None

        try:
            stream = _wait(probe_ok, timeout=45, interval=0.5, what="ffprobe of uploaded RTSP URL")
        except AssertionError:
            result = _ffprobe(binaries["ffprobe"], row["rtsp"])
            raise AssertionError(
                "uploaded RTSP stream never became probeable (rc=%s stderr=%r):\n%s"
                % (result.returncode, result.stderr[-500:], ctrl.log_tail())
            )
        assert stream["codec_name"] == "h264"

        # ---- 3. automatic scan picks up external files -----------------------
        external = video_root / "external-auto.mp4"
        external.write_bytes(external_bytes)
        victim = video_root / "victim.mp4"
        victim.write_bytes(victim_bytes)
        # make the automatic schedule due before enabling it: the worker then
        # queues exactly one auto scan immediately (on_startup/interval seeding)
        with models.db.session_context():
            models.set_runtime("scan_schedule", {"next_auto_at": 0.0, "last_auto_scan_at": None})
        r = client.put(
            "/settings",
            json={"values": {
                "scan.auto_enabled": True,
                "scan.on_startup": True,
                "scan.interval_seconds": 30,
            }},
            headers=admin["headers"],
        )
        assert r.status_code == 200

        def auto_scan_after(scan_id):
            scans = _get(client, admin, "/scans?limit=50")["data"]
            candidates = [
                s for s in scans
                if s["trigger"] == "auto" and s["id"] > scan_id
                and s["state"] in ("success", "failed", "stopped")
            ]
            if not candidates:
                return None
            candidates.sort(key=lambda s: s["id"])
            return candidates[0]

        try:
            auto = _wait(lambda: auto_scan_after(0), timeout=60, interval=0.5,
                         what="automatic scan (trigger=auto)")
        except AssertionError:
            raise AssertionError("automatic scan did not run:\n" + ctrl.log_tail())
        assert auto["state"] == "success", auto
        assert auto["trigger"] == "auto" and auto["added_count"] == 2, auto
        rows = {x["file"]: x for x in _get(client, admin, "/rtsps")["data"]}
        assert {"external-auto.mp4", "victim.mp4", "uploaded clip.mp4"} <= set(rows)
        assert rows["external-auto.mp4"]["scan_id"] == auto["id"]
        assert rows["victim.mp4"]["scan_id"] == auto["id"]
        assert rows["uploaded clip.mp4"]["scan_id"] is None    # unchanged, not re-linked
        sched = _get(client, admin, "/scans/schedule")["data"]
        assert sched["auto_enabled"] is True and sched["interval_seconds"] == 30
        assert sched["next_auto_at"] and sched["last_auto_scan_at"]

        # ---- 4. sentinel: auto scan without marker fails, never prunes ------
        rows_before = {x["file"]: x for x in _get(client, admin, "/rtsps")["data"]}
        assert marker.unlink() is None
        victim.unlink()                                   # a file a buggy scan would prune
        with models.db.session_context():
            models.set_runtime("scan_schedule", {"next_auto_at": 0.0, "last_auto_scan_at": None})
        try:
            failed_auto = _wait(lambda: auto_scan_after(auto["id"]), timeout=60, interval=0.5,
                                what="automatic scan without root marker")
        except AssertionError:
            raise AssertionError("auto scan did not run after marker removal:\n" + ctrl.log_tail())
        assert failed_auto["state"] == "failed" and failed_auto["status"] == -1, failed_auto
        assert failed_auto["trigger"] == "auto"
        assert ".seastar-root" in failed_auto["error"], failed_auto
        assert failed_auto["removed_count"] == 0 and failed_auto["missing_count"] == 0
        assert failed_auto["added_count"] == 0
        assert not marker.exists(), "an automatic scan must not create the marker"
        rows_after = {x["file"]: x for x in _get(client, admin, "/rtsps")["data"]}
        assert set(rows_after) == set(rows_before), (set(rows_before), set(rows_after))
        assert rows_after["victim.mp4"]["missing_since"] is None      # not marked missing
        assert rows_after["external-auto.mp4"]["missing_since"] is None
        assert rows_after["uploaded clip.mp4"]["missing_since"] is None
        assert victim.is_file() is False

        # with records present, a manual scan must also fail closed: it may not
        # auto-bootstrap the missing marker and must not prune/mark anything
        manual_fail_id = _start_api_scan(client, admin)
        failed_manual = _wait_api_scan(client, admin, manual_fail_id,
                                       what="manual scan without marker while records exist")
        assert failed_manual["state"] == "failed" and failed_manual["status"] == -1, failed_manual
        assert "records exist" in failed_manual["error"] and ".seastar-root" in failed_manual["error"]
        assert "Manual auto-bootstrap only applies to an empty library" in failed_manual["error"]
        assert failed_manual["removed_count"] == 0 and failed_manual["missing_count"] == 0
        assert failed_manual["added_count"] == 0
        assert not marker.exists(), "a manual scan must not auto-create the marker when records exist"
        rows_manual = {x["file"]: x for x in _get(client, admin, "/rtsps")["data"]}
        assert set(rows_manual) == set(rows_before)
        assert rows_manual["victim.mp4"]["missing_since"] is None

        # upload init also refuses (409) without creating the marker or a session
        uploads_before = {u["id"] for u in _get(client, admin, "/uploads")["data"]}
        r = client.post("/uploads", json={"filename": "blocked-upload.mp4", "size": 10},
                        headers=admin["headers"])
        assert r.status_code == 409, (r.status_code, r.get_data(as_text=True)[:300])
        body = r.get_json()
        assert body["code"] == "root_unavailable"
        assert ".seastar-root" in body["msg"] and "records exist" in body["msg"]
        assert not marker.exists(), "upload init must not auto-create the marker when records exist"
        uploads_after = {u["id"] for u in _get(client, admin, "/uploads")["data"]}
        assert uploads_after == uploads_before
        assert not (video_root / library.UPLOAD_STAGING_DIR / "blocked-upload.mp4.part").exists()
        assert set(x["file"] for x in _get(client, admin, "/rtsps")["data"]) == set(rows_before)

        # restore the marker and the victim file, then disable auto for the
        # manual missing-grace checks (recovery is checked by the next scan)
        assert library.ensure_root_marker(str(video_root)) is True
        victim.write_bytes(victim_bytes)
        r = client.put("/settings", json={"values": {"scan.auto_enabled": False}},
                       headers=admin["headers"])
        assert r.status_code == 200

        # ---- 5. missing-file grace: mark first, remove only after grace -----
        ext_before = _get(client, admin, "/rtsps")["data"]
        ext_before = next(x for x in ext_before if x["file"] == "external-auto.mp4")
        external.unlink()
        scan1 = _start_api_scan(client, admin)
        scan1 = _wait_api_scan(client, admin, scan1, what="manual scan after external file removal")
        assert scan1["state"] == "success" and scan1["trigger"] == "manual", scan1
        assert scan1["missing_count"] == 1 and scan1["removed_count"] == 0, scan1
        rows = {x["file"]: x for x in _get(client, admin, "/rtsps")["data"]}
        assert "external-auto.mp4" in rows
        ext = rows["external-auto.mp4"]
        assert ext["state"] == "missing" and ext["missing_since"] is not None
        assert ext["rtsp"] == ext_before["rtsp"] and ext["instance_id"] == ext_before["instance_id"]
        assert rows["victim.mp4"]["missing_since"] is None
        assert rows["uploaded clip.mp4"]["missing_since"] is None

        # grace=0: the next scan removes the missing-file record
        r = client.put("/settings", json={"values": {"scan.missing_grace_seconds": 0}},
                       headers=admin["headers"])
        assert r.status_code == 200
        scan2 = _start_api_scan(client, admin)
        scan2 = _wait_api_scan(client, admin, scan2, what="manual scan with grace=0")
        assert scan2["state"] == "success", scan2
        assert scan2["removed_count"] == 1 and scan2["missing_count"] == 0, scan2
        rows = {x["file"]: x for x in _get(client, admin, "/rtsps")["data"]}
        assert "external-auto.mp4" not in rows
        assert {"victim.mp4", "uploaded clip.mp4"} <= set(rows)

        # ---- 6. logout revocation, self password, throttle, audit -----------
        r = client.post(
            "/user",
            json={"username": "viewer2", "password": "viewerpass123"},
            headers=admin["headers"],
        )
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        t1 = _login(client, "viewer2", "viewerpass123")["token"]
        h1 = {"Authorization": "Bearer " + t1}
        assert client.get("/me", headers=h1).status_code == 200
        assert client.post("/logout", headers=h1).status_code == 200
        r = client.get("/me", headers=h1)
        assert r.status_code == 401 and r.get_json()["code"] == "token_revoked"
        # the admin token used by the rest of the flow is unaffected
        assert client.get("/me", headers=admin["headers"]).status_code == 200

        t2 = _login(client, "viewer2", "viewerpass123")["token"]
        h2 = {"Authorization": "Bearer " + t2}
        # wrong current password / weak new password are rejected
        r = client.post("/me/password", json={"current_password": "wrong-current",
                                              "new_password": "NewViewerPass9"}, headers=h2)
        assert r.status_code == 403 and r.get_json()["code"] == "invalid_password"
        r = client.post("/me/password", json={"current_password": "viewerpass123",
                                              "new_password": "password123"}, headers=h2)
        assert r.status_code == 422
        # valid change: fresh token, old token revoked, old password no longer logs in
        r = client.post("/me/password", json={"current_password": "viewerpass123",
                                              "new_password": "NewViewerPass9"}, headers=h2)
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        data = r.get_json()["data"]
        t3 = data["token"]
        h3 = {"Authorization": "Bearer " + t3}
        assert data["user"]["username"] == "viewer2"
        assert client.get("/me", headers=h3).status_code == 200
        assert client.get("/me", headers=h2).status_code == 401
        assert client.post("/login", json={"username": "viewer2", "password": "viewerpass123"}).status_code == 401
        assert client.post("/login", json={"username": "viewer2", "password": "NewViewerPass9"}).status_code == 200
        # 5 failed logins -> 401 each; the 6th attempt is throttled
        for _ in range(5):
            rr = client.post("/login", json={"username": "viewer2", "password": "bad-password"})
            assert rr.status_code == 401
        rr = client.post("/login", json={"username": "viewer2", "password": "NewViewerPass9"})
        assert rr.status_code == 429 and rr.get_json()["code"] == "too_many_attempts"
        assert rr.headers.get("Retry-After")
        # audit API shows the auth events for this live run
        audit = _get(client, admin, "/audit?limit=200&action=auth.")
        actions = {row["action"] for row in audit["data"]}
        assert "auth.password_change" in actions and "auth.logout" in actions
        assert "auth.login" in actions
        assert any(row["result"] == "throttled" for row in audit["data"] if row["action"] == "auth.login")
    finally:
        ctrl.stop()

    # ---- 7. shutdown leaves no MediaMTX/FFmpeg orphans or open RTSP port -----
    ctrl.assert_stopped()
    assert not _port_open(rtsp_port), "RTSP port still open after agent shutdown"
    assert not _find_orphans(data_dir, video_root, (binaries["mediamtx"],))
