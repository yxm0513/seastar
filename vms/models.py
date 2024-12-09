import random
from vms import utils
from flask_sqlalchemy import SQLAlchemy
from dataclasses import dataclass
from flask_msearch import Search
import datetime, logging
from werkzeug.security import generate_password_hash, check_password_hash
db = SQLAlchemy()
search = Search()

class mixins():
    def save(self):
        db.session.add(self)
        db.session.commit()

    def delete(self):
        db.session.delete(self)
        db.session.commit()

    def update(self):
        db.session.commit()


@dataclass
class SiteConfig(db.Model, mixins):
    id: int
    key: str
    value: str
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    key = db.Column(db.String(128))
    value = db.Column(db.String(256))

@dataclass
class RTSP(db.Model, mixins):
    __searchable__ = ["file", "rtsp", "ff_conf", "tags", "path", "info", "comments"]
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
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    md5 = db.Column(db.String(128))
    rtsp = db.Column(db.String(256))
    file = db.Column(db.String(256))
    path = db.Column(db.String(256))
    ff_conf = db.Column(db.String(256))
    thumbnail = db.Column(db.String(128))
    tags = db.Column(db.String(256))
    info = db.Column(db.Text)
    comments = db.Column(db.String(256))
    status = db.Column(db.Integer) # delete -1
    date_added = db.Column(db.DateTime,  default=datetime.datetime.now)
    scan_id = db.Column(db.Integer, db.ForeignKey('scan.id'), nullable=True)
    scan = db.relationship('Scan',
        backref=db.backref('rtsps', lazy=True))

    @classmethod
    def get_last_id(cls):
        obj = cls.query.filter(cls.rtsp.isnot(None)).all()
        if obj:
            logging.info("最新的ID %s" % str(obj[-1].id))
            return int(obj[-1].id)
        else:
            return 0

    @classmethod
    def get_last_scan_ff_conf(cls):
        obj = cls.query.filter(cls.ff_conf.isnot(None)).all() # 因为有一些可能没有配置ff_conf
        if obj:
            logging.info("最新的ff conf %s" % str(obj[-1].ff_conf))
            return str(obj[-1].ff_conf)
        else:
            return ''

    @classmethod
    def get_numbers_of_last_ff_conf(cls):
        ff = cls.get_last_scan_ff_conf()
        count = 0
        if ff:
            count = len(cls.query.filter_by(ff_conf=ff).all())
        logging.info("最新的ff conf 内视频数量: %s" % count)
        return count

@dataclass
class Scan(db.Model, mixins):
    id: int
    percentage: int
    status: int
    md5: str
    log: str
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    percentage = db.Column(db.Integer)
    status = db.Column(db.Integer) # -1 FAIL 1 SUCCESS 2 STOP
    md5 = db.Column(db.Text)
    log = db.Column(db.Text)

    def update(self, status="", percentage=0, md5=""):
        if status:
            self.status = status
        if percentage:
            self.percentage = percentage
        if md5:
            self.md5 = md5
        self.update_log()
        db.session.add(self)
        db.session.commit()

    def update_log(self):
        self.log = utils.read_file('/tmp/app_scan.log')

    def done(self, status="", percentage=0):
        if status:
            self.status = status
        if percentage:
            self.percentage = percentage
        self.update_log()
        self.update()

    @classmethod
    def get_last_id(cls):
        obj = cls.query.all()
        if obj:
            logging.info("最新的scan ID %s" % str(obj[-1].id))
            return int(obj[-1].id)
        else:
            return 0

    @classmethod
    def get_last(cls):
        obj = cls.query.all()
        if obj:
            return obj[-1]
        else:
            return None

@dataclass
class User(db.Model, mixins):
    id: int
    name: str
    premission: int

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(128),nullable=False, unique=True)
    pwd = db.Column(db.String(128),nullable=False)
    premission = db.Column(db.Integer)

    def __init__(self, name, password, premission=1):
        self.name = name
        self.pwd = generate_password_hash(password, method='sha256')
        self.premission = premission

    @classmethod
    def authenticate(cls, **kwargs):
        username = kwargs.get('username')
        password = kwargs.get('password')

        if not username or not password:
            return None

        user = cls.query.filter_by(name=username).first()
        logging.info(user.pwd)
        logging.info(password)
        if not user or not check_password_hash(user.pwd, password):
            return None

        return user

    def update_password(self, pwd):
        self.pwd = generate_password_hash(pwd, method='sha256')
        self.save()
        return True


    def to_dict(self):
        return dict(id=self.id, email=self.email)


@dataclass
class Markdown(db.Model, mixins):
    id: int
    name: str
    content: str
    created_date: str =""
    created_user: str =""
    updated_date: str =""
    updated_user: str =""
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(128),nullable=False, unique=True)
    content = db.Column(db.Text)
    created_date = db.Column(db.DateTime,  default=datetime.datetime.now)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    updated_date = db.Column(db.DateTime,  default=datetime.datetime.now)
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    update_user = db.relationship('User',foreign_keys=updated_by,
        backref=db.backref('update_user', lazy=True))
    create_user = db.relationship('User',foreign_keys=created_by,
        backref=db.backref('create_user', lazy=True))

    def __init__(self, name, content, created_by):
        self.name = name
        self.content = content
        self.created_by = created_by
        #self.created_user = self.get_create_user().name
        self.save()

    def update(self, content, updated_by):
        self.content = content
        self.updated_by = updated_by
        #self.updated_user = self.get_update_user().name
        self.save()

    def get_create_user(self):
        u = User.query.filter_by(id = self.created_by).first()
        if u:
            return u
        else:
            return None
    def get_update_user(self):
        u = User.query.filter_by(id = self.updated_by).first()
        if u:
            return u
        else:
            return None

def init_db():
    db.reflect()
    db.drop_all()
    db.create_all()

def test_db_data(data=True, num=200):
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


