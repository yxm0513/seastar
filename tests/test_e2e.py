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

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time

import psutil
import pytest
import yaml

from vms import config

pytestmark = pytest.mark.e2e

RTSP_PORT = 19100
STATUS_PORT = 19170
CLIP_NAME = "e2e clip.mp4"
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
    mediamtx = _resolve_bin("SEASTART_MEDIAMTX_BIN", "mediamtx", "/root/code/.tools/mediamtx")
    ffmpeg = _resolve_bin("SEASTART_FFMPEG_BIN", "ffmpeg")
    ffprobe = _resolve_bin("SEASTART_FFPROBE_BIN", "ffprobe")
    missing = [name for name, value in (("MediaMTX", mediamtx), ("ffmpeg", ffmpeg), ("ffprobe", ffprobe)) if not value]
    if missing:
        pytest.skip("e2e binaries missing: " + ", ".join(missing) + " (set SEASTART_MEDIAMTX_BIN / SEASTART_FFMPEG_BIN / SEASTART_FFPROBE_BIN)")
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
    markers = [
        str(data_dir / "engines"),
        "e2e clip.mp4",
        str(video_root / "engines"),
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


class AgentProcess:
    def __init__(self, data_dir, video_root, binaries):
        self.data_dir = data_dir
        self.video_root = video_root
        self.binaries = binaries
        self.proc = None
        self.log_path = data_dir / "logs" / "e2e-agent.log"
        self._log_file = None

    def start(self):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_file = open(self.log_path, "ab")
        env = os.environ.copy()
        env.update({
            "PYTHONUNBUFFERED": "1",
            "SEASTART_MEDIAMTX_BIN": self.binaries["mediamtx"],
            "SEASTART_FFMPEG_BIN": self.binaries["ffmpeg"],
            "SEASTART_FFPROBE_BIN": self.binaries["ffprobe"],
            "SEASTART_LOG_DIR": str(self.data_dir / "logs"),
            "SEASTART_ENGINE_CONF_DIR": str(self.data_dir / "engines"),
            "SEASTART_THUMBNAIL_DIR": str(self.data_dir / "thumbnail"),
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

    def assert_stopped(self, client=None, admin=None):
        assert self.proc is not None
        if client is not None:
            # heartbeat expires within 15s; don't wait that long, just check the exit code
            pass
        assert self.proc.poll() is not None, "agent did not exit on SIGTERM:\n" + self.log_tail()
        orphans = _find_orphans(self.data_dir, self.video_root, (self.binaries["mediamtx"],))
        for pid, name, cmdline in orphans:
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
        assert not orphans, "orphaned processes after agent SIGTERM: %r\n--- agent log ---\n%s" % (
            orphans, self.log_tail()
        )


def _configure(client, admin, video_root):
    values = {
        "network.public_ip": "127.0.0.1",
        "network.rtsp_port_start": RTSP_PORT,
        "network.status_port_start": STATUS_PORT,
        "ffserver.max_instances": 2,
        "ffserver.max_streams_per_instance": 4,
        "ffserver.max_readers_per_stream": 4,
        "ffserver.max_active_streams": 2,
        "ffserver.drain_timeout_seconds": 3,
        "storage.video_root": str(video_root),
        # The test host may have little free disk space; the disk reserve is a
        # structural (always enforced) gate, so disable it for the fixture.
        "storage.min_free_gb": 0.0,
        "governance.mode": "observe",
        "governance.sample_interval_s": 2,
        "governance.sustain_s": 0,
    }
    r = client.put("/settings", json={"values": values, "revision": 0}, headers=admin["headers"])
    assert r.status_code == 200, r.get_data(as_text=True)[:500]
    bundle = r.get_json()
    assert bundle["values"]["storage.video_root"] == str(video_root)
    assert bundle["revision"] == 1
    return bundle


def _wait_agent_online(client, admin, ctrl, timeout=30.0):
    def online():
        r = client.get("/ffservers", headers=admin["headers"])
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
    clip = _make_clip(binaries["ffmpeg"], video_root / CLIP_NAME)
    clip_bytes = clip.read_bytes()
    _configure(client, admin, video_root)

    ctrl = AgentProcess(data_dir, video_root, binaries)
    ctrl.start()
    try:
        # 1. agent is alive and publishing heartbeats
        _wait_agent_online(client, admin, ctrl)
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
            body = _get(client, admin, "/ffservers")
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
        assert main["ffserver_live"] == 1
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
            json={"values": {"ffserver.max_readers_per_stream": 6, "alerts.cpu_warn_pct": 75}, "revision": 1},
            headers=admin["headers"],
        )
        assert r.status_code == 200, r.get_data(as_text=True)[:400]
        assert r.get_json()["revision"] == 2
        assert _get(client, admin, "/settings")["values"]["ffserver.max_readers_per_stream"] == 6
        # agent keeps working after the settings change
        try:
            assert _wait(probe_ok, timeout=25, interval=0.5, what="ffprobe after settings update")
        except AssertionError:
            raise AssertionError("stream stopped working after settings update:\n" + ctrl.log_tail())

        # 8. stop the instance: MediaMTX exits, RTSP port closes
        r = client.post(
            "/ffservers/actions",
            json={"action": "stop", "targets": [inst_id], "request_id": "e2e-stop-1"},
            headers=admin["headers"],
        )
        assert r.status_code == 202, r.get_data(as_text=True)[:400]
        assert r.get_json()["results"][0]["desired"] == "stopped"

        def stopped_instance():
            body = _get(client, admin, "/ffservers")
            for item in body["items"]:
                if item["id"] == inst_id and item["state"] == "stopped":
                    return item
            return None

        try:
            stopped = _wait(stopped_instance, timeout=30, what="instance stopped")
        except AssertionError:
            raise AssertionError("instance did not stop:\n" + ctrl.log_tail())
        _wait(lambda: not _port_open(RTSP_PORT), timeout=15, interval=0.25, what="RTSP port closed")
        assert client.get("/scans/active", headers=admin["headers"]).get_json()["data"] is None

        # 9. start it again: same URL/path works without reassignment
        r = client.post(
            "/ffservers/actions",
            json={"action": "start", "targets": [inst_id]},
            headers=admin["headers"],
        )
        assert r.status_code == 202, r.get_data(as_text=True)[:400]
        try:
            started = _wait(running_instance, timeout=30, what="instance running again")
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
            body = _get(client, admin, "/ffservers")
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
            body = _get(client, admin, "/ffservers")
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
