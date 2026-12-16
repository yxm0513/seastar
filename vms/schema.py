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


def ensure_schema():
    """Create tables if missing. Safe to call repeatedly."""
    config.ensure_dirs()
    models.db.create_all()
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
