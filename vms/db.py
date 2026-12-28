"""Native SQLAlchemy 2.x database layer for SeaStar.

The web app and the agent process share one SQLite database.  ``db.session``
is a ``scoped_session`` (thread/task local), so neither Flask application
contexts nor ORM-specific extensions are required.  ``Model.query`` stays
available via ``query_property()`` to keep query call sites concise.
"""
from __future__ import annotations

import contextlib
from typing import Iterator

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    create_engine,
    event,
    text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Session,
    Query,
    backref,
    relationship,
    scoped_session,
    sessionmaker,
)

from vms import config


class Base(DeclarativeBase):
    pass


class _Database:
    """Small facade exposing the SQLAlchemy primitives used by vms."""

    Model = Base
    Column = Column
    Integer = Integer
    BigInteger = BigInteger
    String = String
    Text = Text
    Boolean = Boolean
    DateTime = DateTime
    Float = Float
    ForeignKey = ForeignKey
    Index = Index
    backref = staticmethod(backref)
    relationship = staticmethod(relationship)
    text = staticmethod(text)

    def __init__(self):
        self.engine = None
        self.session = scoped_session(sessionmaker(autoflush=False, expire_on_commit=True))
        Base.query = self.session.query_property()

    def init_engine(self, db_path=None) -> None:
        """Bind the engine; safe to call repeatedly (e.g. after env changes)."""
        path = str(db_path or config.DB_PATH)
        if self.engine is not None and str(self.engine.url.database) == path:
            return
        if self.engine is not None:
            self.session.remove()
            self.engine.dispose()
        self.engine = create_engine(
            "sqlite:///" + path,
            connect_args={"timeout": 15, "check_same_thread": False},
            pool_pre_ping=True,
            future=True,
        )
        self.session.configure(bind=self.engine)

    def init_app(self, app=None, db_path=None):
        """Compatibility entrypoint; FastAPI has no application-context binding."""
        self.init_engine(db_path)
        return app

    def create_all(self):
        self.init_engine()
        Base.metadata.create_all(bind=self.engine)

    def drop_all(self):
        self.init_engine()
        Base.metadata.drop_all(bind=self.engine)

    @contextlib.contextmanager
    def session_context(self) -> Iterator:
        """Release the session on exit without committing (releases the scoped session on exit)."""
        self.init_engine()
        try:
            yield self.session
        finally:
            self.session.remove()

    @contextlib.contextmanager
    def session_scope(self) -> Iterator:
        """Transactional scope that rolls back on error and always releases."""
        self.init_engine()
        try:
            yield self.session
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        finally:
            self.session.remove()


db = _Database()
db.init_engine()


class _WriteEpoch:
    """Monotonic counter bumped on every local commit (used for read caching)."""

    def __init__(self):
        self.value = 0

    def __call__(self) -> int:
        return self.value


write_epoch = _WriteEpoch()


@event.listens_for(Session, "after_commit")
def _bump_write_epoch(_session):
    write_epoch.value += 1
