from flask import Blueprint, request, jsonify, send_from_directory, make_response, current_app
import logging, os, psutil
from vms.ffconf import FF
from vms import models
from vms import utils
from vms import config
from vms import ffconf

from flask_jwt_extended import jwt_required
stat_mod = Blueprint('stat', __name__)

@stat_mod.route("/stats", methods=["GET"])
@jwt_required()
def stats():
    stat = {}
    # CPU
    cpu_usage = psutil.cpu_percent(interval=1)
    stat['cpu_usage'] = f"{cpu_usage}%"
    # mem
    mem = psutil.virtual_memory()
    mem_total = f"{mem.total / (1024 ** 3):.2f}GB"
    mem_avail = f"{mem.available / (1024 ** 3):.2f}GB"
    mem_used = f"{ mem.used / (1024 ** 3):.2f}GB"
    mem_usage = f"{mem.percent}%"
    stat['mem_total'] = mem_total
    stat['mem_avail'] = mem_avail
    stat['mem_used'] = mem_used
    stat['mem_usage'] = mem_usage
    # disk
    disk_usage = psutil.disk_usage('/')
    disk_total = f"{disk_usage.total / (1024 ** 3):.2f}GB"
    disk_used = f"{disk_usage.used / (1024 ** 3):.2f}GB"
    disk_avail = f"{disk_usage.free / (1024 ** 3):.2f}GB"
    disk_usage = f"{disk_usage.percent}%"
    stat['dis_total'] = disk_total
    stat['disk_avail'] = disk_avail
    stat['disk_used'] = disk_used
    stat['disk_usage'] = disk_usage
    # ffserver
    ffs = utils.get_all_ff_servers()
    live = [f for f in ffs if f.is_live()]
    stat['ffserver_live'] = len(live)
    stat['ffserver_all'] = len(ffs)
    # rtsps
    rtsp = models.RTSP.query.order_by(models.RTSP.id).all()
    stat['rtsp'] = len(rtsp)
    # tags
    tags = models.RTSP.get_all_tags()
    stat['tags'] = len(tags)

    return jsonify({"status": "ok", 'data': stat})


# @stat_mod.route("/ffservers", methods=["GET"])
# @jwt_required()
# def ffservers():
#     ffs = utils.get_all_ff_servers()
#     return jsonify({"status": "ok", 'data': [f.to_dict for f in ffs]})

# get all ffserver instances
@stat_mod.route("/ffservers", methods=["GET"])
@jwt_required()
def ffservers():
    data = ffconf.FF.all_instance_to_list()
    return jsonify({"status": "ok", "data": data})

@stat_mod.route("/ffserver", methods=["POST"])
@jwt_required()
def ffserver():
    return jsonify({"status": "ok", 'data': []})