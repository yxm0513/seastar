import subprocess, os, re, psutil
import logging, sys, time, json, uuid, socket
from vms import config
from vms import ffconf


def disable_warnings():
    import warnings
    warnings.filterwarnings(action="ignore", module=".*paramiko.*")
    warnings.filterwarnings(action="ignore", module=".*urllib3.*")

def setup_baisc_config():
    logfile = "/tmp/vms_scan.log"
    logging.basicConfig(
        filename=logfile,
        filemode="a",
        format="%(asctime)-15s %(threadName)s:%(message)s",
        level=logging.DEBUG,
    )

def setup_log(file=False):
    disable_warnings()
    logging.getLogger("paramiko").setLevel(logging.ERROR)
    logging.getLogger("requests").setLevel(logging.ERROR)
    logging.getLogger("urllib3").setLevel(logging.ERROR)
    if file:
        setup_baisc_config()
    else:
        log = logging.getLogger()
        log.setLevel(logging.DEBUG)
        formatter = logging.Formatter("%(asctime)-15s %(threadName)s:%(message)s")
        stdout = logging.StreamHandler(sys.stdout)
        stdout.setFormatter(formatter)
        log.handlers = [] # empty
        log.addHandler(stdout)

def run_cmd(cmd):
    logging.info("CMD : " + cmd)
    p = subprocess.Popen(
        cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    p.wait(timeout=180)
    out = p.stdout.readlines()
    ret = "\n".join(str(x, "utf-8") for x in out)
    err = p.stdout.readlines()
    ret += "\n".join(str(x, "utf-8") for x in err)
    logging.info("OUTPUT: " + ret)
    return ret


def run_screen_job(name, cmd):
    cmd = f"screen -wipe 2>&1 > /dev/null; screen -S {name} -d -m bash -c '%s'" % cmd
    logging.info("SCREEN CMD: %s" % cmd)
    os.system(cmd)


def check_screen_exists(name):
    cmd = f"screen -ls | grep {name} 2>&1 > /dev/null"
    #out = os.system(cmd)
    logging.info("check SCREEN:  %s" % cmd)
    out = subprocess.run(cmd, stdout=subprocess.DEVNULL, shell=True)
    # 有是0, 没有是1, 或者256
    logging.info("get returncode: %s" % out.returncode)
    if out.returncode:
        return False
    else:
        return True

def stop_screen_job(name):
    cmd = f"ps -aux | grep {name} | awk {'print $2'}  | xargs kill -9 2>&1 > /dev/null"
    logging.info("stop SCREEN: %s" % cmd)
    out = os.system("screen -wipe 2>&1 > /dev/null")
    return True

def get_pid_by_name(name='', conf=''):
    logging.info(f"get pid of {name} + {conf}")
    pids = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        pname = proc.info.get('name', '')
        cmdline = proc.info.get('cmdline', [])
        if name and cmdline and name == pname and conf == cmdline[-1].split('/')[-1]:
            pids.append(proc.info['pid'])
    if pids:
        logging.info(f"pids are {pids} for {name} + {conf}")
        if len(pids) == 1:
            return pids[0]
        else:
            logging.info(f"More than one pid for {name} + {conf}")
            return pids
    else:
        return None

def start_ff_server(name, force=True):
    ffs = get_all_ff_servers(live=True)
    if len(ffs) > config.ffserver_max:
        logging.info(f"already have max ffserver")
        return False
    if name.startswith("/"):
        name = name.split("/")[-1]
    run_cmd("screen -ls")
    logging.info(f"start screen for {name}")
    pid = get_pid_by_name(name='ffserver', conf=f"{name}")
    if pid: # 已经存在
        if force: #必须
            stop_ff_server(name)
        else:# 不必须, 已经存在
            return pid
    file = os.path.join(config.ff_conf_path, name)
    run_cmd(f"screen -S ff_{name} -d -m bash -c 'ffserver -f {file}'")
    pid = get_pid_by_name(name='ffserver', conf=f"{name}")
    return pid

def stop_ff_server(name):
    pid = get_pid_by_name(name='ffserver', conf=name)
    cmd = f"kill -9 {pid} 2>&1 > /dev/null"
    logging.info("kill ffserver: %s" % cmd)
    run_cmd(cmd)
    os.system("screen -wipe 2>&1 > /dev/null")
    time.sleep(2)
    run_cmd("screen -ls")
    return True


def get_all_ff_servers(live = None):
    ffs = []
    for root, dirs, files in os.walk(config.ff_conf_path, topdown=True):
        for f in files:
            ffobj = ffconf.FF(f)
            ffs.append(ffobj)
    if live == True:
        return [f for f in ffs if f.live]
    elif live == False:
        return [f for f in ffs if not f.live]
    else:
        return ffs

def start_all_ff_servers():
    ffs = get_all_ff_servers(live=False)
    for f in ffs:
        f.start()

def stop_all_ff_servers():
    ffs = get_all_ff_servers(live=True)
    for f in ffs:
        f.stop()

def write_pid():
    output = open("/tmp/vms.lock", "w")
    pid = str(os.getpid())
    output.write(pid)
    output.close()

def read_pid():
    if os.path.exists("/tmp/vms.lock"):
        output = open("/tmp/vms.lock", "r")
        pid = output.readline()
        output.close()
        return int(pid)
    else:
        return None

def check_pid(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    else:
        return True

def get_uuid():
    return str(uuid.uuid4()).replace("-", "")

def get_current_time():
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

def print_current_time(msg=""):
    print("%s : %s" % (msg, get_current_time()))

def wait_state(target, func, sleep=60, timeout=3000):
    t = 0
    logging.info("target is :%s, func is : %s" % (target, func.__name__))
    while target != func():
        logging.info("state not reached, please wait")
        time.sleep(sleep)
        t += sleep
        if t > timeout:
            logging.info("Timeout to wait")
            raise TimeoutError
    logging.info("state reached")
    return target

def write_port(port):
    output = open("/tmp/app_port", "w")
    output.write(str(port))
    output.close()

def read_port():
    if os.path.exists("/tmp/app_port"):
        output = open("/tmp/app_port", "r")
        port = output.readline()
        output.close()
        try:
            return int(port)
        except:
            return 0
    else:
        return 0

def is_port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("localhost", port)) == 0
# port
# /tmp/app_port -> 防止进程重启，优先级最高
# 其次是config.port_max
def get_available_port():
    logging.info("get an available port")
    port = int(config.port_max)
    while is_port_in_use(port) or os.path.exists(os.path.join(config.ff_conf_path, f"{port}.conf")):
        port += 1
    logging.info("available port is: %s" % port)
    return port


def load_env_config():
    if os.path.exists("/opt/config.json"):
        with open(
            "/opt/config.json",
            encoding="utf-8",
        ) as file:
            return json.load(file)
    else:
        return None


def get_video_file_count():
    ret = run_cmd(r"find /. -type f | grep -E '\.webm$|\.flv$|\.vob$|\.ogg$|\.ogv$|\.drc$|\.gifv$|\.mng$|\.avi$|\.mov$|\.qt$|\.wmv$|\.yuv$|\.rm$|\.rmvb$|/.asf$|\.amv$|\.mp4$|\.m4v$|\.mp4$|\.m?v$|\.svi$|\.3gp$|\.flv$|\.f4v$'| wc -l" )
    t = re.findall(r'[\d+]', ret )
    return t


def flatten(t):
    return [item for sublist in t for item in sublist]


def get_md5(video):
    ret = subprocess.run(["md5sum", video], stdout=subprocess.PIPE)
    if ret.returncode == 0:
        md5_path_list = ret.stdout.decode("utf-8").split("  ")
        return md5_path_list[0]


# ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1
# ffprobe -v error -select_streams v:0 -show_entries stream=codec_name -of default=noprint_wrappers=1:nokey=1
# ffprobe -v quiet -print_format json -show_format -show_streams
def get_dimension(filename):
    result = subprocess.run(["ffprobe", "-v", "error", "-select_streams",
                             "v:0", "-show_entries",
                             "stream=width,height", "-of", "csv=s=x:p=0", filename],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    t = re.findall(r'[\d+|x]', result.stdout.decode("utf-8").split('\n')[-2])
    return "".join(t)

def get_info(filename):
    info = run_cmd(f"ffprobe -v quiet -show_format  -show_streams -pretty \"{filename}\"")
    info = info.replace("\n\n", "\n")
    return info

def get_duration(filename):
    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                             "format=duration", "-of",
                             "default=noprint_wrappers=1:nokey=1", filename],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    t = re.findall(r'[\d+|\.]', result.stdout.decode('utf-8').split("\n")[-2] )
    try:
        return float("".join(t))
    except:
        return 'NA'

def get_codec_name(filename):
    result = subprocess.run(["ffprobe", "-v", "error", "-select_streams",
                             "v:0", "-show_entries",
                             "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", filename],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    t = re.findall(r'[\d+|\w+]', result.stdout.decode("utf-8").split('\n')[-2])
    return "".join(t)


def get_thumbnail(filename, outfile):
    file = os.path.join(config.thumbnail_path, outfile)
    run_cmd(f"ffmpeg -y -v quiet -ss 00:00:01.00 -i '{filename}' -vf 'scale=320:320:force_original_aspect_ratio=decrease' -vframes 1 {file} 2>&1 > /dev/null")
    if os.path.exists(file):
        return outfile
    else:
        return ''


def write_file(file, message):
    output = open(file, "w")
    output.write(message)
    output.close()


def read_file(file):
    if os.path.exists(file):
        F = open(file, "r")
        content = F.read()
        F.close()
        return content
    else:
        return ""


def delete_file(file):
    return True
    if os.path.exists(file):
        os.system(f"rm -rf {file}")
        return True
    else:
        return True