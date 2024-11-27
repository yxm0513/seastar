#!/usr/bin/python

import os
from subprocess import call
import sys
sys.path.append(os.path.join(os.getcwd(), ".."))
from app import config
from app import utils

skip_h264 = False

path = "/Users/yangxinming/study/go/"
ret = input("convert path or file: %s? y/N :\n" % path)

if ret != "y":
    exit()

if os.path.isfile(path):
    backfile = f.replace(path, path + ".back")
    print("backup file: " + backfile)
    os.system("mv \"%s\" \"%s\"" % (path, backfile))
    print("Converting: " + path)
    call(['ffmpeg', '-y', '-i', backfile, "-c:v", "libx264", "-an", path])
    print("Converted: " + path)
if os.path.isdir(path):
    for root, dirs, files in os.walk(path, topdown=False):
        for f in files:
            ext = f.split(".")[-1]
            if ext in config.available_format:
                _from = os.path.join(root, f)
                codec = utils.get_codec_name(_from)
                print(codec)
                if utils.get_codec_name(_from) == 'h264' and skip_h264:
                    continue
                backfile = f.replace(ext, ext + ".back")
                to = os.path.join(root, backfile)
                print("backup file: " + backfile)
                os.system("mv \"%s\" \"%s\"" % (_from, to))
                print("Converting: " + f)
                call(['ffmpeg', '-y', '-i', to, "-c:v", "libx264", "-an", _from])
                print("Converted: " + f)

