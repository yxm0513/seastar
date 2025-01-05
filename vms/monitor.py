import os
from watchdog.events import PatternMatchingEventHandler
from watchdog.observers import Observer


def restart_service():
    # 假设你的服务是通过执行 main.py 启动的
    os.system("pkill -f main.py")  # 杀死当前运行的 main.py 进程
    os.system("python main.py &")  # 重新启动服务

class ConfigFileChangeHandler(PatternMatchingEventHandler):
    def on_any_event(self, event):
        print(f"[{event.event_type}] caught change file {os.path.basename(event.src_path)}")
        if event.is_directory:
            return None
        elif event.event_type == 'modified':
            # 文件被修改，执行重启服务的操作
            print(f'Config file {event.src_path} has been modified. Restarting service.')
            restart_service()



def start_monitoring(path):
    event_handler = ConfigFileChangeHandler(patterns=["*.conf"])  # 监控 *.conf 文件
    observer = Observer()
    observer.schedule(event_handler, path, recursive=True)
    observer.start()
    try:
        while True:
            # 保持监控运行
            pass
    except KeyboardInterrupt:
        observer.stop()
    observer.join()

# 启动监控，假设配置文件在 /path/to/config 目录下
start_monitoring("/path/to/config")