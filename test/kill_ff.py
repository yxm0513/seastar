import sys
sys.path.append("/root/xinming/flask_app")
from app import utils
import os


def kill_process():
    out = utils.run_cmd(
        "ps aux | grep app | grep ffserver | awk {'print $2'} | xargs kill -9"
    )


if __name__ == "__main__":
    kill_process()
    os.system("screen -wipe")
