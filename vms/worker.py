from celery import Celery
from celery_once import QueueOnce
import os, logging, sys
dir_path = os.path.dirname(os.path.realpath(__file__))
sys.path.append(os.path.join(dir_path, ".."))

from vms import app, models, config, utils, ffconf

broker = os.environ.get('STREAMIFY_REDIS_URL', 'redis://localhost:6379/0')
backend = broker

celery_app = Celery('vms', broker=broker, backend=backend)

celery_app.conf.ONCE = {
  'backend': 'celery_once.backends.Redis',
  'settings': {
    'url': broker,
    'default_timeout': 60 * 60
  }
}

def get_total_files():
    total = 0
    for root, dirs, files in os.walk(config.smb, topdown=True):
        dirs[:] = [d for d in dirs if d not in ('deleted')]
        total += len(files)
    return total

def process_file(scan):
    logging.info("start scan data directory")
    logging.info("=" * 80)
    total = get_total_files()
    # 百分百处理，处理文件80%， 处理ff配置20%
    processed = 0
    # read file system
    for root, dirs, files in os.walk(config.smb, topdown=True):
        # 移除两个目录
        dirs[:] = [d for d in dirs if d not in ('deleted')]
        for f in files:
            logging.info("Process file: %s/%s" % (root, f))
            ext = f.split(".")[-1]
            # 如果是隐藏文件滤过
            if f.startswith("."):
                pass # 跳过的，也需要算作百分百
            elif ext.lower() not in config.available_format:
                logging.warning("WARN: incorrect format %s" % f)
            else:
                # 检查文件已经存在
                tmp = models.RTSP.query.filter(models.RTSP.status.isnot(-1)).filter_by(file=f).filter_by(path=root).all()
                if len(tmp):
                    logging.warning("WARN : already has record for %s" % os.path.join(root, f))
                else:
                    # 不同的path 可以md5 一致
                    md5 = utils.get_md5(os.path.join(root, f))
                    # 视频信息
                    info = utils.get_info(os.path.join(root, f))
                    # 缩略图 -> md5一致，缩略图一样
                    thumbnail = utils.get_thumbnail(os.path.join(root, f), "%s.png" % md5)
                    tmp = models.RTSP(md5=md5, rtsp='', path=root, file=f, thumbnail=thumbnail, tags='', info=info, comments="", scan_id=scan.id)
                    tmp.save()
                    logging.info("Add file %s" % (os.path.join(root, f),))
            processed += 1
            # 更新percentage
            scan.update(percentage=int(60 * processed / total))
    return True

def update_rtsp_record(index, fobj):
    tmp = models.RTSP.query.filter(models.RTSP.status.isnot(-1)).filter_by(id=index).first()
    # update database
    tmp.rtsp = config.rtsp_base + ":%s/%s" % (fobj.port, tmp.id)
    tmp.ff_conf = fobj.filename.split('/')[-1]
    logging.info("%s :%s updated with %s %s" % (tmp.id, tmp.file, tmp.rtsp, tmp.ff_conf))
    tmp.save()

def process_ffconfig(scan):
    logging.info("Process ff config")
    logging.info("=" * 80)
    # 算法
    # 获取这次新加入的文件
    #   处理ff conf
    #       1. 视频文件已经不存在的，或者名称变化的，不能算，需要删除配置
    #       2.
    #   删除的文件在处理数据库的时候删除
    # 获取这一次scan的记录
    all = models.RTSP.query.filter_by(scan_id=scan.id).all()
    total = len(all)
    if not total:
        logging.info("No new file, update ff config is not required.")
        scan.update(percentage=80)
        return True
    # 需要更新配置文件
    existing_ff = []
    ports = []

    # 查询可以使用的数量
    for root, dirs, files in os.walk(config.ff_conf_path, topdown=True):
        for f in files:
            tmp = {}
            fobj = ffconf.FfConf(f)
            ports.append(fobj.port)
            # add if still has available slot
            if fobj.size() < config.ff_conf_max:
                tmp['filename'] = f
                tmp['fobj'] = fobj
                tmp['available'] = config.ff_conf_max - fobj.size()
                existing_ff.append(tmp)
            else:
                logging.info("%s has: %s record" % (fobj.filename, fobj.size()))
    # 第一次, existing_ff是空的
    if not existing_ff:
        port = utils.get_available_port()
        f = {}
        f['filename'] = f"{port}.conf"
        f['fobj'] = ffconf.FfConf(f['filename'], port)
        f['available'] = config.ff_conf_max
        existing_ff.append(f)
        port_max = int(port)
    else:
        port_max = max(ports)
    # 往ff里边塞入
    logging.info("%s : to be added!!!" % total)
    updated = []
    # 已经存在的文件, 往slot里加入
    for f in existing_ff:
        if f['available'] <= len(all):
            logging.info("File %s, add %s" % (f['filename'], f['available']))
            for a in all[0:f['available']]:
                f['fobj'].add("%s/%s" % (a.path, a.file), a.id)
                update_rtsp_record(a.id, f['fobj'])
            all = all[f['available']+1:]
            if f['filename'] not in updated:
                updated.append(f['filename'])
        else:
            logging.info("File %s, add %s" % (f['filename'], len(all)))
            for a in all:
                f['fobj'].add("%s/%s" % (a.path, a.file), a.id)
                update_rtsp_record(a.id, f['fobj'])
            all = []
            if f['filename'] not in updated:
                updated.append(f['filename'])

    before = len(all)
    # 还没塞完
    while len(all):
        scan.update(percentage=int(60 + (before-len(all))/before * 20))
        port = utils.get_available_port()
        file = f"{port}.conf"
        fobj = ffconf.FfConf(file, port)
        if(len(all) > config.ff_conf_max):
            logging.info("add %s, %s" % (fobj.filename, config.ff_conf_max))
            for a in all[0:config.ff_conf_max]:
                fobj.add("%s/%s" % (a.path, a.file), a.id)
                update_rtsp_record(a.id, fobj)
            all = all[config.ff_conf_max:]
            if fobj.filename not in updated:
                updated.append(fobj.filename)
        else:
            logging.info("add %s, %s" % (fobj.filename, len(all)))
            for a in all:
                fobj.add("%s/%s" % (a.path, a.file), a.id)
                update_rtsp_record(a.id, fobj)
            all = []
            if fobj.filename not in updated:
                updated.append(fobj.filename)
    for f in updated:
        utils.start_ff_server(f, force=True)
    return True

def get_ff_index():
    index = []
    for root, dirs, files in os.walk(config.ff_conf_path, topdown=True):
        for f in files:
            fobj = ffconf.FfConf(f)
            for i, r in enumerate(fobj.rtsps):
                index.append(r[1])
    return index

def process_database(scan):
    logging.info("Scan database")
    logging.info("=" * 80)
    tmp = models.RTSP.query.all()
    total = len(tmp)
    all = get_ff_index()
    logging.info("Records Total: %s" % total)
    i = 0
    for t in tmp:
        scan.update(percentage=80 + int(i/total * 20) )
        i += 1
        if not t.rtsp: # rtsp没有生成，应该配置文件里是没有的
            logging.info("There is no rtsp address，remove %s %s" % (t.id, t.file))
            t.delete()
            continue
        if not (t.file and os.path.exists(os.path.join(t.path,t.file)) and t.path.startswith(config.smb)):
            logging.info("No file there,remove %s %s" % (t.id, t.file))
            t.delete()
            continue
        if not t.ff_conf:
            logging.info("No ff_conf，remove %s %s" % (t.id, t.file))
            t.delete()
            continue
        else:
            if str(t.id) not in all:
                logging.info("ID no in ff config，remove %s %s" % (t.id, t.file))
                t.delete()
                continue
    return True


def scan(path):
    with app.app_context():
        logging.info("Support file format: %s(case insensitive)" % config.available_format)
        # scan index
        scan = models.Scan(percentage=0)
        scan.save()
        logging.info("Start %s Scan" % scan.id)
        if not os.path.exists(path):
            logging.info("path is not exist : %s" % path)
            scan.done(status=1, percentage=100)
            return True
        try:
            status1 = process_file(scan)
            status2 = process_ffconfig(scan)
            status3 = process_database(scan)
            logging.info("Phase State: %s %s %s" % (status1, status2, status3))
            if status1 and status2 and status3:
                scan.done(status=1, percentage=100)
            else:
                scan.done(status=-1, percentage=100)
        except:
            scan.done(status=-1, percentage=100)
        return True

def keep_consistency():
    scan_id = int(models.Scan.get_last_id())
    tmp = models.RTSP.query.filter_by(scan_id=scan_id).all()
    if len(tmp):
        for t in tmp:
            if not t.rtsp:
                t.delete()


@celery_app.task(base=QueueOnce)
def scan_main():
    utils.setup_log(file=True)
    try:
        return scan(config.smb)
    except Exception as e:
        logging.info(e)
        keep_consistency()
        return False
