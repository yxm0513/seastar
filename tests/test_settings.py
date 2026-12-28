"""Unit tests for the typed settings service (vms.settings)."""
from __future__ import annotations

import json

import pytest

from vms import config, models, settings


def _errors(exc):
    return {(e["field"], e["code"]) for e in exc.value.errors}


# ---------------------------------------------------------------------------
# Defaults / schema
# ---------------------------------------------------------------------------
def test_defaults_match_plan(core_app):
    flat = settings.get_flat()
    assert flat == settings.get_defaults()
    assert flat["network.public_ip"] == "127.0.0.1"
    assert flat["network.rtsp_port_start"] == 9100
    assert flat["network.status_port_start"] == 10100
    assert flat["network.egress_budget_mbps"] == 100.0
    assert flat["ffserver.max_instances"] == 10
    assert flat["ffserver.max_streams_per_instance"] == 10
    assert flat["ffserver.max_readers_per_stream"] == 16
    assert flat["ffserver.max_active_streams"] == 12
    assert flat["ffserver.drain_timeout_seconds"] == 10
    assert flat["storage.video_root"] == config.DEFAULT_VIDEO_ROOT
    assert flat["storage.min_free_gb"] == 5.0
    assert flat["storage.trash_retention_days"] == 7
    # Phase-2 scan / upload groups
    assert flat["scan.auto_enabled"] is False
    assert flat["scan.interval_seconds"] == 600
    assert flat["scan.on_startup"] is True
    assert flat["scan.require_root_marker"] is True
    assert flat["scan.missing_grace_seconds"] == 3600
    assert flat["upload.enabled"] is True
    assert flat["upload.max_file_size_gb"] == 20
    assert flat["upload.session_retention_hours"] == 24
    for res in ("cpu", "mem", "disk", "bw", "clients"):
        assert flat["alerts.%s_warn_pct" % res] == 80
        assert flat["alerts.%s_crit_pct" % res] == 90
    assert flat["alerts.capacity_warn_pct"] == 80
    assert flat["alerts.capacity_crit_pct"] == 95
    assert flat["governance.mode"] == "observe"
    assert flat["governance.sample_interval_s"] == 5
    assert flat["governance.sustain_s"] == 30
    assert flat["governance.recover_s"] == 300
    assert flat["governance.cooldown_s"] == 60
    assert flat["governance.hysteresis_pct"] == 5
    assert flat["governance.scan_pause_at"] == "warn"
    assert flat["governance.scan_probe_budget_per_min"] == 60
    assert flat["governance.scan_yield_ms"] == 500
    assert flat["governance.evict_at"] == "never"
    assert flat["governance.evict_high_priority"] is False


def test_schema_is_consistent(core_app):
    schema = settings.get_schema()
    keys = [f["key"] for f in schema]
    assert keys == [f[0] for f in settings.FIELDS]
    assert len(keys) == len(set(keys)) == len(settings.get_defaults())
    assert set(keys) == set(settings.get_flat())
    by_key = {f["key"]: f for f in schema}
    for field in schema:
        assert field["group"] in settings.GROUPS
        assert field["type"] in ("str", "int", "float", "bool", "enum", "int")
        assert field["apply"] in ("live", "new_scans", "new_instances", "new_streams")
        if field["type"] == "enum":
            assert field["default"] in field["options"]
            assert field["options"]
        if field["type"] in ("int", "float"):
            assert field["min"] is not None and field["max"] is not None
            assert field["min"] <= field["default"] <= field["max"]
        if field["type"] == "bool":
            assert isinstance(field["default"], bool)
    assert settings.GROUPS == ["network", "ffserver", "storage", "scan", "upload", "alerts", "governance", "security"]
    assert [f["key"] for f in schema if f["group"] == "scan"] == [
        "scan.auto_enabled", "scan.interval_seconds", "scan.on_startup",
        "scan.require_root_marker", "scan.missing_grace_seconds",
    ]
    assert [f["key"] for f in schema if f["group"] == "upload"] == [
        "upload.enabled", "upload.max_file_size_gb", "upload.session_retention_hours",
    ]
    assert by_key["scan.interval_seconds"]["min"] == 30
    assert by_key["scan.interval_seconds"]["max"] == 86400
    assert by_key["scan.missing_grace_seconds"]["min"] == 0
    assert by_key["scan.missing_grace_seconds"]["max"] == 604800
    assert by_key["upload.max_file_size_gb"]["min"] == 1
    assert by_key["upload.max_file_size_gb"]["max"] == 1024
    assert by_key["upload.session_retention_hours"]["min"] == 1
    assert by_key["upload.session_retention_hours"]["max"] == 168
    assert by_key["governance.mode"]["options"] == ["observe", "manual", "auto"]
    assert by_key["governance.scan_pause_at"]["options"] == ["never", "warn", "crit"]
    assert by_key["governance.evict_at"]["options"] == ["never", "crit"]
    assert by_key["storage.video_root"]["apply"] == "new_scans"
    assert by_key["network.rtsp_port_start"]["apply"] == "new_instances"
    assert by_key["alerts.cpu_warn_pct"]["group"] == "alerts"
    assert by_key["security.registration_enabled"]["default"] is False
    assert by_key["security.registration_enabled"]["group"] == "security"


def test_bundle_shape_and_initial_revision(core_app):
    bundle = settings.get_bundle()
    assert bundle["revision"] == 0
    assert bundle["values"] == settings.get_defaults()
    assert bundle["defaults"] == settings.get_defaults()
    assert bundle["groups"] == ["network", "ffserver", "storage", "scan", "upload", "alerts", "governance", "security"]
    assert len(bundle["schema"]) == len(settings.FIELDS)


# ---------------------------------------------------------------------------
# Persistence / revision
# ---------------------------------------------------------------------------
def test_partial_update_persists_and_increments_revision(core_app):
    updated = settings.update({"ffserver.max_instances": 4})
    assert updated["revision"] == 1
    assert updated["values"]["ffserver.max_instances"] == 4
    # untouched fields keep their defaults
    assert updated["values"]["ffserver.max_streams_per_instance"] == 10
    assert settings.get_value("ffserver.max_instances") == 4
    assert settings.get_flat()["ffserver.max_instances"] == 4
    assert settings.revision() == 1
    # only the changed key is stored in site_config
    rows = {r.key: json.loads(r.value) for r in models.SiteConfig.query.all()}
    assert rows == {"setting.ffserver.max_instances": 4}
    # a second update (different field) persists both and bumps revision
    updated = settings.update({"governance.mode": "manual"})
    assert updated["revision"] == 2
    assert updated["values"]["ffserver.max_instances"] == 4
    assert updated["values"]["governance.mode"] == "manual"
    assert settings.get_settings()["governance"]["mode"] == "manual"
    assert settings.get_settings()["ffserver"]["max_instances"] == 4


def test_scan_and_upload_settings_update_and_persist(core_app):
    updated = settings.update(
        {
            "scan.auto_enabled": True,
            "scan.interval_seconds": 120,
            "scan.on_startup": False,
            "scan.require_root_marker": False,
            "scan.missing_grace_seconds": 0,
            "upload.enabled": False,
            "upload.max_file_size_gb": 5,
            "upload.session_retention_hours": 48,
        }
    )
    assert updated["revision"] == 1
    v = updated["values"]
    assert v["scan.auto_enabled"] is True
    assert v["scan.interval_seconds"] == 120 and type(v["scan.interval_seconds"]) is int
    assert v["scan.on_startup"] is False
    assert v["scan.require_root_marker"] is False
    assert v["scan.missing_grace_seconds"] == 0
    assert v["upload.enabled"] is False
    assert v["upload.max_file_size_gb"] == 5
    assert v["upload.session_retention_hours"] == 48
    # numeric strings / integral floats are coerced for the new fields too
    updated = settings.update({"scan.interval_seconds": "90", "upload.max_file_size_gb": 10.0})
    assert updated["values"]["scan.interval_seconds"] == 90 and type(updated["values"]["scan.interval_seconds"]) is int
    assert updated["values"]["upload.max_file_size_gb"] == 10 and type(updated["values"]["upload.max_file_size_gb"]) is int
    # persisted flat keys
    rows = {r.key: json.loads(r.value) for r in models.SiteConfig.query.all()}
    assert rows["setting.scan.auto_enabled"] is True
    assert rows["setting.scan.missing_grace_seconds"] == 0
    assert rows["setting.upload.max_file_size_gb"] == 10


def test_update_coerces_numeric_strings_and_floats(core_app):
    updated = settings.update(
        {
            "ffserver.max_instances": "6",
            "network.egress_budget_mbps": 250,
            "ffserver.max_readers_per_stream": 8.0,
            "governance.evict_high_priority": True,
        }
    )
    values = updated["values"]
    assert values["ffserver.max_instances"] == 6 and type(values["ffserver.max_instances"]) is int
    assert values["network.egress_budget_mbps"] == 250.0 and isinstance(values["network.egress_budget_mbps"], float)
    assert values["ffserver.max_readers_per_stream"] == 8 and type(values["ffserver.max_readers_per_stream"]) is int
    assert values["governance.evict_high_priority"] is True
    stored = {r.key: json.loads(r.value) for r in models.SiteConfig.query.all()}
    assert stored["setting.ffserver.max_instances"] == 6


def test_public_ip_is_stripped_and_video_root_normalized(core_app, tmp_path):
    weird_root = str(tmp_path / "a" / ".." / "videos") + "/"
    updated = settings.update(
        {"network.public_ip": "  10.1.2.3  ", "storage.video_root": weird_root}
    )
    assert updated["values"]["network.public_ip"] == "10.1.2.3"
    assert updated["values"]["storage.video_root"] == str(tmp_path / "videos")


def test_invalid_update_does_not_persist_or_bump_revision(core_app):
    with pytest.raises(settings.SettingsValidationError):
        settings.update({"ffserver.max_instances": 0})
    assert settings.revision() == 0
    assert models.SiteConfig.query.count() == 0
    assert settings.get_value("ffserver.max_instances") == 10


def test_revision_conflict(core_app):
    settings.update({"ffserver.max_instances": 5})
    rev = settings.revision()
    assert rev == 1
    with pytest.raises(settings.RevisionConflict):
        settings.update({"ffserver.max_instances": 6}, expected_revision=rev + 1)
    assert settings.revision() == 1
    assert settings.get_value("ffserver.max_instances") == 5
    updated = settings.update({"ffserver.max_instances": 6}, expected_revision=rev)
    assert updated["revision"] == 2
    assert updated["values"]["ffserver.max_instances"] == 6


def test_revision_conflict_with_unchanged_values_still_bumps(core_app):
    # Writing an unchanged value is still an accepted update and bumps revision.
    settings.update({"ffserver.max_instances": 10})
    updated = settings.update({"ffserver.max_instances": 10})
    assert updated["revision"] == 2


def test_get_value_unknown_key_raises(core_app):
    with pytest.raises(KeyError):
        settings.get_value("does.not.exist")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "key,value",
    [
        ("ffserver.max_instances", 0),
        ("ffserver.max_instances", 65),
        ("ffserver.max_instances", -1),
        ("ffserver.max_instances", "abc"),
        ("ffserver.max_instances", "1.5"),
        ("ffserver.max_instances", True),
        ("ffserver.max_instances", 2.5),
        ("ffserver.max_instances", None),
        ("ffserver.max_streams_per_instance", 0),
        ("ffserver.max_streams_per_instance", 101),
        ("ffserver.max_readers_per_stream", 0),
        ("ffserver.max_readers_per_stream", 10001),
        ("ffserver.max_active_streams", 0),
        ("ffserver.max_active_streams", 1001),
        ("ffserver.drain_timeout_seconds", -1),
        ("ffserver.drain_timeout_seconds", 601),
        ("network.rtsp_port_start", 1023),
        ("network.rtsp_port_start", 65001),
        ("network.status_port_start", 1023),
        ("network.status_port_start", 65001),
        ("network.egress_budget_mbps", 0.5),
        ("network.egress_budget_mbps", 100001),
        ("network.egress_budget_mbps", "fast"),
        ("network.egress_budget_mbps", float("nan")),
        ("network.egress_budget_mbps", float("inf")),
        ("network.public_ip", ""),
        ("network.public_ip", "   "),
        ("network.public_ip", "http://10.0.0.1"),
        ("network.public_ip", "10.0.0.1/path"),
        ("network.public_ip", "bad host"),
        ("network.public_ip", "host:3700"),
        ("network.public_ip", "-bad.example"),
        ("network.public_ip", 123),
        ("network.public_ip", "a" * 254),
        ("storage.video_root", "relative/videos"),
        ("storage.video_root", "/"),
        ("storage.video_root", ""),
        ("storage.video_root", 123),
        ("storage.video_root", "/tmp/vi\x00deos"),
        ("storage.min_free_gb", -0.1),
        ("storage.min_free_gb", 1000001),
        ("storage.trash_retention_days", -1),
        ("storage.trash_retention_days", 3651),
        ("alerts.cpu_warn_pct", 0),
        ("alerts.cpu_warn_pct", 100),
        ("alerts.cpu_crit_pct", 100),
        ("alerts.capacity_crit_pct", 100),
        ("alerts.mem_warn_pct", 0),
        ("alerts.disk_warn_pct", 1.5),
        ("alerts.capacity_warn_pct", False),
        ("governance.mode", "automatic"),
        ("governance.mode", 1),
        ("governance.scan_pause_at", "always"),
        ("governance.evict_at", "warn"),
        ("governance.evict_high_priority", 1),
        ("governance.evict_high_priority", "true"),
        ("governance.sample_interval_s", 1),
        ("governance.sample_interval_s", 61),
        ("governance.sustain_s", -1),
        ("governance.sustain_s", 3601),
        ("governance.recover_s", -1),
        ("governance.cooldown_s", 3601),
        ("governance.hysteresis_pct", 21),
        ("governance.scan_probe_budget_per_min", 0),
        ("governance.scan_yield_ms", 60001),
        # Phase-2 scan settings
        ("scan.auto_enabled", 1),
        ("scan.auto_enabled", "true"),
        ("scan.auto_enabled", None),
        ("scan.interval_seconds", 29),
        ("scan.interval_seconds", 86401),
        ("scan.interval_seconds", "abc"),
        ("scan.interval_seconds", 30.5),
        ("scan.on_startup", "yes"),
        ("scan.require_root_marker", 0),
        ("scan.missing_grace_seconds", -1),
        ("scan.missing_grace_seconds", 604801),
        ("scan.missing_grace_seconds", True),
        # Phase-2 upload settings
        ("upload.enabled", "false"),
        ("upload.enabled", 0),
        ("upload.max_file_size_gb", 0),
        ("upload.max_file_size_gb", 1025),
        ("upload.max_file_size_gb", 2.5),
        ("upload.session_retention_hours", 0),
        ("upload.session_retention_hours", 169),
        ("upload.session_retention_hours", "24h"),
    ],
)
def test_single_value_validation_errors(core_app, key, value):
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({key: value})
    assert any(e["field"] == key for e in exc.value.errors), exc.value.errors
    assert settings.revision() == 0
    assert models.SiteConfig.query.count() == 0


def test_unknown_and_empty_patch_rejected(core_app):
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({"ffserver.no_such_key": 1, "network.bogus": "x"})
    assert _errors(exc) == {
        ("ffserver.no_such_key", "unknown_setting"),
        ("network.bogus", "unknown_setting"),
    }
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({})
    assert ("values", "required") in _errors(exc)
    with pytest.raises(settings.SettingsValidationError):
        settings.update([("ffserver.max_instances", 3)])
    assert settings.revision() == 0


@pytest.mark.parametrize(
    "patch",
    [
        {"alerts.cpu_warn_pct": 90},                    # equal to default crit 90
        {"alerts.cpu_warn_pct": 95},                    # above crit
        {"alerts.cpu_crit_pct": 80},                    # equal to default warn 80
        {"alerts.cpu_crit_pct": 70},                    # below warn
        {"alerts.mem_warn_pct": 90},
        {"alerts.disk_warn_pct": 95},
        {"alerts.bw_warn_pct": 90},
        {"alerts.clients_warn_pct": 90},
        {"alerts.capacity_warn_pct": 96},               # above capacity crit default 95
        {"alerts.capacity_crit_pct": 80},               # equal to default capacity warn 80
    ],
)
def test_threshold_ordering_rejected(core_app, patch):
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update(patch)
    fields = {e["field"] for e in exc.value.errors}
    assert fields
    alert_fields = {
        "alerts.%s_%s_pct" % (res, kind)
        for res in ("cpu", "mem", "disk", "bw", "clients", "capacity")
        for kind in ("warn", "crit")
    }
    assert fields <= alert_fields
    assert any(e["code"] in ("must_be_greater", "invalid_value") for e in exc.value.errors)
    assert settings.revision() == 0


def test_threshold_pair_update_accepts_consistent_values(core_app):
    updated = settings.update(
        {
            "alerts.cpu_warn_pct": 70,
            "alerts.cpu_crit_pct": 85,
            "alerts.capacity_warn_pct": 70,
            "alerts.capacity_crit_pct": 90,
            "alerts.disk_warn_pct": 60,
            "alerts.disk_crit_pct": 70,
        }
    )
    v = updated["values"]
    assert (v["alerts.cpu_warn_pct"], v["alerts.cpu_crit_pct"]) == (70, 85)
    assert (v["alerts.capacity_warn_pct"], v["alerts.capacity_crit_pct"]) == (70, 90)
    assert (v["alerts.disk_warn_pct"], v["alerts.disk_crit_pct"]) == (60, 70)


def test_threshold_cross_field_is_validated_against_existing_values(core_app):
    # Raise warn to 85 while crit stays 90: fine.
    settings.update({"alerts.cpu_warn_pct": 85})
    # Now lowering crit to 84 must fail even though only crit is in the patch.
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({"alerts.cpu_crit_pct": 84})
    assert any(e["field"] == "alerts.cpu_crit_pct" for e in exc.value.errors)
    # Raising crit above the stored warn succeeds.
    settings.update({"alerts.cpu_crit_pct": 95})
    assert settings.get_value("alerts.cpu_warn_pct") == 85
    assert settings.get_value("alerts.cpu_crit_pct") == 95


# ---------------------------------------------------------------------------
# Port range / cross-field rules
# ---------------------------------------------------------------------------
def test_rtsp_and_status_ranges_must_be_disjoint(core_app):
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({"network.status_port_start": 9101})
    assert ("network.status_port_start", "port_range_overlap") in _errors(exc)
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({"network.status_port_start": 9105, "ffserver.max_instances": 10})
    assert ("network.status_port_start", "port_range_overlap") in _errors(exc)
    # status range may sit immediately above/below the rtsp range
    ok = settings.update({"network.rtsp_port_start": 9200, "network.status_port_start": 9210})
    assert ok["values"]["network.status_port_start"] == 9210
    # 9100..9109 vs 10100..10109 is valid by default
    settings.update({"network.status_port_start": 10100})


def test_port_range_must_not_contain_backend_port(core_app):
    be_port = config.BE_PORT
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update(
            {"network.rtsp_port_start": be_port, "ffserver.max_instances": 10}
        )
    assert ("network.rtsp_port_start", "port_conflict") in _errors(exc)
    with pytest.raises(settings.SettingsValidationError) as exc:
        settings.update({"network.status_port_start": be_port})
    assert ("network.status_port_start", "port_conflict") in _errors(exc)


def test_port_ranges_do_not_conflict_with_backend_port_by_default(core_app):
    # Backend port 13700 in tests; defaults 9100-9109 / 10100-10109 are clear.
    assert not (9100 <= config.BE_PORT <= 9109)
    assert not (10100 <= config.BE_PORT <= 10109)
    settings.update({"network.rtsp_port_start": 9100, "network.status_port_start": 10100})


# ---------------------------------------------------------------------------
# Robustness against corrupted storage
# ---------------------------------------------------------------------------
def test_malformed_stored_values_fall_back_to_defaults(core_app, caplog):
    from vms.models import db

    db.session.add(models.SiteConfig("setting.ffserver.max_instances", "{not-json"))
    db.session.add(models.SiteConfig("setting.governance.mode", json.dumps("bogus-mode")))
    db.session.add(models.SiteConfig("setting.alerts.cpu_warn_pct", json.dumps(150)))
    db.session.add(models.SiteConfig("setting.unknown.key", json.dumps(1)))
    db.session.commit()
    flat = settings.get_flat()
    assert flat["ffserver.max_instances"] == 10       # malformed JSON -> default
    assert flat["governance.mode"] == "observe"        # invalid enum -> default
    assert flat["alerts.cpu_warn_pct"] == 80           # out-of-range -> default
    assert "unknown.key" not in flat
    # still a fully typed, complete mapping
    assert set(flat) == set(settings.get_defaults())


def test_update_after_corrupt_row_repairs_it(core_app):
    from vms.models import db

    db.session.add(models.SiteConfig("setting.ffserver.max_instances", "{not-json"))
    db.session.commit()
    updated = settings.update({"ffserver.max_instances": 7})
    assert updated["values"]["ffserver.max_instances"] == 7
    row = models.SiteConfig.query.filter_by(key="setting.ffserver.max_instances").one()
    assert json.loads(row.value) == 7
