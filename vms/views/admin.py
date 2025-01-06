from flask import Blueprint, request, jsonify
import logging, os
from vms import models
from flask_jwt_extended import jwt_required

admin_mod = Blueprint('admin', __name__)

@admin_mod.route("/installed", methods=["GET"])
def installed():
    logging.info("received : %s" % request.data)
    # 检查是否已经安装
    installed = models.SiteConfig.query.filter_by(key = 'installed').first()
    if installed and installed.value == "OK":
        return jsonify({"status": "ok", 'installed': True})
    else:
        return jsonify({"status": "ok", 'installed': False})

@admin_mod.route("/finish", methods=["POST"])
def finish():
    # 检查是否已经安装
    installed = models.SiteConfig.query.filter_by(key = 'installed').first()
    if installed:
        installed.value = "OK"
        return jsonify({"status": "ok"})
    else:
        tmp = models.SiteConfig(key="installed", value="OK")
        tmp.save()
        return jsonify({"status": "ok"})


@admin_mod.route("/init_admin", methods=["GET"])
def init_admin():
    logging.info("received : %s" % request.data)
    # 只有未安装, 安装完成就必须有，否则重新安装程序，或者初始化数据
    # 如果已经有了这个用户，但为完成初始化的，就可以更新
    admin = models.User.query.first()
    if admin:
        return jsonify({"status": "ok", 'data': admin})
    else:
        return jsonify({"status": "fail"})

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
            user = models.User.query.filter_by(id=1).first()
            if user:
                user.name = username
                user.update_password(password)
                user.save()
            else:
                user = models.User(username, password, admin=True)
                user.save()
            return jsonify({"status": "ok", 'data': user.to_dict()})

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
                return jsonify({"status": "ok", 'data': user.to_dict()})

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
@admin_mod.route("/sysinfo", methods=["GET", "POST"])
def site_config():
    if request.method == "GET":
        cfg = models.SiteConfig.query.all()
        cfg_dict = {item.key: item.value for item in cfg}
        return jsonify({"status": "ok", "config": cfg_dict})
    if request.method == "POST":
        data = request.json
        for k in data:
            item = models.SiteConfig.query.filter_by(key= k).first()
            if item:
                setattr(item, k, data[k])
                item.update()
            else:
                item = models.SiteConfig(k, data[k])
                item.save()
        cfg = models.SiteConfig.query.all()
        cfg_dict = {item.key: item.value for item in cfg}
        return jsonify({"status": "ok", 'data': cfg_dict})

# init_db
@admin_mod.route("/init_db", methods=["GET"])
@jwt_required()
def init_db():
    logging.info("received : %s" % request.json)
    if request.method == "GET":
        models.init_db(data=False)
        return jsonify({"status": "ok"})
