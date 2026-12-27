from flask import Blueprint, request, jsonify
import logging, os
from vms import models
from flask_jwt_extended import jwt_required, get_jwt_identity

md_mod = Blueprint('markdown', __name__)

# get all
@md_mod.route("/mds", methods=["POST",  "GET", "PUT"])
@jwt_required()
def markdowns():
    logging.info("received : %s" % request.data)
    if request.method == "GET":
        md = models.Markdown.query.all()
        for m in md:
            if m.get_create_user():
                m.created_user = m.get_create_user().name
            if m.get_update_user():
                m.updated_user = m.get_update_user().name
        return jsonify({"status": "ok", 'data': [m.to_dict() for m in md]})


@md_mod.route("/md/<string:name>", methods=["POST", "DELETE", "GET"])
@jwt_required()
def markdown(name):
    if request.method == "GET":
        md = models.Markdown.query.filter_by(name=name).first()
        if md:
            return jsonify({"status": "ok", "data": md})
        else:
            return jsonify({"status": "ok", 'data': {"name":"", "content":""}})
    if request.method == "DELETE":
        md = models.Markdown.query.filter_by(name=name).first()
        if md:
            md.delete()
            return jsonify({"status": "ok"})
        else:
            return jsonify({"status": "fail", 'msg':"Markdown不存在"})
    if request.method == "POST":
        content = request.json["content"]
        md = models.Markdown.query.filter_by(name=name).first()
        current_user = get_jwt_identity()
        user = models.User.query.filter_by(name=current_user).first()
        # 更新
        if md:
            md.update(content, user.id)
            return jsonify({"status": "ok", "msg": "更新成功"})
        else:
        # 新建
            name = request.json["name"]
            content = request.json["content"]
            md = models.Markdown(name, content, user.id)
            md.save()
            return jsonify({"status": "ok", "msg": "新建成功"})
