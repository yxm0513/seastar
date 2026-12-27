import os
import json
import logging
import shutil
import sqlite3

path = os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), ".."))
logging.info("root path :%s" % path)


def _load_dotenv():
    """Load simple KEY=VALUE pairs from .env without extra dependencies."""
    env_file = os.path.join(path, ".env")
    if not os.path.exists(env_file):
        return
    with open(env_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

port_max = 9100
be_port = int(os.environ.get("STREAMIFY_BE_PORT", os.environ.get("be_port", 3700)))
ff_conf_max = 10  # max entries per ffserver config
ffserver_max = 10  # max concurrent ffserver instances

ff_conf_path = os.environ.get("STREAMIFY_FFCONF_PATH", os.path.join(path, "data/ffconf"))
thumbnail_path = os.environ.get("STREAMIFY_THUMBNAIL_PATH", os.path.join(path, "data/thumbnail"))
db_path = os.environ.get("STREAMIFY_DB_PATH", os.path.join(path, "data/db"))
test_path = os.path.join(path, "test")

for folder in (thumbnail_path, ff_conf_path, db_path):
    os.makedirs(folder, exist_ok=True)

# Initialize database from bundled template on first run
db_file = os.path.join(db_path, "test.db")
if not os.path.exists(db_file):
    shutil.copyfile(os.path.join(test_path, "test.db"), db_file)

# Initialize editable config file on first run
vms_json = os.path.join(path, "data/vms.json")
if not os.path.exists(vms_json):
    shutil.copyfile(os.path.join(test_path, "vms.json"), vms_json)

available_format = ["mp4", "avi", "ts", "mkv", "flv", "mov", "264"]
ff_port_start = int(os.environ.get("STREAMIFY_FF_PORT_START", 9100))

# Media directory: env > legacy local path > <project>/data/media
_default_smb = os.path.join(path, "data/media")
if os.environ.get("STREAMIFY_MEDIA"):
    smb = os.environ["STREAMIFY_MEDIA"]
elif os.path.isdir("/Users/xinming/smb"):
    smb = "/Users/xinming/smb"
else:
    smb = _default_smb
os.makedirs(smb, exist_ok=True)

ip = os.environ.get("STREAMIFY_IP", "127.0.0.1")
rtsp_base = os.environ.get("STREAMIFY_RTSP_BASE", "rtsp://%s" % ip)
jwt_secret_key = os.environ.get("STREAMIFY_JWT_SECRET", "something-super-secret-streamify")


def load_env_config():
    """Override settings from /data/vms.json (Docker) or data/vms.json."""
    for cfg in ("/data/vms.json", vms_json):
        if os.path.exists(cfg):
            try:
                with open(cfg, encoding="utf-8") as file:
                    env = json.load(file)
                for k, v in env.items():
                    # Explicit environment variables always win
                    if k.upper() not in os.environ and k not in os.environ:
                        globals()[k] = v
            except (OSError, ValueError) as exc:
                logging.warning("Failed to load config %s: %s", cfg, exc)


load_env_config()

# Environment variables take final precedence
if "STREAMIFY_IP" in os.environ:
    ip = os.environ["STREAMIFY_IP"]
if "STREAMIFY_MEDIA" in os.environ:
    smb = os.environ["STREAMIFY_MEDIA"]
if "STREAMIFY_FF_PORT_START" in os.environ:
    ff_port_start = int(os.environ["STREAMIFY_FF_PORT_START"])
rtsp_base = "rtsp://%s" % ip


def load_db_config():
    conn = sqlite3.connect(db_file)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM site_config")
    for row in cursor.fetchall():
        globals()[row[0]] = row[1]
    conn.close()


try:
    load_db_config()
except Exception as exc:  # first run before table creation
    logging.info("run first time: %s", exc)
