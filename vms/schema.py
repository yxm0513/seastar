"""Database bootstrap helpers (SQLite, WAL, idempotent create_all)."""
from __future__ import annotations

import logging

from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from vms import config, models

log = logging.getLogger(__name__)
_INSTALLED = False


@event.listens_for(Engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record):
    # Only for SQLite connections; other engines have no cursor.execute PRAGMA.
    module = type(dbapi_connection).__module__ or ""
    if "sqlite" not in module and "sqlite" not in type(dbapi_connection).__name__.lower():
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA foreign_keys=ON")
    except Exception:  # pragma: no cover
        log.debug("sqlite pragma setup failed", exc_info=True)
    finally:
        cursor.close()


# Columns added after the first release; applied to existing SQLite databases
# with ALTER TABLE ADD COLUMN (SQLite cannot add multiple at once, constraints
# must be constants).  Fresh databases already get them from create_all.
_COLUMN_UPGRADES = {
    "RTSP": [
        ("updated_at", "DATETIME"),
        ("file_size", "BIGINT"),
        ("mtime_ns", "BIGINT"),
        ("missing_since", "DATETIME"),
    ],
    "scan": [
        ("trigger", "VARCHAR(16) NOT NULL DEFAULT 'manual'"),
        ("heartbeat_at", "DATETIME"),
        ("added_count", "INTEGER NOT NULL DEFAULT 0"),
        ("updated_count", "INTEGER NOT NULL DEFAULT 0"),
        ("missing_count", "INTEGER NOT NULL DEFAULT 0"),
        ("removed_count", "INTEGER NOT NULL DEFAULT 0"),
        ("unchanged_count", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "engine_instance": [
        ("observed_generation", "INTEGER NOT NULL DEFAULT 0"),
    ],
}


def _existing_columns(table):
    rows = models.db.session.execute(text('PRAGMA table_info("%s")' % table)).fetchall()
    return {row[1] for row in rows}


def _ensure_columns():
    for table, columns in _COLUMN_UPGRADES.items():
        try:
            present = _existing_columns(table)
        except Exception:
            continue
        if not present:
            continue
        for name, ddl in columns:
            if name in present:
                continue
            try:
                models.db.session.execute(text('ALTER TABLE "%s" ADD COLUMN %s %s' % (table, name, ddl)))
                models.db.session.commit()
                log.info("schema upgrade: added %s.%s", table, name)
            except Exception:
                models.db.session.rollback()
                log.warning("could not add column %s.%s", table, name, exc_info=True)


def _ensure_indexes():
    try:
        models.db.session.execute(text('CREATE INDEX IF NOT EXISTS ix_rtsp_path_file ON "RTSP" ("path", "file")'))
        models.db.session.commit()
    except Exception:
        models.db.session.rollback()


def ensure_schema():
    """Create tables if missing and add new columns/indexes to existing databases."""
    config.ensure_dirs()
    models.db.create_all()
    _ensure_columns()
    _ensure_indexes()
    return True


def database_path():
    return str(config.DB_PATH)


def healthcheck():
    try:
        models.db.session.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        models.db.session.remove()
