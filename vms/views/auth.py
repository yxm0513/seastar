from flask import Blueprint, request, jsonify
import logging, os
from vms import models
from flask_jwt_extended import create_access_token


auth_mod = Blueprint('auth', __name__)

# get all
@auth_mod.route("/login", methods=["POST"])
def login():
    data = request.get_json()
    #logging.info(data)
    user = models.User.authenticate(**data)
    if not user:
        return jsonify({ 'message': '认证失败', 'authenticated': False }), 200
    access_token = create_access_token(identity=user.name)
    return jsonify({
        "status": "ok",
        "message": "登录成功",
        "data": {
            "id": user.id,
            "token": access_token,
            "username": user.name
        }
    }), 200


@auth_mod.route("/logout", methods=["POST"])
def logout():
    # jwt 没有session 的概念，就是把client端的token删除就认为登出了
    return jsonify({
        "status": "ok",
        "message": "登出成功"
         })
