# SeaStar

SeaStar turns a directory of video files into on-demand RTSP streams. This
branch (`feat/midterm-control-plane-mediamtx`) replaces the legacy
ffserver/screen/Celery prototype with a small, secure, resource-aware appliance:

- **MediaMTX v1.22.1** as the RTSP engine, one instance per RTSP port, with
  **one FFmpeg publisher per active video started on demand** (`runOnDemand`).
- **A single control-plane agent** (`python -m vms.agent`) that reconciles
  desired state in SQLite to real processes, runs library scans, samples
  resource governance and cleans the trash.
- **A Flask API + Vue 2 SPA** for login, library management, scan control,
  engine (ffserver) control, settings and alerts. No Redis, Celery, cron,
  screen or ffserver.
- **One-time setup token**, bcrypt/scrypt password hashing, JWT auth with
  server-side revocation, authenticated media, admin-only mutations and no
  shell interpolation.

RTSP URLs keep the legacy shape `rtsp://<public_ip>:<port>/<id>` because one
MediaMTX process listens on each RTSP port in the configured range (default
9100-9109). See [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) for
the full build contract and [docs/media-engine-evaluation.md](docs/media-engine-evaluation.md)
for the MediaMTX benchmark/PoC evidence.

## Architecture

```
                    browser (Vue 2 SPA served from web/dist)
                                  |
                                  v  HTTP :3700 (JWT)
+--------------------------------------------------------------+
| web process: gunicorn run:app (Flask blueprints, SQLite WAL)  |
|   /login /user /installed /me /sysinfo /settings /rtsps ...   |
+-----------------------------+--------------------------------+
                              | shared SQLite (<data>/db/seastart.db)
                              | desired state, records, scans, runtime state
+-----------------------------v--------------------------------+
| agent process: python -m vms.agent (flock <data>/agent.lock)  |
|   reconciler  -> starts/stops MediaMTX, assigns pending rows  |
|   scanner     -> ffprobe/ffmpeg -> RTSP rows + thumbnails     |
|   governor    -> host CPU/mem/disk/egress + readers sampling  |
|   trash       -> purges <video_root>/deleted by retention     |
+-----------------------------+--------------------------------+
                              | config hot reload (atomic, validated)
                              v
+--------------------------------------------------------------+
| MediaMTX :9100 ... :9109 (one process per port, API loopback) |
|   path /<id> -> runOnDemand FFmpeg publisher (ffmpeg -c copy) |
+--------------------------------------------------------------+
```

- The **web process never starts or stops engines or scans**; it only writes
  desired state and rows. The **agent is the only owner** of MediaMTX
  processes, engine configs, scans and observed instance state.
- Engine configs live in `<data>/engines/<port>.yml`, logs in
  `<data>/logs/engine-<port>.log`, thumbnails in `<data>/thumbnail`.
- A video record is **pending** (no engine assignment, empty RTSP URL) until
  the agent assigns it to a running instance, then **active** with
  `rtsp://<public_ip>:<port>/<id>`. Pending rows wait when capacity/admission
  is full and are assigned automatically when space frees up.
- MediaMTX's admin API is bound to `127.0.0.1:<api_port>` (default
  10100-10109) and is never exposed publicly. RTSP is written with
  loopback-only publish/API permissions and open read (matching legacy
  behaviour; firewall the RTSP ports to trusted clients).

## Requirements

| Component | Version | Notes |
|---|---|---|
| Linux | any modern x86_64/arm64 | single host; cgroups/tc are deployment knobs, not enforced in-app |
| Python | 3.8+ (3.12 in the image) | runtime deps in `requirements.txt` |
| FFmpeg / FFprobe | 4.2+ tested (5.x in image) | publishing + thumbnails; ffprobe metadata |
| MediaMTX | **v1.22.1** (pinned) | single static binary; `SEASTART_MEDIAMTX_BIN` |
| Node.js | 20 + npm | only to build `web/dist`; not needed at runtime |
| util-linux `flock` | any | active-publisher admission gate (installed in image) |

The image installs ffmpeg, util-linux and the checksum-verified MediaMTX
v1.22.1 binary. Local development needs `ffmpeg`/`ffprobe` on `PATH` and a
MediaMTX binary (set `SEASTART_MEDIAMTX_BIN`, or place one at
`mediamtx` on `PATH`).

## Quickstart (local, no Docker)

```bash
# 1. Python environment (Python 3.8+; this repo's CI/dev venv may already exist)
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 2. Build the SPA into web/dist (optional for API-only use)
cd web && npm ci --ignore-scripts --no-audit --no-fund && npm run build && cd ..

# 3. Tell SeaStar where your videos and binaries are (defaults in parentheses)
export SEASTART_VIDEO_ROOT=/path/to/videos      # default /smb
export SEASTART_MEDIAMTX_BIN=/path/to/mediamtx  # default: mediamtx on PATH
export SEASTART_PUBLIC_IP=192.168.1.50          # default 127.0.0.1; first-run default for public_ip
# Optional: SEASTART_DATA_DIR (default ./data), SEASTART_JWT_SECRET, SEASTART_SETUP_TOKEN

# 4. Start the web server + agent (Ctrl-C stops both; agent stops MediaMTX)
./scripts/dev.sh
```

Open <http://localhost:3700>. On first start the app generates a one-time
**setup token**, prints it in the log and stores it in
`<data>/setup_token.txt` (mode 0600). Use it in the install screen to create
the first administrator; then set the public IP / RTSP port and finish
installation.

Useful Make targets:

```bash
make install-dev   # pip install -r requirements-dev.txt
make web-build     # npm ci --ignore-scripts + npm run build -> web/dist
make dev           # scripts/dev.sh (gunicorn + agent)
make agent         # agent only (foreground)
make test          # pytest, fast tests (no e2e)
make e2e           # full agent + MediaMTX + ffmpeg end-to-end test
make docker-up     # docker compose up -d --build
```

### Manual install via API (curl)

```bash
BASE=http://127.0.0.1:3700
TOKEN=$(cat data/setup_token.txt)

# 1. Create the first admin (install flow; requires the setup token once)
curl -s -X POST "$BASE/user" -H 'Content-Type: application/json' \
  -d "{\"install\":true,\"setup_token\":\"$TOKEN\",\"username\":\"admin\",\"password\":\"change-me-now\"}"
# -> {"status":"ok","data":{"id":1,"name":"admin","username":"admin","admin":true,"token":"<JWT>"}}

# 2. Store the JWT and configure public IP + capacity
JWT=<token from above>
curl -s -X PUT "$BASE/settings" -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  -d '{"values":{"network.public_ip":"192.168.1.50","storage.video_root":"/path/to/videos"}}'

# 3. Mark installation finished
curl -s -X POST "$BASE/finish" -H "Authorization: Bearer $JWT"

# 4. Start a scan (the agent walks storage.video_root)
curl -s -X POST "$BASE/scans/start" -H "Authorization: Bearer $JWT"
```

## First-run setup and authentication

- `GET /installed` is public and reports `installed`, `setup_required` and
  `setup_token_required`.
- While **no user exists**, `POST /user` with `install: true` requires the
  setup token. It is read from `SEASTART_SETUP_TOKEN`, otherwise generated
  and persisted in `<data>/setup_token.txt` (0600) and printed on startup.
  The setup token is **not** accepted for creating further users; after the
  first admin exists, user creation requires an admin JWT.
- Passwords must be 6-256 characters; usernames 3-64 characters
  (`[A-Za-z0-9._@-]`). Passwords are stored as salted Werkzeug hashes.
- JWT tokens: signed with `SEASTART_JWT_SECRET` or a generated
  `<data>/.jwt_secret` (0600), lifetime `SEASTART_TOKEN_HOURS` (default 8).
  Tokens carry `uid`, `admin` and a `token_version`; the **database is
  checked on every request**, so deleting a user, changing their password or
  demoting them invalidates existing tokens immediately.
- Media routes (`/video/<id>`, `/thumbnail/<path>`) accept the JWT either as
  `Authorization: Bearer ...` or as `?jwt=<token>` (needed by `<img>`/
  `<video>` tags). All other routes require the Authorization header; only
  `GET /installed`, `POST /login`, `POST /logout` and `GET /healthz` are
  public.
- Admin-only: user management, finish, `/sysinfo`, `PUT /settings`, scan
  start/stop, ffserver actions/delete, video deletion, markdown mutations.
  Reading library/stat/scan data is available to any authenticated user;
  tag/comment edits are available to any authenticated user.

## How streaming works

- Each RTSP port has one MediaMTX process with a validated YAML config
  rendered from the DB. The config is written atomically and hot-reloaded by
  MediaMTX; the agent waits for the loopback Control API (`/v3/paths/list`)
  before reporting the instance `running`.
- Every active video is a **path** named after its record id. The path's
  `runOnDemand` hook starts an FFmpeg publisher on the first reader and stops
  it a few seconds after the last reader leaves. Multiple readers of one path
  share one publisher; `ffserver.max_readers_per_stream` maps to per-path
  `maxReaders`.
- Publisher command (arguments are quoted, never shell-interpolated):
  `ffmpeg -nostdin -hide_banner -loglevel warning -re -stream_loop -1 -i <file> -c copy -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:<port>/<id>`.
  v1 does **not transcode**: H.264/AAC files work with `-c copy`; other
  codecs/formats may fail to publish (see [Limitations](#limitations)).
- Removing a path that still has readers disconnects them (a MediaMTX
  property). Deleting a video moves the file to `<video_root>/deleted` and
  removes the DB row immediately; the agent removes the path from the engine
  config on its next reconcile, so any reader still connected to that path is
  disconnected at that point (let active readers finish/drain first for a
  graceful cutover; the E2E test waits for an idle instance before deleting).
  The agent always renders the complete desired path set, never a transient
  subset. Drain waits for readers/deadline before stopping an instance.
- Engine lifecycle: `desired_state` in {running, stopped, draining} vs
  `observed_state` in {stopped, starting, running, draining, stopping, failed,
  unknown}. Start/stop/restart/drain/cancel-drain actions are accepted by the
  API and executed by the agent. Crashes restart with backoff (1, 2, 4, 8, 16,
  30, 60 s, capped at 60 s and retried while the instance stays desired
  running); the instance shows `failed` while waiting for the next retry, and
  a manual start/restart resets the retry counter. On agent restart, processes
  are adopted only when the exact config path and start time match. SIGTERM to
  the agent stops MediaMTX and its FFmpeg publishers. Stopped instance rows are
  **not** auto-removed: delete an empty stopped row explicitly with
  `DELETE /ffservers/<id>`.
- **Active publisher cap:** each active video costs one FFmpeg publisher
  (~42 MB RSS in the evaluation). Admission is gated by
  `ffserver.max_active_streams` (default 12) in addition to the structural
  instance/stream limits; pending rows wait until slots free up. Per-port
  instance count defaults to 10 (ports 9100-9109). See `/ffservers` for
  capacity and pending rows.

## Engine API cheat sheet

All calls need `Authorization: Bearer <JWT>`; `$JWT` below is an admin token.

```bash
# List instances, capacity, pending streams, agent liveness
curl -s "$BASE/ffservers" -H "Authorization: Bearer $JWT"

# Start / stop / restart / drain / cancel_drain (admin)
curl -s -X POST "$BASE/ffservers/actions" -H "Authorization: Bearer $JWT" \
  -H 'Content-Type: application/json' \
  -d '{"action":"stop","targets":[1],"request_id":"op-123"}'
# 202 {status:"ok", revision, results:[{id, ok, state, desired, error?}]}
# 409 resource_critical when admission blocks a start/restart
# 409 state_conflict when from_state does not match any target (no changes)

# Delete a stopped instance that has no streams (admin).  Stopped rows are not
# auto-removed; deletion is allowed only when observed state is "stopped" and
# the instance has zero assigned streams.
curl -s -X DELETE "$BASE/ffservers/1" -H "Authorization: Bearer $JWT"

# Stats (typed metrics + legacy keys) and scans
curl -s "$BASE/stats" -H "Authorization: Bearer $JWT"
curl -s -X POST "$BASE/scans/start" -H "Authorization: Bearer $JWT"
curl -s "$BASE/scans/active" -H "Authorization: Bearer $JWT"
curl -s -X POST "$BASE/scans/stop" -H "Authorization: Bearer $JWT"
```

The full API contract (auth, videos, tags/search, markdown, media auth, error
shape `{status:"fail", code, msg}`, status codes and idempotency) is in
[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) §7. Legacy
`POST /ffserver` returns `410 gone`; `POST /action` is a DB-backed
compatibility shim; `GET /scan/<id>` remains.

## Settings

Settings are typed, validated and stored in SQLite (flat dotted keys), and are
hot-read by web and agent on every use. `GET /settings` (admin) returns
`values`, `defaults`, `schema` and `revision`; `PUT /settings` accepts a
partial `values` map and optional `revision` (stale revision → 409
`revision_conflict`; validation errors → 422 with `errors:[{field, code, msg}]`).

| Group | Keys (defaults) | Notes |
|---|---|---|
| network | `public_ip` (127.0.0.1), `rtsp_port_start` (9100), `status_port_start` (10100), `egress_budget_mbps` (100.0) | public_ip applies to new assignments; port start applies to new instances; ranges must be disjoint and avoid the web port |
| ffserver | `max_instances` (10), `max_streams_per_instance` (10), `max_readers_per_stream` (16), `max_active_streams` (12), `drain_timeout_seconds` (10) | structural admission + per-path maxReaders + active-publisher gate |
| storage | `video_root` (/smb or `SEASTART_VIDEO_ROOT`), `min_free_gb` (5.0), `trash_retention_days` (7) | video_root applies to subsequent scans; trash lives in `<video_root>/deleted` |
| alerts | `{cpu,mem,disk,bw,clients}_{warn,crit}_pct` (80/90), `capacity_{warn,crit}_pct` (80/95) | warn < crit, crit <= 99, capacity crit < 100 |
| governance | `mode` (observe), `sample_interval_s` (5), `sustain_s` (30), `recover_s` (300), `cooldown_s` (60), `hysteresis_pct` (5), `scan_pause_at` (warn), `scan_probe_budget_per_min` (60), `scan_yield_ms` (500), `evict_at` (never), `evict_high_priority` (false) | modes: observe / manual / auto; see below |

Capacity percentages: **capacity** = instances/streams used vs
`max_instances * max_streams_per_instance`; **clients** = readers vs
`active_paths * max_readers_per_stream`; **disk** = statvfs on the video root;
**bw** = non-loopback egress vs `egress_budget_mbps`; **cpu/mem** = host scope.
`/stats` is served from a cached agent snapshot (no blocking sampling in the
web process) with `agent_online`, typed metrics and legacy keys for the old
UI components. Alerts carry `{code, severity, scope, value_pct, threshold_pct,
message_key, params}`.

Governance modes:

- **observe** (default): compute/report alerts and "would block" decisions;
  enforce only structural caps and the disk reserve.
- **manual**: threshold levels gate admission (new instances / starts /
  new streams / scans) with sustain, hysteresis and recovery; stop/drain/cancel
  and scan cancellation are always allowed.
- **auto**: same blocks, plus optionally stop **at most one idle instance**
  per cooldown when `evict_at` is `crit`; auto-evicted instances are restored
  one at a time after recovery when admission allows. Instances with active
  readers are never auto-evicted.

Changing `network.rtsp_port_start`/`max_instances` after deployment means the
published Docker port range (or firewall) must be updated to match; default
9100-9109 in `docker-compose.yml`.

## Docker

```bash
cp .env.example .env       # optional; set SEASTART_PUBLIC_IP / secrets
docker compose up -d --build
docker compose logs -f seastart
# first-run token (when no user exists):
docker compose logs seastart | grep 'Setup token'
```

The image is a single container (multi-stage build):

1. `web-build` (node:20-bookworm-slim): `npm ci --ignore-scripts` +
   `npm run build` → `web/dist`.
2. `mediamtx` (debian:bookworm-slim): downloads MediaMTX **v1.22.1** for the
   target architecture (`TARGETARCH`: amd64, arm64, armv7/armv6) and verifies
   its SHA-256 checksum.
3. `runtime` (python:3.12-slim): ffmpeg/ffprobe, util-linux (`flock`),
   tini, pinned Python deps, app code, built SPA and the MediaMTX binary.
   `scripts/docker-entrypoint.sh` supervises the agent and gunicorn (2
   workers × 4 threads by default) and forwards SIGTERM; if either dies the
   container exits so Docker can restart it.

Compose publishes the web port (3700 by default), RTSP TCP **and** UDP
9100-9109, and mounts two named volumes: `seastart-data` → `/data` (SQLite,
engine configs/logs, thumbnails, generated secrets) and `seastart-media` →
`/smb` (video library). To scan a host directory instead, change the `/smb`
volume to `- /path/to/videos:/smb`. The MediaMTX Control API ports
(10100-10109) stay loopback-only inside the container and are not published.
A healthcheck probes `GET /healthz` on the web port; `stop_grace_period` is
30 s to let the agent stop MediaMTX cleanly.

Notes:

- `.env` is read by Compose for interpolation and is git-ignored. It is
  **not** copied into the image. `SEASTART_JWT_SECRET` / `SEASTART_SETUP_TOKEN`
  may be left empty; they are generated under `/data` (0600) on first start.
- The container runs as root by default so bind-mounted media directories work
  without UID mapping. For hardened deployments, run with `user:` and give
  that UID ownership of the volumes.
- Only one container may own a data directory at a time (the agent lock and
  SQLite file are single-host). Do not scale the service replicas.
- Docker is optional. `Dockerfile` and `docker-compose.yml` are validated
  logically in this environment (no full image build was run because of disk
  limits). The web build (`make web-build`), MediaMTX config validation and
  the publisher gate are exercised separately by the test suite; the image
  build itself (base-image downloads, apt, MediaMTX checksum download) was not
  run here.

## Migration from the legacy ffserver deployment

The old stack (ffserver binary + `data/ffconf/*.conf` + `screen` +
cron `start_ff.py` + Celery/Redis worker + `test.db`) is retired. To migrate
an existing installation:

1. **Stop the old stack**: remove the pm2 `ff` app and cron entry, stop
   ffserver/screen/celery worker/redis and the legacy web app. Back up
   `data/db/test.db`, `data/ffconf/`, and the video library.
2. **Install** this branch (see Quickstart or Docker) pointing
   `SEASTART_VIDEO_ROOT` at the existing media directory.
3. **Run the migration CLI** against a **fresh** target database (the target
   is selected by `SEASTART_DATA_DIR`/`SEASTART_DB_PATH`, not a CLI flag):

   ```bash
   SEASTART_DATA_DIR=/data python -m vms.migrate_legacy \
     --legacy-db /path/to/old/test.db \
     --ffconf-dir /path/to/old/ffconf \
     --video-root /smb --desired stopped --json
   ```

   Flags: `--legacy-db` (default `<data>/db/test.db`), `--ffconf-dir`
   (default `<repo>/data/ffconf`; accepts `<port>.conf` and
   `ffconf-<port>.conf`), `--video-root` (rewrite every imported record's
   path to this directory), `--desired stopped|running` (desired state of the
   imported engine instances; default `stopped`), `--public-ip` (set
   `network.public_ip`), `--auto-public-ip` (import the legacy
   `ip_address`/`ip` setting when it is not `0.0.0.0`/`127.0.0.1`),
   `--force` and `--json`. The legacy `ip_address`/`ff_port` are **not**
   copied automatically — use `--public-ip`/`--auto-public-ip`; ports are
   adjusted only when the legacy RTSP ports fall outside the configured range.
   Migration is **not idempotent**: it refuses a non-empty target unless
   `--force` is given (with `--force` existing rows are kept and duplicates
   are skipped; a fresh target is the recommended path).

   It imports users (password hashes preserved; rotate them afterwards),
   scans (unfinished legacy scans become `stopped`), markdown (authors
   detached), and RTSP records with their **original ids preserved** and their
   original `rtsp://...` URL kept verbatim when present, so old URLs keep
   pointing at the same MediaMTX path. It creates one `EngineInstance` per
   legacy port (9100-9109 in the fixture) with `desired=--desired` and
   `observed=stopped`, marks the target installed if users were imported, and
   leaves records whose port cannot be determined pending. Legacy ffserver
   config files are not reused or modified. A fixture of the legacy DB and
   configs is kept under `tests/fixtures/legacy/`.
4. **Start the engines**: import creates the instance rows with desired state
   `stopped` by default. Review `GET /ffservers` and start them (UI or
   `POST /ffservers/actions {"action":"start","targets":[...]}`), or rerun
   with `--desired running`. The agent renders each config from the imported
   active rows and starts MediaMTX; the preserved URLs
   `rtsp://<ip>:<port>/<id>` work again because the legacy ids (and therefore
   the MediaMTX path ids) and ports are unchanged. Pending rows (no derivable
   port) are assigned into free slots once an instance runs.
5. **Verify** with `ffprobe rtsp://<ip>:9100/<id>`, a scan, and the UI.
6. Keep the old ffserver files until verification passes, then delete them.

Legacy ffserver cannot be installed from this repo any more: `build/ffserver.tar`,
`build/ffcronfile`, `build/nginx.conf`, `build/Dockerfile`,
`docker-compose-redis.yml`, `start_worker.sh`, `pm2.config.js`'s ff app,
`test/*.sh` and the old `vms/{worker,scan,sync,monitor,ffconf}.py` modules
have been removed with the legacy data. The legacy `/action` and
`/scan/<id>` API shapes are emulated on top of the DB. See
[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) for details.

## Security

- No default credentials. First-admin creation requires the one-time setup
  token; the token is single-purpose (only effective while zero users exist).
- JWT secret and setup token come from the environment or 0600 files under the
  data dir; they are never committed. Set them explicitly for production.
- Every request re-checks the user row and `token_version`; password changes,
  user deletion and admin demotion take effect immediately.
- All routes except `GET /installed`, `POST /login`, `POST /logout` and
  `GET /healthz` require a valid JWT; media additionally allows `?jwt=`.
  Admin-only endpoints verify the role from the database, not the token claim.
- FFmpeg/ffprobe are invoked with argument arrays (no shell); library paths
  are validated against the configured video root before deletion; thumbnails
  are served by basename only; the Flask app has no static source folder and
  unknown API paths return JSON 404.
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options:
  SAMEORIGIN`, `Referrer-Policy: no-referrer`. CORS is off unless
  `SEASTART_CORS_ORIGINS` lists explicit origins.
- **RTSP is unauthenticated for readers** in v1, matching legacy behaviour:
  anyone who can reach ports 9100-9109 can read any active path. Publish and
  the MediaMTX Control API are restricted to localhost by config. Restrict
  RTSP with firewall/network policy, or put the web UI behind a TLS reverse
  proxy; do not expose the agent API/metrics ports.
- The web UI stores the JWT in browser storage (existing SPA design); use TLS
  if the UI is reachable over untrusted networks.
- Secrets and data live under `/data` in Docker; back up the volume and keep
  it private.

## Operations

- **Logs:** web/agent → stdout/stderr (Docker logs); engine logs
  `<data>/logs/engine-<port>.log`; scan logs are bounded and exposed via the
  scans API/UI. Audit events (`AuditLog`) cover setup, user changes, settings,
  engine actions and evictions.
- **Health:** `GET /healthz` (public, liveness) and `GET /stats` /
  `GET /ffservers` (`agent_online` from a fresh heartbeat ≤ 15 s; stale
  snapshot → `stale` flags and the UI banner warns).
- **Trash:** deleted media is moved to `<video_root>/deleted/<id>-<timestamp>-<name>`
  and purged after `storage.trash_retention_days` (0 keeps forever) by the
  agent. Deletion failures leave the record intact.
- **Disk:** keep `storage.min_free_gb` free on the video filesystem; scans
  pause at file/probe boundaries on low disk and when governance blocks scans,
  and resume automatically. Missing-file records are pruned only under the
  current `storage.video_root`.
- **Capacity planning:** ~22-31 MB RSS per idle MediaMTX instance, ~42 MB per
  active FFmpeg publisher, ~28 MB per active MediaMTX; H.264 720p/2.2 Mbps
  publisher costs ~0.5 % of one core and 20 readers ~4.6 % (see
  `docs/media-engine-evaluation.md`). Size `ffserver.max_active_streams`
  and `ffserver.max_instances` (and container memory limits / cgroups) for
  your host; egress is not shaped in-app (`network.egress_budget_mbps` is used
  for alerting/admission only).
- **Backups:** stop the container/agent (or use SQLite online backup) and copy
  the `/data` volume; media/trash live under the video root. Back up
  `<data>/.jwt_secret` and `setup_token.txt` if you rely on generated secrets.

## Tests

```bash
# Fast suite: settings/security/API/library/engine/agent/scanner/governance/
# migration (no external processes)
make test
# or: /root/code/.venv/bin/python -m pytest tests/ -q -m "not e2e"

# End-to-end: real agent + MediaMTX + ffmpeg (install -> login -> scan ->
# pending/active -> ffprobe RTSP -> media auth -> settings -> stop/start)
make e2e
```

- Tests use a private temp `SEASTART_DATA_DIR`/`SEASTART_DB_PATH`/
  `SEASTART_VIDEO_ROOT` and a per-test fresh SQLite DB; they never touch the
  repo's `data/` or your videos. `SEASTART_TEST_KEEP=1` keeps the temp dir.
- E2E requires `ffprobe`/`ffmpeg` and a MediaMTX binary
  (`SEASTART_MEDIAMTX_BIN`, else `/root/code/.tools/mediamtx`, else
  `mediamtx` on `PATH`); it skips with a clear message when they are absent.
  It generates a small H.264/AAC MP4 itself and cleans up agent/MediaMTX
  processes.
- Layout: `tests/test_settings.py`, `tests/test_security.py`,
  `tests/test_api.py`, `tests/test_media_api.py`, `tests/test_engine.py`,
  `tests/test_agent.py`, `tests/test_scanner.py`,
  `tests/test_governance.py`, `tests/test_migration.py`,
  `tests/test_e2e.py`; shared helpers in `tests/helpers.py`, legacy fixtures
  in `tests/fixtures/legacy/`. `tests/test_e2e.py` is the only test that
  spawns the agent/MediaMTX/FFmpeg (and is what `make e2e` runs).
- The frontend build is verified separately: `cd web && npm ci --ignore-scripts
  && npm run build` (Node 20; webpack 3 via `--openssl-legacy-provider`).

## Limitations / non-goals (v1)

- Single node only; no multi-node clustering, no per-user RTSP credentials,
  no WebRTC/HLS UI, no in-app `tc`/cgroup enforcement (documented deployment
  knobs).
- Publishers use `-c copy` and loop the file; H.264/AAC MP4 is the tested
  path. Other codecs/extensions may need a transcode fallback (not in v1).
  Looping emits "non monotonically increasing dts" warnings in readers at loop
  boundaries; playback completes, but validate with your player/codec.
- `maxReaders` is per path (per video), not an aggregate per instance;
  aggregate capacity is governed by the application-level instance/stream and
  active-publisher caps plus OS/firewall limits.
- Drain stops assigning new rows to the instance and stops it when readers
  reach 0 or the drain deadline passes. MediaMTX has no runtime "reject new
  readers while keeping existing ones" hook, so a new RTSP client may still
  connect to a draining instance's port until it actually stops; use
  firewall/network policy if strict rejection is required.
- Changing `network.public_ip` does not rewrite already-assigned RTSP URLs;
  it applies to new assignments. Changing `storage.video_root` affects
  subsequent scans; records outside the new root are not pruned.
- Per-port MediaMTX means up to `max_instances` processes; keep the range and
  memory budget modest. Single-instance topology is a future option once URL
  compatibility can be dropped.
- There is no built-in SMB client: mount network storage at the OS/container
  level and point `storage.video_root` at the mount.
- Container image is not built in this environment's test run (disk limit);
  see Docker section.

## Repository layout

```
vms/
  __init__.py        Flask app factory, security headers, SPA fallback
  config.py          env/bootstrap paths + secrets/binaries
  models.py          SQLAlchemy models (EngineInstance, RTSP, Scan, User, ...)
  schema.py          SQLite WAL/PRAGMA bootstrap, create_all
  settings.py        typed settings schema, validation, revisioned updates
  security.py        setup token, JWT decorators (DB-checked), input checks
  library.py         safe video-root/trash helpers, search escaping
  agent.py           agent daemon: reconcile loop, flock, lifecycle, trash
  engine/            MediaMTX config renderer/validator, API client, publisher
  governance.py      resource sampler + admission/levels snapshot
  scanner.py         DB-queued scan worker (ffprobe/ffmpeg, pause/cancel)
  migrate_legacy.py  legacy ffserver/test.db -> new schema CLI
  views/             API blueprints (auth, admin, rtsp, stat, settings_api,
                     scans, markdown)
web/                 Vue 2 + Element UI SPA (webpack 3; build -> web/dist)
scripts/             docker-entrypoint.sh, dev.sh
tests/               pytest suite + legacy fixtures
docs/                implementation plan, engine evaluation, eval artifacts
Dockerfile, docker-compose.yml, .env.example, Makefile
```
