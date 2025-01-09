from flask import Blueprint, request, jsonify, send_from_directory, make_response, current_app
import logging, os
from celery_once import AlreadyQueued
from vms import models
from vms import utils
from vms import config
from vms import ffconf
from flask_jwt_extended import jwt_required
rtsp_mod = Blueprint('rtsp', __name__)


# get all
@rtsp_mod.route("/rtsps", methods=["GET", "PUT", "POST"])
@rtsp_mod.route("/rtsps/<int:page>", methods=["GET", "PUT", "POST"])
@jwt_required()
def rtsps(page=None):
    """
    @api {GET} /rtsps 获取所有rtsp记录
    @apiVersion 0.0.1
    @apiName get_rtsps
    @apiGroup rtsp
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data rtsp记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {"status": "ok",
        'data': [
            {
                id: int
                md5: str
                rtsp: str
                file: str
                path: str
                ff_conf: str
                thumbnail: str
                tags: str
                info: str # 可用于标注信息
                status: int
                comments: str
                scan_id: str
                date_added: str
            },
            ...
        ]
        }
    """
    """
    @api {PUT} /rtsps 批量更新
    @apiVersion 0.0.1
    @apiName update_rtsps
    @apiGroup rtsp
    @apiParam {Requestbody}  {ids:[], form : {tags : '', comments:''}} 指定ids 以及需要更新的tags和comments
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} success rtsp记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok",
            'success': [],
        }
    """
    """
    @api {POST} /rtsps 批量删除
    @apiVersion 0.0.1
    @apiName delete_rtsps
    @apiGroup rtsp
    @apiParam {Requestbody}  {ids:[]} 指定需要删除的ids
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} success rtsp记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok",
        }
    """
    if request.method == "GET":
        if page:
            per_page = 30
            all = models.RTSP.query.order_by(models.RTSP.id.desc()).paginate(int(page),per_page,error_out=False)
            return jsonify({"status": "ok", 'data': {'items': all.items, 'total': all.total }})
        else:
            all = models.RTSP.query.order_by(models.RTSP.id.desc()).all() # delete is -1
            return jsonify({"status": "ok", 'data': all})
    if request.method == "PUT":
        ids = request.json["ids"]
        tags = request.json["form"]["tags"]
        comments = request.json["form"]["comments"]
        all = models.RTSP.query.filter(models.RTSP.id.in_(ids)).all()
        for a in all:
            a.tags = tags
            a.comments = comments
            a.save()
        return jsonify({"status": "ok", 'data': all})
    if request.method == "POST":
        ids = request.json["ids"]
        logging.info("删除 %s" % ids)
        F = []
        if ids:
            all = models.RTSP.query.filter(models.RTSP.id.in_(ids)).all()
            for tmp in all:
                # 删除文件
                if not os.path.exists(f"{config.smb}/deleted/"):
                    os.system(f"mkdir -p '{config.smb}/deleted/'")
                cmd = f"mv '{tmp.path}/{tmp.file}' '{config.smb}/deleted/'"
                logging.info(cmd)
                os.system(cmd)
                # 更新数据库
                if tmp:
                    tmp.delete()
                # 更新配置文件
                if tmp.ff_conf:
                    ff = ffconf.FfConf(tmp.ff_conf)
                    ff.delete(tmp.id)
                    if tmp.ff_conf not in F:
                        F.append(tmp.ff_conf)
                logging.info("删除 thumbnail %s" % os.path.join(config.thumbnail_path, tmp.thumbnail))
                if tmp.thumbnail and os.path.exists(os.path.join(config.thumbnail_path, tmp.thumbnail)):
                    os.system("rm -rf '%s'" % os.path.join(config.thumbnail_path, tmp.thumbnail))
            # restart ff
            for f in F:
                utils.start_ff_server(f, force=True)
        return jsonify({"status": "ok"})
    return jsonify({"status": "ok"})


# get all ffserver instances
@rtsp_mod.route("/ffs", methods=["GET"])
@jwt_required()
def ffs():
    data = ffconf.FF.all_instance_to_list()
    return jsonify({"status": "ok", "data": data})


# get all by md5
@rtsp_mod.route("/md5/<string:md5>", methods=["GET"])
@jwt_required()
def md5(md5=""):
    if request.method == "GET":
        all = models.RTSP.query.filter_by(md5=md5).all()
        return jsonify({"status": "ok", 'data': all})

# get one/delete one/update one
@rtsp_mod.route("/rtsp/<int:rtsp_id>", methods=["GET", "POST", "DELETE", "PUT"])
# @jwt_required()
def rtsp(rtsp_id):
    """
    @api {GET} /rtsp/<int:rtsp_id> 获取rtsp记录详情
    @apiVersion 0.0.1
    @apiName rtsp_get
    @apiGroup rtsp
    @apiParam {path}  int:rtsp_id 指定rtsp_id
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data rtsp记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {"status": "ok",
        'data':
            {
                id: int
                md5: str
                rtsp: str
                file: str
                path: str
                ff_conf: str
                thumbnail: str
                tags: str
                info: str
                status: int
                comments: str
                scan_id: str
                date_added: str
            },
        }
    """
    """
    @api {PUT} /rtsp/<int:rtsp_id> 更新rtsp记录
    @apiVersion 0.0.1
    @apiName rtsp_update
    @apiGroup rtsp
    @apiParam {path}  int:rtsp_id 指定rtsp_id
    @apiSuccess {Object} status 状态
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok"
        }
    """
    """
    @api {DELETE} /rtsp/<int:rtsp_id> 删除rtsp记录
    @apiVersion 0.0.1
    @apiName rtsp_delete
    @apiGroup rtsp
    @apiParam {path}  int:rtsp_id 指定rtsp_id
    @apiSuccess {Object} status 状态
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok"
        }
    """
    if request.method == "GET":
        tmp = models.RTSP.query.get(rtsp_id)
        return jsonify({"status": "ok", "data": tmp, "info": tmp.info})
        # 这里因为提高响应速度才使用的info，否则所有的记录/rtsps都会带着，现在是需要的时候再用
    if request.method == "DELETE":
        tmp = models.RTSP.query.get(rtsp_id)
        # 删除文件
        if not os.path.exists(f"{config.smb}/deleted/"):
            os.system(f"mkdir -p '{config.smb}/deleted/'")
        cmd = f"mv '{tmp.path}/{tmp.file}' '{config.smb}/deleted/'"
        logging.info(cmd)
        os.system(cmd)
        if tmp:
            # 更新配置文件
            ff = ffconf.FfConf(tmp.ff_conf)
            ff.delete(tmp.id)
            # 更新数据库
            tmp.delete()
            # 删除thumbnail
            logging.info("删除 thumbnail %s" % os.path.join(config.thumbnail_path, tmp.thumbnail))
            if tmp.thumbnail and os.path.exists(os.path.join(config.thumbnail_path, tmp.thumbnail)):
                os.system("rm -rf '%s'" % os.path.join(config.thumbnail_path, tmp.thumbnail))
            # restart ff -> 删除暂时不重启，问题不大
            # utils.start_ff_server(tmp.ff_conf, force=True)
    if request.method == "PUT":
        tmp = models.RTSP.query.get(rtsp_id)
        logging.info("更新 RTSP %s" % rtsp_id)
        if tmp:
            tmp.tags = request.json["tags"]
            tmp.comments = request.json["comments"]
            tmp.save()
            return jsonify({"status": "ok"})
    if request.method == "POST":
        pass # 暂时不需要增加
    return jsonify({"status": "ok"})

@jwt_required()
@rtsp_mod.route("/tags", methods=["GET"])
def tags():
    """
    @api {GET} /tags 获取所有tags
    @apiVersion 0.0.1
    @apiName tags
    @apiGroup rtsp
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data tags记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {"status": "ok",
        'data': [
            {
                'tags' :  str
                'count' : int
                'obj' :  rtsp记录
            },
            ...
        ]
        }
    """
    if request.method == "GET":
        all = models.RTSP.query.filter(models.RTSP.status.isnot(-1)).all()
        tags = {}
        for a in all:
            tmp = [x.strip() for x in a.tags.replace('，',',').split(',')]
            for t in tmp:
                if not t:
                    continue
                if t in tags:
                    tags[t].append(a)
                else:
                    tags[t] = [a]
        ret = []
        for t in tags:
            tmp = {}
            tmp['tags'] = t
            tmp['count'] = len(tags[t])
            tmp['obj'] = tags[t]
            ret.append(tmp)
        # order by count desc
        ret.sort(key=lambda x:x['count'],reverse=True)
    return jsonify({"status": "ok", "data": ret})


@rtsp_mod.route("/tag/<string:tag>", methods=["GET"])
@jwt_required()
def tag(tag):
    """
    @api {GET} /tag/<string:tag> 获取tag 相关的rtsp记录
    @apiVersion 0.0.1
    @apiName tag
    @apiGroup rtsp
    @apiParam {path}  string:tag tag
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data rtsp记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {"status": "ok",
        'data': [
             rtsp记录
            ...
        ]
        }
    """
    if request.method == "GET":
        all = models.RTSP.query.filter(models.RTSP.status.isnot(-1)).all()
        tags = {}
        for a in all:
            tmp = a.tags.split(",")
            for t in tmp:
                t.strip()
                if not t:
                    continue
                if t in tags:
                    tags[t].append(a)
                else:
                    tags[t] = [a]
        ret = tags[tag]
    return jsonify({"status": "ok", "data": ret})


@rtsp_mod.route("/search", methods=["GET"])
@jwt_required()
def search():
    """
    @api {GET} /search 搜索相关的rtsp记录
    @apiVersion 0.0.1
    @apiName tag
    @apiGroup rtsp
    @apiParam {String} q 关键字
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data rtsp记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {"status": "ok",
        'data': [
             rtsp记录
            ...
        ]
        }
    """
    if request.method == "GET":
        q = request.args.get("q")
        page = request.args.get("page")
        logging.info(f"search : {q} page : {page}")
        #all = models.RTSP.query.msearch(q,limit=20).all()
        if page:
            per_page = 30
            all = models.RTSP.query.msearch(q).paginate(int(page),per_page,error_out=False)
            return jsonify({"status": "ok", 'data': {'items': all.items, 'total': all.total }})
        else:
            all = models.RTSP.query.msearch(q).all()
            logging.info(f"search result: {all}")
            return jsonify({"status": "ok", "data": {'items': all, 'total': len(all) }})


@rtsp_mod.route("/scan/<int:scan_id>", methods=["GET"])
@jwt_required()
def scan(scan_id):
    """
    @api {GET} /scan/<int:scan_id> 获取单次扫描信息
    @apiVersion 0.0.1
    @apiName scan
    @apiGroup scans
    @apiParam {path}  int:scan_id 指定scan_id
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data 扫描记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok",
            'data': {
                id: int
                percentage: int
                status: int
                log: str
            }
        }
    """
    if request.method == "GET":
        all = models.RTSP.query.filter_by(scan=scan_id).all()
        return jsonify({"status": "ok", "data": all[0]})

@rtsp_mod.route("/scans", methods=["GET"])
@jwt_required()
def scans():
    """
    @api {GET} /scans 获取所有扫描记录
    @apiVersion 0.0.1
    @apiName scans
    @apiGroup scans
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data 扫描记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok",
            'data': [
                {
                    id: int,
                    percentage: int,
                    status: int,
                    log: str,
                    md5: str, # 文件名不同,md5一致的记录
                },
                ....
            ]
        }
    """
    if request.method == "GET":
        all = models.Scan.query.order_by(models.Scan.id.desc()).limit(10).all()
        return jsonify({"status": "ok", "data": all})

@rtsp_mod.route("/action", methods=["POST"])
@jwt_required()
def action():
    """
    @api {GET} /action 扫描相关操作
    @apiVersion 0.0.1
    @apiName action
    @apiGroup scans
    @apiParam (RequestBody) event_id : id  1： 启动扫描， 2： 获取扫描状态， 3. 停止扫描，
    @apiSuccess {Object} status 状态
    @apiSuccess {Object} data 扫描记录
    @apiSuccessExample {Json} 成功返回:
        HTTP 1.1/ 200K
        {
            "status": "ok",
        }
    @apiErrorExample {json} Error-Response:
       {
            "status": "false",
            "msg": "有扫描进行中 ... "
        }
    """
    logging.info("received : %s" % request.json)
    config.task_id = None
    config.result = None
    if request.method == "POST":
        if request.json["event_id"] == 1: # start scan
            if not config.task_id:
                try:
                    result = current_app.celery.send_task('vms.worker.scan_main', args=[], kwargs={})
                    config.task_id = result.id
                    logging.info(f'created task with id {config.task_id}')
                    return jsonify({"status": "ok", "data": f"{config.task_id}"})
                except AlreadyQueued:
                    logging.info(f"already has task running")
                    return jsonify({"status": "fail", "data": "already running"})
            else:
                logging.info(f"already has task running {config.task_id}")
                return jsonify({"status": "fail", "data": "already running"})
        if request.json["event_id"] == 2: # check scan
            active_tasks = current_app.celery.control.inspect().active()
            # 检查任务是否正在运行
            is_running = any(
                task['id'] == config.task_id for worker_tasks in active_tasks.values() for task in worker_tasks)
            if is_running:
                return jsonify({"status": "ok", "data": 'Running'})
            else:
                return jsonify({"status": "ok", "data": 'Stopped'})
        if request.json["event_id"] == 3: # stop scan
            if config.task_id:
                current_app.celery.control.revoke(config.task_id, terminate=True)
                if result.ready():
                    try:
                        task_result = result.get()
                        logging.info("任务结果:", task_result)
                    except Exception as e:
                        logging.info("任务执行失败:", e)
                    config.result = None
                    config.task_id = None
            scan = models.Scan.get_last()
            scan.status = 2
            scan.save()
            return jsonify({"status": "ok"})
    return jsonify({"status": "ok"})


@rtsp_mod.route("/ffservers", methods=["GET"])
@jwt_required()
def ffservers():
    pass

@rtsp_mod.route("/ffserver/<port>", methods=["POST"])
@jwt_required()
def ffserver():
    pass

@rtsp_mod.route('/thumbnail/<path>', methods=["GET"])
#@jwt_required()
def send_file(path):
    logging.info("send file : %s" % path)
    response = make_response(send_from_directory(config.thumbnail_path, path))
    response.headers.add('Access-Control-Allow-Origin', '*')
    return response

@rtsp_mod.route("/video/<rtsp_id>", methods = ['GET'])
# @jwt_required()
def send_video(rtsp_id):
    if request.method == 'GET':
        rtsp = models.RTSP.query.filter_by(id=rtsp_id).first()
        logging.info("file is : %s/%s" % (rtsp.path, rtsp.file))
        response = make_response(send_from_directory(rtsp.path, rtsp.file))
        response.headers.add("Access-Control-Allow-Origin", "*")
        return response



