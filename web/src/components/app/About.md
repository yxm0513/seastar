## 视频管理

### 想解决的问题？

- 统一管理测试视频资源，以及相关标注数据， 方面快捷的获得 RTSP 流
- 自动化测试可通过 API 取相关数据，视频信息，视频时长，分辨率，编解码格式，标注，Tag 等

### 使用

1.  使用 samba 共享文件夹上传或维护视频
2.  页面点选扫描（或者每天定时自动扫描）
3.  查看新生成的记录获取 RTSP 流及相关信息

<img src="../../assets/1.png" alt="drawing" width="250"/>
<img src="../../assets/2.png" alt="drawing" width="250"/>
<img src="../../assets/3.png" alt="drawing" width="250"/>

单机版本(可以自行部署)
- 网页： http://10.151.116.110:8001
- API： http://10.151.116.110:3701

多机版本
- 网页： http://10.151.3.73:8000
- API： http://10.151.3.73:3700

注意：

- 使用的 samba 目录： /storage2/app_samba，对应的外部访问路径 :\\10.151.3.74\app\，
- 扫描会保持文件系统，数据库，Ffserver 配置文件三者同一
- 扫描的 screen 启动之后, screen 名称：app_scan
- 同一机器在一个时间只能启动一个扫描，可以 Stop 后从新启动
- 同一视频需要产生多个 rtsp,可通过拷贝文件完成，页面详情信息页可以查询相同文件的多个 rtsp 地址
- ffserver 的 screen 启动之后, 名称规则：app_port.conf
- 页面点选删除: 实际文件会转移到 smb/deleted 下， 再次扫描忽略这些文件（一般是视频不可播放，可以删除转码之后再加入）
- Tags: 用逗号隔开，尽量不要使用空格
- 注意：samba 暂时没有用户权限管理，请勿删除他人文件

### 安装部署
1. 使用docker 安装
2. 修改允许使用私有库 /etc/docker/daemon.json
```buildoutcfg
{ "insecure-registries":[“10.151.3.73:5000"] }
```
3. 拉取镜像
```buildoutcfg
docker pull 10.151.3.73:5000/app:latest
```
4. 启动容器
```buildoutcfg
docker run --name app --net=host -d -v <host_data_path>:/data -v <host_video_path>:/smb 10.151.3.73:5000/app
```
   - 参数
      - -e ip=xxx:指定本机IP, 必须项，不指定容器不能启动
      - -e be_port=xxx : 默认是3700
      - -e fe_port=xxx : 默认是8000
      - -v host_data_path: 配置文件等，持久化用于备份
      - -v host_video_path: 视频扫描的目录
      - --net 需要使用host 方式，因为ffserver会在容器内启动ffserver, 在容器启动时并不能不确定port mapping的关系
   - 示例
      - docker run --name app --net=host -d -e ip=10.151.116.110 -e fe_port=8001 -e be_port=3701 -v /home/sensetime/data:/data  -v /home/sensetime/xinzhou:/smb 10.151.3.73:5000/app 
5. 把host_video_path 可以通过smaba docker 分享出去
     > e.g https://hub.docker.com/r/dperson/samba


或者使用docker-compose部署
1. 参照上边1，2
2. 安装docker-compose
3. 部署docker-compose up -d

```buildoutcfg
version: "3.9"

services:
  app:
    image: 10.151.3.73:5000/app
    environment:
      ip: '10.151.116.110'
      fe_port: 8001
      be_port: 3701
    network_mode: "host"
    volumes:
      - /home/sensetime/data:/data
      - /home/sensetime/xinzhou:/smb
  smb:
    image: dperson/samba
    networks:
      - default
    ports:
      - "139:139/tcp"
      - "445:445/tcp"
    tmpfs:
      - /tmp
    restart: unless-stopped
    volumes:
      - /home/sensetime/xinzhou:/smb
    command: '-s "app;/smb;yes;no;no;admin;" -u "admin;admin" -p'

networks:
  default:
```


### 设计

<img src="../../assets/design.png"  width="80%"/>

### 开发

- 代码仓库： https://gitlab.sz.sensetime.com/yangxinming/flask_app.git
- 后端： flask, sqlite（单机）, MySQL(多机), msearch(whoosh)
- 前端： vue, element-UI, webpack


开发环境安装

            安装需要的软件：screen, pm2, nodejs, python3, MySQL(多机版)
              yum install screen mysql-devel gcc gcc-devel python-devel
              tar -cf /root/bin from 10.151.3.73 -> cp to target machine
            git clone https://gitlab.sz.sensetime.com/yangxinming/flask_app.git
            单机版使用：branch 0.3.0_back_pagenation
            多机版使用：branch v0.5.0_dev
            make install -> 出什么错就解决什么问题，一般最大的问题是系统上版本的问,node, python, mysql
               一定是先切换到相应的branch，再make install, 因为不同的branch 需要的依赖有所差别
            【多机】配置app/config.py 中的自身IP，或者/opt/app.json文件
            make start : 启动服务
            【多机】然后通过扫描页面添加本机

一般管理

            make start/stop/restart
            pm2.config.js 为服务配置文件
            服务状态可通过pm2查看
            ffserver screen 启动之后, screen名称规则：app_ff_port.conf
            扫描的 screen 启动之后, screen名称：app_scan

### QA

    1. Q: Mac OS 上使用--net=host 方式，由于有中间的vm,所有能起效
       A: 使用Linux 部署


### 其他

- http://10.151.3.73:8000/md/app_release
- http://10.151.3.73:8000/md/app_todo
