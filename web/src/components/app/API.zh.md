# API 参考

所有接口均使用 JSON。除公开接口（`/installed`、`/login`、`/register`、`/healthz`）外，请求需携带 `Authorization: Bearer <token>`，多数写操作需要管理员令牌。成功响应通常为 `{"status":"ok", ...}`，失败为 `{"status":"fail","code":"...","msg":"..."}`（可能带 `errors`）。

## 认证与账户

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/installed` | 公开 | 安装与注册状态（`installed`、`setup_required`、`registration_enabled`） |
| POST | `/login` | 公开 | 使用 `username`、`password` 登录，返回 JWT |
| POST | `/register` | 公开（开启注册时） | 自助注册，仅创建普通用户 |
| POST | `/logout` | 已登录 | 注销当前令牌 |
| GET | `/me` | 用户 | 当前账户信息 |
| POST | `/me/password` | 用户 | 修改本人密码（`current_password`、`new_password`） |

## 用户管理（管理员）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/user` | 用户列表 |
| POST | `/user` | 创建用户（`username`、`password`、`admin`） |
| PATCH | `/user/<name>` | 修改角色（`admin`） |
| POST | `/user/<name>` | 重置密码 |
| DELETE | `/user/<name>` | 删除用户 |

## 媒体库

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/rtsps` 或 `/rtsps/<page>` | 列出全部或分页视频 |
| GET | `/rtsp/<id>` | 视频详情 |
| PUT | `/rtsps` | 批量更新 `tags`/`comments` |
| PUT | `/rtsp/<id>` | 更新单条视频 |
| DELETE | `/rtsp/<id>` | 将文件移入回收站并删除记录（管理员） |
| GET | `/tags`、`/tag/<tag>` | 标签分组 / 按标签查询 |
| GET | `/search?q=&page=` | 搜索媒体库 |
| GET | `/md5/<md5>` | 按内容哈希查询同源视频 |
| GET | `/video/<id>` | 播放/下载视频（Bearer 或 `?jwt=`） |
| GET | `/thumbnail/<name>` | 缩略图（Bearer 或 `?jwt=`） |

## 扫描与上传（写操作需管理员）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/scans`、`/scans/active`、`/scans/<id>`、`/scans/schedule` | 扫描历史与调度状态 |
| POST | `/scans/start`、`/scans/stop` | 启动/停止扫描 |
| POST | `/uploads` | 创建可续传上传会话 |
| GET | `/uploads`、`/uploads/<id>` | 查询上传会话 |
| PATCH | `/uploads/<id>` | 追加分片（`Upload-Offset`、`application/octet-stream`） |
| POST | `/uploads/<id>/complete` | 完成上传并进入导入队列 |
| DELETE | `/uploads/<id>` | 取消/删除上传会话 |

## 引擎、设置、统计与审计

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/engine-instances` | 引擎实例、容量与 Agent 在线状态（旧路径 `/ffservers` 仍兼容） |
| POST | `/engine-instances/actions` | `start` / `stop` / `restart` / `drain` / `cancel_drain` / `merge` |
| DELETE | `/engine-instances/<id>` | 删除已停止的引擎实例 |
| GET | `/settings/interfaces` | 本机可用 IPv4、推荐地址与当前 `network.public_ip`（管理员） |
| GET/PUT | `/settings` | 读取/更新类型化设置（管理员），更新时携带 `revision` |
| GET | `/stats` | 缓存的系统指标与容量信息 |
| GET | `/audit` | 审计日志（管理员） |
| GET | `/alerts` | 告警中心：活动告警、已处理与历史记录 |
| POST | `/alerts/<id>/ack`、`/alerts/<id>/unack` | 标记已处理 / 取消处理（管理员） |

## 系统

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/sysinfo` | 兼容用管理员摘要 |
| GET | `/healthz` | 存活探针 |
