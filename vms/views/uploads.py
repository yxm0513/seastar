"""Resumable uploads API (admin only).

Sessions stage chunks at <video_root>/.seastart-uploads/<id>.part and atomically
move the completed part to a unique final path under the managed video root.
The agent's ScannerWorker ingests queued sessions into the library.
"""
from __future__ import annotations

import hashlib
import os
import re
import uuid

from flask import Blueprint, g, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from vms import library, models, security, settings
from vms.views._helpers import audit, control_lock, json_body, optional_body as _optional_body

uploads_mod = Blueprint("uploads", __name__)

HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
HASH_READ_SIZE = 1024 * 1024
RESERVING_STATES = ("uploading", "queued", "ingesting")


def _fail(code, msg, status, data=None, errors=None):
    body = {"status": "fail", "code": code, "msg": msg}
    if errors is not None:
        body["errors"] = errors
        if data is None:
            data = {"errors": errors}
    if data is not None:
        body["data"] = data
    return jsonify(body), status


def _flat():
    return settings.get_flat()


def _root():
    return library.get_video_root()


def _part_path(session_id, root=None):
    return library.staging_file_path(session_id, root or _root())


def _part_size(path):
    try:
        return os.path.getsize(path) if os.path.isfile(path) else 0
    except OSError:
        return 0


def _reconcile_uploading(session, root):
    """Bring a stored offset in line with the real staging file size."""
    if session.state != "uploading":
        return int(session.offset or 0)
    actual = _part_size(_part_path(session.id, root))
    if int(session.offset or 0) != actual:
        session.offset = actual
        session.updated_at = models.utcnow()
    return actual


def _reserve_target_name(root, filename, exclude_id=None):
    """Pick a safe, unique target basename, also avoiding active reservations."""
    clean = library.sanitize_upload_filename(filename)
    stem, ext = os.path.splitext(clean)
    reserved = set()
    rows = models.UploadSession.query.filter(
        models.UploadSession.state.in_(list(RESERVING_STATES))
    ).all()
    for row in rows:
        if row.id != exclude_id and row.target_name:
            reserved.add(row.target_name)
    candidate = clean
    counter = 0
    while candidate in reserved or os.path.exists(os.path.join(root, candidate)):
        counter += 1
        candidate = "%s-%d%s" % (stem, counter, ext)
    return candidate


def _hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(HASH_READ_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Create / list / detail
# ---------------------------------------------------------------------------
@uploads_mod.route("/uploads", methods=["POST"])
@security.admin_required
def create_upload():
    data = json_body()
    if data is None:
        return _fail("invalid_request", "JSON object body required", 400)
    flat = _flat()
    if not flat.get("upload.enabled", True):
        return _fail("uploads_disabled", "uploads are disabled", 409)
    if "filename" not in data or "size" not in data:
        return _fail("invalid_request", "filename and size are required", 400)

    raw_filename = data.get("filename")
    raw_size = data.get("size")
    try:
        filename = library.sanitize_upload_filename(raw_filename)
    except library.LibraryError as exc:
        msg = str(exc)
        return _fail(
            "unsupported_format", msg, 422,
            errors=[{"field": "filename", "code": "unsupported_format", "msg": msg}],
        )
    if isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size < 1:
        msg = "size must be a positive integer number of bytes"
        return _fail(
            "invalid_size", msg, 422,
            errors=[{"field": "size", "code": "invalid_size", "msg": msg}],
        )
    size = int(raw_size)
    max_gb = int(flat.get("upload.max_file_size_gb", 20))
    max_bytes = max_gb * 1024 ** 3
    if size > max_bytes:
        return _fail(
            "file_too_large", "file exceeds upload.max_file_size_gb", 413,
            data={"size": size, "max_bytes": max_bytes},
        )

    sha256 = data.get("sha256")
    if sha256 is not None and sha256 != "":
        if not isinstance(sha256, str) or not HEX64_RE.match(sha256.strip()):
            msg = "sha256 must be a 64-character hex string"
            return _fail(
                "validation_error", msg, 422,
                errors=[{"field": "sha256", "code": "invalid", "msg": msg}],
            )
        sha256 = sha256.strip().lower()
    else:
        sha256 = None

    root = _root()
    if not os.path.isdir(root):
        return _fail("root_unavailable", "video root is missing or not a directory", 409)
    if not os.access(root, os.W_OK):
        return _fail("root_unavailable", "video root is not writable", 409)
    min_free_bytes = int(float(flat.get("storage.min_free_gb", 5.0)) * 1024 ** 3)
    free_bytes = library.free_bytes(root)
    required_bytes = size + min_free_bytes
    if free_bytes < required_bytes:
        return _fail(
            "insufficient_space", "not enough free space for upload plus disk reserve", 507,
            data={
                "free_bytes": int(free_bytes),
                "required_bytes": int(required_bytes),
                "size": size,
                "min_free_bytes": int(min_free_bytes),
            },
        )
    # Marker assertion happens only after every validation/space check passed so
    # failed create calls have no filesystem side effects. Auto-bootstrap is only
    # allowed for an empty library; once records exist an admin must create the
    # marker on the healthy mount (prevents blessing an unmounted empty root).
    if flat.get("scan.require_root_marker", True) and not library.has_root_marker(root):
        if not library.marker_bootstrap_allowed():
            return _fail(
                "root_unavailable",
                "video root marker (.seastart-root) is missing while library records exist; "
                "create it on the healthy mount (touch <video_root>/.seastart-root) and retry",
                409,
            )
        if not library.ensure_root_marker(root):
            return _fail("root_unavailable", "could not prepare the video root", 409)

    upload_id = uuid.uuid4().hex
    staging_dir = library.upload_staging_dir(root)
    part_path = library.staging_file_path(upload_id, root)
    with control_lock("uploads"):
        try:
            target_name = _reserve_target_name(root, filename)
            os.makedirs(staging_dir, exist_ok=True)
            with open(part_path, "xb"):
                pass
        except library.LibraryError as exc:
            return _fail(
                "unsupported_format", str(exc), 422,
                errors=[{"field": "filename", "code": "unsupported_format", "msg": str(exc)}],
            )
        except OSError:
            return _fail("root_unavailable", "could not create upload staging file", 409)
        session = models.UploadSession(
            id=upload_id,
            filename=filename,
            target_name=target_name,
            size=size,
            offset=0,
            chunk_size=library.CHUNK_SIZE_BYTES,
            sha256=sha256,
            state="uploading",
            error="",
            video_id=None,
            created_by=g.current_user.name,
        )
        models.db.session.add(session)
        try:
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()
            try:
                os.remove(part_path)
            except OSError:
                pass
            return _fail("upload_failed", "could not persist upload session", 500)
        body = session.to_dict()
    audit("upload.create", target=upload_id, detail={
        "filename": filename, "target_name": target_name, "size": size,
    })
    return jsonify({"status": "ok", "data": body})


@uploads_mod.route("/uploads", methods=["GET"])
@security.admin_required
def list_uploads():
    root = _root()
    with control_lock("uploads"):
        rows = (
            models.UploadSession.query
            .order_by(models.UploadSession.created_at.desc(), models.UploadSession.id.desc())
            .all()
        )
        changed = False
        data = []
        for row in rows:
            before = int(row.offset or 0)
            _reconcile_uploading(row, root)
            if int(row.offset or 0) != before:
                changed = True
            data.append(row.to_dict())
        if changed:
            models.db.session.commit()
    return jsonify({"status": "ok", "data": data})


@uploads_mod.route("/uploads/<string:upload_id>", methods=["GET"])
@security.admin_required
def get_upload(upload_id):
    root = _root()
    with control_lock("uploads"):
        session = models.db.session.get(models.UploadSession, upload_id)
        if session is None:
            return _fail("not_found", "upload session not found", 404)
        before = int(session.offset or 0)
        _reconcile_uploading(session, root)
        if int(session.offset or 0) != before:
            models.db.session.commit()
        data = session.to_dict()
    return jsonify({"status": "ok", "data": data})


# ---------------------------------------------------------------------------
# Chunk upload
# ---------------------------------------------------------------------------
@uploads_mod.route("/uploads/<string:upload_id>", methods=["PATCH"])
@security.admin_required
def patch_upload(upload_id):
    mimetype = (request.mimetype or "").lower()
    if mimetype != "application/octet-stream":
        return _fail(
            "unsupported_media_type",
            "Content-Type must be application/octet-stream",
            415,
        )
    raw_offset = request.headers.get("Upload-Offset")
    if raw_offset is None or not re.fullmatch(r"\d+", raw_offset.strip()):
        return _fail("invalid_request", "Upload-Offset header must be a non-negative integer", 400)
    header_offset = int(raw_offset.strip())
    try:
        chunk = request.get_data(cache=False)
    except RequestEntityTooLarge:
        return _fail("file_too_large", "request body is too large", 413)

    with control_lock("uploads"):
        session = models.db.session.get(models.UploadSession, upload_id)
        if session is None:
            return _fail("not_found", "upload session not found", 404)
        if session.state != "uploading":
            return _fail(
                "invalid_state", "upload session is not accepting chunks", 409,
                data={"state": session.state},
            )
        root = _root()
        part = _part_path(session.id, root)
        actual = _part_size(part)
        size = int(session.size or 0)
        if int(session.offset or 0) != actual:
            session.offset = actual
            session.updated_at = models.utcnow()
            models.db.session.commit()
        if header_offset != actual:
            return _fail(
                "invalid_offset", "Upload-Offset does not match the current offset", 409,
                data={"offset": actual, "size": size},
            )
        if not chunk:
            return _fail("invalid_request", "chunk must not be empty", 400)
        chunk_size = int(session.chunk_size or library.CHUNK_SIZE_BYTES)
        if len(chunk) > chunk_size:
            return _fail(
                "file_too_large", "chunk exceeds upload chunk_size", 413,
                data={"received": len(chunk), "chunk_size": chunk_size},
            )
        if actual + len(chunk) > size:
            return _fail(
                "file_too_large", "chunk would exceed declared upload size", 413,
                data={"offset": actual, "size": size, "received": len(chunk)},
            )
        new_offset = actual + len(chunk)
        try:
            os.makedirs(os.path.dirname(part), exist_ok=True)
            with open(part, "ab") as fh:
                fh.write(chunk)
                fh.flush()
                os.fsync(fh.fileno())
        except OSError:
            return _fail("upload_failed", "could not write upload chunk", 500)
        session.offset = new_offset
        session.updated_at = models.utcnow()
        try:
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()
            try:
                os.truncate(part, actual)
            except OSError:
                pass
            return _fail("upload_failed", "could not update upload offset", 500)
        return jsonify({
            "status": "ok",
            "data": {
                "id": session.id,
                "offset": new_offset,
                "size": size,
                "state": session.state,
            },
        })


# ---------------------------------------------------------------------------
# Complete / delete
# ---------------------------------------------------------------------------
@uploads_mod.route("/uploads/<string:upload_id>/complete", methods=["POST"])
@security.admin_required
def complete_upload(upload_id):
    data = _optional_body()
    if data is None:
        return _fail("invalid_request", "malformed JSON body", 400)
    body_sha = data.get("sha256")
    if body_sha is not None and body_sha != "":
        if not isinstance(body_sha, str) or not HEX64_RE.match(body_sha.strip()):
            msg = "sha256 must be a 64-character hex string"
            return _fail(
                "validation_error", msg, 422,
                errors=[{"field": "sha256", "code": "invalid", "msg": msg}],
            )
        body_sha = body_sha.strip().lower()
    else:
        body_sha = None

    with control_lock("uploads"):
        session = models.db.session.get(models.UploadSession, upload_id)
        if session is None:
            return _fail("not_found", "upload session not found", 404)
        if session.state != "uploading":
            return _fail(
                "invalid_state", "upload session cannot be completed in its current state", 409,
                data={"state": session.state},
            )
        root = _root()
        part = _part_path(session.id, root)
        actual = _part_size(part)
        size = int(session.size or 0)
        if int(session.offset or 0) != actual:
            session.offset = actual
            session.updated_at = models.utcnow()
            models.db.session.commit()
        if actual != size or not os.path.isfile(part):
            return _fail(
                "invalid_offset", "upload is not complete", 409,
                data={"offset": actual, "size": size},
            )
        stored_sha = (session.sha256 or "").strip().lower() or None
        if body_sha and stored_sha and body_sha != stored_sha:
            msg = "sha256 does not match the value recorded for this session"
            return _fail(
                "validation_error", msg, 422,
                errors=[{"field": "sha256", "code": "invalid", "msg": msg}],
            )
        expected = body_sha or stored_sha
        actual_sha = None
        if expected:
            try:
                actual_sha = _hash_file(part)
            except OSError:
                return _fail("upload_failed", "could not read upload data", 500)
            if actual_sha != expected:
                session.state = "failed"
                session.error = "sha256 mismatch"
                session.updated_at = models.utcnow()
                models.db.session.commit()
                return _fail(
                    "checksum_mismatch", "uploaded data does not match sha256", 422,
                    data={"expected": expected, "actual": actual_sha},
                )
        try:
            if not (library.is_within(root, part) and library.is_within(root, os.path.join(root, session.target_name))):
                return _fail("root_unavailable", "upload paths are outside the video root", 409)
            if os.path.exists(os.path.join(root, session.target_name)):
                session.target_name = _reserve_target_name(
                    root, session.target_name, exclude_id=session.id
                )
            final_path = os.path.join(root, session.target_name)
            os.replace(part, final_path)
        except library.LibraryError:
            return _fail("root_unavailable", "could not resolve a safe final path", 409)
        except OSError:
            session.error = "could not move upload to final path"
            session.updated_at = models.utcnow()
            try:
                models.db.session.commit()
            except Exception:
                models.db.session.rollback()
            return _fail("upload_failed", "could not finalize upload", 500)

        session.offset = size
        session.state = "queued"
        session.error = ""
        session.sha256 = expected or session.sha256
        session.completed_at = models.utcnow()
        session.updated_at = models.utcnow()
        try:
            models.db.session.commit()
        except Exception:
            models.db.session.rollback()
            try:
                os.replace(final_path, part)
            except OSError:
                pass
            return _fail("upload_failed", "could not save completed upload", 500)
        result = session.to_dict()
    audit("upload.complete", target=upload_id, detail={
        "filename": result.get("filename"), "target_name": result.get("target_name"),
        "size": result.get("size"), "sha256": result.get("sha256"),
    })
    return jsonify({"status": "ok", "data": result})


@uploads_mod.route("/uploads/<string:upload_id>", methods=["DELETE"])
@security.admin_required
def delete_upload(upload_id):
    with control_lock("uploads"):
        session = models.db.session.get(models.UploadSession, upload_id)
        if session is None:
            return _fail("not_found", "upload session not found", 404)
        state = session.state
        if state == "ingesting":
            return _fail(
                "invalid_state", "upload is being ingested and cannot be cancelled", 409,
                data={"state": state},
            )
        root = _root()
        part = _part_path(session.id, root)
        final_path = os.path.join(root, session.target_name or "")
        filename = session.filename
        try:
            if state == "queued":
                if (session.target_name and library.is_within(root, final_path)
                        and os.path.isfile(final_path) and not os.path.islink(final_path)):
                    os.remove(final_path)
                if os.path.isfile(part):
                    os.remove(part)
            elif state == "ingested":
                # The final file is now library media; only drop the session row.
                pass
            else:
                if os.path.isfile(part):
                    os.remove(part)
            models.db.session.delete(session)
            models.db.session.commit()
        except OSError:
            models.db.session.rollback()
            return _fail("upload_failed", "could not remove upload files", 500)
        except Exception:
            models.db.session.rollback()
            return _fail("upload_failed", "could not delete upload session", 500)
    audit("upload.cancel", target=upload_id, detail={"state": state, "filename": filename})
    return jsonify({"status": "ok", "data": {"id": upload_id, "deleted": True}})
