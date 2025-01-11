## Streamify: RTSP管理

### 想解决的问题？

- 统一管理测试视频资源，以及标注数据，快捷的获得RTSP流
- 自动化测试可通过 API 取相关数据，视频信息，视频时长，分辨率，编解码格式，标注，Tag 等

### 使用

1.  使用 samba 共享文件夹上传或维护视频
2.  页面点选扫描
3.  查看新生成的记录获取 RTSP 流及相关信息

[//]: # (<img src="../../assets/1.png" alt="drawing" width="250"/>)

[//]: # (<img src="../../assets/2.png" alt="drawing" width="250"/>)

[//]: # (<img src="../../assets/3.png" alt="drawing" width="250"/>)

单机版本(可以自行部署)
- 网页： http://:8001
- API： http://:3701

注意：

- 使用的 samba 目录： /path_to/data_samba，对应的外部访问路径 :\\IP_address\path_to_samba\，
- 扫描会保持文件系统，数据库，Ffserver 配置文件三者同一
- 同一机器在一个时间只能启动一个扫描，可以 Stop 后从新启动
- 同一视频需要产生多个 rtsp,可通过拷贝文件完成，页面详情信息页可以查询相同文件的多个 rtsp 地址
- 页面点选删除: 实际文件会转移到 smb/deleted 下， 再次扫描忽略这些文件（一般是视频不可播放，可以删除转码之后再加入）
- Tags: 用逗号隔开

### 安装部署
1. 使用docker 安装
2. 修改允许使用私有库 /etc/docker/daemon.json
```
{ "insecure-registries":[“server:5000"] }
```
3. 拉取镜像
```
docker pull server:5000/app:latest
```
4. 启动容器
```
docker run --name app --net=host -d -v <host_data_path>:/data -v <host_video_path>:/smb server:5000/app
```
   - 参数
      - -e ip=xxx:指定本机IP, 必须项，不指定容器不能启动
      - -e be_port=xxx : 默认是3700
      - -e fe_port=xxx : 默认是8000
      - -v host_data_path: 配置文件等，持久化用于备份
      - -v host_video_path: 视频扫描的目录
      - --net 需要使用host 方式，因为ffserver会在容器内启动ffserver, 在容器启动时并不能不确定port mapping的关系
   - 示例
      - docker run --name app --net=host -d -e ip=192.168.1.100 -e fe_port=8001 -e be_port=3701 -v /home/data:/data  -v /home/xinzhou:/smb server:5000/app 
5. 把host_video_path 可以通过smaba docker 分享出去
     > e.g https://hub.docker.com/r/dperson/samba


或者使用docker-compose部署
1. 参照上边1，2
2. 安装docker-compose
3. 部署docker-compose up -d

```
version: "3.9"

services:
  app:
    image: server:5000/app
    environment:
      ip: '192.168.1.100'
      fe_port: 8001
      be_port: 3701
    network_mode: "host"
    volumes:
      - /home/data:/data
      - /home/xinzhou:/smb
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
      - /home/xinzhou:/smb
    command: '-s "app;/smb;yes;no;no;admin;" -u "admin;admin" -p'

networks:
  default:
```

### QA

    1. Q: Mac OS 上使用--net=host 方式，由于有中间的vm,所有能起效
       A: 使用Linux 部署