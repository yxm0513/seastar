"""MediaMTX adapter: per-port config rendering, atomic writes, API reads,
and safe publisher command generation.

One MediaMTX process per RTSP port keeps legacy URLs
(rtsp://<public_ip>:<port>/<id>).  Config is rendered from DB state by the
agent; MediaMTX reloads it automatically when the file changes.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shlex
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import requests
import yaml

from vms import config

log = logging.getLogger(__name__)

GATE_SCRIPT = Path(__file__).with_name("publisher_gate.sh")


def conf_name(port):
    return "%s.yml" % int(port)


def conf_path(port):
    return Path(config.ENGINE_CONF_DIR) / conf_name(port)


def gate_script_path():
    return GATE_SCRIPT


def slots_dir():
    return Path(config.DATA_DIR) / "publisher_slots"


def write_max_publishers(max_active):
    """Persist the gate's slot count atomically (0 -> 1 minimum)."""
    try:
        max_active = max(1, int(max_active))
    except (TypeError, ValueError):
        max_active = 1
    target = slots_dir()
    target.mkdir(parents=True, exist_ok=True)
    tmp = target / (".max.%s.tmp" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(str(max_active))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, target / "max")
    return max_active


def _atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%s.tmp" % (path.name, os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        try:
            dfd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    return path


def publisher_command(port, stream_id, media_path, slots=None, gate=None, ffmpeg=None):
    slots = str(slots or slots_dir())
    gate = str(gate or gate_script_path())
    ffmpeg = ffmpeg or config.ffmpeg_bin()
    target = "rtsp://127.0.0.1:%s/%s" % (int(port), int(stream_id))
    return shlex.join([
        gate, slots, ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "warning",
        "-re", "-stream_loop", "-1", "-i", media_path,
        "-c", "copy", "-f", "rtsp", "-rtsp_transport", "tcp", target,
    ])


def render_config(port, api_port, streams, flat, slots=None, gate=None, ffmpeg=None):
    """Render the complete MediaMTX YAML config for one instance.

    streams: iterable of objects/dicts with id and file and path attributes
    or keys (file_path is computed here).  Only active assignments should be
    passed.  Returns deterministic text.
    """
    max_readers = int(flat.get("ffserver.max_readers_per_stream", 16))
    paths = {}
    for s in streams:
        if isinstance(s, dict):
            sid, path, name = s.get("id"), s.get("path"), s.get("file")
        else:
            sid, path, name = s.id, s.path, s.file
        if sid is None or not name:
            continue
        media = os.path.join(path or "", name)
        entry = {
            "maxReaders": max_readers,
            "runOnDemand": publisher_command(port, sid, media, slots=slots, gate=gate, ffmpeg=ffmpeg),
        }
        paths[str(int(sid))] = entry
    cfg = {
        "logLevel": "warn",
        "logDestinations": ["stdout"],
        "api": True,
        "apiAddress": "127.0.0.1:%s" % int(api_port),
        "metrics": False,
        "rtsp": True,
        "rtspTransports": ["tcp", "udp"],
        "rtspAddress": ":%s" % int(port),
        "rtmp": False,
        "hls": False,
        "webrtc": False,
        "srt": False,
        "moq": False,
        "playback": False,
        "authInternalUsers": [
            {"user": "any", "pass": None, "ips": ["127.0.0.1", "::1"],
             "permissions": [{"action": "publish"}, {"action": "read"}, {"action": "api"}]},
            {"user": "any", "pass": None, "ips": [],
             "permissions": [{"action": "read"}]},
        ],
        "pathDefaults": {
            "source": "publisher",
            "runOnDemandRestart": False,
            "runOnDemandStartTimeout": "15s",
            "runOnDemandCloseAfter": "10s",
        },
        "paths": paths,
    }
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=100000, default_flow_style=False)


def validate_media_type(text, binary=None, timeout=8):
    """Validate YAML with 'mediamtx --validate-conf'. Returns (ok, message)."""
    if os.environ.get("SEASTART_MEDIAMTX_VALIDATE", "1") == "0":
        return True, "validation disabled"
    binary = binary or config.mediamtx_bin()
    if not binary or (not shutil.which(binary) and not os.path.isfile(binary)):
        return False, "MediaMTX binary not found: %s" % binary
    tmpdir = Path(config.ENGINE_CONF_DIR)
    tmpdir.mkdir(parents=True, exist_ok=True)
    fd, tmppath = tempfile.mkstemp(prefix=".validate-", suffix=".yml", dir=str(tmpdir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            proc = subprocess.run([binary, "--validate-conf", tmppath], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, "validate failed: %s" % exc
        out = (proc.stdout or b"").decode("utf-8", "replace").strip()
        return proc.returncode == 0, out[-500:]
    finally:
        try:
            os.unlink(tmppath)
        except OSError:
            pass


def write_instance_config(port, text, validate=True, binary=None):
    """Validate then atomically write <port>.yml. Returns (ok, hash_or_error)."""
    if validate:
        ok, message = validate_media_type(text, binary=binary)
        if not ok:
            return False, message or "config validation failed"
    try:
        _atomic_write(conf_path(port), text)
    except OSError as exc:
        return False, "write config failed: %s" % exc
    return True, hashlib.sha256(text.encode("utf-8")).hexdigest()


def remove_instance_config(port):
    try:
        p = conf_path(port)
        if p.exists():
            p.unlink()
    except OSError:
        log.warning("could not remove config %s", conf_path(port), exc_info=True)


def list_config_files():
    d = Path(config.ENGINE_CONF_DIR)
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.glob("*.yml"))


def api_paths(api_port, timeout=1.0):
    """Return MediaMTX /v3/paths/list items, or None when the API is unavailable."""
    url = "http://127.0.0.1:%s/v3/paths/list" % int(api_port)
    try:
        sess = requests.Session()
        sess.trust_env = False
        resp = sess.get(url, timeout=timeout)
        if resp.status_code != 200:
            return None
        data = resp.json()
        items = data.get("items")
        return items if isinstance(items, list) else None
    except Exception:
        return None


def readers_from_items(items):
    total = 0
    for item in items or []:
        try:
            total += int(item.get("readerCount") or 0)
        except (TypeError, ValueError):
            pass
    return total


def port_available(port, host="0.0.0.0"):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        try:
            s.close()
        except OSError:
            pass


def api_listen_ready(api_port):
    """True when something accepts TCP on 127.0.0.1:api_port."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", int(api_port))) == 0
    except OSError:
        return False
    finally:
        try:
            s.close()
        except OSError:
            pass
