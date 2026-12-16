"""Migrate a legacy SeaStar/ffserver database + config files into the new schema.

Usage:
  SEASTART_DATA_DIR=/data python -m vms.migrate_legacy \
      --legacy-db /path/to/old/test.db --ffconf-dir /path/to/old/ffconf \
      [--video-root /smb] [--desired stopped|running] [--force] [--json]

What it does:
  * reads the old SQLite tables (RTSP, Scan, User, site_config, markdown)
  * recreates EngineInstance rows for every legacy RTSP port found in
    <port>.conf (or ffconf-<port>.conf) files, preserving the old port/URL
      so existing rtsp://host:9100..:<id> URLs keep working after cutover
  * imports users with their existing password hashes (rotate them afterwards),
    scans, markdown and RTSP records as pending/active according to their old
    ff_conf mapping
  * writes the target DB configured by SEASTART_DATA_DIR / SEASTART_DB_PATH
  * refuses to touch a non-empty target unless --force is given

It does NOT modify the legacy files and does NOT start processes.  Stop the old
ffserver/cron/pm2 control paths before starting the new agent on the same ports.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from vms import config, create_app, models, settings
from vms.engine import mediamtx as engine


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _table_exists(con, name):
    row = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def _rows(con, table):
    if not _table_exists(con, table):
        return []
    try:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute('SELECT * FROM "%s"' % table).fetchall()]
    except sqlite3.Error:
        return []


def load_ffconf_files(ffconf_dir):
    """Return {port: set(stream_ids)} from <port>.conf / ffconf-<port>.conf files."""
    mapping = {}
    if not ffconf_dir or not os.path.isdir(ffconf_dir):
        return mapping
    for name in sorted(os.listdir(ffconf_dir)):
        m = re.search(r"(\d+)\.conf$", name)
        if not m:
            continue
        port = int(m.group(1))
        path = os.path.join(ffconf_dir, name)
        try:
            text = open(path, "r", encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        ids = [int(x) for x in re.findall(r"<Stream\s+(\d+)>", text)]
        ids += [int(x) for x in re.findall(r"<Stream\s+(\d+)>", text)]
        mapping[port] = sorted(set(ids))
    return mapping


def _legacy_port_for(row, ff_map):
    ff = (row.get("ff_conf") or "").strip()
    if ff:
        m = re.search(r"(\d+)\.conf$", ff)
        if m:
            return int(m.group(1))
    rtsp = row.get("rtsp") or ""
    m = re.search(r"rtsp://[^/:]+:(\d+)/", rtsp)
    if m:
        return int(m.group(1))
    if len(ff_map) == 1:
        return next(iter(ff_map))
    return None


def migrate(args):
    app = create_app(register_blueprints=False)
    config.ensure_dirs()
    legacy_db = os.path.abspath(os.path.expanduser(args.legacy_db))
    if not os.path.isfile(legacy_db):
        raise SystemExit("legacy database not found: %s" % legacy_db)
    con = sqlite3.connect("file:%s?mode=ro" % legacy_db, uri=True)
    try:
        old_rtsp = _rows(con, "RTSP")
        old_users = _rows(con, "user")
        old_scans = _rows(con, "scan")
        old_markdown = _rows(con, "markdown")
        old_site = {r.get("key"): r.get("value") for r in _rows(con, "site_config")}
    finally:
        con.close()
    ff_map = load_ffconf_files(args.ffconf_dir)
    legacy_root = None
    for r in old_rtsp:
        p = r.get("path") or ""
        if p:
            legacy_root = p
            break
    target_root = os.path.abspath(os.path.expanduser(args.video_root)) if args.video_root else None

    # resolve ports for all legacy rows; build expected engine instances
    ports = set(ff_map.keys())
    for r in old_rtsp:
        p = _legacy_port_for(r, ff_map)
        if p is not None:
            ports.add(p)
    # derive port->stream id mapping; fall back to ff_conf filename/rtsp
    result = {"target_db": str(config.DB_PATH), "instances": [], "users": 0, "rtsps": 0,
              "scans": 0, "markdown": 0, "pending": 0, "ports": sorted(ports)}

    with app.app_context():
        existing_instances = models.EngineInstance.query.count()
        existing_rtsp = models.RTSP.query.count()
        existing_users = models.User.query.count()
        if (existing_instances or existing_rtsp or existing_users) and not args.force:
            raise SystemExit(
                "target database %s already has data (instances=%d rtsp=%d users=%d); "
                "use a fresh SEASTART_DATA_DIR or --force" % (config.DB_PATH, existing_instances, existing_rtsp, existing_users)
            )
        # target may have settings; use them for port ranges/public IP
        flat = settings.get_flat()
        rtsp_start = int(flat["network.rtsp_port_start"])
        status_start = int(flat["network.status_port_start"])
        max_instances = int(flat["ffserver.max_instances"])
        public_ip = flat["network.public_ip"]
        if args.public_ip:
            flat = settings.update({"network.public_ip": args.public_ip})["values"]
            public_ip = flat["network.public_ip"]

        # Validate ports fit within configured ranges; if not, adjust settings
        # only when the user has not explicitly changed them? Simpler: require
        # them to be within range or raise a clear error.
        bad_ports = [p for p in ports if not (rtsp_start <= p < rtsp_start + max_instances)]
        if bad_ports:
            # expand ranges to cover legacy ports by shifting start down if safe
            min_port = min(ports)
            max_port = max(ports)
            if len(ports) > max_instances:
                raise SystemExit("legacy uses %d RTSP ports but ffserver.max_instances=%d; raise the setting and retry" % (len(ports), max_instances))
            new_start = min_port
            new_status = status_start
            # place status range after rtsp range if it would overlap
            if not (new_start + max_instances - 1 < new_status):
                new_status = new_start + max_instances
            updates = {"network.rtsp_port_start": new_start, "network.status_port_start": new_status}
            flat = settings.update(updates)["values"]
            rtsp_start = new_start
            status_start = new_status
            result["settings_adjusted"] = updates

        instances = {}
        for port in sorted(ports):
            api_port = status_start + (port - rtsp_start)
            inst = models.EngineInstance.query.filter_by(port=port).first()
            if inst is None:
                inst = models.EngineInstance(
                    port=port, api_port=api_port, conf_name=engine.conf_name(port),
                    desired_state=args.desired, observed_state="stopped",
                    generation=0, observed_generation=0, restart_count=0, auto_evicted=False,
                )
                models.db.session.add(inst)
                models.db.session.flush()
            instances[port] = inst
        models.db.session.commit()
        result["instances"] = [{"port": i.port, "api_port": i.api_port, "conf": i.conf_name,
                                "desired": i.desired_state} for i in instances.values()]

        # Users (import hashes; no plaintext known). Preserve admin flags.
        used_names = {u.name for u in models.User.query.all()}
        for row in old_users:
            name = (row.get("name") or "").strip()
            pwd = row.get("pwd") or ""
            if not name or name in used_names or not pwd:
                continue
            u = models.User(name=name, password="migrate-placeholder", admin=bool(row.get("admin")))
            u.pwd = pwd
            u.token_version = int(row.get("token_version") or 0)
            u.created_at = _parse_dt(row.get("created_at")) or models.utcnow()
            models.db.session.add(u)
            used_names.add(name)
            result["users"] += 1
        models.db.session.commit()

        # Settings boot flag: if legacy installed (or users imported), mark installed.
        if str(old_site.get("installed") or "").upper() in ("OK", "1", "TRUE") or result["users"]:
            row = models.SiteConfig.query.filter_by(key="installed").first()
            if row is None:
                models.db.session.add(models.SiteConfig("installed", "OK"))
            else:
                row.value = "OK"
            models.db.session.commit()

        # Scans (history only; unfinished legacy scans are marked stopped).
        # Preserve scan ids on a fresh target; on --force skip scan import when
        # the target already has history to keep it idempotent.
        scan_map = {}
        existing_scans = models.Scan.query.count()
        for row in ([] if (existing_scans and args.force) else old_scans):
            old_status = row.get("status")
            if old_status == 1:
                state, status = "success", 1
            elif old_status == -1:
                state, status = "failed", -1
            else:
                state, status = "stopped", 2
            sc = models.Scan(
                id=(int(row["id"]) if row.get("id") is not None and models.db.session.get(models.Scan, int(row["id"])) is None else None),
                percentage=int(row.get("percentage") or 0), status=status,
                md5=str(row.get("md5") or ""), log=str(row.get("log") or "")[:MAX_LEGACY_LOG],
                state=state, phase="legacy", total_files=0, processed_files=0,
                error="", started_at=None, finished_at=models.utcnow(),
                created_at=_parse_dt(row.get("created_at")) or models.utcnow(),
            )
            models.db.session.add(sc)
            models.db.session.flush()
            scan_map[row.get("id")] = sc.id
            result["scans"] += 1
        models.db.session.commit()

        # Markdown pages
        for row in old_markdown:
            name = (row.get("name") or "").strip()
            if not name or models.Markdown.query.filter_by(name=name).first():
                continue
            md = models.Markdown(name=name, content=row.get("content") or "", created_by=None)
            md.created_date = _parse_dt(row.get("created_date")) or models.utcnow()
            md.updated_date = _parse_dt(row.get("updated_date")) or md.created_date
            md.created_by = None
            md.updated_by = None
            models.db.session.add(md)
            result["markdown"] += 1
        models.db.session.commit()

        # RTSP rows
        for row in old_rtsp:
            old_id = row.get("id")
            port = _legacy_port_for(row, ff_map)
            inst = instances.get(port)
            old_file = row.get("file") or ""
            old_path = row.get("path") or ""
            new_path = old_path
            if target_root:
                new_path = target_root
            # Idempotent on --force: skip records already imported (same path/file)
            # and skip a legacy id that is already occupied by a different row.
            duplicate = models.RTSP.query.filter_by(path=new_path, file=old_file).first()
            if duplicate is not None:
                continue
            if old_id is not None and models.db.session.get(models.RTSP, int(old_id)) is not None:
                result["skipped"] = result.get("skipped", 0) + 1
                continue
            md5 = row.get("md5") or ""
            item = models.RTSP(
                id=(int(old_id) if old_id is not None else None),
                md5=md5, rtsp="", file=old_file, path=new_path, ff_conf="",
                thumbnail=row.get("thumbnail") or "", tags=row.get("tags") or "",
                info=row.get("info") or "", comments=row.get("comments") or "",
                status=row.get("status"), scan_id=scan_map.get(row.get("scan_id")),
                date_added=_parse_dt(row.get("date_added")) or models.utcnow(),
                assignment_state="pending", instance_id=None,
            )
            if inst is not None:
                item.instance_id = inst.id
                item.ff_conf = inst.conf_name
                item.assignment_state = "active"
            else:
                result["pending"] += 1
            models.db.session.add(item)
            models.db.session.flush()
            if inst is not None:
                # Keep legacy ids (and therefore legacy URLs) stable.  The URL
                # path is the MediaMTX path = new record id; with preserved ids
                # both match.  Only synthesize a URL when legacy had none.
                old_rtsp = (row.get("rtsp") or "").strip()
                item.rtsp = old_rtsp or library_build(public_ip, port, item.id)
                models.db.session.commit()
            result["rtsps"] += 1
        models.db.session.commit()

        # Update instance stream counts (cache field; agent refreshes)
        for inst in instances.values():
            inst.stream_count = models.RTSP.query.filter_by(instance_id=inst.id).count()
        models.db.session.commit()

        # Update stored public IP if requested or legacy vms.json ip existed and
        # target still has the default loopback.
        legacy_ip = old_site.get("ip") or old_site.get("ip_address")
        if args.auto_public_ip and legacy_ip and legacy_ip not in ("0.0.0.0", "127.0.0.1"):
            try:
                flat = settings.update({"network.public_ip": legacy_ip})["values"]
                result["public_ip"] = legacy_ip
            except settings.SettingsValidationError:
                pass

    result["ok"] = True
    return result


def library_build(public_ip, port, rtsp_id):
    from vms import library
    return library.build_rtsp_url(public_ip, port, rtsp_id)


MAX_LEGACY_LOG = 32768


def main(argv=None):
    parser = argparse.ArgumentParser(description="Migrate legacy SeaStar ffserver data into the new schema")
    parser.add_argument("--legacy-db", default=str(config.DATA_DIR / "db" / "test.db"),
                        help="path to legacy SQLite DB (default: <data>/db/test.db)")
    parser.add_argument("--ffconf-dir", default=str(Path(config.BASE_DIR) / "data" / "ffconf"),
                        help="directory containing legacy <port>.conf / ffconf-<port>.conf files")
    parser.add_argument("--video-root", default=None,
                        help="optional new video root: rewrite every imported record's path to this directory")
    parser.add_argument("--desired", choices=["stopped", "running"], default="stopped",
                        help="desired state for imported EngineInstance rows (default stopped for safe cutover)")
    parser.add_argument("--public-ip", default=None, help="set network.public_ip for the target")
    parser.add_argument("--auto-public-ip", action="store_true",
                        help="also import legacy ip_address/ip setting when it is not 0.0.0.0/127.0.0.1")
    parser.add_argument("--force", action="store_true", help="allow importing into a non-empty target DB")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON summary")
    args = parser.parse_args(argv)
    try:
        result = migrate(args)
    except SystemExit:
        raise
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print("migration failed: %s" % exc, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("Migration complete -> %s" % result["target_db"])
        print("  engine instances: %s" % ", ".join("%s(%s)" % (i["port"], i["desired"]) for i in result["instances"]) or "none")
        print("  users: %(users)s  rtsps: %(rtsps)s  pending: %(pending)s  scans: %(scans)s  markdown: %(markdown)s" % result)
        print("  legacy ffserver configs: %s" % result["ports"])
        print("Next: stop old cron/pm2/ffserver processes on these ports, start the web + agent,")
        print("      then start/review the imported instances (default desired=stopped).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
