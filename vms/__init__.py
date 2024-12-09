from flask import Flask
from vms.views.rtsp import rtsp_mod
from vms.views.auth import auth_mod
from vms.views.admin import admin_mod
from vms.views.markdown import md_mod
from vms.models import db, RTSP, search
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from datetime import timedelta

app = Flask(__name__, static_url_path='', static_folder='')
CORS(app, resources={r"*": {"origins": "*"}})
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///../data/db/test.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = True
app.config['MSEARCH_ENABLE'] = True
app.config['JWT_SECRET_KEY'] = 'aise-something-super-secret'
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=1)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0

jwt = JWTManager(app)

db.init_app(app)
search.init_app(app)
app.register_blueprint(auth_mod)
app.register_blueprint(admin_mod)
app.register_blueprint(rtsp_mod)
app.register_blueprint(md_mod)


