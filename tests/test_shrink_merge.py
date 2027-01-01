"""Empty-instance shrink, manual merge, and delete-to-engine linkage."""
from __future__ import annotations

import time

from helpers import audit_rows, make_instance, make_rtsp
from vms import models, settings
from vms.agent import Agent


def _agent(app):
    return Agent(app, keep_running=True, enable_scan=False, enable_governance=False)


def _state(app, inst_id):
    with models.db.session_context():
        row = models.db.session.get(models.EngineInstance, inst_id)
        return row.desired_state, row.stream_count


def _streams(app, inst_id):
    with models.db.session_context():
        return models.RTSP.query.filter_by(instance_id=inst_id).all()


def _action(client, admin, action, targets):
    return client.post(
        "/engine-instances/actions",
        json={"action": action, "targets": targets},
        headers=admin["headers"],
    )


def _old_start():
    return time.time() - 120


def test_shrink_empty_instance_after_grace(app):
    keep = make_instance(app, 9100, observed="running", desired="running", process_started_at=_old_start())
    empty = make_instance(app, 9101, observed="running", desired="running", process_started_at=_old_start())
    make_rtsp(app, file="a.mp4", path="/videos", md5="a", instance_id=keep,
              assignment_state="active", ff_conf="9100.yml",
              rtsp="rtsp://127.0.0.1:9100/1")

    _agent(app)._shrink_empty_instances(settings.get_flat())
    assert _state(app, empty)[0] == "stopped"
    assert _state(app, keep)[0] == "running"


def test_shrink_keeps_last_instance_and_respects_disabled_switch(app):
    only = make_instance(app, 9100, observed="running", desired="running", process_started_at=_old_start())
    agent = _agent(app)
    agent._shrink_empty_instances(settings.get_flat())
    assert _state(app, only)[0] == "running"

    second = make_instance(app, 9101, observed="running", desired="running", process_started_at=_old_start())
    flat = settings.get_flat()
    flat["governance.auto_shrink_empty"] = False
    agent._shrink_empty_instances(flat)
    assert _state(app, second)[0] == "running"


def test_delete_stream_updates_config_and_reclaims_empty_instance(client, app, admin, video_root):
    keep = make_instance(app, 9100, observed="running", desired="running", process_started_at=_old_start())
    extra = make_instance(app, 9101, observed="running", desired="running", process_started_at=_old_start())
    rid = make_rtsp(app, file="demo.mp4", path=str(video_root), md5="demo",
                    instance_id=extra, assignment_state="active",
                    ff_conf="9101.yml", rtsp="rtsp://127.0.0.1:9101/1")
    (video_root / "demo.mp4").write_bytes(b"test")

    r = client.delete("/rtsp/%d" % rid, headers=admin["headers"])
    assert r.status_code == 200, r.get_data(as_text=True)
    agent = _agent(app)
    flat = settings.get_flat()
    agent._sync_all_configs(flat)
    agent._shrink_empty_instances(flat)
    assert _state(app, extra)[0] == "stopped"
    assert _state(app, keep)[0] == "running"
    assert not _streams(app, extra)


def test_merge_moves_streams_and_changes_rtsp_url(client, app, admin):
    src = make_instance(app, 9101, observed="running", desired="running")
    dst = make_instance(app, 9100, observed="running", desired="running")
    rows = [
        make_rtsp(app, file="a%d.mp4" % i, path="/videos", md5="a%d" % i,
                  instance_id=src, assignment_state="active", ff_conf="9101.yml",
                  rtsp="rtsp://127.0.0.1:9101/%d" % (i + 1))
        for i in range(2)
    ]

    r = _action(client, admin, "merge", [src])
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["merged"] == 1 and body["reassigned"] == 2
    assert _state(app, src) == ("stopped", 0)
    assert _state(app, dst) == ("running", 2)
    with models.db.session_context():
        for row in rows:
            fresh = models.db.session.get(models.RTSP, row)
            assert fresh.instance_id == dst
            assert fresh.ff_conf == "9100.yml"
            assert fresh.rtsp == "rtsp://127.0.0.1:9100/%d" % fresh.id
    assert audit_rows(app, "engine.merge")


def test_merge_refuses_active_readers_and_full_capacity(client, app, admin):
    src = make_instance(app, 9101, observed="running", desired="running", active_readers=1)
    dst = make_instance(app, 9100, observed="running", desired="running")
    make_rtsp(app, file="a.mp4", path="/videos", md5="a",
              instance_id=src, assignment_state="active", ff_conf="9101.yml",
              rtsp="rtsp://127.0.0.1:9101/1")
    r = _action(client, admin, "merge", [src])
    assert r.status_code == 409
    conflict = r.get_json()
    assert conflict["code"] == "merge_conflict"
    assert "active readers" in conflict["msg"]

    with models.db.session_context():
        row = models.db.session.get(models.EngineInstance, src)
        row.active_readers = 0
        models.db.session.commit()
    # Fill target to max_streams_per_instance (default 10)
    for i in range(10):
        make_rtsp(app, file="f%d.mp4" % i, path="/videos", md5="f%d" % i,
                  instance_id=dst, assignment_state="active", ff_conf="9100.yml",
                  rtsp="rtsp://127.0.0.1:9100/%d" % (i + 100))
    r = _action(client, admin, "merge", [src])
    assert r.status_code == 409
    assert r.get_json()["code"] == "merge_conflict"
    assert "free stream slots" in r.get_json()["msg"]
