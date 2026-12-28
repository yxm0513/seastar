"""Agent unit tests (no MediaMTX processes spawned).

Covers the assignment/creation regression (a pending row must not create a new
instance while an earlier desired-running instance is still starting), capacity
math, admission blocks, port selection, crash-backoff sequence, heartbeat and
auto-eviction/restore decision logic.
"""
from __future__ import annotations

import os
import socket
import time

import pytest

from helpers import governance_snapshot, make_instance, make_rtsp
from vms import models, settings
from vms.agent import BACKOFF_SECONDS, Agent

ADM_UNBLOCKED = {"block_starts": False, "block_new_instances": False, "block_new_streams": False}


def _agent(app):
    return Agent(app, keep_running=True, enable_scan=False, enable_governance=False)


def _pending_row(app, name="a.mp4"):
    return make_rtsp(app, rtsp="", file=name, path="/videos", md5="md5-" + name)


def _instance_rows(app):
    with models.db.session_context():
        return models.EngineInstance.query.order_by(models.EngineInstance.port.asc()).all()


def _row_state(app, rid):
    with models.db.session_context():
        row = models.db.session.get(models.RTSP, rid)
        return {
            "instance_id": row.instance_id,
            "assignment_state": row.assignment_state,
            "ff_conf": row.ff_conf,
            "rtsp": row.rtsp,
        }


# ===========================================================================
# Assignment / instance creation
# ===========================================================================
def test_pending_row_with_starting_instance_does_not_create_another(app):
    """Regression: one pending row must not spawn an instance every cycle."""
    inst_id = make_instance(app, 9100, observed="starting", desired="running")
    rid = _pending_row(app)
    agent = _agent(app)
    flat = settings.get_flat()

    # cycle while the first instance is still starting: no assignment, AND no
    # second instance (round-robin creation bug)
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    rows = _instance_rows(app)
    assert [r.port for r in rows] == [9100]
    assert [r.id for r in rows] == [inst_id]
    state = _row_state(app, rid)
    assert state["instance_id"] is None and state["assignment_state"] == "pending"
    assert state["rtsp"] == "" and state["ff_conf"] == ""

    # once the instance is observed running, the next cycle assigns the row and
    # still creates no additional instance
    with models.db.session_context():
        inst = models.db.session.get(models.EngineInstance, inst_id)
        inst.observed_state = "running"
        models.db.session.commit()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    rows = _instance_rows(app)
    assert [r.port for r in rows] == [9100]
    state = _row_state(app, rid)
    assert state["instance_id"] == inst_id
    assert state["assignment_state"] == "active"
    assert state["ff_conf"] == "9100.yml"
    assert state["rtsp"] == "rtsp://127.0.0.1:9100/%d" % rid
    # assignment is audited
    with models.db.session_context():
        actions = [a.action for a in models.AuditLog.query.all()]
    assert "streams.assigned" in actions


def test_pending_row_uses_stopped_but_desired_running_instance(app):
    # A row created while an instance is desired=running/observed=stopped (it is
    # about to start) must not cause another instance either.
    make_instance(app, 9100, observed="stopped", desired="running")
    rid = _pending_row(app)
    agent = _agent(app)
    agent._assign_and_create(settings.get_flat(), ADM_UNBLOCKED)
    assert [r.port for r in _instance_rows(app)] == [9100]
    assert _row_state(app, rid)["instance_id"] is None
    # stopped-but-not-auto-evicted desired=running rows count as planned capacity
    with models.db.session_context():
        inst = models.EngineInstance.query.one()
        inst.observed_state = "running"
        models.db.session.commit()
    agent._assign_and_create(settings.get_flat(), ADM_UNBLOCKED)
    assert [r.port for r in _instance_rows(app)] == [9100]
    assert _row_state(app, rid)["instance_id"] is not None


def test_pending_rows_create_only_enough_instances_for_capacity(app):
    # 11 pending rows, 10 streams per instance, max_instances=2 -> 2 instances
    settings.update({"ffserver.max_instances": 2})
    ids = [_pending_row(app, "f%02d.mp4" % i) for i in range(11)]
    agent = _agent(app)
    flat = settings.get_flat()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    rows = _instance_rows(app)
    assert [(r.port, r.api_port, r.desired_state, r.observed_state) for r in rows] == [
        (9100, 10100, "running", "stopped"),
        (9101, 10101, "running", "stopped"),
    ]
    # nothing assigned yet (no running instance), nothing more created on retry
    assert all(_row_state(app, rid)["instance_id"] is None for rid in ids)
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    assert [r.port for r in _instance_rows(app)] == [9100, 9101]
    # when both are running, FIFO fills the first then the second
    with models.db.session_context():
        for inst in models.EngineInstance.query.all():
            inst.observed_state = "running"
        models.db.session.commit()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    instances = _instance_rows(app)
    with models.db.session_context():
        owners = [models.db.session.get(models.RTSP, rid).instance_id for rid in ids]
    assert owners[:10] == [instances[0].id] * 10
    assert owners[10:] == [instances[1].id]
    assert _row_state(app, ids[0])["rtsp"] == "rtsp://127.0.0.1:9100/%d" % ids[0]
    assert _row_state(app, ids[10])["rtsp"] == "rtsp://127.0.0.1:9101/%d" % ids[10]
    assert _row_state(app, ids[10])["ff_conf"] == "9101.yml"


def test_max_instances_caps_creation_and_leaves_rest_pending(app):
    settings.update({"ffserver.max_instances": 1})
    ids = [_pending_row(app, "g%02d.mp4" % i) for i in range(15)]
    agent = _agent(app)
    flat = settings.get_flat()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    assert len(_instance_rows(app)) == 1
    with models.db.session_context():
        inst = models.EngineInstance.query.one()
        inst.observed_state = "running"
        models.db.session.commit()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    # 10 assigned to the single instance; the other 5 stay pending
    states = [_row_state(app, rid) for rid in ids]
    assert sum(1 for s in states if s["assignment_state"] == "active") == 10
    assert sum(1 for s in states if s["assignment_state"] == "pending") == 5
    assert all(s["instance_id"] is None for s in states[10:])
    # repeated cycles do not create an 11th/2nd instance and leave the rest waiting
    for _ in range(3):
        agent._assign_and_create(flat, ADM_UNBLOCKED)
    assert len(_instance_rows(app)) == 1
    assert sum(1 for rid in ids if _row_state(app, rid)["instance_id"] is None) == 5


def test_assignment_respects_max_readers_unrelated_but_stream_slots(app):
    # Instance with 2 streams / max_streams 2 is full; extra pending row not assigned
    settings.update({"ffserver.max_streams_per_instance": 2})
    inst = make_instance(app, 9100, observed="running", desired="running")
    [make_rtsp(app, rtsp="rtsp://1.2.3.4:9100/%d" % i, file="f%d.mp4" % i, path="/v",
               instance_id=inst, assignment_state="active") for i in (1, 2)]
    extra = _pending_row(app, "extra.mp4")
    agent = _agent(app)
    flat = settings.get_flat()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    # the existing instance is full, so a second instance is created for "extra";
    # the row waits until that instance is running (it is not crammed into inst)
    rows = _instance_rows(app)
    assert [r.port for r in rows] == [9100, 9101]
    assert _row_state(app, extra)["instance_id"] is None
    with models.db.session_context():
        new_inst = models.EngineInstance.query.filter_by(port=9101).one()
        new_inst.observed_state = "running"
        new_inst_id = new_inst.id
        models.db.session.commit()
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    assert _row_state(app, extra)["instance_id"] == new_inst_id
    assert _row_state(app, extra)["rtsp"] == "rtsp://127.0.0.1:9101/%d" % extra
    # first instance still owns exactly its two rows
    with models.db.session_context():
        assert models.RTSP.query.filter_by(instance_id=inst).count() == 2


# ===========================================================================
# Admission blocks
# ===========================================================================
def test_block_new_streams_prevents_assignment_but_not_stopping(app):
    inst = make_instance(app, 9100, observed="running", desired="running")
    rid = _pending_row(app)
    agent = _agent(app)
    flat = settings.get_flat()
    blocked = {"block_starts": False, "block_new_instances": False, "block_new_streams": True}
    agent._assign_and_create(flat, blocked)
    assert _row_state(app, rid)["instance_id"] is None
    assert len(_instance_rows(app)) == 1
    # once unblocked, the pending row is assigned to the already-running instance
    agent._assign_and_create(flat, ADM_UNBLOCKED)
    assert _row_state(app, rid)["instance_id"] == inst
    assert len(_instance_rows(app)) == 1


@pytest.mark.parametrize("flag", ["block_starts", "block_new_instances", "block_new_streams"])
def test_start_or_instance_blocks_prevent_instance_creation(app, flag):
    _pending_row(app)
    agent = _agent(app)
    adm = dict(ADM_UNBLOCKED)
    adm[flag] = True
    agent._assign_and_create(settings.get_flat(), adm)
    assert _instance_rows(app) == []
    # unblocking creates the instance
    agent._assign_and_create(settings.get_flat(), ADM_UNBLOCKED)
    assert [r.port for r in _instance_rows(app)] == [9100]


# ===========================================================================
# Port selection / backoff / heartbeat
# ===========================================================================
def test_free_port_skips_used_and_busy_ports(app):
    agent = _agent(app)
    assert agent._free_port(19100, 3, set()) == 19100
    assert agent._free_port(19100, 3, {19100}) == 19101
    assert agent._free_port(19100, 3, {19100, 19101}) == 19102
    assert agent._free_port(19100, 3, {19100, 19101, 19102}) is None
    # a port with a live listener is skipped
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("0.0.0.0", 19111))
        sock.listen(1)
        assert agent._free_port(19111, 2, set()) == 19112
    finally:
        sock.close()


def test_backoff_sequence_is_capped(app):
    agent = _agent(app)
    assert BACKOFF_SECONDS == [1, 2, 4, 8, 16, 30, 60]
    assert [agent._backoff(n) for n in range(1, 11)] == [1, 2, 4, 8, 16, 30, 60, 60, 60, 60]
    assert agent._backoff(0) == 1
    assert agent._backoff(10 ** 6) == 60


def test_heartbeat_writes_runtime_state(app):
    agent = _agent(app)
    before = time.time()
    agent._heartbeat()
    after = time.time()
    with models.db.session_context():
        hb = models.get_runtime("agent_heartbeat")
    assert hb["state"] == "ok"
    assert hb["pid"] == os.getpid()
    assert before <= hb["ts"] <= after


# ===========================================================================
# Auto eviction / restore decisions
# ===========================================================================
def test_auto_evict_only_in_auto_crit_mode_and_idle(app):
    idle_small = make_instance(app, 9100, observed="running", desired="running",
                                active_readers=0, stream_count=1)
    idle_big = make_instance(app, 9101, observed="running", desired="running",
                             active_readers=0, stream_count=5)
    busy = make_instance(app, 9102, observed="running", desired="running",
                         active_readers=3, stream_count=0)
    agent = _agent(app)
    adm_blocked = {"block_starts": True}

    # observe mode: never evicts, even with a critical fresh snapshot
    settings.update({"governance.mode": "observe", "governance.evict_at": "crit", "governance.cooldown_s": 0})
    governance_snapshot(app, mode="observe", level="critical", admission={"block_starts": True})
    agent._maybe_auto_scale(settings.get_flat(), adm_blocked)
    for iid in (idle_small, idle_big, busy):
        inst = next(r for r in _instance_rows(app) if r.id == iid)
        assert inst.desired_state == "running" and inst.auto_evicted is False

    # auto + evict_at=crit: evict exactly one idle instance (lowest stream count)
    settings.update({"governance.mode": "auto", "governance.evict_at": "crit", "governance.cooldown_s": 0})
    governance_snapshot(app, mode="auto", level="critical", admission={"block_starts": True})
    agent._maybe_auto_scale(settings.get_flat(), adm_blocked)
    rows = {r.id: r for r in _instance_rows(app)}
    assert rows[idle_small].desired_state == "stopped" and rows[idle_small].auto_evicted is True
    assert rows[idle_big].desired_state == "running" and rows[idle_big].auto_evicted is False
    assert rows[busy].desired_state == "running" and rows[busy].auto_evicted is False
    with models.db.session_context():
        assert models.AuditLog.query.filter_by(action="engine.auto_evict").count() == 1

    # a fresh ok snapshot restores the auto-evicted instance (desired running)
    governance_snapshot(app, mode="auto", level="ok", admission={"block_starts": False})
    agent._maybe_auto_scale(settings.get_flat(), {"block_starts": False})
    rows = {r.id: r for r in _instance_rows(app)}
    assert rows[idle_small].desired_state == "running" and rows[idle_small].auto_evicted is False
    with models.db.session_context():
        assert models.AuditLog.query.filter_by(action="engine.auto_restore").count() == 1


def test_auto_evict_requires_fresh_snapshot_and_evict_at_crit(app):
    idle = make_instance(app, 9100, observed="running", desired="running",
                         active_readers=0, stream_count=0)
    agent = _agent(app)
    adm_blocked = {"block_starts": True}
    settings.update({"governance.mode": "auto", "governance.evict_at": "never", "governance.cooldown_s": 0})
    governance_snapshot(app, mode="auto", level="critical", admission={"block_starts": True})
    agent._maybe_auto_scale(settings.get_flat(), adm_blocked)
    assert next(r for r in _instance_rows(app) if r.id == idle).desired_state == "running"
    # evict_at=crit but stale snapshot -> no eviction
    settings.update({"governance.evict_at": "crit"})
    governance_snapshot(app, ts=time.time() - 600, mode="auto", level="critical",
                        admission={"block_starts": True})
    agent._maybe_auto_scale(settings.get_flat(), adm_blocked)
    assert next(r for r in _instance_rows(app) if r.id == idle).desired_state == "running"
    # evict_at=crit but only warn level -> no eviction
    governance_snapshot(app, mode="auto", level="warning", admission={"block_starts": False})
    agent._maybe_auto_scale(settings.get_flat(), adm_blocked)
    assert next(r for r in _instance_rows(app) if r.id == idle).desired_state == "running"
