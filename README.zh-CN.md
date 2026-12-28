# SeaStar

[![English](https://img.shields.io/badge/docs-English-blue.svg)](README.md)
[![简体中文](https://img.shields.io/badge/docs-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-lightgrey.svg)](README.zh-CN.md)

SeaStar 是一个可自托管的单机视频库与按需 RTSP 流媒体控制台。它从受管目录索引视频文件，通过标签与备注进行整理，并利用 MediaMTX 与 FFmpeg 将任意视频按需发布为 RTSP 流。

适合家庭实验室、测试/QA 团队和中小型部署，需要稳定可重复的 `rtsp://host:port/<id>` 地址，同时不想维护脆弱的传统流媒体服务栈。

## 功能特性

- **媒体库**：扫描目录或上传文件，查看缩略图与 ffprobe 元数据，支持搜索、标签、备注、下载和删除（文件移入回收站）。
- **按需 RTSP**：按配置端口创建 MediaMTX 实例；只有存在观看者时才启动 FFmpeg 发布器。
- **可续传上传**：浏览器分片上传，支持暂停/恢复、可选 SHA-256 校验与服务端导入。
- **安全扫描**：手动与定时增量扫描、根目录哨兵标记、缺失文件宽限期、重复元数据复用和扫描进程看门狗。
- **账户与安全**：首次安装令牌、管理员/普通用户角色、可选自助注册、登录限流、JWT 失效控制、密码策略和审计日志。
- **系统管理**：带乐观锁版本校验的类型化运行时设置、系统健康横幅、资源治理告警、引擎生命周期控制（启动/停止/重启/排空）。
- **中英双语**：控制台与内置文档完整支持简体中文和英文。
- **性能优化**：路由级代码分割、标签懒加载、Markdown 编辑器按需加载、Element Plus 按需引入、静态资源预压缩与缓存头、SQLite WAL 与索引。
- **部署便携**：本地 Python + Node 运行，或以单容器 Docker 部署（内置 MediaMTX 与 FFmpeg）。

## 架构

```
浏览器（Vue 3 + Vite + Element Plus）
        │  HTTPS/JSON + 媒体下载
        ▼
FastAPI（uvicorn/gunicorn）── SQLite（WAL，共享）
        │                       ▲
        │ 期望状态              │ 观测状态
        ▼                       │
SeaStar agent（python -m vms.agent）
   ├─ ScannerWorker 子进程（扫描 / 上传导入，ffprobe + ffmpeg 缩略图）
   ├─ Governor（指标采样、准入、告警）
   └─ MediaMTX 实例（每个 RTSP 端口一个）+ 按需 FFmpeg 发布器
```

- **web** 提供 API 与构建后的前端，不启动任何媒体进程。
- **agent** 将期望状态同步为 MediaMTX 进程和配置，运行受监管的扫描子进程，并写入指标快照。
- 两个进程共享 WAL 模式的 **SQLite** 数据库。

## 运行模式

SeaStar 通过 `SEASTART_ENV` 明确区分三种运行模式（启动时写入日志，用于诊断与约定）：

| 模式 | `SEASTART_ENV` | 入口 | 说明 |
|---|---|---|---|
| 开发 | `development`（默认） | `make dev` / `scripts/dev.sh` | 使用 `./data`、`./videos` 在本机同时启动 Web（gunicorn 1 个 uvicorn worker，可用 `SEASTART_WEB_MODE=uvicorn`）与 Agent；缺少 `web/dist` 且已安装前端依赖时会自动构建；缺少可选二进制会告警但仍可启动。前端热更新可配合 `make web-dev`（Vite `:8000`）。 |
| 测试 | `test` | `make test`、`make e2e`、`make ui-smoke` | 快速测试使用隔离的临时数据/视频目录与假二进制；真实 E2E 额外需要 MediaMTX/FFmpeg；`ui-smoke` 针对运行中的实例执行 Chrome/CDP 冒烟。模式由 `tests/conftest.py` 自动设置。 |
| 生产 | `production` | `make prod` 或 `make docker-up` | 主机模式：`scripts/prod.sh` 以 gunicorn（2 个 uvicorn workers）+ Agent 运行，缺少 `web/dist`、依赖、MediaMTX 或 FFmpeg/FFprobe 时立即失败。容器模式：Docker Compose，带重启策略、健康检查、持久化卷，并内置 MediaMTX/FFmpeg。对外需置于 HTTPS/TLS 之后。 |

Docker Compose 是推荐的**生产打包方式**，但开发与测试不依赖 Docker。本地默认开发流程是 `make dev`，首次可用 `make setup` 一步准备好本地环境。

## 环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.10+（Docker 镜像为 3.12） | 运行依赖见 `requirements.txt` |
| Node.js | 22 LTS 或 24 | 仅构建前端时使用 |
| FFmpeg / FFprobe | 已测试 5+ | 发布流、缩略图、元数据 |
| MediaMTX | Dockerfile 固定 v1.22.1 | 静态二进制；用 `SEASTART_MEDIAMTX_BIN` 指定 |
| 系统 | Linux 或 macOS | 生产推荐 Docker |

## 本地快速开始

```bash
make setup        # 创建 .venv、安装 Python 依赖、npm ci + 构建、下载 .tools/mediamtx
export SEASTART_VIDEO_ROOT="$HOME/videos"   # 媒体库根目录（首次安装的默认值）
export SEASTART_PUBLIC_IP=192.168.1.50      # 生成 RTSP 地址使用的对外地址
make dev                                    # 开发模式：同时启动 web 与 agent，Ctrl-C 停止
```

`make setup` 需要 Node.js 22 LTS 或 24、Python 3.10+ 与 `curl`。它会校验并下载 MediaMTX v1.22.1 到 `.tools/mediamtx`；`ffmpeg`/`ffprobe` 需另行安装。手动步骤同样可用：

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
npm --prefix web ci --ignore-scripts --no-audit --no-fund && npm --prefix web run build
./scripts/install-tools.sh
```

访问 `http://localhost:3700`。首次启动会打印一次性**安装令牌**并写入 `<data>/setup_token.txt`（权限 `0600`）。在安装向导中输入令牌创建首个管理员，然后配置公网地址/RTSP 端口并完成安装。

常用命令：

```bash
make setup       # 一键准备本地环境（依赖 + 前端 + MediaMTX 工具）
make tools       # （重新）下载固定版本 MediaMTX 到 .tools/mediamtx
make dev         # 开发模式：启动 web + agent
make prod        # 本机生产模式（gunicorn + agent，前置检查失败即退出）
make web-build   # 构建前端到 web/dist
make test        # 测试模式：快速后端测试（不依赖真实 MediaMTX/FFmpeg）
make e2e         # 测试模式：真实 agent + MediaMTX + FFmpeg 端到端测试
make ui-smoke    # 可选的 Chrome/CDP 界面冒烟测试（需运行中的实例）
```

本地开发前端可使用 `make web-dev`（Vite 监听 `:8000`，将 `/__api` 代理到后端），同时启动后端。

## Docker 部署（生产打包）

Docker Compose 推荐用于正式部署，但开发/测试不需要 Docker。镜像内固定 `SEASTART_ENV=production`。

```bash
docker compose up -d --build
docker compose logs seastart | grep -i "setup token"
```

- 镜像会构建前端、下载校验和验证的 MediaMTX v1.22.1、安装 FFmpeg/FFprobe，并在 tini 下同时运行 web 与 agent。
- 默认端口：Web `3700`，RTSP `9100-9109`。修改 RTSP 端口范围或实例数量时请同步调整 `docker-compose.yml`。
- 持久化卷：`seastart-data`（`/data`：数据库、密钥、缩略图、引擎配置）与 `seastart-media`（`/smb`：视频库）。可将媒体卷改为宿主机目录挂载以扫描已有文件。
- `.env.example` 列出了支持的环境变量。密钥留空即可，首次启动会自动生成并保存到数据卷。

## 首次安装、用户与注册

1. 全新数据库没有任何账户，必须使用日志/文件中的安装令牌创建首个**管理员**。
2. 管理员可在**用户**页面创建、重置密码、调整角色或删除账户。
3. **自助注册**默认关闭。开启方式：**设置 → 安全 → 允许自助注册**。开启后登录页会显示注册入口；新账户始终为普通用户，之后可由管理员提升权限。
4. 密码需 8–256 位、非常见弱密码且不能与用户名相同。登录失败按 IP + 用户名限流。
5. 修改/重置密码或调整角色会使受影响令牌立即失效；退出登录会吊销当前 JWT。

## 核心流程

- **媒体库与扫描** — 设置 `storage.video_root` 后在**扫描**页面手动扫描。空库首次扫描（或上传）会创建 `.seastart-root` 哨兵标记。自动扫描可选，缺少标记时安全失败不删除记录。缺失文件会经过宽限期后才移除；删除的文件移入 `<video_root>/deleted`。
- **上传** — 管理员可在**上传**页面分片（4 MiB）上传、暂停/恢复、重试并查看进度。完成后由 agent 导入媒体库。
- **引擎与播放** — SeaStar 从 `network.rtsp_port_start`（默认 `9100`）开始管理 MediaMTX 实例，播放地址为 `rtsp://<public_ip>:<port>/<video_id>`。有观看者时按需拉流，空闲超时后停止发布。可在**引擎**页面或 API 启动/停止/重启/排空实例。
- **设置与治理** — 所有运行时限制（实例数、流数、观看连接数、活跃发布器、扫描调度、上传限制、告警阈值、注册开关）均为类型化配置并带版本校验。资源治理支持 `observe`（默认安全）、`manual`、`auto` 模式。
- **文档** — 管理员可在**文档**页面创建 Markdown 运维手册，所有登录用户可阅读。

## 配置

引导项使用环境变量；运行行为存储在数据库中，可在界面或 API 中修改：

| 变量 | 用途 |
|---|---|
| `SEASTART_DATA_DIR` | 数据目录（默认 `./data`） |
| `SEASTART_DB_PATH` | SQLite 路径 |
| `SEASTART_VIDEO_ROOT` | 媒体库根目录首次默认值（默认 `/smb`） |
| `SEASTART_BE_PORT` | Web 端口（默认 `3700`） |
| `SEASTART_PUBLIC_IP` | 对外地址首次默认值 |
| `SEASTART_JWT_SECRET` / `SEASTART_SETUP_TOKEN` | 可选覆盖；否则自动生成到数据目录 |
| `SEASTART_TOKEN_HOURS` | 访问令牌有效期（默认 8 小时） |
| `SEASTART_CORS_ORIGINS` | 跨域浏览器来源白名单，逗号分隔；留空仅同源 |
| `SEASTART_MEDIAMTX_BIN` / `SEASTART_FFMPEG_BIN` / `SEASTART_FFPROBE_BIN` | 二进制路径 |
| `SEASTART_SCAN_STALL_TIMEOUT` | 扫描/导入看门狗秒数（默认 600，0 关闭） |

## API 概览

在当前应用内 **API** 页面可查看完整接口说明，`/healthz` 可用于存活探测。接口使用 JSON；需要认证的接口使用 `Authorization: Bearer <token>`。媒体地址支持以 `?jwt=` 传递令牌，供 `<video>`/`<img>` 使用。

## 项目结构

```
vms/                 FastAPI 应用、模型、SQLite 架构、设置、安全、
                     MediaMTX 适配器、Agent、扫描子进程、治理与视图
web/                 Vue 3 + Vite + Element Plus 前端（构建到 web/dist）
scripts/             本地开发与 Docker 启动脚本
tests/               pytest 后端测试（单元/API/集成与真实 E2E）
                     以及可选的 Chrome/CDP 界面冒烟脚本
Dockerfile           单容器镜像（web + agent + MediaMTX + FFmpeg）
docker-compose.yml   单服务部署
```

## 测试

```bash
make test                            # 快速后端测试
SEASTART_MEDIAMTX_BIN=... make e2e   # 真实 MediaMTX/FFmpeg 端到端测试
npm --prefix web run build           # 前端生产构建检查
node tests/e2e.mjs                   # 界面冒烟（需运行实例与 Chrome）
```

## 安全说明

- 对外暴露时请置于 HTTPS/TLS 之后；JWT 存储在浏览器本地存储中。
- MediaMTX 生成的配置允许任意 IP 读取 RTSP（无逐用户鉴权）。如有限制需求，请通过防火墙或网络策略限制 RTSP 端口。
- 数据目录包含 JWT 密钥、安装令牌与数据库，请限制其访问权限。
- 自助注册仅创建普通用户，管理员权限必须显式授予。
- 请分别备份 `<data>` 与视频库；删除的视频位于 `<video_root>/deleted`。

## 许可证

本仓库暂未包含许可证文件，分发或销售前请先补充许可证。
