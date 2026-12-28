"""Unit/integration tests for vms.engine.mediamtx (renderer, quoting, gate, validation)."""
from __future__ import annotations

import os
import shlex
import shutil
import stat
import subprocess
import time

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from vms import config, settings
from vms.engine import mediamtx

TRUE_BIN = shutil.which("true") or "true"
_REPO = Path(__file__).resolve().parents[1]
MEDIAMTX = os.environ.get("SEASTART_MEDIAMTX_BIN", "")
if not MEDIAMTX or not os.path.isfile(MEDIAMTX):
    MEDIAMTX = str(_REPO / ".tools" / "mediamtx")
HAS_MEDIAMTX = os.path.isfile(MEDIAMTX) and os.access(MEDIAMTX, os.X_OK)


def _flat(**overrides):
    flat = settings.get_defaults()
    flat.update(overrides)
    return flat


def test_conf_paths():
    assert mediamtx.conf_name(9100) == "9100.yml"
    assert mediamtx.conf_name("9101") == "9101.yml"
    assert mediamtx.conf_path(9100) == Path(config.ENGINE_CONF_DIR) / "9100.yml"
    assert mediamtx.slots_dir() == Path(config.DATA_DIR) / "publisher_slots"


def test_render_config_structure_and_paths():
    streams = [
        {"id": 1, "path": "/videos", "file": "one.mp4"},
        {"id": 7, "path": "/videos/sub dir", "file": "two words.mp4"},
    ]
    text = mediamtx.render_config(9100, 10100, streams, _flat())
    cfg = yaml.safe_load(text)
    assert cfg["rtspAddress"] == ":9100"
    assert cfg["apiAddress"] == "127.0.0.1:10100"
    assert cfg["api"] is True and cfg["rtsp"] is True
    assert cfg["metrics"] is False
    for disabled in ("rtmp", "hls", "webrtc", "srt", "moq", "playback"):
        assert cfg[disabled] is False, disabled
    assert cfg["rtspTransports"] == ["tcp", "udp"]
    assert cfg["logLevel"] == "warn"
    assert cfg["logDestinations"] == ["stdout"]
    defaults = cfg["pathDefaults"]
    assert defaults["source"] == "publisher"
    assert defaults["runOnDemandRestart"] is False
    assert defaults["runOnDemandStartTimeout"] == "15s"
    assert defaults["runOnDemandCloseAfter"] == "10s"
    # loopback-only publish/api, open read (two "any" rules)
    users = cfg["authInternalUsers"]
    assert len(users) == 2
    assert users[0]["user"] == "any" and users[0]["pass"] is None
    assert "127.0.0.1" in users[0]["ips"] and "::1" in users[0]["ips"]
    assert {p["action"] for p in users[0]["permissions"]} == {"publish", "read", "api"}
    assert users[1]["ips"] == [] and [p["action"] for p in users[1]["permissions"]] == ["read"]
    # paths: ids are strings, maxReaders from settings, runOnDemand built from engine
    assert set(cfg["paths"]) == {"1", "7"}
    assert cfg["paths"]["1"]["maxReaders"] == 16
    assert cfg["paths"]["7"]["maxReaders"] == 16
    cmd = cfg["paths"]["7"]["runOnDemand"]
    assert "two words.mp4" in cmd
    assert "rtsp://127.0.0.1:9100/7" in cmd
    assert str(mediamtx.slots_dir()) in cmd
    assert str(mediamtx.gate_script_path()) in cmd
    # max_readers_per_stream and ffmpeg binary are honoured
    text2 = mediamtx.render_config(9100, 10100, streams, _flat(**{"ffserver.max_readers_per_stream": 3}), ffmpeg="/opt/ffmpeg/bin/ffmpeg")
    cfg2 = yaml.safe_load(text2)
    assert cfg2["paths"]["1"]["maxReaders"] == 3
    assert "/opt/ffmpeg/bin/ffmpeg" in cfg2["paths"]["1"]["runOnDemand"]
    # deterministic output (same inputs -> identical text/hash)
    assert mediamtx.render_config(9100, 10100, streams, _flat()) == text
    assert yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=100000, default_flow_style=False) == text


def test_render_config_accepts_objects_and_skips_incomplete_streams():
    streams = [
        SimpleNamespace(id=3, path="/videos", file="obj.mp4"),
        SimpleNamespace(id=4, path="/videos", file=""),
        {"id": None, "path": "/videos", "file": "no-id.mp4"},
        {"id": 5, "file": "no-path.mp4"},
    ]
    cfg = yaml.safe_load(mediamtx.render_config(9100, 10100, streams, _flat()))
    assert set(cfg["paths"]) == {"3", "5"}
    assert "/videos/obj.mp4" in cfg["paths"]["3"]["runOnDemand"]
    assert "no-path.mp4" in cfg["paths"]["5"]["runOnDemand"]


def test_render_config_with_no_streams_has_empty_paths():
    cfg = yaml.safe_load(mediamtx.render_config(9100, 10100, [], _flat()))
    assert cfg["paths"] == {}
    assert cfg["rtspAddress"] == ":9100"


def test_publisher_command_quotes_arguments_and_target():
    cmd = mediamtx.publisher_command(9100, 12, "/tmp/a b.mp4", slots="/slots", gate="/gate.sh", ffmpeg="/usr/bin/ffmpeg")
    argv = shlex.split(cmd)
    assert argv[0] == "/gate.sh"
    assert argv[1] == "/slots"
    assert argv[2] == "/usr/bin/ffmpeg"
    assert argv[3:9] == ["-nostdin", "-hide_banner", "-loglevel", "warning", "-re", "-stream_loop"]
    assert argv[9] == "-1" and argv[10] == "-i" and argv[11] == "/tmp/a b.mp4"
    assert argv[12:] == ["-c", "copy", "-f", "rtsp", "-rtsp_transport", "tcp", "rtsp://127.0.0.1:9100/12"]


def test_publisher_command_is_shell_safe(tmp_path):
    """A hostile filename must reach ffmpeg literally and execute nothing."""
    slots = tmp_path / "slots"
    slots.mkdir()
    (slots / "max").write_text("1", encoding="utf-8")
    marker = tmp_path / "pwned-marker"
    media = tmp_path / ("a b 'quoted' \"double\" ;touch pwned-marker ; $(touch pwned-marker) `touch pwned-marker`.mp4")
    media.write_bytes(b"x")
    args_file = tmp_path / "args.txt"
    fake_ffmpeg = tmp_path / "fake-ffmpeg"
    fake_ffmpeg.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$ARGS_FILE"\n', encoding="utf-8")
    fake_ffmpeg.chmod(fake_ffmpeg.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    cmd = mediamtx.publisher_command(
        19100, 42, str(media), slots=str(slots), gate=str(mediamtx.gate_script_path()), ffmpeg=str(fake_ffmpeg)
    )
    env = dict(os.environ, ARGS_FILE=str(args_file))
    result = subprocess.run(["/bin/sh", "-c", cmd], env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert not marker.exists(), "shell injection: marker file was created"
    argv = args_file.read_text(encoding="utf-8").splitlines()
    assert argv[:7] == ["-nostdin", "-hide_banner", "-loglevel", "warning", "-re", "-stream_loop", "-1"]
    assert argv[8] == str(media), (argv[8], str(media))
    assert argv[-5:] == ["-f", "rtsp", "-rtsp_transport", "tcp", "rtsp://127.0.0.1:19100/42"]


def test_publisher_gate_enforces_slots_with_flock(tmp_path):
    slots = tmp_path / "slots"
    slots.mkdir()
    (slots / "max").write_text("1", encoding="utf-8")
    release = tmp_path / "release"
    marker = tmp_path / "started"
    fake_ffmpeg = tmp_path / "fake-ffmpeg"
    # first holder signals it is running, then waits until the test releases it
    fake_ffmpeg.write_text(
        '#!/bin/sh\ntouch "$STARTED"\nwhile [ ! -f "$RELEASE" ]; do sleep 0.05; done\n', encoding="utf-8"
    )
    fake_ffmpeg.chmod(fake_ffmpeg.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    gate = str(mediamtx.gate_script_path())
    env = dict(os.environ, STARTED=str(marker), RELEASE=str(release))
    first = subprocess.Popen([gate, str(slots), str(fake_ffmpeg), "arg1"], env=env)
    try:
        deadline = time.time() + 10
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert marker.exists(), "first gate invocation did not run ffmpeg"
        # second publisher on the single slot must be refused with exit 75
        second = subprocess.run([gate, str(slots), str(fake_ffmpeg), "arg2"], env=env,
                                capture_output=True, text=True, timeout=10)
        assert second.returncode == 75, (second.returncode, second.stdout, second.stderr)
        assert "publisher slots exhausted" in second.stderr
    finally:
        release.write_text("1")
        first.wait(timeout=10)
    # after the first exits the slot is free again
    release.write_text("1")
    third = subprocess.run([gate, str(slots), TRUE_BIN], env=env, capture_output=True, text=True, timeout=10)
    assert third.returncode == 0, third.stderr


def test_publisher_gate_invalid_max_falls_back_to_one(tmp_path):
    slots = tmp_path / "slots"
    slots.mkdir()
    (slots / "max").write_text("not-a-number", encoding="utf-8")
    gate = str(mediamtx.gate_script_path())
    release = tmp_path / "release"
    marker = tmp_path / "started"
    fake = tmp_path / "fake"
    fake.write_text('#!/bin/sh\ntouch "$STARTED"\nwhile [ ! -f "$RELEASE" ]; do sleep 0.05; done\n', encoding="utf-8")
    fake.chmod(0o755)
    env = dict(os.environ, STARTED=str(marker), RELEASE=str(release))
    first = subprocess.Popen([gate, str(slots), str(fake)], env=env)
    try:
        deadline = time.time() + 10
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.05)
        second = subprocess.run([gate, str(slots), TRUE_BIN], env=env, capture_output=True, text=True, timeout=10)
        assert second.returncode == 75
    finally:
        release.write_text("1")
        first.wait(timeout=10)


def test_write_instance_config_and_remove(tmp_path, monkeypatch):
    # redirect engine config dir to a temp dir for this test
    monkeypatch.setattr(config, "ENGINE_CONF_DIR", tmp_path / "engines")
    monkeypatch.setenv("SEASTART_MEDIAMTX_VALIDATE", "0")
    text = mediamtx.render_config(19999, 19998, [{"id": 1, "path": "/v", "file": "a.mp4"}], _flat())
    ok, result = mediamtx.write_instance_config(19999, text, validate=True)
    assert ok is True and len(result) == 64
    path = tmp_path / "engines" / "19999.yml"
    assert path.is_file() and path.read_text(encoding="utf-8") == text
    # rewriting replaces atomically and returns the new hash
    text2 = mediamtx.render_config(19999, 19998, [], _flat())
    ok, result2 = mediamtx.write_instance_config(19999, text2, validate=True)
    assert ok is True and result2 != result
    assert path.read_text(encoding="utf-8") == text2
    assert mediamtx.list_config_files() == ["19999.yml"]
    mediamtx.remove_instance_config(19999)
    assert not path.exists()
    assert mediamtx.list_config_files() == []


def test_write_instance_config_invalid_keeps_previous(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENGINE_CONF_DIR", tmp_path / "engines")
    # Fake validator: reject text containing "BROKEN"
    import vms.engine.mediamtx as m

    original = m.validate_media_type
    monkeypatch.setattr(m, "validate_media_type", lambda text, binary=None, timeout=8: ("BROKEN" not in text, "bad"))
    try:
        (tmp_path / "engines").mkdir()
        old = tmp_path / "engines" / "19999.yml"
        old.write_text("old: config\n", encoding="utf-8")
        ok, msg = mediamtx.write_instance_config(19999, "BROKEN: yes\n", validate=True)
        assert ok is False and "bad" in msg
        assert old.read_text(encoding="utf-8") == "old: config\n"
        ok, msg = mediamtx.write_instance_config(19999, "good: yes\n", validate=True)
        assert ok is True
        assert old.read_text(encoding="utf-8") == "good: yes\n"
    finally:
        monkeypatch.setattr(m, "validate_media_type", original)


@pytest.mark.skipif(not HAS_MEDIAMTX, reason="MediaMTX binary not available")
def test_real_mediamtx_validates_rendered_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ENGINE_CONF_DIR", tmp_path / "engines")
    text = mediamtx.render_config(
        19100, 19170, [{"id": 1, "path": "/tmp/my videos", "file": "clip one's \"file\".mp4"}], _flat()
    )
    ok, message = mediamtx.validate_media_type(text, binary=MEDIAMTX)
    assert ok is True, message
    ok, result = mediamtx.write_instance_config(19100, text, validate=True, binary=MEDIAMTX)
    assert ok is True and (tmp_path / "engines" / "19100.yml").is_file()
    assert mediamtx.validate_media_type("bogusField: 1\n", binary=MEDIAMTX)[0] is False
