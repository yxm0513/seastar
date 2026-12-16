"""Markdown pages API.  Reads: any authenticated user; mutations: admin."""
from __future__ import annotations

from flask import Blueprint, g, jsonify
from sqlalchemy.exc import IntegrityError

from vms import models, security
from vms.views._helpers import audit, json_body, validation_error

md_mod = Blueprint("markdown", __name__)


@md_mod.route("/mds", methods=["GET"])
@security.login_required
def list_markdowns():
    rows = models.Markdown.query.order_by(models.Markdown.id.asc()).all()
    return jsonify({"status": "ok", "data": [row.to_dict() for row in rows]})


@md_mod.route("/md/<string:name>", methods=["GET"])
@security.login_required
def get_markdown(name):
    row = models.Markdown.query.filter_by(name=name).first()
    if row is None:
        # Legacy create flow: the editor opens an empty document when the page
        # does not exist yet and POSTs to create it.  Tests and old clients
        # rely on 200 + empty content (not 404).
        return jsonify({"status": "ok", "data": {"name": name, "content": ""}})
    return jsonify({"status": "ok", "data": row.to_dict()})


@md_mod.route("/md/<string:name>", methods=["POST"])
@security.admin_required
def save_markdown(name):
    data = json_body()
    if data is None:
        return security.json_error("invalid_request", "JSON object body required", 400)
    content = data.get("content")
    if not isinstance(content, str):
        return validation_error(
            [{"field": "content", "code": "invalid", "msg": "content must be a string"}],
            "invalid markdown content",
        )
    user = g.current_user
    row = models.Markdown.query.filter_by(name=name).first()
    if row is not None:
        row.update_content(content, user.id)
        created = False
    else:
        try:
            row = models.Markdown(name, content, user.id)
            models.db.session.add(row)
            models.db.session.commit()
        except IntegrityError:
            models.db.session.rollback()
            row = models.Markdown.query.filter_by(name=name).first()
            if row is None:
                return security.json_error("already_exists", "markdown name is already in use", 409)
            row.update_content(content, user.id)
            created = False
        else:
            created = True
    audit("markdown." + ("create" if created else "update"), target=name)
    return jsonify({"status": "ok", "msg": "新建成功" if created else "更新成功"})


@md_mod.route("/md/<string:name>", methods=["DELETE"])
@security.admin_required
def delete_markdown(name):
    row = models.Markdown.query.filter_by(name=name).first()
    if row is None:
        return security.json_error("not_found", "markdown not found", 404)
    row.delete()
    audit("markdown.delete", target=name)
    return jsonify({"status": "ok"})
