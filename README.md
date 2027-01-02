<p align="center">
  <img src="docs/starfish.svg" alt="SeaStar" width="150" />
</p>

<h1 align="center">SeaStar</h1>

<p align="center"><strong>Self-hosted video library with on-demand RTSP streaming</strong></p>

SeaStar turns a folder of video files into a private video library with stable RTSP endpoints. Drop videos into a folder (or upload them in the browser), scan the library, organize with tags and comments, then hand any player or NVR an `rtsp://<host>:<port>/<video_id>` URL. Streams start only when someone watches and stop when nobody is connected, so idle videos use no CPU.

It is built for homelabs, labs, QA teams and small deployments that want predictable RTSP endpoints without maintaining a media-server stack by hand.

**What you get**

- **On-demand RTSP** — MediaMTX instances managed by the SeaStar agent, with FFmpeg publishers that start when a reader connects and stop after an idle timeout.
- **Web console** — preview, tags, comments, batch edit/delete, copy RTSP URLs and downloads; three languages (简体 / 繁體 / English) and two themes (Prisma / Grafbase).
- **Resumable uploads** — chunked browser uploads with pause/resume, retry and optional SHA-256 verification; deletions move files to a `deleted` folder instead of erasing them.
- **Engine pool** — start, stop, restart, drain or merge engine instances; empty instances are reclaimed automatically.
- **Operations built in** — manual and scheduled scans, alert center, audit log, typed runtime settings, and role-based user management.
- **Simple deployment** — one Docker container with SQLite, MediaMTX and FFmpeg bundled; no external services required.

## Quick start (Docker, one command)

Requirements: Docker with Compose v2. Run `./scripts/quickstart.sh` (or `make quickstart`):

```bash
./scripts/quickstart.sh
```

The script:

1. creates `.env` from `.env.example` and detects your LAN IP for `SEASTAR_PUBLIC_IP`;
2. builds the container image from source (no prebuilt GHCR image is published yet; a published `ghcr.io/yxm0513/seastar:latest` is used automatically when available);
3. starts the container, waits for `/healthz`, and prints the console URL, RTSP example and one-time setup token.

Then:

1. Put video files in `./videos` (mounted into the container as `/smb`).
2. Open `http://<host>:3700/`, enter the setup token, and create the first administrator.
3. Pick the advertised IP (detected local addresses are offered, or type a hostname) and the first RTSP port, then finish setup.
4. Go to **Scan** (under **Run**, `/scanner`) to index the videos, then open **Media** to preview, tag, comment, copy the RTSP URL or download them.

Stop with `docker compose down`; data stays in the `seastar-data` volume and videos stay in `./videos`.

Prefer the manual steps?

```bash
cp .env.example .env
docker compose up -d --build     # builds the image from source and starts the container
docker compose logs seastar | grep -i "setup token"
```

## Using the console

| Page | Path | What it is for |
|---|---|---|
| Overview | `/` | KPI summary, quick links and system status. Click the SeaStar logo to return here. |
| Media | `/media` | Search, preview, edit tags/comments, copy RTSP URLs, download and delete (batch edit/delete supported). On phones it switches to cards. |
| Engines | `/engines` | MediaMTX instances on each RTSP port: start, stop, restart, drain, merge or remove; shows capacity and readers. |
| Tags | `/labels` | Browse the library grouped by tag (called Labels in older docs). |
| Scan | `/scanner` | Run manual scans, inspect scan history and schedule. |
| Alerts | `/alert-center` | Active and history alerts; administrators can mark alerts handled or reopen them. |
| Upload | `/upload` | Resumable browser uploads with pause/resume, retry and optional SHA-256 checks. Administrators only. |
| Settings | `/setting` | Typed runtime settings (network, engines, storage, scanning, uploads, alerts, governance, security). Administrators only. |
| Users | `/users` | Create accounts, reset passwords, promote or demote administrators. Administrators only. |
| Audit | `/audit-log` | Filterable history of sign-ins, settings changes, engine actions, uploads and deletions. Administrators only. |
| About / API | `/about`, `/api` | Built-in overview and endpoint reference. |

Old `/vms/...` bookmarks and links are redirected to the new paths automatically.

The header also has the language selector (**简体 / 繁体 / EN**, Simplified Chinese by default), the theme selector (**Prisma / Grafbase**) and the alert bell. Both preferences are remembered in the browser.

### Media library and scanning

- Set `storage.video_root` and run a scan from the **Scanner** page. The first scan (or upload) on an empty library creates a `.seastar-root` sentinel marker; auto-scan is optional and refuses to prune an unmounted folder.
- Missing files enter a grace period before removal. Deleting a video moves its file to `<video_root>/deleted` (cleaned up after the configured retention days) rather than destroying it.
- Administrators can upload files in resumable chunks; completed uploads are ingested by the agent.

### Engines and RTSP

- RTSP URLs follow `rtsp://<public_ip>:<port>/<video_id>`; ports start at `network.rtsp_port_start` (default `9100`).
- FFmpeg publishers start on demand while a stream has readers and stop after the idle timeout.
- **Engines** shows every instance. You can start, stop, restart, drain (stop new streams, wait for existing readers) or merge an instance. Merge moves its streams to another running instance with free slots and stops the source — RTSP URLs change, so clients must reconnect with the new address.
- Empty instances are reclaimed automatically after a startup grace period, keeping at least one running instance. Disable this with `governance.auto_shrink_empty` in **Settings → Governance**.
- **Public IP is editable**: **Settings → Network & RTSP** (and the install wizard) lists detected local IPv4 addresses and also accepts a hostname. Changing it immediately rewrites the host part of every existing RTSP URL; ports and video IDs are unchanged. MediaMTX keeps listening on all interfaces, so no restart is needed.

### Accounts, alerts and settings

- On a fresh database no account exists. The one-time **setup token** is printed in the log and stored in `<data>/setup_token.txt` (mode `0600`); it is required to create the first administrator.
- Self-service registration is off by default. Enable **Settings → Security → Allow self-service registration** to show a sign-up link; new accounts are always regular users until an administrator promotes them.
- Passwords must be 8–256 characters, not a common password and different from the username. Repeated failures are throttled per IP + username. Changing a password or role, or signing out, invalidates affected tokens.
- Runtime limits (instances, streams per instance, readers, active publishers, scan schedule, upload limits, alert thresholds, governance mode) are typed, validated and version-checked with `revision`. Resource governance defaults to `observe`; `manual` and `auto` can throttle scans or evict idle engines.

## Local development

Requirements: Python 3.10+, Node.js 22 LTS or 24, FFmpeg/FFprobe 5+, and `curl`.

```bash
make setup        # create .venv, install Python deps, npm ci + build, download .tools/mediamtx
export SEASTAR_VIDEO_ROOT="$HOME/videos"   # library root (becomes the first-run default)
export SEASTAR_PUBLIC_IP=192.168.1.50      # advertised host in generated RTSP URLs
make dev                                    # development mode: web + agent, Ctrl-C stops both
```

Open `http://localhost:3700`. `make setup` downloads checksum-verified MediaMTX v1.22.1 into `.tools/mediamtx`; FFmpeg/FFprobe must already be installed. Run `make help` for all targets. For frontend hot reload, run `make web-dev` (Vite on `:8000`, proxies `/__api` to the backend) alongside `make dev`.

Manual setup:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
npm --prefix web ci --ignore-scripts --no-audit --no-fund && npm --prefix web run build
./scripts/install-tools.sh
```

### Runtime modes

| Mode | `SEASTAR_ENV` | Entry point | What it does |
|---|---|---|---|
| Development | `development` (default) | `make dev` / `scripts/run.sh dev` | Runs gunicorn (1 uvicorn worker) + agent against `./data` and `./videos`. Builds `web/dist` if missing; missing media binaries warn but the stack still starts. |
| Test | `test` | `make test`, `make e2e`, `make ui-smoke` | `pytest` uses isolated temporary data/video folders and fake binaries for the fast suite; real E2E needs MediaMTX/FFmpeg; `ui-smoke` drives Chrome over CDP against a running instance. |
| Production | `production` | `make prod` or Docker Compose | On a host, `scripts/run.sh prod` runs gunicorn (2 uvicorn workers) + agent and fails fast if `web/dist`, dependencies or media binaries are missing. In Docker: restart policy, healthcheck, persistent volumes and bundled MediaMTX/FFmpeg. |

## Docker image and releases

- The image builds the SPA, bundles checksum-verified MediaMTX v1.22.1 and FFmpeg/FFprobe, and runs web + agent under tini as a non-root user. No prebuilt image is published to GHCR yet; build it once with `docker compose build` (or via `./scripts/quickstart.sh`).
- Default ports: web `3700`, RTSP `9100-9109` (TCP/UDP). If you change `network.rtsp_port_start` or `engines.max_instances`, update the published range in `docker-compose.yml` too. The MediaMTX status API ports (`10100-10109`) stay loopback-only inside the container.
- Volumes: `seastar-data` (`/data` — SQLite database, secrets, thumbnails, engine configs) and `./videos` (`/smb` — video library). Point `./videos` at an existing host directory to scan it.
- `.env.example` documents every supported environment variable. Leave secrets empty to generate them into the data volume on first start.
- Pushing a `v*` tag (or triggering the workflow manually) publishes multi-arch (`linux/amd64`, `linux/arm64`) images to GHCR via `.github/workflows/release.yml`.

## Configuration

Bootstrap values are environment variables (see `.env.example`); day-to-day behavior lives in the database and is edited in **Settings** or through `PUT /settings`.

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

- **web** serves the API and the built SPA and never starts media processes.
- **agent** reconciles desired state into MediaMTX processes and configs, runs the supervised scan worker and writes metrics snapshots.
- **SQLite** in WAL mode is shared by both processes.

## Requirements

| Component | Version | Notes |
|---|---|---|
| Python | 3.10+ (3.12 in Docker image) | runtime dependencies in `requirements.txt` |
| Node.js | 22 LTS or 24 | only to build the frontend |
| FFmpeg / FFprobe | 5+ tested | publishing, thumbnails, metadata |
| MediaMTX | v1.22.1 pinned in Dockerfile | static binary; override with `SEASTAR_MEDIAMTX_BIN` |
| OS | Linux or macOS | Docker recommended for production |

## Testing

```bash
make test      # fast backend suite (unit/API/integration)
make e2e       # real MediaMTX/FFmpeg end-to-end test
make ui-smoke  # Chrome/CDP UI smoke test against a running instance
```

`make ui-smoke` writes screenshots and reports only when passed `--artifacts` (`node tests/e2e.mjs --artifacts`); by default it just prints pass/fail checks.

## Project structure

```
vms/                 FastAPI app, models, SQLite schema, settings, security,
                     network discovery, MediaMTX adapter, agent, scanner,
                     governance, views
web/                 Vue 3 + Vite + Element Plus SPA (built to web/dist)
scripts/             Local dev, Docker entrypoint and quickstart helpers
tests/               pytest backend suite (unit/API/integration + real E2E)
                     and optional Chrome/CDP UI smoke script
.github/workflows/   Release workflow (multi-arch image to GHCR)
Dockerfile           single-container image (web + agent + MediaMTX + FFmpeg)
docker-compose.yml   single-service deployment
```

## Security notes

- Put the service behind HTTPS/TLS when it is reachable outside a trusted network; JWTs are kept in browser storage.
- RTSP ports are not individually authenticated by MediaMTX. Restrict them with firewall or network policy if needed.
- Keep the data directory private: it holds the JWT secret, setup token and SQLite database.
- Self-service registration only creates regular users; administrator rights must be granted explicitly.
- Back up `<data>` and the video library separately. Deleted media moves to `<video_root>/deleted`.

## License

No license file is included in this repository. Add one before distributing or selling the software.
