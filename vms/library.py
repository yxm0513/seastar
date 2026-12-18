"""Shared filesystem/library helpers used by API views and the agent/scanner.

Keep all path handling and trash semantics here so deletion, scanning and
cleanup agree on path validation.  No shell commands are used.
"""
from __future__ import annotations

import logging
import os
import shutil
import time

from vms import config, settings

log = logging.getLogger(__name__)


class LibraryError(Exception):
    pass


def get_video_root():
    root = settings.get_flat().get("storage.video_root") or config.DEFAULT_VIDEO_ROOT
    return os.path.abspath(os.path.expanduser(root))


def is_within(root, path):
    try:
        root_real = os.path.realpath(root)
        path_real = os.path.realpath(path)
        return os.path.commonpath([root_real, path_real]) == root_real
    except (ValueError, OSError):
        return False


def build_rtsp_url(public_ip, port, rtsp_id):
    return "rtsp://%s:%s/%s" % (public_ip, int(port), int(rtsp_id))


def trash_dir(video_root=None):
    root = video_root or get_video_root()
    return os.path.join(root, config.TRASH_DIR_NAME)


def move_to_trash(rtsp, video_root=None):
    """Move an RTSP record's media file into <video_root>/deleted with a unique name.

    Returns the destination path. Raises LibraryError when the source cannot be
    moved safely. Missing source is treated as already deleted (returns None).
    """
    root = video_root or get_video_root()
    src = os.path.join(rtsp.path or "", rtsp.file or "")
    if not rtsp.file:
        raise LibraryError("record has no file name")
    if not is_within(root, os.path.dirname(src)):
        raise LibraryError("file is outside the configured video root")
    if not os.path.lexists(src):
        log.info("media file already missing, skipping move: %s", src)
        return None
    if os.path.isdir(src):
        raise LibraryError("media path is a directory")
    deleted = trash_dir(root)
    try:
        os.makedirs(deleted, exist_ok=True)
    except OSError as exc:
        raise LibraryError("cannot create trash directory: %s" % exc)
    base = os.path.basename(src)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(deleted, "%s-%s-%s" % (rtsp.id, stamp, base))
    counter = 1
    while os.path.exists(dest):
        dest = os.path.join(deleted, "%s-%s-%d-%s" % (rtsp.id, stamp, counter, base))
        counter += 1
    try:
        shutil.move(src, dest)
    except OSError as exc:
        raise LibraryError("failed to move file to trash: %s" % exc)
    log.info("moved %s -> %s", src, dest)
    return dest


def remove_thumbnail(rtsp, video_root=None):
    name = rtsp.thumbnail or ""
    if not name:
        return
    path = os.path.join(config.THUMBNAIL_DIR, os.path.basename(name))
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        log.warning("could not remove thumbnail %s", path, exc_info=True)


def delete_record_media(rtsp, video_root=None):
    """Move media to trash + remove thumbnail. Raises LibraryError on move failure."""
    dest = move_to_trash(rtsp, video_root=video_root)
    remove_thumbnail(rtsp, video_root=video_root)
    return dest


def purge_trash(video_root=None, retention_days=None, now=None):
    """Delete files in <video_root>/deleted older than retention_days.

    retention_days <= 0 keeps everything. Returns number of files removed.
    Never touches files outside the trash directory and never removes dirs.
    """
    if retention_days is None:
        retention_days = int(settings.get_flat().get("storage.trash_retention_days", 7))
    try:
        retention_days = int(retention_days)
    except (TypeError, ValueError):
        return 0
    if retention_days <= 0:
        return 0
    root = os.path.realpath(video_root or get_video_root())
    trash = os.path.realpath(trash_dir(root))
    if not trash.startswith(root + os.sep) or not os.path.isdir(trash):
        return 0
    cutoff = (time.time() if now is None else now) - retention_days * 86400
    removed = 0
    try:
        entries = list(os.scandir(trash))
    except OSError:
        return 0
    for entry in entries:
        try:
            if entry.is_file(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_mtime < cutoff:
                os.remove(entry.path)
                removed += 1
        except OSError:
            log.warning("could not purge trash entry %s", entry.path, exc_info=True)
    return removed


def safe_thumbnail_name(name):
    """Return a sanitized thumbnail basename, or empty string if unsafe."""
    name = os.path.basename(name or "")
    if not name or name in (".", ".."):
        return ""
    return name


def serialize_search_query(q):
    q = (q or "").strip()
    if not q:
        return "%"
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%" + escaped + "%"


# ---------------------------------------------------------------------------
# Managed video root marker / upload staging / filename helpers
# ---------------------------------------------------------------------------
ROOT_MARKER_NAME = ".seastart-root"
UPLOAD_STAGING_DIR = ".seastart-uploads"
CHUNK_SIZE_BYTES = 4 * 1024 * 1024


def root_marker_path(root=None):
    return os.path.join(root or get_video_root(), ROOT_MARKER_NAME)


def has_root_marker(root=None):
    marker = root_marker_path(root)
    try:
        return os.path.isfile(marker) and not os.path.islink(marker)
    except OSError:
        return False


def ensure_root_marker(root=None):
    """Create the managed-root marker file (admin assertion that this is the live mount)."""
    root = root or get_video_root()
    marker = root_marker_path(root)
    if has_root_marker(root):
        return True
    try:
        os.makedirs(root, exist_ok=True)
        tmp = marker + ".tmp.%s" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("seastart-managed-root\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, marker)
        return True
    except OSError as exc:
        log.warning("could not create root marker %s: %s", marker, exc)
        return False


def marker_bootstrap_allowed():
    """Only a brand-new library (zero RTSP rows) may auto-create the root marker.

    Once records exist, creating a marker in an empty/unmounted directory could
    bless the wrong filesystem; an admin must create it on the healthy mount.
    """
    try:
        from vms import models
        return models.db.session.query(models.RTSP.id).first() is None
    except Exception:
        return False


def upload_staging_dir(root=None):
    return os.path.join(root or get_video_root(), UPLOAD_STAGING_DIR)


def staging_file_path(upload_id, root=None):
    return os.path.join(upload_staging_dir(root), "%s.part" % upload_id)


def free_bytes(path):
    try:
        st = os.statvfs(path)
        return int(st.f_bavail * st.f_frsize)
    except OSError:
        return 0


def sanitize_upload_filename(filename):
    """Validate a client-supplied basename for upload; return it or raise LibraryError."""
    if not isinstance(filename, str):
        raise LibraryError("filename must be a string")
    name = filename.strip()
    if not name or len(name) > 200:
        raise LibraryError("filename must be 1-200 characters")
    if "/" in name or "\\" in name or "\x00" in name:
        raise LibraryError("filename must not contain path separators")
    if name in (".", "..") or name.startswith("."):
        raise LibraryError("filename must not be hidden")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise LibraryError("filename contains control characters")
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in config.AVAILABLE_VIDEO_FORMATS:
        raise LibraryError("unsupported video format: %s" % (ext or "no extension"))
    return name
