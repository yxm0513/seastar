"""Shared media analysis helpers for scan ingestion and upload ingestion.

Both ScannerWorker scans and queued-upload ingestion need the same expensive
work per file: md5, one ffprobe JSON call, one ffmpeg thumbnail call, duplicate
content reuse, argv-only execution and process-group timeouts.  Keeping that in
one module avoids drift between the two ingestion paths.
"""
from __future__ import annotations

import hashlib
import logging
import os
import signal
import subprocess

from vms import config, models

log = logging.getLogger(__name__)

PROBE_TIMEOUT = 20
THUMB_TIMEOUT = 30


def human_error(err, limit=300):
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    text = (err or "").strip().replace("\n", " | ")
    return text[-limit:]


def run_argv(argv, timeout, stop_event=None):
    """Run a child with an argv list, bounded timeout and process-group kill."""
    proc = subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out or b"", err or b""
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.kill()
        except OSError:
            pass
        try:
            out, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out, err = b"", b""
        return -9, out, err


def md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _thumbnail_path(name):
    return os.path.join(str(config.THUMBNAIL_DIR), name)


def _reuse_by_md5(md5):
    """Find an existing record with usable metadata/thumbnail for the same content."""
    for row in models.RTSP.query.filter_by(md5=md5).order_by(models.RTSP.id.asc()).all():
        if not row.info or not row.thumbnail:
            continue
        if os.path.isfile(_thumbnail_path(os.path.basename(row.thumbnail))):
            return row
    return None


def _probe(full, timeout=PROBE_TIMEOUT):
    return run_argv(
        [config.ffprobe_bin(), "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", full],
        timeout=timeout,
    )


def _make_thumbnail(full, thumb_path, timeout=THUMB_TIMEOUT):
    os.makedirs(str(config.THUMBNAIL_DIR), exist_ok=True)
    # 1s first; short clips may have no frame there, retry at 0s.
    for seek in ("1", "0"):
        rc, _out, _err = run_argv(
            [config.ffmpeg_bin(), "-nostdin", "-hide_banner", "-loglevel", "error",
             "-y", "-ss", seek, "-i", full,
             "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
             "-frames:v", "1", "-threads", "1", thumb_path],
            timeout=timeout,
        )
        try:
            if rc == 0 and os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0:
                return True
        except OSError:
            pass
    return False


def analyze_video(full, flat=None, pace=None, logs=None, stop_event=None, md5_fn=None):
    """Analyze one video file and return (md5, info, thumbnail_name, warnings).

    pace: optional callable invoked before each external command; may raise to
    cancel (scanner pause/cancel).  logs: optional list for human messages.
    Metadata/thumbnail are reused from an existing record with the same md5.
    """
    messages = logs if logs is not None else []
    md5 = (md5_fn or md5_file)(full)
    reused = _reuse_by_md5(md5)
    if reused is not None:
        return md5, reused.info or "", reused.thumbnail or "", messages

    info = ""
    if pace:
        pace()
    try:
        rc, out, err = _probe(full)
        if rc == 0 and out:
            info = out.decode("utf-8", "replace")[:65536]
        else:
            messages.append("ffprobe failed for %s: rc=%s %s" % (full, rc, human_error(err)))
    except Exception as exc:
        messages.append("ffprobe exception for %s: %s" % (full, exc))

    thumbnail = ""
    thumb_name = "%s.png" % md5
    thumb_path = _thumbnail_path(thumb_name)
    if os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0:
        thumbnail = thumb_name
    else:
        if pace:
            pace()
        try:
            if _make_thumbnail(full, thumb_path):
                thumbnail = thumb_name
            else:
                messages.append("thumbnail failed for %s" % full)
        except Exception as exc:
            messages.append("thumbnail exception for %s: %s" % (full, exc))
    return md5, info, thumbnail, messages
