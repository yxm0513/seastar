"""Database bootstrap helpers (SQLite, WAL, idempotent create_all)."""
from __future__ import annotations

import contextlib
import logging

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None

from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from vms import config, models

log = logging.getLogger(__name__)
_INSTALLED = False


@contextlib.contextmanager
def _schema_lock():
    """Serialize schema bootstrap across gunicorn workers and the agent."""
    handle = None
    if fcntl is not None:
        try:
            lock_path = config.DATA_DIR / ".schema.lock"
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(lock_path, "a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except OSError:
            if handle is not None:
                handle.close()
                handle = None
    try:
        yield
    finally:
        if handle is not None:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()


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
        cursor.execute("PRAGMA cache_size=-16000")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA mmap_size=134217728")
    except Exception:  # pragma: no cover
        log.debug("sqlite pragma setup failed", exc_info=True)
    finally:
        cursor.close()


# Columns added after the first release; applied to existing SQLite databases
# with ALTER TABLE ADD COLUMN (SQLite cannot add multiple at once, constraints
# must be constants).  Fresh databases already get them from create_all.
_COLUMN_UPGRADES = {
    "user": [
        ("created_at", "DATETIME"),
        ("token_version", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "RTSP": [
        ("updated_at", "DATETIME"),
        ("file_size", "BIGINT"),
        ("mtime_ns", "BIGINT"),
        ("missing_since", "DATETIME"),
        ("instance_id", "INTEGER"),
        ("assignment_state", "VARCHAR(16) NOT NULL DEFAULT 'pending'"),
    ],
    "scan": [
        ("state", "VARCHAR(16) NOT NULL DEFAULT 'queued'"),
        ("phase", "VARCHAR(32) DEFAULT ''"),
        ("cancel_requested", "BOOLEAN NOT NULL DEFAULT 0"),
        ("paused_reason", "VARCHAR(128) DEFAULT ''"),
        ("total_files", "INTEGER NOT NULL DEFAULT 0"),
        ("processed_files", "INTEGER NOT NULL DEFAULT 0"),
        ("error", "TEXT DEFAULT ''"),
        ("started_at", "DATETIME"),
        ("finished_at", "DATETIME"),
        ("created_at", "DATETIME"),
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
    statements = [
        'CREATE INDEX IF NOT EXISTS ix_rtsp_path_file ON "RTSP" ("path", "file")',
        'CREATE INDEX IF NOT EXISTS ix_rtsp_status ON "RTSP" ("status")',
        'CREATE INDEX IF NOT EXISTS ix_scan_state ON "scan" ("state")',
        'CREATE INDEX IF NOT EXISTS ix_scan_created_at ON "scan" ("created_at")',
    ]
    for stmt in statements:
        try:
            models.db.session.execute(text(stmt))
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()


def ensure_schema():
    """Create tables if missing and add new columns/indexes to existing databases."""
    config.ensure_dirs()
    with _schema_lock():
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
