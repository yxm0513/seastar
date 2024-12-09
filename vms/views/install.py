from flask import Blueprint, request, jsonify
import logging, os
from vms import models
from flask_jwt_extended import jwt_required

install_mod = Blueprint('install', __name__)

@install_mod.route("/install", methods=["POST",  "GET", "PUT"])
@jwt_required()
def install():
    logging.info("received : %s" % request.data)
