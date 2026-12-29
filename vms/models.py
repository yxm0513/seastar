"""SQLAlchemy models for SeaStar.

Data model summary:
  EngineInstance  one MediaMTX process / RTSP port group
  RTSP            a video record (pending until assigned to an instance)
  Scan            one scan job (queued/running/paused/...)
  User, SiteConfig, RuntimeState, AuditLog, Markdown

The web process and the agent process share this SQLite database. The agent is
the only process that mutates EngineInstance observed state and engine config;
web requests only write desired state / records.
"""
from __future__ import annotations

import datetime
import json
import logging

from vms.db import db
from vms.passwords import check_password_hash, generate_password_hash
log = logging.getLogger(__name__)


def utcnow():
    # Naive UTC to match the existing SQLite DateTime columns.
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def iso(dt):
    if not dt:
        return None
    if isinstance(dt, str):
        return dt
    return dt.replace(microsecond=0).isoformat() + "Z"


class Mixin:
    def save(self):
        db.session.add(self)
        db.session.commit()
        return self

    def delete(self):
        db.session.delete(self)
        db.session.commit()

    def update(self):
        db.session.add(self)
        db.session.commit()


class User(db.Model, Mixin):
    __tablename__ = "user"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(128), nullable=False, unique=True)
    pwd = db.Column(db.String(256), nullable=False)
    admin = db.Column(db.Boolean, nullable=False, default=False)
    token_version = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)

    def __init__(self, name, password, admin=False):
        self.name = name
        self.set_password(password)
        self.admin = bool(admin)
        self.token_version = 0

    def set_password(self, password):
        self.pwd = generate_password_hash(password)

    def update_password(self, password):
        self.set_password(password)
        self.token_version = (self.token_version or 0) + 1
        self.save()

    @classmethod
    def authenticate(cls, username, password):
        if not username or not password:
            return None
        user = cls.query.filter_by(name=username).first()
        if not user or not check_password_hash(user.pwd, password):
            return None
        return user

    def is_admin(self):
        return bool(self.admin)

    def to_dict(self, with_token=False):
        data = {"id": self.id, "name": self.name, "username": self.name, "admin": bool(self.admin)}
        if with_token:
            data["token"] = make_access_token(self)
        return data


class SiteConfig(db.Model, Mixin):
    __tablename__ = "site_config"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    key = db.Column(db.String(128), unique=True, nullable=False)
    value = db.Column(db.Text, default="")

    def __init__(self, key, value):
        self.key = key
        self.value = value


class RuntimeState(db.Model):
    __tablename__ = "runtime_state"
    key = db.Column(db.String(128), primary_key=True)
    value = db.Column(db.Text, default="null")
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)


class EngineInstance(db.Model, Mixin):
    """One managed streaming engine instance (MediaMTX process + RTSP port)."""
    __tablename__ = "engine_instance"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    port = db.Column(db.Integer, nullable=False, unique=True)
    api_port = db.Column(db.Integer, nullable=False, unique=True)
    conf_name = db.Column(db.String(128), nullable=False, unique=True)
    desired_state = db.Column(db.String(16), nullable=False, default="running")
    observed_state = db.Column(db.String(16), nullable=False, default="stopped")
    pid = db.Column(db.Integer, nullable=True)
    process_started_at = db.Column(db.Float, nullable=True)
    generation = db.Column(db.Integer, nullable=False, default=0)
    observed_generation = db.Column(db.Integer, nullable=False, default=0)
    config_hash = db.Column(db.String(64), nullable=True)
    drain_started_at = db.Column(db.DateTime, nullable=True)
    drain_deadline = db.Column(db.DateTime, nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    stopped_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.Text, default="")
    restart_count = db.Column(db.Integer, nullable=False, default=0)
    next_retry_at = db.Column(db.DateTime, nullable=True)
    auto_evicted = db.Column(db.Boolean, nullable=False, default=False)
    stream_count = db.Column(db.Integer, nullable=False, default=0)
    active_readers = db.Column(db.Integer, nullable=False, default=0)
    cpu_pct = db.Column(db.Float, nullable=True)
    rss_bytes = db.Column(db.BigInteger, nullable=True)
    last_health_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    streams = db.relationship(
        "RTSP", backref=db.backref("engine", lazy="joined"), lazy="select",
        foreign_keys="RTSP.instance_id",
    )

    def to_dict(self):
        return {
            "id": self.id,
            "port": self.port,
            "api_port": self.api_port,
            "filename": self.conf_name,
            "conf_name": self.conf_name,
            "state": self.observed_state,
            "observed_state": self.observed_state,
            "desired": self.desired_state,
            "desired_state": self.desired_state,
            "pid": self.pid,
            "generation": self.generation,
            "observed_generation": self.observed_generation or 0,
            "streams": self.stream_count or 0,
            "readers": self.active_readers or 0,
            "cpu_pct": self.cpu_pct,
            "rss_bytes": self.rss_bytes,
            "started_at": iso(self.started_at),
            "stopped_at": iso(self.stopped_at),
            "last_error": self.last_error or "",
            "auto_evicted": bool(self.auto_evicted),
            "restart_count": self.restart_count or 0,
            "next_retry_at": iso(self.next_retry_at),
            "drain_deadline": iso(self.drain_deadline),
            "last_health_at": iso(self.last_health_at),
        }


class RTSP(db.Model, Mixin):
    __tablename__ = "RTSP"
    __table_args__ = (db.Index("ix_rtsp_path_file", "path", "file"),)
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    md5 = db.Column(db.String(128), index=True)
    rtsp = db.Column(db.String(512), default="")
    file = db.Column(db.String(512))
    path = db.Column(db.String(1024))
    ff_conf = db.Column(db.String(256), default="")
    thumbnail = db.Column(db.String(256), default="")
    tags = db.Column(db.String(512), default="")
    info = db.Column(db.Text, default="")
    comments = db.Column(db.Text, default="")
    status = db.Column(db.Integer, nullable=True, index=True)
    scan_id = db.Column(db.Integer, db.ForeignKey("scan.id"), nullable=True, index=True)
    date_added = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    file_size = db.Column(db.BigInteger, nullable=True)
    mtime_ns = db.Column(db.BigInteger, nullable=True)
    missing_since = db.Column(db.DateTime, nullable=True, index=True)
    instance_id = db.Column(db.Integer, db.ForeignKey("engine_instance.id"), nullable=True, index=True)
    assignment_state = db.Column(db.String(16), nullable=False, default="pending")

    def __init__(self, **kwargs):
        # tolerate legacy constructor keyword names
        for key, value in kwargs.items():
            setattr(self, key, value)

    @property
    def state(self):
        if self.missing_since is not None:
            return "missing"
        if self.instance_id and self.rtsp:
            return "active"
        return "pending"

    def to_dict(self):
        return {
            "id": self.id,
            "md5": self.md5 or "",
            "rtsp": self.rtsp or "",
            "file": self.file or "",
            "path": self.path or "",
            "ff_conf": self.ff_conf or "",
            "thumbnail": self.thumbnail or "",
            "tags": self.tags or "",
            "info": self.info or "",
            "comments": self.comments or "",
            "status": self.status,
            "scan_id": self.scan_id,
            "date_added": iso(self.date_added),
            "updated_at": iso(self.updated_at),
            "instance_id": self.instance_id,
            "assignment_state": self.assignment_state or self.state,
            "state": self.state,
            "file_size": self.file_size,
            "mtime_ns": self.mtime_ns,
            "missing_since": iso(self.missing_since),
        }


class Scan(db.Model, Mixin):
    __tablename__ = "scan"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    percentage = db.Column(db.Integer, default=0)
    status = db.Column(db.Integer, nullable=True)       # legacy: NULL running, 1 success, -1 failed, 2 stopped
    md5 = db.Column(db.Text, default="")
    log = db.Column(db.Text, default="")
    state = db.Column(db.String(16), nullable=False, default="queued", index=True)
    phase = db.Column(db.String(32), default="")
    cancel_requested = db.Column(db.Boolean, nullable=False, default=False)
    paused_reason = db.Column(db.String(128), default="")
    total_files = db.Column(db.Integer, nullable=False, default=0)
    processed_files = db.Column(db.Integer, nullable=False, default=0)
    error = db.Column(db.Text, default="")
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)
    heartbeat_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    trigger = db.Column(db.String(16), nullable=False, default="manual")
    added_count = db.Column(db.Integer, nullable=False, default=0)
    updated_count = db.Column(db.Integer, nullable=False, default=0)
    missing_count = db.Column(db.Integer, nullable=False, default=0)
    removed_count = db.Column(db.Integer, nullable=False, default=0)
    unchanged_count = db.Column(db.Integer, nullable=False, default=0)

    ACTIVE_STATES = ("queued", "running", "paused", "stopping")

    def to_dict(self, include_log=True):
        data = {
            "id": self.id,
            "percentage": self.percentage or 0,
            "status": self.status,
            "state": self.state or "queued",
            "phase": self.phase or "",
            "cancel_requested": bool(self.cancel_requested),
            "paused_reason": self.paused_reason or "",
            "total_files": self.total_files or 0,
            "processed_files": self.processed_files or 0,
            "error": self.error or "",
            "md5": self.md5 or "",
            "started_at": iso(self.started_at),
            "finished_at": iso(self.finished_at),
            "heartbeat_at": iso(self.heartbeat_at),
            "created_at": iso(self.created_at),
            "trigger": self.trigger or "manual",
            "added_count": int(self.added_count or 0),
            "updated_count": int(self.updated_count or 0),
            "missing_count": int(self.missing_count or 0),
            "removed_count": int(self.removed_count or 0),
            "unchanged_count": int(self.unchanged_count or 0),
        }
        if include_log:
            data["log"] = self.log or ""
        return data


class UploadSession(db.Model, Mixin):
    """Resumable upload session (staging file -> final library file -> ingest)."""
    __tablename__ = "upload_session"
    id = db.Column(db.String(64), primary_key=True)
    filename = db.Column(db.String(512), nullable=False)
    target_name = db.Column(db.String(512), nullable=False)
    size = db.Column(db.BigInteger, nullable=False)
    offset = db.Column(db.BigInteger, nullable=False, default=0)
    chunk_size = db.Column(db.Integer, nullable=False, default=4194304)
    sha256 = db.Column(db.String(128), nullable=True)
    state = db.Column(db.String(16), nullable=False, default="uploading", index=True)
    error = db.Column(db.Text, default="")
    video_id = db.Column(db.Integer, nullable=True)
    created_by = db.Column(db.String(128), default="")
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    completed_at = db.Column(db.DateTime, nullable=True)

    ACTIVE_STATES = ("uploading", "queued", "ingesting")
    FINAL_STATES = ("ingested", "failed", "cancelled", "expired")

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "target_name": self.target_name,
            "size": int(self.size or 0),
            "offset": int(self.offset or 0),
            "chunk_size": int(self.chunk_size or 4194304),
            "state": self.state or "uploading",
            "error": self.error or "",
            "video_id": self.video_id,
            "sha256": self.sha256 or "",
            "created_by": self.created_by or "",
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
            "completed_at": iso(self.completed_at),
        }


class AuditLog(db.Model):
    __tablename__ = "audit_log"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)
    actor = db.Column(db.String(128), default="system")
    action = db.Column(db.String(64), nullable=False)
    target = db.Column(db.String(128), default="")
    result = db.Column(db.String(32), default="ok")
    detail = db.Column(db.Text, default="")

    @classmethod
    def write(cls, action, target="", actor="system", result="ok", detail=None):
        try:
            row = cls(actor=actor, action=action, target=str(target), result=result,
                      detail=json.dumps(detail or {}, ensure_ascii=False))
            db.session.add(row)
            db.session.commit()
            return row
        except Exception:  # audit logging must never break main flow
            db.session.rollback()
            log.exception("audit write failed")
            return None


class Markdown(db.Model, Mixin):
    __tablename__ = "markdown"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(128), nullable=False, unique=True)
    content = db.Column(db.Text, default="")
    created_date = db.Column(db.DateTime, default=utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_date = db.Column(db.DateTime, default=utcnow)
    updated_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    update_user = db.relationship("User", foreign_keys=[updated_by])
    create_user = db.relationship("User", foreign_keys=[created_by])

    def __init__(self, name, content, created_by=None):
        self.name = name
        self.content = content
        self.created_by = created_by
        self.updated_by = created_by

    def update_content(self, content, updated_by):
        self.content = content
        self.updated_by = updated_by
        self.updated_date = utcnow()
        self.save()

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "content": self.content or "",
            "created_date": iso(self.created_date),
            "updated_date": iso(self.updated_date),
            "created_by": self.created_by,
            "updated_by": self.updated_by,
            "created_user": self.create_user.name if self.create_user else "",
            "updated_user": self.update_user.name if self.update_user else "",
        }


class Alert(db.Model, Mixin):
    """One lifecycle record of an active system alert (government or availability).

    A record is opened the first time its ``code`` is reported active, kept up
    to date on every sync, resolved (``resolved_at``) once the condition clears
    and reopened as a new row if it recurs later.  Operators may acknowledge
    (mark as handled) an active record without hiding the underlying condition.
    """
    __tablename__ = "alert"
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    code = db.Column(db.String(64), nullable=False, index=True)
    scope = db.Column(db.String(32), nullable=False, default="")
    severity = db.Column(db.String(16), nullable=False, default="warning")
    message_key = db.Column(db.String(128), nullable=False, default="")
    params = db.Column(db.Text, nullable=False, default="{}")
    value_pct = db.Column(db.Float, nullable=True)
    threshold_pct = db.Column(db.Float, nullable=True)
    first_seen_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    last_seen_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    acked_at = db.Column(db.DateTime, nullable=True)
    acked_by = db.Column(db.String(128), nullable=True)
    ack_note = db.Column(db.String(512), nullable=True)
    resolved_at = db.Column(db.DateTime, nullable=True)

    def params_dict(self):
        try:
            value = json.loads(self.params or "{}")
        except (TypeError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def status(self):
        if self.resolved_at is not None:
            return "resolved"
        if self.acked_at is not None:
            return "handled"
        return "unhandled"

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "scope": self.scope,
            "severity": self.severity,
            "message_key": self.message_key,
            "params": self.params_dict(),
            "value_pct": self.value_pct,
            "threshold_pct": self.threshold_pct,
            "first_seen_at": iso(self.first_seen_at),
            "last_seen_at": iso(self.last_seen_at),
            "acked_at": iso(self.acked_at),
            "acked_by": self.acked_by,
            "ack_note": self.ack_note or "",
            "resolved_at": iso(self.resolved_at),
            "status": self.status(),
        }


# ---------------------------------------------------------------------------
# Runtime state helpers
# ---------------------------------------------------------------------------
def get_runtime(key, default=None):
    row = db.session.get(RuntimeState, key)
    if row is None:
        return default
    try:
        return json.loads(row.value)
    except (TypeError, ValueError):
        return default


def set_runtime(key, value):
    row = db.session.get(RuntimeState, key)
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if row is None:
        row = RuntimeState(key=key, value=encoded, updated_at=utcnow())
        db.session.add(row)
    else:
        row.value = encoded
        row.updated_at = utcnow()
    db.session.commit()


def make_access_token(user):
    """Create a signed JWT access token for ``user``."""
    from vms.security import create_access_token
    return create_access_token(
        identity=user.name,
        additional_claims={"uid": user.id, "admin": bool(user.admin), "ver": user.token_version or 0},
    )
