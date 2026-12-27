import os
from flask import Flask, jsonify, send_from_directory
from vms import config
from vms.views.rtsp import rtsp_mod
from vms.views.auth import auth_mod
from vms.views.admin import admin_mod
from vms.views.stat import stat_mod
from vms.models import db, RTSP, search, Scan, User
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from datetime import timedelta
import random, logging

dist_dir = os.path.abspath(os.path.join(config.path, 'web', 'dist'))
# Static files are served via serve_spa() below; disable Flask's built-in static
# route so it does not shadow SPA history routes like /login or /vms/scan.
app = Flask(__name__, static_folder=None)
CORS(app, resources={r"*": {"origins": "*"}})
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(config.db_path, 'test.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = True
app.config['MSEARCH_ENABLE'] = True
app.config['JWT_SECRET_KEY'] = config.jwt_secret_key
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
# flask-msearch 0.2.8 expects Flask-SQLAlchemy <3's app.extensions['sqlalchemy'].db;
# supply the SQLAlchemy object explicitly so it works with Flask-SQLAlchemy 3.x.
search.db = db
search.init_app(app)
app.register_blueprint(auth_mod)
app.register_blueprint(admin_mod)
app.register_blueprint(rtsp_mod)
app.register_blueprint(stat_mod)


@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_spa(path):
    """Serve the built Vue SPA, with JSON fallback when dist is absent."""
    if not os.path.isdir(dist_dir):
        return jsonify({'status': 'ok', 'service': 'Streamify API'})
    if path and os.path.isfile(os.path.join(dist_dir, path)):
        return send_from_directory(dist_dir, path)
    return send_from_directory(dist_dir, 'index.html')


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
