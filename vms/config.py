import os, logging, json, sqlite3
smb = '/Users/xinming/smb'
path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..")
logging.info("root path :%s" % path)

port_max = 9100

be_port = 3700
ff_conf_max = 10 # 配置文件内文件数量
ffserver_max = 10 # 同时启动的ffserver
ff_conf_path = os.path.join(path, "data/ffconf")
thumbnail_path = os.path.join(path, "data/thumbnail")
db_path = os.path.join(path, "data/db")
test_path = os.path.join(path, "test")

if not os.path.exists(thumbnail_path):
    os.system(f"mkdir -p {thumbnail_path}")
if not os.path.exists(ff_conf_path):
    os.system(f"mkdir -p {ff_conf_path}")
if not os.path.exists(db_path):
    os.system(f"mkdir -p {db_path}")
# init admin user
if not os.path.exists("%s/test.db" % db_path):
    os.system("cp %s/test.db %s" % (test_path, db_path))
# init config file
if not os.path.exists("%s/data/vms.json" % path):
    os.system("cp %s/vms.json %s/data/vms.json" % (test_path, path))


available_format = ["mp4", "avi", "ts", "mkv", "flv", "mov", "264"] # lowercase
ff_port_start = 9100
ip = "127.0.0.1"
rtsp_base = "rtsp://%s" % ip

def load_env_config():
    if os.path.exists("/data/vms.json"):
        with open("/data/vms.json", encoding="utf-8",) as file:
            env = json.load(file)
            for k in env:
                globals()[k] = env[k]
load_env_config()

def load_db_config():
    conn = sqlite3.connect(f'{db_path}/test.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM site_config")
    rows = cursor.fetchall()
    for row in rows:
        globals()[row[0]] = row[1]
try:
   load_db_config()
except:
   print("run first time")


