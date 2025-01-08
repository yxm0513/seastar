from flask import Flask
from vms.views.rtsp import rtsp_mod
from vms.views.auth import auth_mod
from vms.views.admin import admin_mod
from vms.views.markdown import md_mod
from vms.views.stat import stat_mod
from vms.models import db, RTSP, search, Scan, User
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from datetime import timedelta
import random, logging

app = Flask(__name__, static_url_path='', static_folder='')
CORS(app, resources={r"*": {"origins": "*"}})
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///../data/db/test.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = True
app.config['MSEARCH_ENABLE'] = True
app.config['JWT_SECRET_KEY'] = 'something-super-secret-streamify'
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=1)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

from vms.worker import celery_app as celery
if not hasattr(app, 'celery'):
    setattr(app, 'celery', celery)

if app.debug:
    logging.basicConfig(level=logging.INFO, filename='/tmp/dev.log')
else:
    logging.basicConfig(level=logging.WARNING, filename='/tmp/dev.log')

jwt = JWTManager(app)
db.init_app(app)
search.init_app(app)
app.register_blueprint(auth_mod)
app.register_blueprint(admin_mod)
app.register_blueprint(rtsp_mod)
app.register_blueprint(md_mod)
app.register_blueprint(stat_mod)

def init_db():
    with app.app_context():
        db.reflect()
        db.drop_all()
        db.create_all()

def init_test_data(data=True, num=200):
    with app.app_context():
        user1 = User(name="admin", password="admin")
        user1.save()
        if data:
            # add some fake data
            # 1 成功， -1 失败  NUll in progress
            test1 = Scan(percentage=100, status=1)
            test1.save()

            test2 = Scan(percentage=70, status=-1)
            test2.save()

            test3 = Scan(percentage=30)
            test3.save()

            for i in range(num):
                scan_id = random.choice([test1.id, test2.id, test3.id])
                tags = random.choice(['人体','人脸', '人体，人脸', '机动车', '非机动车', '电梯', '园区'])
                test = RTSP(md5='testmd5', rtsp='rtsp://xxxx/%s' % i , file="file %s" % i, path="path_%s" % i, ff_conf = "8100.conf", thumbnail="", tags=tags, info="test info",comments="hello", scan_id=scan_id)
                test.save()
