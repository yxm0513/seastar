"""Unit tests for vms.governance (sampler, hysteresis, alerts, admission, freshness).

These tests never start external processes.  psutil + os.statvfs are
monkeypatched so results do not depend on the host load or free disk space
(the CI host has less than the default 5 GiB reserve).
"""
from __future__ import annotations

import threading
import time
import types

import pytest

from helpers import governance_snapshot, make_instance, make_rtsp, set_runtime
from vms import models, governance, settings
from vms.governance import (
    Governor,
    admission_from_snapshot,
    fresh_admission,
    level_from_snapshot,
    raw_level,
    read_snapshot,
    snapshot_freshness,
)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------
@pytest.fixture
def fake_metrics(monkeypatch):
    """Deterministic host metrics; mutate the returned state to change values."""
    state = {
        "cpu": 10.0,
        "mem_pct": 20.0,
        "mem_total": 8 * 1024 ** 3,
        "mem_used": int(1.6 * 1024 ** 3),
        "net": {
            "eth0": types.SimpleNamespace(bytes_sent=1_000_000),
            "lo": types.SimpleNamespace(bytes_sent=7_000_000_000),
        },
        "stat": types.SimpleNamespace(
            f_blocks=1_000_000, f_bfree=400_000, f_bavail=400_000, f_frsize=1
        ),
    }
    monkeypatch.setattr(governance.psutil, "cpu_percent", lambda interval=None: state["cpu"])
    monkeypatch.setattr(
        governance.psutil, "virtual_memory",
        lambda: types.SimpleNamespace(
            total=state["mem_total"], used=state["mem_used"], percent=state["mem_pct"]
        ),
    )
    monkeypatch.setattr(governance.psutil, "net_io_counters", lambda pernic=True: state["net"])
    monkeypatch.setattr(governance.os, "statvfs", lambda path: state["stat"])
    return state


def configure(mode=None, **overrides):
    """Persist per-test settings. min_free_gb=0 avoids host-disk dependence."""
    values = {
        "storage.min_free_gb": 0.0,
        "governance.sustain_s": 0,
        "governance.recover_s": 0,
        "governance.sample_interval_s": 2,
        "governance.hysteresis_pct": 5,
        "network.egress_budget_mbps": 100.0,
        "storage.video_root": "/tmp/seastart-test-videos",
    }
    if mode is not None:
        values["governance.mode"] = mode
    values.update(overrides)
    return settings.update(values)


def sample(app, now=1_700_000_000.0):
    """Run one sampler pass against the test app context and return the stored snapshot."""
    governor = Governor(app, now_fn=lambda: now)
    snap = governor.sample_once(now=now)
    return governor, snap


def gauge(cpu=0.0, mem=0.0, disk=0.0, bw=0.0, clients=0.0):
    values = {"cpu": cpu, "mem": mem, "disk": disk, "bw": bw, "clients": clients}
    return {name: {"value": value, "warn": 80, "crit": 90} for name, value in values.items()}


# ---------------------------------------------------------------------------
# Pure threshold helpers
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "warn", "crit", "expected"),
    [
        (0, 80, 90, 0),
        (79.9, 80, 90, 0),
        (80, 80, 90, 1),
        (89.9, 80, 90, 1),
        (90, 80, 90, 2),
        (100, 80, 90, 2),
        (None, 80, 90, 0),
        ("bad", 80, 90, 0),
    ],
)
def test_raw_level_thresholds(value, warn, crit, expected):
    assert raw_level(value, warn, crit) == expected


def test_tail_and_level_helpers():
    assert governance._level_name(0) == "ok"
    assert governance._level_name(1) == "warning"
    assert governance._level_name(2) == "critical"
    assert governance._rank("warning") == 1
    assert governance._rank("critical") == 2


# ---------------------------------------------------------------------------
# Snapshot shape + observe mode
# ---------------------------------------------------------------------------
def test_observe_mode_reports_but_does_not_block(app, fake_metrics):
    configure(mode="observe")
    fake_metrics["cpu"] = 95.0
    fake_metrics["mem_pct"] = 95.0

    governor, _built = sample(app)
    snap = read_snapshot()
    assert snap == _built
    assert snap["mode"] == "observe"
    assert snap["level"] == "critical"
    assert snap["scope"] == "host"
    assert snap["ts"] == 1_700_000_000.0

    # Each gauge carries the numeric value and the matching string level.
    assert snap["cpu"]["usage_pct"] == 95.0
    assert snap["cpu"]["level"] == "critical"
    assert snap["cpu"]["warn_pct"] == 80
    assert snap["cpu"]["crit_pct"] == 90
    assert snap["mem"]["level"] == "critical"
    assert snap["disk"]["usage_pct"] == 60.0  # 1 - 400000/1000000
    assert snap["disk"]["free_bytes"] == 400_000
    assert snap["disk"]["mount"] == "/tmp/seastart-test-videos"

    codes = [alert["code"] for alert in snap["alerts"]]
    assert codes == ["cpu", "mem"]
    cpu_alert = snap["alerts"][0]
    assert cpu_alert["severity"] == "critical"
    assert cpu_alert["scope"] == "cpu"
    assert cpu_alert["value_pct"] == 95.0
    assert cpu_alert["threshold_pct"] == 90
    assert cpu_alert["message_key"] == "alert.cpu_crit"
    assert snap["alerts"][1]["code"] == "mem"

    # Observe mode: would-block flags are computed, nothing is enforced.
    admission = snap["admission"]
    assert admission["mode"] == "observe"
    assert admission["enforced"] is False
    assert admission["block_starts"] is False
    assert admission["block_restarts"] is False
    assert admission["block_new_streams"] is False
    assert admission["block_new_instances"] is False
    assert admission["block_scans"] is False
    assert admission["would_block_starts"] is True
    assert admission["would_block_restarts"] is True
    assert admission["would_block_scans"] is True
    assert admission["would_block_new_streams"] is True
    assert admission["would_block_new_instances"] is True
    assert admission["block_starts"] is False
    assert admission["reasons"] == []

    # Capacity baseline (no rows).
    capacity = snap["capacity"]
    assert capacity["used"] == 0
    assert capacity["pending"] == 0
    assert capacity["max"] == 100
    assert capacity["used_pct"] == 0.0
    assert capacity["full"] is False
    assert capacity["live_instances"] == 0
    assert capacity["max_instances"] == 10
    assert isinstance(snap["ffservers"], list)
    assert "governor" in snap


def test_manual_mode_enforces_level_blocks(app, fake_metrics):
    configure(mode="manual")
    fake_metrics["cpu"] = 91.0
    _, snap = sample(app)
    admission = snap["admission"]
    assert snap["level"] == "critical"
    assert admission["enforced"] is True
    assert admission["block_starts"] is True
    assert admission["block_restarts"] is True
    assert admission["block_scans"] is True
    assert admission["block_new_streams"] is True
    assert admission["block_new_instances"] is True
    codes = [reason["code"] for reason in admission["reasons"]]
    assert "resource_critical" in codes
    assert "scan_paused" in codes


def test_warn_level_blocks_new_instances_but_not_starts_until_crit(app, fake_metrics):
    configure(mode="manual", **{"governance.scan_pause_at": "crit"})
    fake_metrics["cpu"] = 85.0
    _, snap = sample(app)
    admission = snap["admission"]
    assert snap["level"] == "warning"
    assert admission["block_starts"] is False
    assert admission["block_restarts"] is False
    assert admission["block_new_streams"] is False
    assert admission["block_new_instances"] is True
    assert admission["block_scans"] is False
    assert admission["would_block_starts"] is False
    assert admission["would_block_scans"] is False
    assert admission["would_block_new_streams"] is False
    codes = [reason["code"] for reason in admission["reasons"]]
    assert codes == []

    # scan_pause_at=warn blocks scans at the warning level.
    settings.update({"governance.scan_pause_at": "warn"})
    _, snap2 = sample(app, now=1_700_000_010.0)
    assert snap2["admission"]["block_scans"] is True
    assert [r["code"] for r in snap2["admission"]["reasons"]] == ["scan_paused"]

    # scan_pause_at=never does not block scans at critical.
    settings.update({"governance.scan_pause_at": "never"})
    fake_metrics["cpu"] = 95.0
    _, snap3 = sample(app, now=1_700_000_020.0)
    assert snap3["admission"]["block_scans"] is False
    assert snap3["admission"]["block_starts"] is True


def test_disk_reserve_blocks_scans_and_new_streams_even_in_observe(app, fake_metrics):
    configure(mode="observe", **{"storage.min_free_gb": 1_000_000.0})
    _, snap = sample(app)
    assert snap["level"] == "critical"
    assert snap["admission"]["enforced"] is False
    assert snap["admission"]["disk_low"] is True
    # Structural/disk guards are enforced in every mode; threshold blocks are not.
    assert snap["admission"]["block_scans"] is True
    assert snap["admission"]["block_new_streams"] is True
    assert snap["admission"]["block_starts"] is False
    assert snap["admission"]["block_new_instances"] is False
    codes = [alert["code"] for alert in snap["alerts"]]
    assert "disk_reserve" in codes
    reserve = [a for a in snap["alerts"] if a["code"] == "disk_reserve"][0]
    assert reserve["severity"] == "critical"
    assert reserve["scope"] == "disk"
    assert reserve["threshold_pct"] is None
    assert reserve["params"]["min_free_gb"] == 1_000_000.0
    reason_codes = [r["code"] for r in snap["admission"]["reasons"]]
    assert "disk_reserve" in reason_codes


# ---------------------------------------------------------------------------
# Capacity, clients, bandwidth
# ---------------------------------------------------------------------------
def test_capacity_full_and_pending_rows_are_reported(app, fake_metrics):
    configure(
        mode="observe",
        **{
            "ffserver.max_instances": 1,
            "ffserver.max_streams_per_instance": 1,
        },
    )
    instance_id = make_instance(app, 9100, observed="running", active_readers=0)
    make_rtsp(
        app, md5="a" * 32, rtsp="rtsp://127.0.0.1:9100/1", file="a.mp4",
        path="/tmp/seastart-test-videos", ff_conf="9100.yml",
        instance_id=instance_id, assignment_state="active",
    )
    make_rtsp(
        app, md5="b" * 32, rtsp="", file="b.mp4",
        path="/tmp/seastart-test-videos", ff_conf="",
        instance_id=None, assignment_state="pending",
    )

    _, snap = sample(app)
    capacity = snap["capacity"]
    assert capacity["used"] == 1
    assert capacity["max"] == 1
    assert capacity["pending"] == 1
    assert capacity["used_pct"] == 100.0
    assert capacity["full"] is True
    assert capacity["level"] == "critical"
    assert capacity["live_instances"] == 1
    assert capacity["max_instances"] == 1
    assert capacity["instance_rows"] == 1

    admission = snap["admission"]
    assert admission["capacity_full"] is True
    # capacity full is structural and therefore enforced even in observe mode
    assert admission["block_new_streams"] is True
    assert admission["block_starts"] is False
    assert "capacity_full" in [r["code"] for r in admission["reasons"]]
    assert any(a["code"] == "capacity" for a in snap["alerts"])
    cap_alert = [a for a in snap["alerts"] if a["code"] == "capacity"][0]
    assert cap_alert["severity"] == "critical"
    assert cap_alert["threshold_pct"] == 95


def test_legacy_soft_deleted_rows_do_not_count_toward_capacity(app, fake_metrics):
    configure(mode="observe")
    instance_id = make_instance(app, 9100, observed="running")
    # status == -1 means soft-deleted in the legacy schema; the API excludes
    # these rows from capacity, so governance must too.
    make_rtsp(
        app, md5="c" * 32, rtsp="rtsp://127.0.0.1:9100/1", file="old.mp4",
        path="/tmp/seastart-test-videos", ff_conf="9100.yml", status=-1,
        instance_id=instance_id, assignment_state="active",
    )
    make_rtsp(
        app, md5="d" * 32, rtsp="", file="old-pending.mp4",
        path="/tmp/seastart-test-videos", ff_conf="", status=-1,
        instance_id=None, assignment_state="pending",
    )
    _, snap = sample(app)
    assert snap["capacity"]["used"] == 0
    assert snap["capacity"]["pending"] == 0
    assert snap["capacity"]["full"] is False
    assert snap["capacity"]["used_pct"] == 0.0


def test_clients_metric_uses_readers_over_active_paths(app, fake_metrics):
    configure(
        mode="observe",
        **{
            "ffserver.max_instances": 2,
            "ffserver.max_streams_per_instance": 2,
            "ffserver.max_readers_per_stream": 16,
        },
    )
    inst_one = make_instance(app, 9100, observed="running", active_readers=8)
    make_instance(app, 9101, observed="stopped", active_readers=5)  # stopped rows still in capacity math? readers count all rows
    for idx in (1, 2):
        make_rtsp(
            app, md5=("%d" % idx) * 32, rtsp="rtsp://127.0.0.1:9100/%d" % idx,
            file="%d.mp4" % idx, path="/tmp/seastart-test-videos",
            ff_conf="9100.yml", instance_id=inst_one, assignment_state="active",
        )

    _, snap = sample(app)
    clients = snap["clients"]
    # readers = 8 + 5; active paths = 2; capacity = 2 * 16 = 32
    assert clients["connections"] == 13
    assert clients["capacity"] == 32
    assert clients["active_paths"] == 2
    assert clients["max_readers_per_stream"] == 16
    assert clients["usage_pct"] == round(100.0 * 13 / 32, 1)
    assert clients["level"] == "ok"


def test_bandwidth_uses_egress_delta_and_ignores_loopback(app, fake_metrics):
    configure(mode="observe", **{"network.egress_budget_mbps": 100.0})
    governor = Governor(app)
    flat = settings.get_flat()
    snap1 = governor.build_snapshot(flat, 1_700_000_000.0)
    assert snap1["bw"]["egress_mbps"] == 0.0  # first sample primes counters

    # 12.5 MB in 10 s = 10 Mbit/s = 10% of a 100 Mbit/s budget; loopback is ignored.
    fake_metrics["net"]["eth0"].bytes_sent += 12_500_000
    fake_metrics["net"]["lo"].bytes_sent += 999_000_000
    snap2 = governor.build_snapshot(flat, 1_700_000_010.0)
    assert snap2["bw"]["egress_mbps"] == 10.0
    assert snap2["bw"]["usage_pct"] == 10.0
    assert snap2["bw"]["budget_mbps"] == 100.0
    assert snap2["bw"]["level"] == "ok"


# ---------------------------------------------------------------------------
# Hysteresis state machine
# ---------------------------------------------------------------------------
def test_hysteresis_sustain_and_recover_warn():
    flat = {"governance.sustain_s": 30, "governance.recover_s": 300, "governance.hysteresis_pct": 5}
    governor = Governor(None)

    governor._update_resource_level(1, gauge(cpu=85.0), flat, 100.0)
    assert governor.resource_rank == 0
    governor._update_resource_level(1, gauge(cpu=85.0), flat, 129.9)
    assert governor.resource_rank == 0  # not sustained yet
    governor._update_resource_level(1, gauge(cpu=85.0), flat, 130.0)
    assert governor.resource_rank == 1  # sustained for 30 s

    # In the hysteresis band (75..80): raw is ok but exit is not allowed.
    governor._update_resource_level(0, gauge(cpu=77.0), flat, 150.0)
    assert governor.resource_rank == 1
    assert governor._recover_since is None

    governor._update_resource_level(0, gauge(cpu=70.0), flat, 160.0)
    assert governor.resource_rank == 1
    assert governor._recover_since == 160.0
    governor._update_resource_level(0, gauge(cpu=70.0), flat, 459.9)
    assert governor.resource_rank == 1  # not recovered for 300 s yet
    governor._update_resource_level(0, gauge(cpu=70.0), flat, 460.0)
    assert governor.resource_rank == 0
    assert governor._recover_since is None


def test_hysteresis_crit_requires_sustain_and_lower_exit_band():
    flat = {"governance.sustain_s": 30, "governance.recover_s": 300, "governance.hysteresis_pct": 5}
    governor = Governor(None)
    governor._update_resource_level(2, gauge(cpu=95.0), flat, 100.0)
    assert governor.resource_rank == 0
    governor._update_resource_level(2, gauge(cpu=95.0), flat, 130.0)
    assert governor.resource_rank == 2

    # 86 is below crit (90) but not below crit - hysteresis (85): stay critical.
    governor._update_resource_level(0, gauge(cpu=86.0), flat, 200.0)
    assert governor.resource_rank == 2
    assert governor._recover_since is None
    governor._update_resource_level(0, gauge(cpu=84.0), flat, 210.0)
    assert governor.resource_rank == 2
    assert governor._recover_since == 210.0
    governor._update_resource_level(0, gauge(cpu=84.0), flat, 509.9)
    assert governor.resource_rank == 2
    governor._update_resource_level(0, gauge(cpu=84.0), flat, 510.0)
    assert governor.resource_rank == 0


def test_saturation_100pct_rises_immediately_without_sustain():
    flat = {"governance.sustain_s": 30, "governance.recover_s": 300, "governance.hysteresis_pct": 5}
    governor = Governor(None)
    governor._update_resource_level(2, gauge(cpu=100.0), flat, 100.0)
    assert governor.resource_rank == 2
    assert governor._candidate_since is None


def test_warn_then_crit_requires_new_sustain_after_level_up():
    flat = {"governance.sustain_s": 30, "governance.recover_s": 300, "governance.hysteresis_pct": 5}
    governor = Governor(None)
    governor._update_resource_level(1, gauge(cpu=85.0), flat, 100.0)
    governor._update_resource_level(1, gauge(cpu=85.0), flat, 130.0)
    assert governor.resource_rank == 1
    governor._update_resource_level(2, gauge(cpu=95.0), flat, 131.0)
    assert governor.resource_rank == 1
    # Candidate for crit starts at 131, so 160.9 is not enough and 161.0 is.
    governor._update_resource_level(2, gauge(cpu=95.0), flat, 160.9)
    assert governor.resource_rank == 1
    governor._update_resource_level(2, gauge(cpu=95.0), flat, 161.0)
    assert governor.resource_rank == 2


# ---------------------------------------------------------------------------
# Snapshot readers / freshness helpers
# ---------------------------------------------------------------------------
def test_freshness_and_admission_helpers(app):
    assert read_snapshot() is None
    assert fresh_admission() is None
    assert level_from_snapshot() == "ok"

    now = time.time()
    governance_snapshot(
        app, ts=now, mode="manual", level="warning",
        admission={"block_scans": True, "block_starts": False},
    )
    snap = read_snapshot()
    assert isinstance(snap, dict)
    assert snap["level"] == "warning"
    assert snap["admission"]["block_scans"] is True

    fresh, age = snapshot_freshness(snap, now=now + 5.0)
    assert fresh is True
    assert 4.9 <= age <= 5.1
    assert fresh_admission(now=now + 5.0)["block_scans"] is True
    assert admission_from_snapshot(now=now + 5.0, require_fresh=True)["block_scans"] is True
    assert level_from_snapshot() == "warning"

    fresh, age = snapshot_freshness(snap, now=now + 100.0)
    assert fresh is False
    assert age > 90.0
    assert fresh_admission(now=now + 100.0) is None
    # Explicitly allowed to read a stale snapshot without freshness filtering.
    stale_adm = admission_from_snapshot(snap, now=now + 100.0, require_fresh=False)
    assert stale_adm["block_scans"] is True

    # A malformed snapshot is treated as missing.
    set_runtime(app, "governance_snapshot", {"admission": {"block_scans": True}})
    assert read_snapshot() == {"admission": {"block_scans": True}}
    fresh, age = snapshot_freshness(read_snapshot())
    assert fresh is False and age is None
    assert fresh_admission() is None
    assert admission_from_snapshot(require_fresh=True) is None


def test_governor_thread_writes_snapshot_and_stops(app, fake_metrics):
    configure(mode="observe", **{"governance.sample_interval_s": 2})
    stop_event = threading.Event()
    governor = Governor(app, stop_event=stop_event)
    governor.start()
    try:
        deadline = time.time() + 8.0
        snap = None
        while time.time() < deadline:
            with models.db.session_context():
                snap = read_snapshot()
            if snap is not None:
                break
            time.sleep(0.05)
        assert snap is not None, "Governor did not write a snapshot in time"
        assert snap["mode"] == "observe"
        assert snap["level"] in ("ok", "warning", "critical")
        assert isinstance(snap["admission"], dict)
        assert "block_starts" in snap["admission"]
        assert governor.is_alive()
    finally:
        stop_event.set()
        governor.join(timeout=5.0)
    assert not governor.is_alive()
