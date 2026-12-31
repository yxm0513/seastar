"""Tests for advertised public IP discovery and synchronized RTSP URL rewrites."""
from __future__ import annotations

import json

from vms import models, network, settings
from tests.helpers import make_instance, make_rtsp


def test_rewrite_rtsp_host_preserves_port_path_and_userinfo():
    assert settings.rewrite_rtsp_host("rtsp://127.0.0.1:9100/7", "192.168.1.20") == (
        "rtsp://192.168.1.20:9100/7"
    )
    assert settings.rewrite_rtsp_host("rtsp://old.lan:9101/9?x=1", "cam.example.com") == (
        "rtsp://cam.example.com:9101/9?x=1"
    )
    assert settings.rewrite_rtsp_host("rtsp://u:p@10.0.0.1:9100/3", "10.0.0.2") == (
        "rtsp://u:p@10.0.0.2:9100/3"
    )
    assert settings.rewrite_rtsp_host("", "192.168.1.20") == ""
    assert settings.rewrite_rtsp_host("not-a-url", "192.168.1.20") == "not-a-url"


def test_changing_public_ip_rewrites_existing_rtsp_urls(core_app):
    inst = make_instance(core_app, 9100)
    a = make_rtsp(
        core_app, file="a.mp4", path="/videos", md5="a" * 32,
        instance_id=inst, rtsp="rtsp://127.0.0.1:9100/101",
        ff_conf="9100.yml", assignment_state="active",
    )
    b = make_rtsp(
        core_app, file="b.mp4", path="/videos", md5="b" * 32,
        rtsp="rtsp://old.host:9101/102",
        ff_conf="9101.yml", assignment_state="active",
    )
    pending = make_rtsp(
        core_app, file="p.mp4", path="/videos", md5="c" * 32,
        rtsp="", assignment_state="pending",
    )

    settings.update({"network.public_ip": "192.168.50.7"})

    with models.db.session_context():
        rows = {r.id: r for r in models.RTSP.query.all()}
        assert rows[a].rtsp == "rtsp://192.168.50.7:9100/101"
        assert rows[b].rtsp == "rtsp://192.168.50.7:9101/102"
        assert rows[pending].rtsp == ""
        audit = models.AuditLog.query.filter_by(action="settings.public_ip_changed").one()
        assert json.loads(audit.detail) == {
            "old": "127.0.0.1",
            "new": "192.168.50.7",
            "updated": 2,
        }


def test_unchanged_public_ip_does_not_rewrite_or_audit(core_app):
    make_rtsp(core_app, file="a.mp4", path="/videos", md5="d" * 32,
              rtsp="rtsp://other.host:9100/1", assignment_state="active")
    settings.update({"network.public_ip": "127.0.0.1"})
    with models.db.session_context():
        row = models.RTSP.query.one()
        assert row.rtsp == "rtsp://other.host:9100/1"
        assert models.AuditLog.query.filter_by(action="settings.public_ip_changed").count() == 0


def test_public_ip_change_via_api_records_admin_actor(client, core_app, admin):
    r = client.put(
        "/settings",
        json={"values": {"network.public_ip": "10.9.8.7"}},
        headers=admin["headers"],
    )
    assert r.status_code == 200
    with models.db.session_context():
        audit = (
            models.AuditLog.query.filter_by(action="settings.public_ip_changed")
            .order_by(models.AuditLog.id.desc())
            .first()
        )
        assert audit is not None
        assert audit.actor == admin["username"]


def test_settings_interfaces_lists_addresses_and_requires_admin(client, admin, regular):
    assert client.get("/settings/interfaces").status_code == 401
    assert client.get("/settings/interfaces", headers=regular["headers"]).status_code == 403
    r = client.get("/settings/interfaces", headers=admin["headers"])
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["current"] == "127.0.0.1"
    assert data["suggested"]
    addresses = data["addresses"]
    assert addresses
    for item in addresses:
        assert item["address"] and "interface" in item
    assert any(item["address"] == "127.0.0.1" for item in addresses)


def test_network_payload_marks_loopback_last():
    addresses, suggested = network.list_addresses()
    assert suggested
    assert addresses[-1]["address"] == "127.0.0.1"
    assert addresses[-1]["interface"] == "loopback"
