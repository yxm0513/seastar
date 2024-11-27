import os, re
import subprocess
for root, dirs, files in os.walk("../data/ffconf", topdown=False):
    for f in files:
        p = "".join(re.findall('[\d+]', f ))
        print("screen %s" % p)
        code = os.system("ps aux |grep ffserver | grep -i 'app_ff_%s.conf' | grep -v grep" % p)
        if code:
            print("start %s" % p)
            cmd = "screen -S app_ff_%s.conf -d -m bash -c '/ffmpeg-4.3.1-amd64-static/ffserver -f ../data/ffconf/%s'" % (p,f)
            print(cmd)
            os.system(cmd)
