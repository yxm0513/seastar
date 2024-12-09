from flask import Blueprint, request, jsonify
import logging, os
from vms import models
from flask_jwt_extended import jwt_required

admin_mod = Blueprint('admin', __name__)


@admin_mod.route("/user", methods=["POST",  "GET", "PUT"])
def user():
    logging.info("received : %s" % request.data)

    if request.method == 'POST' and 'install' in request.json:
        username = request.json["username"]
        password = request.json["password"]
        installed = models.SiteConfig.query.filter_by(key="install").first()
        if installed:
            return jsonify({"status": "fail", 'msg': "已经安装过了，不能设置管理员"})
        else:
            user = models.User(username, password)
            user.save()
            return jsonify({"status": "ok", 'data': user})

    @jwt_required()
    def require_jwt():
        if request.method == "GET":
            users = models.User.query.all()
            return jsonify({"status": "ok", 'data': users})
        if request.method == "POST":
            username = request.json["username"]
            password = request.json["password"]
            user = models.User.query.filter_by(name=username).first()
            if user:
                return jsonify({"status": "fail", 'msg':"用户已经存在"})
            else:
                user = models.User(username, password)
                user.save()
                return jsonify({"status": "ok", 'data': user})

    return require_jwt()



@admin_mod.route("/user/<string:username>", methods=["POST", "DELETE"])
@jwt_required()
def douser(username):
    if request.method == "DELETE":
        user = models.User.query.filter_by(name=username).first()
        if user:
            user.delete()
            return jsonify({"status": "ok"})
        else:
            return jsonify({"status": "fail", 'msg':"用户不存在"})
    if request.method == "POST":
        password = request.json["password"]
        user = models.User.query.filter_by(name=username).first()
        if user:
            user.update_password(password)
            return jsonify({"status": "ok"})
        else:
            return jsonify({"status": "fail", 'msg':"用户不存在"})



# site_config, 不是隐私的数据
@admin_mod.route("/site", methods=["GET"])
def site_config():
    if request.method == "GET":
        cfg = models.SiteConfig.all()
        return jsonify({"status": "ok", "config": cfg})


# init_db
@admin_mod.route("/init_db", methods=["GET"])
@jwt_required()
def init_db():
    logging.info("received : %s" % request.json)
    if request.method == "GET":
        models.init_db(data=False)
        return jsonify({"status": "ok"})
