# SeaStar

[![English](https://img.shields.io/badge/docs-English-blue.svg)](README.md)
[![简体中文](https://img.shields.io/badge/docs-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-lightgrey.svg)](README.zh-CN.md)

SeaStar is a self-hosted, single-node video library and on-demand RTSP streaming console. It indexes video files from a managed directory, organizes them with tags and comments, and publishes any video as an RTSP stream using MediaMTX and FFmpeg.

It is designed for homelabs, labs, QA teams, and small deployments that need repeatable `rtsp://host:port/<id>` endpoints without maintaining a fragile media server stack.

## Features

- **Media library** — scan a directory or upload files, view thumbnails and ffprobe metadata, search, tag, comment, download and delete (moves files to trash).
- **On-demand RTSP** — one MediaMTX instance per configured port; FFmpeg publishers start only while a stream has readers.
- **Resumable uploads** — chunked browser uploads with pause/resume, optional SHA-256 verification, and server-side ingestion.
- **Safe scanning** — manual and scheduled incremental scans, a root sentinel marker, missing-file grace period, duplicate metadata reuse and scan worker watchdog.
- **Accounts and security** — one-time setup token, administrator/regular roles, optional self-registration, login throttling, JWT revocation, password policy and audit log.
- **System management** — typed runtime settings with optimistic revision checks, system health banners, resource governance alerts, engine lifecycle controls (start/stop/restart/drain).
- **Bilingual UI and docs** — English and Simplified Chinese throughout the console and built-in documentation.
- **Performance-minded** — route-level code splitting, lazy tabs, lazy-loaded Markdown editor, tree-shaken Element Plus components, precompressed static assets, static cache headers, SQLite WAL and indexes.
- **Portable deployment** — runs locally with Python + Node, or as a single Docker container with MediaMTX and FFmpeg included.

## Architecture

```
Browser (Vue 3 + Vite + Element Plus)
        │  HTTPS/JSON + media downloads
        ▼
FastAPI (uvicorn/gunicorn) ── SQLite (WAL, shared)
        │                       ▲
        │ desired state         │ observed state
        ▼                       │
SeaStar agent (python -m vms.agent)
   ├─ ScannerWorker child (scan / upload ingestion, ffprobe + ffmpeg thumbnails)
   ├─ Governor (metrics, admission, alerts)
   └─ MediaMTX instances (one per RTSP port) + on-demand FFmpeg publishers
```

- **web** serves the API and the built SPA, and never starts media processes.
- **agent** reconciles desired state into MediaMTX processes and configs, runs the supervised scan worker, and writes metrics snapshots.
- **SQLite** in WAL mode is shared by both processes.

## Runtime modes

SeaStar has three explicit runtime modes selected by `SEASTART_ENV` (logged at startup; record/diagnostic only):

| Mode | `SEASTART_ENV` | Entry point | What it does |
|---|---|---|---|
| Development | `development` (default) | `make dev` / `scripts/dev.sh` | Runs the local web server (gunicorn with 1 uvicorn worker, or `SEASTART_WEB_MODE=uvicorn`) and agent against `./data` and `./videos`. Builds `web/dist` automatically if missing (when `web/node_modules` exists); missing optional binaries produce warnings but the stack still starts. Use `make web-dev` alongside it for Vite hot reload on `:8000`. |
| Test | `test` | `make test`, `make e2e`, `make ui-smoke` | `pytest` uses isolated temporary data/video directories and fake binaries for the fast suite; real E2E additionally needs MediaMTX/FFmpeg; `ui-smoke` runs the Chrome/CDP script against a running instance. Mode is set automatically by `tests/conftest.py`. |
| Production | `production` | `make prod` or `make docker-up` | On a host: `scripts/prod.sh` runs gunicorn (2 uvicorn workers) + agent, fails fast if `web/dist`, dependencies, MediaMTX, FFmpeg/FFprobe are missing. Containerized: Docker Compose with restart policy, healthcheck, persistent volumes and bundled MediaMTX/FFmpeg. Put HTTPS/TLS in front. |

Docker Compose is the recommended **packaging for production**, not a requirement for development or tests. Local `make dev` is the default developer workflow; `make setup` prepares the local environment in one step.

## Requirements

| Component | Version | Notes |
|---|---|---|
| Python | 3.10+ (3.12 in Docker image) | runtime dependencies in `requirements.txt` |
| Node.js | 22 LTS or 24 | only to build the frontend |
| FFmpeg / FFprobe | 5+ tested | publishing, thumbnails, metadata |
| MediaMTX | v1.22.1 pinned in Dockerfile | static binary; set `SEASTART_MEDIAMTX_BIN` |
| OS | Linux or macOS | Docker recommended for production |

## Quick start (local)

```bash
make setup        # create .venv, install Python deps, npm ci + build, download .tools/mediamtx
export SEASTART_VIDEO_ROOT="$HOME/videos"   # library root (becomes the first-run default)
export SEASTART_PUBLIC_IP=192.168.1.50      # advertised host in generated RTSP URLs
make dev                                    # development mode: web + agent, Ctrl-C stops both
```

`make setup` requires Node.js 22 LTS or 24, Python 3.10+, and `curl`. It downloads checksum-verified MediaMTX v1.22.1 into `.tools/mediamtx`; `ffmpeg`/`ffprobe` must already be installed. To do it manually:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
npm --prefix web ci --ignore-scripts --no-audit --no-fund && npm --prefix web run build
./scripts/install-tools.sh
```

Open `http://localhost:3700`. On first start SeaStar prints a one-time **setup token** and stores it in `<data>/setup_token.txt` (mode `0600`). Enter it in the install wizard to create the first administrator, then configure the public address/RTSP port and finish installation.

Useful commands:

```bash
make setup       # one-command local bootstrap (deps + frontend + MediaMTX tool)
make tools       # (re)download pinned MediaMTX into .tools/mediamtx
make dev         # development mode: web + agent
make prod        # production mode on this host (gunicorn + agent, fail-fast)
make web-build   # build frontend into web/dist
make test        # test mode: fast backend suite (no real MediaMTX/FFmpeg E2E)
make e2e         # test mode: real agent + MediaMTX + FFmpeg E2E
make ui-smoke    # optional Chrome/CDP UI smoke against a running instance
```

For local frontend development use `make web-dev` (Vite on `:8000`, proxies `/__api` to the backend) together with the backend.

## Docker (production packaging)

Docker Compose is recommended for deployment; it is optional for development. The image sets `SEASTART_ENV=production`.

```bash
docker compose up -d --build
docker compose logs seastart | grep -i "setup token"
```

- The image builds the SPA, downloads checksum-verified MediaMTX v1.22.1, installs FFmpeg/FFprobe, and runs web + agent under tini.
- Default ports: web `3700`, RTSP `9100-9109`. Update `docker-compose.yml` if you change the RTSP port range or instance count.
- Persistent volumes: `seastart-data` (`/data` — database, secrets, thumbnails, engine configs) and `seastart-media` (`/smb` — video library). Replace the media volume with a bind mount to scan an existing host directory.
- `.env.example` documents supported environment variables. Leave secrets empty to generate them into the data volume on first start.

## First-run setup, users and registration

1. No account exists on a fresh database. The setup token from the log/file is required to create the first **administrator**.
2. Administrators can create, reset, promote/demote and delete accounts on the **Users** page.
3. **Self-service registration** is disabled by default. Enable *Allow self-service registration* in **Settings → Security** to show a registration link on the sign-in page. New accounts are always regular users; administrators can promote them later.
4. Passwords must be 8–256 characters, not a common password, and different from the username. Repeated login failures are throttled per IP + username.
5. Changing or resetting a password or role invalidates affected tokens immediately; logout revokes the current JWT.

## Core workflows

- **Library & scanning** — set `storage.video_root` and run a manual scan from the **Scan** page. The first scan (or upload) on an empty library creates a `.seastart-root` sentinel marker. Auto-scan is optional and fails closed without the marker. Missing files enter a grace period before removal; deleted files move to `<video_root>/deleted`.
- **Uploads** — administrators can upload files in chunks (4 MiB), pause/resume, retry, and inspect progress on the **Upload** page. Completed uploads are ingested by the agent.
- **Engines & playback** — SeaStar manages MediaMTX instances on ports starting at `network.rtsp_port_start` (default `9100`). Live URLs follow `rtsp://<public_ip>:<port>/<video_id>`; readers connect on demand and publishers stop after the idle timeout. Start/stop/restart/drain instances from **Engines** or the API.
- **Settings & governance** — all runtime limits (instances, streams, readers, active publishers, scan schedule, upload limits, alert thresholds, registration) are typed and validated with revision checks. Resource governance can run in `observe`, `manual`, or `auto` mode; observe is the safe default.
- **Documents** — admins can create Markdown runbooks in **Documents**; all signed-in users can read them.

## Configuration

Bootstrap settings are environment variables; operational behavior lives in the database and is editable in the UI/API:

| Variable | Purpose |
|---|---|
| `SEASTART_DATA_DIR` | data directory (default `./data`) |
| `SEASTART_DB_PATH` | SQLite path |
| `SEASTART_VIDEO_ROOT` | first-run default for library root (default `/smb`) |
| `SEASTART_BE_PORT` | web port (default `3700`) |
| `SEASTART_PUBLIC_IP` | first-run default advertised host |
| `SEASTART_JWT_SECRET` / `SEASTART_SETUP_TOKEN` | optional overrides; otherwise generated files in data dir |
| `SEASTART_TOKEN_HOURS` | access token lifetime (default 8) |
| `SEASTART_CORS_ORIGINS` | comma-separated allowed browser origins; empty = same-origin only |
| `SEASTART_MEDIAMTX_BIN` / `SEASTART_FFMPEG_BIN` / `SEASTART_FFPROBE_BIN` | binary paths |
| `SEASTART_SCAN_STALL_TIMEOUT` | scan/ingest watchdog seconds (default 600, 0 disables) |

## API overview

See **API** inside the application for the current endpoint reference, or call `/healthz` for liveness. Responses use JSON; authenticated endpoints accept `Authorization: Bearer <token>`. Media endpoints accept the token as a query parameter (`?jwt=`) for `<video>`/`<img>` elements.

## Project structure

```
vms/                 FastAPI app, models, SQLite schema, settings, security,
                     MediaMTX adapter, agent, scanner worker, governance, views
web/                 Vue 3 + Vite + Element Plus SPA (built to web/dist)
scripts/             Local dev and Docker entrypoint helpers
tests/               pytest backend suite (unit/API/integration + real E2E)
                     and optional Chrome/CDP UI smoke script
Dockerfile           single-container image (web + agent + MediaMTX + FFmpeg)
docker-compose.yml   single-service deployment
```

## Testing

```bash
make test                    # fast backend suite
SEASTART_MEDIAMTX_BIN=... make e2e   # real MediaMTX/FFmpeg end-to-end
npm --prefix web run build   # frontend production build check
node tests/e2e.mjs           # UI smoke (needs running instance + Chrome)
```

## Security notes

- Serve behind HTTPS/TLS when accessible outside a trusted network; JWTs are stored in browser storage.
- RTSP readers are not individually authenticated by MediaMTX (`read` allowed for any IP in generated engine configs). Use firewall/network policy to restrict RTSP ports if required.
- Keep the data directory private (it contains the JWT secret, setup token and SQLite database).
- Optional registration only creates regular users; administrator rights must be granted explicitly.
- Back up `<data>` and the video library separately; deleted media goes to `<video_root>/deleted`.

## License

No license file is included in this repository. Add one before distributing or selling the software.
