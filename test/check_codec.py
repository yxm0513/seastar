#!/usr/bin/python

import os
from subprocess import call
import sys
sys.path.append("/root/xinming/flask_app")
from vms import config
from vms import utils

path = "/storage2/app_samba/aie/garbage/垃圾检测/阴天"

for root, dirs, files in os.walk(path, topdown=False):
    for f in files:
        ext = f.split(".")[-1]
        if ext in config.available_format:
            _from = os.path.join(root, f)
            codec = utils.get_codec_name(_from)
            print("%s : %s"% (f, codec))
