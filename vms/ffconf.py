import re, logging, sys, os
from . import utils, config

class FfConf():
    def __init__(self, filename, port=None):
        if not port:
            self.port = config.port_max
        if not filename.startswith("/"):
            filename = os.path.join(config.ff_conf_path, filename)
        self.filename = filename
        self.content = utils.read_file(filename)
        if self.content:
            tmp = self.content.split("<", 1)
            self.header = tmp[0].strip()
            self.entries = '<' + tmp[1].strip()
            self.rtsps = re.findall(r"(?P<config><Stream (?P<id>\d+)>\nFile \"(?P<file>.*)\"\nFormat rtp\n<\/Stream>)", self.entries)
            # ('<Stream 1>\nFile "/tmp/3.mp4"\nFormat rtp\n</Stream>', '1', '/tmp/3.mp4')
            # (string, index, file)
            self.port  = re.findall(r"RTSPPort (?P<port>\d+)", self.header)[0]
        else: # new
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
        self.check()

    def size(self):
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
        if self.rtsps:
            tmp = ""
            for r in self.rtsps:
                tmp += r[0] + "\n" # 就是需要的字符串
            self.content = self.header + "\n"+ tmp
        else:
            self.content = ""
        return self.content

    def check(self):
        self.rtsps = [r for r in self.rtsps if os.path.exists(r[2])]
        if len(self.rtsps):
            self.get_content()
            self.save()
        else:
            self.delete_file()
    def save(self):
        self.get_content()
        utils.write_file(self.filename, self.content)

    def delete_file(self):
        utils.delete_file(self.filename)


class FF():
    instances = []
    def __new__(cls, filename=''):
        for instance in cls.instances:
            if instance.filename == filename:
                return instance
        instance = super().__new__(cls)
        instance.__init__(filename)
        return instance

    def __init__(self, filename=''):
        if not hasattr(self, 'initialized'):
            self.filename = filename
            self.ffconf = FfConf(self.filename)
            self.pid = 0
            FF.instances.append(self)
            self.initialized = True

    def __del__(self):
        FF.instances.remove(self)

    @property
    def live(self):
        return self.is_live()
    @classmethod
    def get_instances(cls, live=False, stat=False):
        if live or stat:
            tmp = []
            for i in cls.instances:
                if i.is_live():
                    tmp.append(i)
            if stat:
                return len(tmp), len(cls.instances)
            else:
                return tmp
        else:
            return cls.instances

    def start(self):
        utils.start_ff_server(self.filename)
        self.pid = utils.get_pid_by_name(name='ffserver', conf=self.filename)
        if self.pid:
            return True
        else:
            return False

    def is_live(self):
        self.pid = utils.get_pid_by_name(name='ffserver', conf=self.filename)
        if self.pid:
            return True
        else:
            return False

    def stop(self):
        self.pid = utils.get_pid_by_name(name='ffserver', conf=self.filename)
        if self.pid:
            if utils.stop_ff_server(self.filename):
                self.pid = 0
                return True
            else:
                return False
        else:
            return True

    def restart(self):
        self.stop()
        self.start()

    def to_dict(self):
        return {
            'live': self.live,
            'filename': self.filename,
            'pid': self.pid
        }
    @classmethod
    def all_instance_to_list(cls):
        return [i.to_dict() for i in cls.instances]



if __name__ == '__main__':
    f = FfConf("../test/test.conf")
    f.delete(index=1)
    f.delete(index=6)
    f.add("test")
