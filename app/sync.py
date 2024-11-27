# 同步文件的修改到数据库和配置文件
import os, logging
import sys, re
dir_path = os.path.dirname(os.path.realpath(__file__))
sys.path.append(os.path.join(dir_path, ".."))

from app import app, models, config, utils, ffconf

action = True


def get_ff_index():
    index = []
    for root, dirs, files in os.walk(config.ff_conf_path, topdown=True):
        for f in files:
            fobj = ffconf.FfConf(f)
            for i,r in enumerate(fobj.rtsps):
                index.append(r[1])
    return index


# 数据库记录，没有配置文件，没有文件的
def check_db():
    logging.info("检查数据库")
    tmp = models.RTSP.query.all()
    all = get_ff_index()
    for t in tmp:
        if not t.rtsp: # rtsp没有生成，应该配置文件里是没有的
            logging.info("没有rtsp地址，删除记录 %s %s" % (t.id, t.file))
            if action:
                t.delete()
            continue
        if not (t.file and os.path.exists(os.path.join(t.path,t.file))):
            logging.info("文件不存在记录 %s %s" % (t.id, t.file))
            if action:
                t.delete()
            continue
        if not t.ff_conf:
            logging.info("没有ff配置文件，删除记录 %s %s" % (t.id, t.file))
            if action:
                t.delete()
            continue
        else:
            if str(t.id) not in all:
                logging.info("ID 不在ff配置文件，删除记录 %s %s" % (t.id, t.file))
                if action:
                    t.delete()
                continue

# 缩略图没有记录的
def check_thumbnail():
    logging.info("检查缩略图")
    for root, dirs, files in os.walk(config.thumbnail_path, topdown=True):
        for f in files:
            tmp = models.RTSP.query.filter_by(thumbnail=f).first()
            if not tmp:
                cmd = "rm -rf %s" % os.path.join(config.thumbnail_path, f)
                logging.info(cmd)
                if action:
                    os.system(cmd)
    logging.info("生成缩略图")
    all = models.RTSP.query.filter_by(thumbnail="").all()
    for a in all:
        logging.info("更新缩略图 %s" % a.file)
        md5 = utils.get_md5(os.path.join(a.path, a.file))
        thumbnail = utils.get_thumbnail(os.path.join(a.path, a.file), "%s.png" % md5)
        if thumbnail:
            a.md5 = md5
            a.thumbnail = thumbnail
            a.save()
            logging.info("更新缩略图完成 %s %s" % (a.file, thumbnail))
        else:
            logging.info("生成缩略图失败 %s" % (a.file))



# 配置文件超过上限的, entry 没有数据库的
def check_ff():
    logging.info("检查ff配置文件")
    for root, dirs, files in os.walk(config.ff_conf_path, topdown=True):
        for f in files:
            update = False
            tmp = {}
            fobj = ffconf.FfConf(f)
            logging.info("%s 包括: %s 记录" % (fobj.filename, len(fobj)))
            for i,r in enumerate(fobj.rtsps):
                index  = r[1]
                tmp = models.RTSP.query.filter_by(id=index).first()
                if not tmp:
                    logging.info("配置文件删除 %s" % fobj.rtsps[i][0])
                    del fobj.rtsps[i]
                    update = True
            if update:
                #更新配置文件，删除整个文件
                if len(fobj.rtsps) == 0:
                    if action:
                        logging.info("配置文件删除 %s" % fobj.filename)
                        fobj.delete_file()
                else:
                    if action:
                        fobj.save()
            else:
                logging.info("%s is fine" % f)

def check():
    with app.app_context():
        check_db()
        check_thumbnail()
        check_ff()

if __name__ == '__main__':
    utils.setup_log(file=False)
    check()
