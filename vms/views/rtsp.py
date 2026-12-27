"""Video library, tags, search, media and deletion endpoints."""
from __future__ import annotations

import os
import shutil

from flask import Blueprint, jsonify, request, send_from_directory
from sqlalchemy import or_

from vms import config, library, models, security
from vms.views._helpers import audit, control_lock, json_body, validation_error

rtsp_mod = Blueprint("rtsp", __name__)

PER_PAGE = 30


# ---------------------------------------------------------------------------
# Small parsers / serializers
# ---------------------------------------------------------------------------
def _parse_ids(raw, allow_empty=True):
    if not isinstance(raw, list):
        raise ValueError("ids must be a list of integers")
    if not raw and not allow_empty:
        raise ValueError("ids must not be empty")
    out = []
    seen = set()
    for item in raw:
        if isinstance(item, bool):
            raise ValueError("ids must be integers")
        if isinstance(item, int):
            value = item
        elif isinstance(item, str) and item.strip().isdigit():
            value = int(item.strip())
        else:
            raise ValueError("ids must be integers")
        if value <= 0:
            raise ValueError("ids must be positive integers")
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _parse_tags(text):
    out = []
    for piece in (text or "").replace("，", ",").split(","):
        piece = piece.strip()
        if piece and piece not in out:
            out.append(piece)
    return out


def _update_payload(data):
    """Extract tags/comments updates from a JSON body, or raise ValueError."""
    form = data.get("form") if isinstance(data, dict) and "form" in data else data
    if not isinstance(form, dict):
        raise ValueError("form object is required")
    updates = {}
    for field in ("tags", "comments"):
        if field in form:
            value = form[field]
            if value is None:
                value = ""
            if not isinstance(value, str):
                raise ValueError("%s must be a string" % field)
            updates[field] = value
    if not updates:
        raise ValueError("at least one of tags or comments is required")
    return updates


# ---------------------------------------------------------------------------
# Collections
# ---------------------------------------------------------------------------
@rtsp_mod.route("/rtsps", methods=["GET"], defaults={"page": None})
@rtsp_mod.route("/rtsps/<int:page>", methods=["GET"])
@security.login_required
def rtsps_get(page=None):
    query = models.RTSP.query.order_by(models.RTSP.id.desc())
    if page is None:
        return jsonify({"status": "ok", "data": [row.to_dict() for row in query.all()]})
    total = query.count()
    if page < 1:
        items = []
    else:
        items = query.limit(PER_PAGE).offset((page - 1) * PER_PAGE).all()
    return jsonify({
        "status": "ok",
        "data": {"items": [row.to_dict() for row in items], "total": total},
    })


@rtsp_mod.route("/md5/<string:md5>", methods=["GET"])
@security.login_required
def rtsps_by_md5(md5):
    rows = models.RTSP.query.filter_by(md5=md5).order_by(models.RTSP.id.asc()).all()
    return jsonify({"status": "ok", "data": [row.to_dict() for row in rows]})


@rtsp_mod.route("/rtsps", methods=["PUT"])
@security.login_required
def rtsps_update():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    try:
        ids = _parse_ids(data.get("ids"))
    except ValueError as exc:
        return security.json_error("invalid_request", str(exc), 400)
    if not ids:
        return jsonify({"status": "ok", "data": []})
    try:
        updates = _update_payload(data)
    except ValueError as exc:
        return validation_error(
            [{"field": "form", "code": "invalid", "msg": str(exc)}], str(exc)
        )
    rows = models.RTSP.query.filter(models.RTSP.id.in_(ids)).all()
    for row in rows:
        for field, value in updates.items():
            setattr(row, field, value)
    models.db.session.commit()
    return jsonify({"status": "ok", "data": [row.to_dict() for row in rows]})


@rtsp_mod.route("/rtsps", methods=["POST"])
@security.admin_required
def rtsps_delete():
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    try:
        ids = _parse_ids(data.get("ids"))
    except ValueError as exc:
        return security.json_error("invalid_request", str(exc), 400)
    deleted, failed, results = [], [], []
    for rid in ids:
        row = models.db.session.get(models.RTSP, rid)
        if row is None:
            item = {"id": rid, "ok": False, "code": "not_found", "msg": "video not found"}
            failed.append(item)
            results.append(item)
            continue
        ok, code, msg = _delete_one(row)
        if ok:
            deleted.append(rid)
            results.append({"id": rid, "ok": True})
        else:
            item = {"id": rid, "ok": False, "code": code, "msg": msg}
            failed.append(item)
            results.append(item)
    audit(
        "video.batch_delete",
        target="videos",
        result="ok" if not failed else "partial",
        detail={"deleted": deleted, "failed": failed},
    )
    return jsonify({
        "status": "ok",
        "data": {"deleted": deleted, "failed": failed, "results": results},
    })


# ---------------------------------------------------------------------------
# Single record
# ---------------------------------------------------------------------------
@rtsp_mod.route("/rtsp/<int:rtsp_id>", methods=["GET"])
@security.login_required
def rtsp_get(rtsp_id):
    row = models.db.session.get(models.RTSP, rtsp_id)
    if row is None:
        return security.json_error("not_found", "video not found", 404)
    return jsonify({"status": "ok", "data": row.to_dict(), "info": row.info or ""})


@rtsp_mod.route("/rtsp/<int:rtsp_id>", methods=["PUT"])
@security.login_required
def rtsp_update(rtsp_id):
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    row = models.db.session.get(models.RTSP, rtsp_id)
    if row is None:
        return security.json_error("not_found", "video not found", 404)
    try:
        updates = _update_payload(data)
    except ValueError as exc:
        return validation_error(
            [{"field": "form", "code": "invalid", "msg": str(exc)}], str(exc)
        )
    for field, value in updates.items():
        setattr(row, field, value)
    models.db.session.commit()
    return jsonify({"status": "ok"})


@rtsp_mod.route("/rtsp/<int:rtsp_id>", methods=["DELETE"])
@security.admin_required
def rtsp_delete(rtsp_id):
    row = models.db.session.get(models.RTSP, rtsp_id)
    if row is None:
        return security.json_error("not_found", "video not found", 404)
    ok, code, msg = _delete_one(row)
    if not ok:
        return security.json_error(code or "delete_failed", msg or "could not delete video", 500, data={"id": rtsp_id})
    audit("video.delete", target=str(rtsp_id), detail={"id": rtsp_id})
    return jsonify({"status": "ok", "data": {"id": rtsp_id, "deleted": True}})


def _delete_one(row):
    """Move the media file to trash, delete the DB row, then report.

    The row is kept intact when the move fails.  If the DB commit fails after
    the file was moved, the file is moved back so the library stays consistent.
    Deletion is serialized per record so two concurrent DELETE requests cannot
    both move/delete the same row.
    """
    src = os.path.join(row.path or "", row.file or "")
    with control_lock("videos"):
        try:
            dest = library.delete_record_media(row)
        except library.LibraryError as exc:
            return False, "delete_failed", str(exc)
        try:
            models.db.session.delete(row)
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()
            if dest:
                try:
                    shutil.move(dest, src)
                except OSError:
                    pass
            return False, "delete_failed", "database delete failed; media file was restored"
    return True, None, None


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------
@rtsp_mod.route("/tags", methods=["GET"])
@security.login_required
def tags():
    rows = models.RTSP.query.filter(
        or_(models.RTSP.status.is_(None), models.RTSP.status != -1)
    ).all()
    by_tag = {}
    for row in rows:
        for tag in _parse_tags(row.tags):
            by_tag.setdefault(tag, []).append(row)
    data = []
    for tag, items in by_tag.items():
        data.append({
            "tags": tag,
            "count": len(items),
            "obj": [item.to_dict() for item in items],
        })
    data.sort(key=lambda item: (-item["count"], item["tags"]))
    return jsonify({"status": "ok", "data": data})


@rtsp_mod.route("/tag/<string:tag>", methods=["GET"])
@security.login_required
def tag_records(tag):
    rows = models.RTSP.query.filter(
        or_(models.RTSP.status.is_(None), models.RTSP.status != -1)
    ).all()
    wanted = tag.strip()
    data = [row.to_dict() for row in rows if wanted in _parse_tags(row.tags)]
    return jsonify({"status": "ok", "data": data})


# ---------------------------------------------------------------------------
# Search (SQL LIKE; no flask-msearch)
# ---------------------------------------------------------------------------
@rtsp_mod.route("/search", methods=["GET"])
@security.login_required
def search():
    q = request.args.get("q", "")
    page_raw = request.args.get("page")
    query = models.RTSP.query
    pattern = library.serialize_search_query(q)
    if (q or "").strip():
        query = query.filter(
            or_(
                models.RTSP.file.like(pattern, escape="\\"),
                models.RTSP.rtsp.like(pattern, escape="\\"),
                models.RTSP.ff_conf.like(pattern, escape="\\"),
                models.RTSP.tags.like(pattern, escape="\\"),
                models.RTSP.path.like(pattern, escape="\\"),
                models.RTSP.info.like(pattern, escape="\\"),
                models.RTSP.comments.like(pattern, escape="\\"),
            )
        )
    query = query.order_by(models.RTSP.id.desc())
    if page_raw not in (None, ""):
        try:
            page = int(str(page_raw).strip())
        except ValueError:
            page = 0
        if page < 1:
            return security.json_error("invalid_request", "page must be a positive integer", 400)
        total = query.count()
        items = query.limit(PER_PAGE).offset((page - 1) * PER_PAGE).all()
    else:
        items = query.all()
        total = len(items)
    return jsonify({
        "status": "ok",
        "data": {"items": [row.to_dict() for row in items], "total": total},
    })


# ---------------------------------------------------------------------------
# Authenticated media
# ---------------------------------------------------------------------------
@rtsp_mod.route("/video/<int:rtsp_id>", methods=["GET"])
@security.media_auth_required
def send_video(rtsp_id):
    row = models.db.session.get(models.RTSP, rtsp_id)
    if row is None or not row.path or not row.file:
        return security.json_error("not_found", "video not found", 404)
    return send_from_directory(os.path.abspath(row.path), row.file, conditional=True)


@rtsp_mod.route("/thumbnail/<path:name>", methods=["GET"])
@security.media_auth_required
def send_thumbnail(name):
    safe = library.safe_thumbnail_name(name)
    if not safe or safe != name:
        return security.json_error("not_found", "thumbnail not found", 404)
    return send_from_directory(str(config.THUMBNAIL_DIR), safe, conditional=True)
