"""Migration CLI tests: legacy ffserver/test.db -> new schema (python -m vms.migrate_legacy)."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "legacy"
LEGACY_DB = FIXTURES / "legacy.db"
FFCONF_DIR = FIXTURES


def _run_migration(tmp_path, *extra_args, data_dir=None, env_extra=None, legacy_db=None):
    data_dir = Path(data_dir or tmp_path / "data")
    env = os.environ.copy()
    env["SEASTART_DATA_DIR"] = str(data_dir)
    env["SEASTART_DB_PATH"] = str(data_dir / "db" / "seastart.db")
    env["SEASTART_VIDEO_ROOT"] = str(tmp_path / "videos")
    env.pop("SEASTART_SETUP_TOKEN", None)
    if env_extra:
        env.update(env_extra)
    cmd = [
        sys.executable, "-m", "vms.migrate_legacy",
        "--legacy-db", str(legacy_db or LEGACY_DB),
        "--ffconf-dir", str(FFCONF_DIR),
        "--json",
        *extra_args,
    ]
    proc = subprocess.run(cmd, cwd=str(Path(__file__).resolve().parents[1]), env=env,
                          capture_output=True, text=True, timeout=120)
    result = _parse_json(proc.stdout)
    return proc, result, data_dir / "db" / "seastart.db"


def _parse_json(stdout):
    """The --json summary is pretty-printed; ignore any leading log lines."""
    text = (stdout or "").strip()
    if not text:
        return None
    start = text.find("{")
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except ValueError:
        return None


def _rows(db_path, sql, params=()):
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(sql, params).fetchall()]
    finally:
        con.close()


def _legacy_counts():
    con = sqlite3.connect(str(LEGACY_DB))
    try:
        return {
            table: con.execute('SELECT COUNT(*) FROM "%s"' % table).fetchone()[0]
            for table in ("RTSP", "scan", "user", "markdown")
        }
    finally:
        con.close()


def test_migration_cli_imports_legacy_fixture(tmp_path):
    legacy = _legacy_counts()
    video_root = tmp_path / "videos"
    proc, result, db_path = _run_migration(
        tmp_path, "--video-root", str(video_root), "--desired", "stopped"
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert result is not None, (proc.stdout, proc.stderr)
    assert result["ok"] is True
    assert result["target_db"] == str(db_path)
    assert db_path.is_file()
    # The fixture has RTSP rows on all ten legacy ports 9100-9109 and ffconf
    # files for only 9100/9101; every port referenced by a row must get an
    # EngineInstance regardless of whether its .conf file was copied.
    expected_ports = list(range(9100, 9110))
    assert result["ports"] == expected_ports
    assert [inst["port"] for inst in result["instances"]] == expected_ports
    for idx, inst in enumerate(result["instances"]):
        assert inst["conf"] == "%d.yml" % (9100 + idx)
        assert inst["api_port"] == 10100 + idx
        assert inst["desired"] == "stopped"
    assert result["users"] == legacy["user"] == 1
    assert result["rtsps"] == legacy["RTSP"] == 92
    assert result["scans"] == legacy["scan"] == 23
    assert result["markdown"] == legacy["markdown"] == 1
    assert result["pending"] == 0   # every legacy row had a port -> active
    # legacy ffserver config files are not modified or converted
    assert (FFCONF_DIR / "ffconf-9100.conf").is_file()

    # --- target DB contents ---
    instances = _rows(db_path, "SELECT * FROM engine_instance ORDER BY port")
    assert [r["port"] for r in instances] == expected_ports
    assert all(r["observed_state"] == "stopped" for r in instances)
    assert all(r["desired_state"] == "stopped" for r in instances)
    assert all(r["api_port"] == 10100 + i for i, r in enumerate(instances))
    by_port = {r["port"]: r["id"] for r in instances}

    legacy_rtsps = _rows(LEGACY_DB, 'SELECT * FROM "RTSP" ORDER BY id')
    legacy_ids = [row["id"] for row in legacy_rtsps]
    rtsps = _rows(db_path, 'SELECT * FROM "RTSP" ORDER BY id')
    assert len(rtsps) == 92
    # Legacy ids have a gap (1-8, 10-93).  They MUST be preserved: the old URLs
    # are path-keyed by id and the agent renders MediaMTX paths from RTSP.id, so
    # renumbering rows would leave most preserved URLs pointing at missing paths.
    assert [row["id"] for row in rtsps] == legacy_ids
    assert 9 not in {row["id"] for row in rtsps}
    assert max(legacy_ids) == 93
    # every imported row is active, assigned to the instance for its legacy port,
    # with its path rewritten to --video-root and its original URL preserved
    for row, old in zip(rtsps, legacy_rtsps):
        assert row["id"] == old["id"]
        assert row["path"] == str(video_root)
        assert row["assignment_state"] == "active"
        assert row["instance_id"] in set(by_port.values())
        assert row["ff_conf"].endswith(".yml")
        port = int(old["ff_conf"].split(".")[0])
        assert row["instance_id"] == by_port[port]
        # URL kept verbatim and its path suffix equals the row id (MediaMTX path)
        assert row["rtsp"] == old["rtsp"] == "rtsp://127.0.0.1:%d/%d" % (port, row["id"])
    # spot check the row after the id gap: legacy id 10 (83.mp4) keeps URL /10
    gapped = next(row for row in rtsps if row["file"] == "83.mp4")
    assert gapped["id"] == 10 and gapped["rtsp"] == "rtsp://127.0.0.1:9101/10"
    # spot checks against the legacy fixture
    legacy_first = _rows(LEGACY_DB, 'SELECT * FROM "RTSP" WHERE id=1')[0]
    first = rtsps[0]
    assert first["id"] == 1
    assert first["md5"] == legacy_first["md5"]
    assert first["file"] == legacy_first["file"]
    assert first["path"] == str(video_root)
    assert first["thumbnail"] == legacy_first["thumbnail"]
    assert first["tags"] == legacy_first["tags"]
    assert first["comments"] == legacy_first["comments"]
    assert first["info"] == legacy_first["info"]
    assert first["rtsp"] == legacy_first["rtsp"] == "rtsp://127.0.0.1:9100/1"
    # the original path from the legacy DB is no longer referenced
    assert not _rows(db_path, 'SELECT id FROM "RTSP" WHERE path LIKE ?', ("/Users/%",))

    # legacy users keep their password hash (no plaintext!)
    users = _rows(db_path, "SELECT * FROM user")
    legacy_user = _rows(LEGACY_DB, 'SELECT * FROM "user"')[0]
    assert len(users) == 1
    assert users[0]["name"] == legacy_user["name"]
    assert users[0]["admin"] == 1
    assert users[0]["pwd"] == legacy_user["pwd"]
    assert users[0]["pwd"] != "admin" and "placeholder" not in users[0]["pwd"]
    assert users[0]["token_version"] == 0

    # scans keep their terminal outcome: 1 -> success, -1 -> failed, 2 -> stopped
    scans = _rows(db_path, "SELECT * FROM scan ORDER BY id")
    assert len(scans) == 23
    legacy_scans = _rows(LEGACY_DB, "SELECT * FROM scan ORDER BY id")
    for scan, old in zip(scans, legacy_scans):
        assert scan["status"] == old["status"]
        assert scan["percentage"] == old["percentage"]
        expected_state = {1: "success", -1: "failed", 2: "stopped", None: "stopped"}.get(old["status"])
        assert scan["state"] == expected_state, (scan["id"], old["status"], scan["state"])
        # Phase-2 scan columns get safe defaults for imported history
        assert scan["trigger"] == "manual"
        assert scan["heartbeat_at"] is None
        for count_col in ("added_count", "updated_count", "missing_count",
                          "removed_count", "unchanged_count"):
            assert scan[count_col] == 0, (scan["id"], count_col)
    # Phase-2 schema is present on the migrated DB (empty upload table, RTSP
    # incremental/missing columns default to "never fingerprinted / not missing")
    assert _rows(db_path, "SELECT COUNT(*) AS n FROM upload_session")[0]["n"] == 0
    for row in rtsps:
        assert row["missing_since"] is None
        assert row["file_size"] is None and row["mtime_ns"] is None
        assert row["updated_at"] is not None
    # unfinished legacy scans (status NULL) were marked stopped, not left active
    assert not _rows(db_path, "SELECT id FROM scan WHERE state IN ('queued','running','paused','stopping')")
    # RTSP.scan_id remaps to the new scan ids and stays linked
    linked = [r for r in rtsps if r["scan_id"] is not None]
    assert len(linked) == 92
    assert {r["scan_id"] for r in linked} <= {s["id"] for s in scans}

    # markdown imported with authors detached (legacy user ids are not preserved)
    mds = _rows(db_path, "SELECT * FROM markdown")
    assert len(mds) == 1 and mds[0]["name"] == "ddd" and mds[0]["content"] == "dddd"
    assert mds[0]["created_by"] is None and mds[0]["updated_by"] is None

    # installed flag set because the legacy site had users
    site = {r["key"]: r["value"] for r in _rows(db_path, "SELECT * FROM site_config")}
    assert site.get("installed") == "OK"
    # stream_count cache populated
    assert all(r["stream_count"] > 0 for r in instances)
    assert sum(r["stream_count"] for r in instances) == 92


def test_migration_preserves_working_password_hash(tmp_path):
    # Copy the legacy DB and inject a known Werkzeug hash: migration must copy it
    # verbatim so the old admin password keeps working after cutover.
    legacy_copy = tmp_path / "legacy-known.db"
    shutil.copyfile(LEGACY_DB, legacy_copy)
    known_hash = generate_password_hash("legacy-pass-123")
    con = sqlite3.connect(str(legacy_copy))
    try:
        con.execute("UPDATE user SET pwd=? WHERE id=1", (known_hash,))
        con.commit()
    finally:
        con.close()
    proc, result, db_path = _run_migration(
        tmp_path, "--video-root", str(tmp_path / "videos"), legacy_db=legacy_copy
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert result["ok"] is True
    users = _rows(db_path, "SELECT * FROM user")
    assert len(users) == 1
    assert users[0]["pwd"] == known_hash
    assert check_password_hash(users[0]["pwd"], "legacy-pass-123") is True
    assert check_password_hash(users[0]["pwd"], "wrong-password") is False


def test_migration_desired_running_and_public_ip(tmp_path):
    proc, result, db_path = _run_migration(
        tmp_path,
        "--video-root", str(tmp_path / "videos"),
        "--desired", "running",
        "--public-ip", "10.20.30.40",
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert result["ok"] is True
    instances = _rows(db_path, "SELECT * FROM engine_instance ORDER BY port")
    assert all(r["desired_state"] == "running" for r in instances)
    assert all(r["observed_state"] == "stopped" for r in instances)   # processes are not started by migration
    site = {r["key"]: r["value"] for r in _rows(db_path, "SELECT * FROM site_config")}
    assert json.loads(site["setting.network.public_ip"]) == "10.20.30.40"
    # existing legacy URLs are preserved verbatim even when public_ip changes
    row1 = _rows(db_path, 'SELECT * FROM "RTSP" WHERE id=1')[0]
    assert row1["rtsp"] == "rtsp://127.0.0.1:9100/1"


def test_migration_refuses_non_empty_target_unless_force(tmp_path):
    args = ("--video-root", str(tmp_path / "videos"))
    proc, result, db_path = _run_migration(tmp_path, *args)
    assert proc.returncode == 0 and result["ok"] is True
    assert _rows(db_path, 'SELECT COUNT(*) AS n FROM "RTSP"')[0]["n"] == 92
    # second run without --force: refused, target untouched
    proc2, result2, db_path2 = _run_migration(tmp_path, *args)
    assert proc2.returncode != 0
    assert "already has data" in (proc2.stdout + proc2.stderr)
    assert result2 is None or result2.get("ok") is not True
    assert _rows(db_path, 'SELECT COUNT(*) AS n FROM "RTSP"')[0]["n"] == 92
    assert _rows(db_path, "SELECT COUNT(*) AS n FROM engine_instance")[0]["n"] == 10
    # with --force the existing rows are kept and duplicates are skipped
    proc3, result3, _ = _run_migration(tmp_path, *args, "--force")
    assert proc3.returncode == 0, (proc3.stdout, proc3.stderr)
    assert result3["ok"] is True
    assert result3["rtsps"] == 0 and result3["users"] == 0 and result3["markdown"] == 0
    assert result3["pending"] == 0
    assert _rows(db_path, 'SELECT COUNT(*) AS n FROM "RTSP"')[0]["n"] == 92
    assert _rows(db_path, "SELECT COUNT(*) AS n FROM user")[0]["n"] == 1
    assert _rows(db_path, "SELECT COUNT(*) AS n FROM scan")[0]["n"] == 23
    assert _rows(db_path, "SELECT COUNT(*) AS n FROM markdown")[0]["n"] == 1
    assert _rows(db_path, "SELECT COUNT(*) AS n FROM engine_instance")[0]["n"] == 10


def test_migration_missing_legacy_db_fails(tmp_path):
    proc, result, db_path = _run_migration(
        tmp_path, legacy_db=tmp_path / "does-not-exist.db"
    )
    assert proc.returncode != 0
    assert "legacy database not found" in (proc.stdout + proc.stderr)
    assert not db_path.exists() or _rows(db_path, 'SELECT COUNT(*) AS n FROM "RTSP"')[0]["n"] == 0


def test_migration_handles_rows_without_ffconf_mapping_as_pending(tmp_path):
    # A legacy row whose port cannot be derived (no ff_conf, no rtsp port, and
    # multiple ffconf files) must still be imported, as pending rather than lost.
    legacy_copy = tmp_path / "legacy-unmapped.db"
    shutil.copyfile(LEGACY_DB, legacy_copy)
    con = sqlite3.connect(str(legacy_copy))
    try:
        con.execute("UPDATE RTSP SET ff_conf='', rtsp='' WHERE id=92")
        pending_file = con.execute("SELECT file FROM RTSP WHERE id=92").fetchone()[0]
        con.execute("DELETE FROM RTSP WHERE id=91")   # keep row count deterministic
        con.commit()
    finally:
        con.close()
    # empty ffconf dir -> port cannot be inferred at all
    empty_dir = tmp_path / "no-ffconf"
    empty_dir.mkdir()
    env = os.environ.copy()
    data_dir = tmp_path / "data-pending"
    env.update({
        "SEASTART_DATA_DIR": str(data_dir),
        "SEASTART_DB_PATH": str(data_dir / "db" / "seastart.db"),
        "SEASTART_VIDEO_ROOT": str(tmp_path / "videos"),
    })
    env.pop("SEASTART_SETUP_TOKEN", None)
    proc = subprocess.run(
        [sys.executable, "-m", "vms.migrate_legacy", "--legacy-db", str(legacy_copy),
         "--ffconf-dir", str(empty_dir), "--video-root", str(tmp_path / "videos"), "--json"],
        cwd=str(Path(__file__).resolve().parents[1]), env=env,
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    result = _parse_json(proc.stdout)
    # rows with empty ff_conf/rtsp cannot be mapped; one (id 92) stays pending
    assert result["ok"] is True
    assert result["rtsps"] == 91
    assert result["pending"] == 1
    db_path = data_dir / "db" / "seastart.db"
    pending_rows = _rows(db_path, 'SELECT * FROM "RTSP" WHERE assignment_state = ?', ("pending",))
    assert len(pending_rows) == 1
    pending = pending_rows[0]
    assert pending["id"] == 92
    assert pending["file"] == pending_file
    assert pending["instance_id"] is None
    assert pending["rtsp"] == "" and pending["ff_conf"] == ""
    assert not _rows(db_path, 'SELECT id FROM "RTSP" WHERE assignment_state = ? AND instance_id IS NOT NULL', ("pending",))
    # mapped rows still work without ffconf files (port from rtsp/ff_conf)
    active = _rows(db_path, 'SELECT * FROM "RTSP" WHERE id=1')[0]
    assert active["assignment_state"] == "active" and active["rtsp"] == "rtsp://127.0.0.1:9100/1"
