import re, logging, sys, os
from . import utils, config

class FfConf():
    def __init__(self, filename, port=0):
        if not filename.startswith("/"):
            filename = os.path.join(config.ff_conf_path, filename)
        self.filename = filename
        self.content = utils.read_file(filename)
        if self.content:
            tmp = self.content.split("<", 1)
            self.header = tmp[0].strip()
            self.entries = '<' + tmp[1].strip()
            self.rtsps = re.findall("(?P<config><Stream (?P<id>\d+)>\nFile \"(?P<file>.*)\"\nFormat rtp\n<\/Stream>)", self.entries)
            # ('<Stream 1>\nFile "/storage2/app_samba/ais_func_test/action/EVS_ch71_Main_20201026105000_20201026230500_3.mp4"\nFormat rtp\n</Stream>', '1', '/storage2/app_samba/ais_func_test/action/EVS_ch71_Main_20201026105000_20201026230500_3.mp4')
            self.port  = re.findall("RTSPPort (?P<port>\d+)", self.header)[0]
        else: # 新建
            self.header ='''RTSPPort %s
HTTPBindAddress 0.0.0.0
RTSPBindAddress 0.0.0.0
MaxHTTPConnections 2000
MaxClients 1000
MaxBandwidth 10000
''' % port
            self.entries = ""
            self.rtsps = []
            self.port = port

    def __len__(self):
        return len(self.rtsps)

    def get_all_index(self):
        ret = []
        for r in self.rtsps:
            ret.append(r[1])
        return ret

    def delete(self, index):
        update = False
        logging.info("delete index :%s" % index)
        for i,r in enumerate(self.rtsps):
            if int(r[1]) == int(index):
                print("del index %s" % index)
                del self.rtsps[i]
                update = True
        if update:
            #更新配置文件，删除整个文件
            if len(self.rtsps) == 0:
                self.delete_file()
            else:
                self.save()
        else:
            logging.info("删除的index不存在")

    def add(self, filename, index=None):
        if not index:
            index = int(self.rtsps[-1][1]) + 1
        if index in self.get_all_index():
            self.delete(index)
            self.save()
        template = "<Stream %s>\nFile \"%s\"\nFormat rtp\n</Stream>" % (index, filename)
        entry = (template, index, filename)
        self.rtsps.append(entry)
        self.save()

    def get_content(self):
        tmp = ""
        for r in self.rtsps:
            tmp += r[0] + "\n" # 就是需要的字符串
        self.content = self.header + "\n"+ tmp

    def save(self):
        self.get_content()
        utils.write_file(self.filename, self.content)

    def delete_file(self):
        utils.delete_file(self.filename)


if __name__ == '__main__':
    f = FfConf("../test/test.conf")
    f.delete(index=1)
    f.delete(index=6)
    f.add("test")
