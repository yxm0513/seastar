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
|   /login /user /uploads /audit /scans /ffservers /settings... |
+-----------------------------+--------------------------------+
                              | shared SQLite (<data>/db/seastart.db)
                              | desired state, records, scans, runtime state
+-----------------------------v--------------------------------+
| agent process: python -m vms.agent (flock <data>/agent.lock)  |
|   reconciler  -> starts/stops MediaMTX, assigns pending rows  |
|   governor    -> host CPU/mem/disk/egress + readers sampling  |
|   housekeeping-> trash, expired uploads, revoked JWTs        |
|   watchdog    -> supervises scan-worker child, restarts stalls|
|        | spawns child; watches Scan.heartbeat_at / updated_at |
|        v                                                       |
|   scan worker: python -m vms.scan_worker --data-dir <data>    |
|     auto/manual scans + upload ingestion (shared vms.ingest)  |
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
  processes, engine configs, the scan worker and observed instance state.
- Engine configs live in `<data>/engines/<port>.yml`; logs are
  `<data>/logs/agent.log`, `<data>/logs/scan_worker.log` (scan/upload
  ingestion child) and `<data>/logs/engine-<port>.log`; thumbnails live in
  `<data>/thumbnail`.
- **Scan/upload ingestion runs in its own supervised child process**
  (`python -m vms.scan_worker --data-dir <data>`, started by the agent with a
  new session and its own log). A hard-hanging filesystem call (e.g. an
  unresponsive NFS mount) can therefore stall the worker without wedging the
  agent's reconciler. `Scan.heartbeat_at` records progress while a scan runs
  (and `UploadSession.updated_at` for ingestion); the agent's watchdog
  (`SEASTART_SCAN_STALL_TIMEOUT`, default 600 s, `0` disables; or
  `Agent(scan_stall_timeout=...)`) SIGKILLs the worker and its children when
  no progress is seen, marks the stalled scan `failed`/`status=-1` (audit
  `scan.stalled`) or the stalled upload `failed` (audit
  `upload.ingest_failed`), and restarts the worker after 2 s. If the child
  exits unexpectedly, running/paused scans and `ingesting` uploads are
  requeued and the worker is restarted with backoff (2, 4, 8, 16, 30 s; 1 s
  after a stable run of ≥15 s). SIGTERM to the agent stops the child
  gracefully, waits up to 6 s then kills the process tree, requeues interrupted
  work and leaves no orphan `vms.scan_worker`; `--no-scan` and `--once`
  never start a worker (and `--keep-running` only affects engines).
- A video record is **pending** (no engine assignment, empty RTSP URL) until
  the agent assigns it to a running instance, then **active** with
  `rtsp://<public_ip>:<port>/<id>`. Pending rows wait when capacity/admission
  is full and are assigned automatically when space frees up.
- MediaMTX's admin API is bound to `127.0.0.1:<api_port>` (default
  10100-10109) and is never exposed publicly. RTSP is written with
  loopback-only publish/API permissions and open read (matching legacy
  behaviour; firewall the RTSP ports to trusted clients).
- The scan-worker child does two kinds of work, serialized: queued **upload
  ingestion** first (no Scan row; creates the video row directly), then
  **scan** runs (manual or scheduled automatic). Both use the shared
  `vms.ingest` helper for md5/ffprobe/thumbnail and duplicate-content reuse,
  and record progress in `Scan.heartbeat_at`/`UploadSession.updated_at` for
  the parent's watchdog.
  Resumable uploads are staged under `<video_root>/.seastart-uploads/` and
  moved atomically into the library on completion; see [Uploads](#uploads-resumable-admin-only).
  Automatic scans, the root sentinel and missing-file grace are described in
  [Scans](#scans-automatic-incremental-sentinel-and-missing-file-grace).
- Periodic agent housekeeping purges expired trash by retention, expires
  abandoned upload sessions, prunes old terminal upload history and removes
  expired JWT revocations.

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

After install: start a **manual scan** from the Scan page/API (on a fresh
library with zero RTSP records, the first manual scan or upload creates the
`<video_root>/.seastart-root` sentinel marker and records the library), upload
files on the **Upload** page (admin), or enable periodic **auto-scan** in
Settings → Scan (auto scans require the marker and only run while
`scan.auto_enabled=true`). Once records exist the marker is never
auto-created: create it on the healthy mount (`touch <video_root>/.seastart-root`)
and manual scan/upload creation work again; with a missing marker they fail
closed without pruning. Library changes made by other hosts on NFS are picked
up on the next auto-scan interval or a manual scan; see
[Scans](#scans-automatic-incremental-sentinel-and-missing-file-grace),
[Uploads](#uploads-resumable-admin-only), and
[NFS / network storage](#nfs--network-storage-and-auto-scan).

Useful Make targets:

```bash
make install-dev   # pip install -r requirements-dev.txt
make web-build     # npm ci --ignore-scripts + npm run build -> web/dist
make dev           # scripts/dev.sh (gunicorn + agent)
make agent         # agent only (foreground)
make test          # pytest, fast tests (no e2e)
make e2e           # full agent (+ vms.scan_worker) + MediaMTX + ffmpeg end-to-end test
make test-all      # all pytest tests incl. e2e
make ui-e2e        # optional Playwright UI harness, 11-step (not pytest; see tests/ui/README.md)
make ui-zh-smoke   # optional zh/en install+login UI smoke (not pytest)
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
- Passwords must be **8-256 characters** and are stored as salted Werkzeug
  hashes. A small common-password list is rejected
  (`security.COMMON_PASSWORDS`: `password`, `password1`, `password123`,
  `12345678`, `qwerty123`, `admin123`, `letmein1`, `welcome123`,
  `changeme`, `seastart`, ...), and the password must not equal the
  username. Usernames are 3-64 characters (`[A-Za-z0-9._@-]`).
- Self-service password change: `POST /me/password` (any authenticated user)
  with `{current_password, new_password}` verifies the current password,
  updates the hash, bumps `token_version` and returns a fresh token in
  `{status:"ok", data:{token, user}}`. Existing tokens (including the one
  used for the request) are invalid immediately. Wrong current password → 403
  `invalid_password`; weak/common/new-equals-username password → 422
  `validation_error` with an error on field `new_password`; audit
  `auth.password_change`. The UI has a self-password dialog in the user menu.
- Admin role changes: `PATCH /user/<username>` (admin) with
  `{admin: bool}` promotes or demotes a user, bumps `token_version` and
  returns the user. Demoting yourself or the last administrator is refused
  with 409 `cannot_demote_self` / `cannot_demote_last_admin`; the UI Users
  page exposes a role checkbox on create plus promote/demote actions and
  disables those actions where they are not allowed.
- Login throttling: 5 failed logins per (client IP + username) within 300 s
  lock that pair for 300 s. The first five failures return the generic 401
  `invalid_credentials`; the next attempt returns 429 `too_many_attempts`
  with a `Retry-After` header (seconds) and `data.retry_after`. A successful
  login clears the counter. Audit records `auth.login` with result
  `ok`/`failure` (passwords are never logged).
- Logout revocation: access tokens carry a `jti`. `POST /logout` with a
  valid bearer token records `revoked_jti:<jti>` until the token's `exp`;
  a revoked token is rejected afterwards with 401 `token_revoked`. Logout
  without a token, or with an invalid/expired token, still returns 200 and
  revokes nothing. The agent housekeeping prunes expired revocations.
- Audit API: `GET /audit?limit=100&action=&actor=` (admin only) returns
  `{status:"ok", data:[{id, created_at, actor, action, target, result, detail}]}`
  newest first. `limit` is 1-500 (default 100), `action` matches a prefix
  (exact included), `actor` matches exactly, and `detail` is JSON-decoded
  when possible. The admin UI Audit page (`/vms/audit`) lists logs with action
  and actor filters and a refresh button.
- JWT tokens: signed with `SEASTART_JWT_SECRET` or a generated
  `<data>/.jwt_secret` (0600), lifetime `SEASTART_TOKEN_HOURS` (default 8).
  Tokens carry `uid`, `admin`, `jti` and a `token_version`; the
  **database is checked on every request**, so deleting a user, changing their
  password or demoting them invalidates existing tokens immediately, and the
  `jti` revocation list rejects logged-out tokens.
- Media routes (`/video/<id>`, `/thumbnail/<path>`) accept the JWT either as
  `Authorization: Bearer ...` or as `?jwt=<token>` (needed by `<img>`/
  `<video>` tags). All other routes require the Authorization header; only
  `GET /installed`, `POST /login`, `POST /logout` and `GET /healthz` are
  public.
- Admin-only: user management (including promote/demote), finish, `/sysinfo`,
  `PUT /settings`, scan start/stop, ffserver actions/delete, uploads,
  `/audit`, video deletion and markdown mutations. Self-password changes and
  reading library/stat/scan data are available to any authenticated user;
  tag/comment edits are available to any authenticated user.
- Planned/not in this phase: HttpOnly refresh-token rotation, 2FA, email-based
  password reset, full SSO. The SPA stores the access token in browser storage;
  use TLS if the UI is reachable over untrusted networks.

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
[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) §7. Phase-2
additions (auth, scans, uploads, audit, UI) are described here and in
[docs/PHASE2_PLAN.md](docs/PHASE2_PLAN.md). Legacy `POST /ffserver` returns
`410 gone`; `POST /action` is a DB-backed compatibility shim; `GET
/scan/<id>` remains.

## Scans: automatic, incremental, sentinel, and missing-file grace

Phase-2 scan behavior is configured by the `scan.*` settings (below) and is
executed by the agent's supervised scan-worker child (`vms.scan_worker`); the
API only creates/stops Scan rows. Full phase-2 design notes are in
[docs/PHASE2_PLAN.md](docs/PHASE2_PLAN.md); round-2 hardening (scan-worker
process/watchdog, marker bootstrap policy) is summarized in
[docs/OPTIMIZATION_REVIEW.md](docs/OPTIMIZATION_REVIEW.md) and
[docs/PHASE2_VERIFICATION.md](docs/PHASE2_VERIFICATION.md).

- **Manual vs auto:** `POST /scans/start` (admin) creates a
  `Scan(trigger="manual")`. With `scan.auto_enabled=true`, the worker runs
  automatic scans every `scan.interval_seconds` (30-86400 s; default 600).
  When idle it consults RuntimeState `scan_schedule` (`{next_auto_at,
  last_auto_scan_at}`, epoch seconds): on startup with no schedule it runs
  immediately when `scan.on_startup=true`, otherwise it schedules
  `now + interval`. Automatic scans never overlap an active
  (queued/running/paused/stopping) scan, and manual scans do not reset the
  automatic schedule. `GET /scans/schedule` (any authenticated user) returns
  `{auto_enabled, interval_seconds, on_startup, require_root_marker,
  next_auto_at, last_auto_scan_at}`.
- **Root sentinel and bootstrap policy:** SeaStar no longer trusts an empty or
  unmounted video root. The root directory should contain a marker file
  `<video_root>/.seastart-root` (`ROOT_MARKER_NAME`;
  `library.root_marker_path/has_root_marker/ensure_root_marker`,
  `library.marker_bootstrap_allowed`). It must be a regular file owned by the
  runtime user (a symlink or directory is not accepted). With
  `scan.require_root_marker=true` (default):
  - **Fresh library (zero RTSP rows):** a **manual** scan or an upload
    `POST /uploads` may create the marker as an admin assertion and continue
    (scan logs "Created managed-root marker .seastart-root"). This is the only
    auto-bootstrap path.
  - **Records exist and marker missing:** manual scans fail closed
    (`state=failed`, `status=-1`, error mentions `records exist` and
    `.seastart-root`; "Manual auto-bootstrap only applies to an empty
    library"). `POST /uploads` returns 409 `root_unavailable` with a message
    mentioning `.seastart-root` and existing records. Neither path creates
    the marker, prunes or marks records, adds rows, or creates
    sessions/staging parts. `library.marker_bootstrap_allowed()` is true only
    when there are zero RTSP rows (any row counts, including pending or
    `status=-1`).
  - **Automatic scans never create the marker** (with or without records):
    a missing marker ends the scan `failed` with "not marked as a managed
    library", and it marks/prunes nothing.
  - **Admin fix:** create the marker on the healthy mount
    (`touch <video_root>/.seastart-root`) and retry. A missing/unreadable root
    or unreadable marker always fails without pruning.
  - **Bypass:** `scan.require_root_marker=false` skips the marker requirement
    for both scans (manual and auto) and for upload creation, and never creates
    a marker as a side effect.
- **Heartbeat and stall watchdog:** a running scan records
  `Scan.heartbeat_at` at start and while it walks/processes files (exposed in
  `Scan.to_dict()` and `GET /scans/<id>`); stalled upload ingestion is
  detected via `UploadSession.updated_at`. The agent's watchdog compares these
  to `SEASTART_SCAN_STALL_TIMEOUT` (default 600 s; `0` disables; overridable
  via `Agent(scan_stall_timeout=...)`) and, on a stall, SIGKILLs the scan-worker
  child and its ffprobe/ffmpeg descendants, marks the scan `failed`/`status=-1`
  with an error starting `scan worker stalled:` (audit `scan.stalled`), or
  the upload `failed` with `upload ingestion stalled:` (audit
  `upload.ingest_failed`, no video row), then restarts the worker after 2 s.
  A stalled scan is not retried automatically; a stalled upload must be
  re-uploaded or its session deleted. Child crash requeue/backoff, graceful
  shutdown and `--no-scan`/`--once` behaviour are under
  [Architecture](#architecture).
- **Incremental scans:** each RTSP row stores the file's `file_size` and
  `mtime_ns`. Files whose size+mtime are unchanged skip md5/ffprobe/thumbnail
  work (counted `unchanged_count`). Changed files are re-probed: md5, info and
  thumbnail are recomputed and the existing row is updated in place — same
  record id, RTSP URL, instance assignment and scan linkage — counted
  `updated_count`; a replaced thumbnail is dropped if the md5 changed. Legacy
  rows without fingerprints get fingerprints recorded; if they already have
  info+thumbnail they are skipped as unchanged, otherwise processed. New files
  become pending RTSP rows (`added_count`). Duplicate content (same md5)
  reuses existing metadata/thumbnail.
- **Missing files and grace:** a scan never deletes a record just because one
  pass did not see the file. The first miss sets `missing_since` (derived
  record state `missing`, counted `missing_count`); URL, instance assignment
  and history are kept and no URL churn happens. If the file reappears,
  `missing_since` is cleared and the record is unchanged (or updated if its
  fingerprint changed). With `scan.missing_grace_seconds` > 0 (default 3600)
  the record is removed only on a later scan after
  `missing_since + grace` has elapsed (`removed_count`); with
  `scan.missing_grace_seconds=0` removal happens on the first miss (legacy
  behavior, useful for disposable storage). Pruning only touches records whose
  `path` is under the current `storage.video_root`; records outside the root
  are never pruned. Removing a record deletes its thumbnail; the engine drops
  the path on the next reconcile.
- **Counts and serialization:** `Scan` rows expose `trigger` (manual|auto)
  and `added_count`, `updated_count`, `missing_count`, `removed_count`,
  `unchanged_count` alongside the existing state/phase/progress fields.
  `RTSP` rows expose `file_size`, `mtime_ns`, `missing_since`,
  `updated_at` and a derived state `missing` when `missing_since` is set
  (otherwise `active`/`pending`). A `missing` record keeps its MediaMTX
  path/URL until it is removed (publishers will fail to open the missing file
  for readers).
- **No inotify over NFS:** scans are periodic, not file-watcher based. With
  `scan.auto_enabled=true`, new files are picked up on the next interval
  (10 minutes by default); use a shorter interval or a manual scan for faster
  pickup. The API remains the source of truth: one scan at a time; overlapping
  starts return 409 `scan_already_running`; `POST /scans/stop` requests
  cancellation at the next file/probe boundary (or immediately while queued).

```bash
# Auto-scan status (any authenticated user)
curl -s "$BASE/scans/schedule" -H "Authorization: Bearer $JWT"
# Start a manual scan (admin); response includes trigger and the new count fields
curl -s -X POST "$BASE/scans/start" -H "Authorization: Bearer $JWT"
```

## Uploads (resumable, admin-only)

Administrators can upload files from the browser or API without a full-file
multipart POST. The UI splits the file into chunks and the server appends them
to a staging part; an interrupted upload resumes from the server's reported
offset.

- **Settings:** `upload.enabled` (true), `upload.max_file_size_gb` (20),
  `upload.session_retention_hours` (24). A filename must be a plain basename of
  1-200 characters with an extension in `config.AVAILABLE_VIDEO_FORMATS`;
  path separators, hidden names, control characters and unsupported extensions
  are **rejected** (422 `unsupported_format`), not silently stripped
  (`library.sanitize_upload_filename`). The destination is
  `<video_root>/<target_name>` where `target_name` is the validated basename,
  unique-suffixed on collision with an existing file or another active
  session's reservation (`clip.mp4` → `clip-1.mp4`). Staging is
  `<video_root>/.seastart-uploads/<id>.part`
  (`UPLOAD_STAGING_DIR=".seastart-uploads"`); the scan worker skips dot
  directories, so in-flight uploads are never scanned. Upload initialization
  follows the root-sentinel bootstrap policy: on a **fresh library (zero RTSP
  rows)** it may create `.seastart-root`; once records exist and the marker is
  missing, `POST /uploads` returns 409 `root_unavailable` (message mentions
  `.seastart-root` and existing records) **without** creating the marker, a
  session, a staging dir/part or any other side effect. The marker check runs
  only after filename/size/sha256, root, writability and free-space validation.
  `scan.require_root_marker=false` bypasses the requirement for upload creation
  and never creates the marker.
- **API (admin JWT; standard `{status, code, msg, data}` responses):**

  | Method + path | Body | Result |
  |---|---|---|
  | `POST /uploads` | `{filename, size, sha256?}` | 200 `{status:"ok", data: session}`; offset 0, `chunk_size` (4 MiB), validated unique `target_name` |
  | `GET /uploads` | – | 200 sessions newest first (offset reconciled with the part file) |
  | `GET /uploads/<id>` | – | 200 session |
  | `PATCH /uploads/<id>` | raw bytes + `Upload-Offset` header, `Content-Type: application/octet-stream` | 200 `{status:"ok", data:{id, offset, size, state}}` |
  | `POST /uploads/<id>/complete` | optional `{sha256}` | 200 session in state `queued` (part renamed to the final path) |
  | `DELETE /uploads/<id>` | – | 200 `{status:"ok", data:{id, deleted:true}}` |

  Session fields: `id, filename, target_name, size, offset, chunk_size, state,
  error, video_id, sha256, created_by, created_at, updated_at, completed_at`.
  States: `uploading` → `queued` (complete) → `ingesting` → `ingested` or
  `failed`; plus `cancelled`/`expired`.
- **Chunk semantics:** `Upload-Offset` must equal the current session offset
  and the actual part-file size; each chunk is 1..`chunk_size` bytes and the
  total may not exceed `size`. Offset mismatch → 409 `invalid_offset` with
  `data:{offset,size}` where `offset` is the authoritative actual part size
  (re-read the session and continue from its `offset`); wrong state → 409
  `invalid_state`; chunk larger than `chunk_size` or total beyond `size` →
  413 `file_too_large`; missing/malformed offset header or empty chunk → 400
  `invalid_request`; missing/wrong content type → 415
  `unsupported_media_type`. The part is fsynced before the new offset is
  returned. The stored offset is reconciled against the actual part-file size
  on `GET /uploads`/`GET /uploads/<id>` and on the next `PATCH`, so an
  interrupted server or client can resume from the real byte count.
- **Complete and checksum:** complete requires `offset == size` and the part
  file; an optional `sha256` is verified against the streamed bytes. A mismatch
  returns 422 `checksum_mismatch` with `data:{expected, actual}`, sets state
  `failed` and keeps the part for inspection (delete the session to remove
  it). On success the part is renamed within the same filesystem to the final
  unique name and the session becomes `queued`.
- **Agent ingestion:** the agent's scan-worker child processes `queued` uploads
  before scans (no `Scan` row is created). It probes the file (shared ingest
  helper: md5, duplicate-metadata reuse, ffprobe JSON, thumbnail), creates a
  pending RTSP row (or links the existing row if an auto-scan already indexed
  the same path/file), sets `video_id`, and marks the session `ingested`;
  failures set `failed` with `error` (audited `upload.ingest_failed`). The
  new row then follows the normal pending → active assignment flow. A queued
  session left in `ingesting` by a crashed worker (or graceful agent shutdown)
  is requeued automatically. If ingestion makes no progress for more than
  `SEASTART_SCAN_STALL_TIMEOUT`, the watchdog kills and restarts the worker and
  marks the session `failed` with an `upload ingestion stalled:` error (no
  video row); re-upload the file or delete the session.
- **Errors:** uploads disabled → 409 `uploads_disabled`; malformed body or
  missing `filename`/`size` → 400 `invalid_request`; bad filename
  (separators, hidden, control chars, unsupported extension, too long) → 422
  `unsupported_format` with an error on field `filename`; bad size → 422
  `invalid_size`; file over `upload.max_file_size_gb` → 413
  `file_too_large` with `data:{size,max_bytes}`; free space below
  `size + storage.min_free_gb` → 507 `insufficient_space` with
  `data:{free_bytes,required_bytes,...}`; root missing/not writable, or
  marker missing while library records exist → 409 `root_unavailable` (no
  marker/session/staging side effects); invalid `sha256` value → 422
  `validation_error` on field `sha256`; unknown session → 404 `not_found`;
  non-admin → 403; unauthenticated → 401.
- **Cancel/delete:** deleting an `uploading`/`failed`/`queued` session
  removes the staging part (and, for `queued`, the final file if it still
  exists and has not been ingested); deleting an `ingested` session only
  drops the history row (the video and file remain); deleting an
  `ingesting` session is refused with 409 `invalid_state`.
- **Expiry:** the agent housekeeping expires sessions left in `uploading`
  older than `upload.session_retention_hours` and deletes their staging
  files; `expired` sessions keep history. Ingested videos are never
  auto-deleted by session expiry.
- **UI:** the admin Upload page (`/vms/upload`, nav "上传/Upload") supports
  drag-and-drop or a file picker, sequential chunks from `chunk_size`,
  progress, pause/resume (resume re-reads the server offset; selecting the same
  filename+size resumes an incomplete session listed by `GET /uploads`),
  cancel, retry, per-file state (uploading/queued/ingesting/ingested/failed)
  and a link to the created video after ingestion. Errors such as auth,
  too-large, disk and unsupported format are shown per file.
- **NFS:** staging and final files are on the same filesystem (the video
  root), so the rename is atomic. Standard UID/GID/root_squash caveats apply
  (see [NFS / network storage](#nfs--network-storage-and-auto-scan)); the disk
  reserve is checked at session creation and scans still respect
  `storage.min_free_gb`.

## Settings

Settings are typed, validated and stored in SQLite (flat dotted keys), and are
hot-read by web and agent on every use. `GET /settings` (admin) returns
`values`, `defaults`, `schema` and `revision`; `PUT /settings` accepts a
partial `values` map and optional `revision` (stale revision → 409
`revision_conflict`; validation errors → 422 with `errors:[{field, code, msg}]`).

Group order (also the order returned in `GET /settings` → `groups` and the UI):
**network, ffserver, storage, scan, upload, alerts, governance**.

| Group | Keys (defaults) | Notes |
|---|---|---|
| network | `public_ip` (127.0.0.1), `rtsp_port_start` (9100), `status_port_start` (10100), `egress_budget_mbps` (100.0) | public_ip applies to new assignments; port start applies to new instances; ranges must be disjoint and avoid the web port |
| ffserver | `max_instances` (10), `max_streams_per_instance` (10), `max_readers_per_stream` (16), `max_active_streams` (12), `drain_timeout_seconds` (10) | structural admission + per-path maxReaders + active-publisher gate |
| storage | `video_root` (/smb or `SEASTART_VIDEO_ROOT`), `min_free_gb` (5.0), `trash_retention_days` (7) | video_root applies to subsequent scans; trash lives in `<video_root>/deleted`; marker `<video_root>/.seastart-root`; uploads stage in `<video_root>/.seastart-uploads` |
| scan | `auto_enabled` (false), `interval_seconds` (600, 30-86400), `on_startup` (true), `require_root_marker` (true), `missing_grace_seconds` (3600, 0-604800) | automatic periodic scans, root sentinel, missing-file grace; see [Scans](#scans-automatic-incremental-sentinel-and-missing-file-grace) |
| upload | `enabled` (true), `max_file_size_gb` (20, 1-1024), `session_retention_hours` (24, 1-168) | resumable admin uploads; see [Uploads](#uploads-resumable-admin-only) |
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

New in Phase 2 (settings schema and UI Settings page include the `scan` and
`upload` groups; older deployments get the new defaults automatically when
the app starts): `scan.auto_enabled`, `scan.interval_seconds`,
`scan.on_startup`, `scan.require_root_marker`, `scan.missing_grace_seconds`,
`upload.enabled`, `upload.max_file_size_gb`,
`upload.session_retention_hours`. `scan.interval_seconds` changes take
effect on the next scheduling decision; `scan.auto_enabled`/`on_startup`
are read live by the agent; `missing_grace_seconds=0` restores immediate
pruning of missing files; `require_root_marker=false` disables the marker
guard for both scans and upload creation (no marker required or created).
`PUT /settings` continues to reject unknown keys, out-of-range values and
stale revisions.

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

## NFS / network storage and auto-scan

SeaStar does **not** mount network shares itself (no dynamic NFS/SSH credentials
or mount management in the UI/API). Mount storage at the OS/container level and
point `storage.video_root` at the mount. The root sentinel, incremental scans
and missing-file grace exist so an NFS-style mount that disappears or is
remounted does not silently empty the library.

### Mounting (NFSv4.2, systemd/fstab)

Example `/etc/fstab` entry (adjust server, export and options to your NAS):

```
nas.example.lan:/export/seastart /mnt/seastart-videos nfs4 rw,noatime,hard,timeo=600,retrans=2,vers=4.2,_netdev,nofail,x-systemd.automount,x-systemd.device-timeout=15s 0 0
```

- `_netdev` + `x-systemd.automount` make systemd wait for the network and mount
  on first access; `nofail` keeps boot going if the NAS is down.
- `hard` preserves data integrity on transient network loss (IO may block
  until the server returns; pair with long `timeo`/mount watchdogs). If you
  prefer scans to fail fast instead of blocking, use `soft,timeo=...` and
  accept possible IO errors; the missing-file grace still protects records.
- Verify with `mount | grep seastart-videos` and `touch <root>/.seastart-upload-test`
  as the UID that runs the app **before** starting scans.

### UID/GID, root_squash and containers

The Docker image runs as **root by default** so bind-mounted local media
"just works". NFS exports commonly use `root_squash` (the default): the
container's root is mapped to `nobody`, so it **cannot** create the marker,
the `.seastart-uploads` staging directory, uploaded/final files or the
`deleted` trash directory, cannot rename parts, and cannot delete records.
Choose one of:

1. **Run as a matching non-root user** — set `user: "1000:1000"` in Compose
   (or `SEASTART_UID`-style ownership) and make the export writable by that
   UID/GID. Also `chown` the `/data` volume (SQLite DB, engine configs/logs,
   thumbnails, secrets) to the same UID; or run the agent/web as that user
   outside Docker.
2. **Export with `no_root_squash` for this host only** — simplest for a
   trusted LAN appliance host, weaker isolation (root in the container maps to
   root on the export).
3. **Anonymous mapping** — `all_squash,anonuid=<uid>,anongid=<gid>` on the
   export and ensure that UID owns the directory.

The marker, staging dir and target files must all be writable by the app UID;
NFSv4 ACLs/root_squash can differ per export, so test `POST /uploads` and a
manual scan as the actual runtime user. For Compose, replace the named media
volume with the host mount (do not put the staging dir on a different
filesystem from the final file — the complete rename must be atomic):

```yaml
    volumes:
      - seastart-data:/data
      - /mnt/seastart-videos:/smb
```

### Sentinel, mount loss and scanning

- With `scan.require_root_marker=true` (default), the root must contain
  `.seastart-root`. Marker auto-bootstrap is allowed **only for a fresh
  library (zero RTSP rows)**: a manual scan or upload init may create it then.
  Once records exist, a missing marker is never auto-created: a manual scan
  fails closed (`records exist` / `.seastart-root` error, no mark/prune) and
  `POST /uploads` returns 409 `root_unavailable`; automatic scans only run
  with an existing marker. After an outage the mountpoint is typically an empty
  local directory with no marker, so auto scans fail with a clear
  `.seastart-root` error and manual/upload actions fail closed without touching
  records. Restore the mount, create the marker on the healthy mount if needed
  (`touch <root>/.seastart-root`), and retry. With
  `scan.require_root_marker=false` the guard is disabled (no marker required
  or created), so an unmounted empty directory can be scanned as empty — use
  that only if you accept the risk.
- **Hard-hanging mounts:** an unresponsive NFS syscall can block the scan-worker
  child; the agent watchdog detects the stale heartbeat after
  `SEASTART_SCAN_STALL_TIMEOUT` (default 600 s), kills and restarts only the
  worker, marks the scan (or upload ingestion) failed, and never prunes. The
  agent and running streams stay responsive; re-run the scan/upload once the
  mount recovers.
- **No inotify over NFS:** files written by another host do not trigger
  scans. Auto-scan is periodic (`scan.interval_seconds`, default 600 s; min
  30 s) and files appear after the next interval, or trigger a manual scan.
- **Missing grace:** a transient empty mount or a moved file marks records
  `missing` (`missing_since`) without deleting them; they are removed only
  after the grace period has elapsed on a later scan. If the file returns
  before removal, `missing_since` is cleared. `storage.video_root` changes
  affect subsequent scans; records under the previous root are not pruned.
- **Disk reserve:** `storage.min_free_gb` is checked against `statvfs` of the
  video root (the NFS mount's free space, not the host OS disk); scans pause
  and upload creation is refused when it would be crossed. Size it for your
  export and leave headroom for the trash and uploads.
- **Agent data dir stays local:** `/data` (SQLite, engine configs, logs,
  thumbnails, upload session metadata) should remain on local disk or a
  reliable volume; only the media root is expected to be NFS.
- **Dynamic mounting is out of scope:** no credentials are stored in the UI and
  no process is restarted on mount changes; use systemd automount/fstab (or
  your NAS client) and verify the mount before a manual scan.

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
- Password policy: 8-256 characters, a common-password deny list
  (`security.COMMON_PASSWORDS`), and no password equal to the username; this is
  enforced for first-admin setup, admin user creation, admin password reset and
  self-service password change. Passwords are stored as salted Werkzeug hashes.
- Login throttling: 5 failures per (client IP + username) in 300 s lock that
  pair for 300 s; the first five failures are generic 401
  `invalid_credentials`, later attempts are 429 `too_many_attempts` with
  `Retry-After`/`data.retry_after`. Successful login clears that pair only.
  Login success/failure/throttle is audited without passwords.
- Logout revocation: access tokens carry `jti`; `POST /logout` with a valid
  bearer records `revoked_jti:<jti>` until `exp`, and revoked tokens are
  rejected with 401 `token_revoked`. `POST /logout` without/with an invalid
  token is still a 200 no-op. The agent housekeeping prunes expired entries.
- `POST /me/password` (self-service) verifies the current password, updates the
  hash, bumps `token_version` and returns a fresh token; the prior token is
  invalid immediately. `PATCH /user/<name>` promotes/demotes an administrator
  (cannot demote self except as the last-admin guard; role changes bump
  `token_version`). Admin-only `GET /audit` exposes the audit log.
- All routes except `GET /installed`, `POST /login`, `POST /logout` and
  `GET /healthz` require a valid JWT; media additionally allows `?jwt=`.
  Admin-only endpoints verify the role from the database, not the token claim.
  Uploads, audit, settings, user management and engine actions are admin-only;
  `/me/password` requires any authenticated user; `/scans/schedule` is readable
  by any authenticated user.
- FFmpeg/ffprobe are invoked with argument arrays (no shell); library paths
  are validated against the configured video root before deletion; thumbnails
  are served by basename only; upload filenames are validated (no path
  separators/hidden/control chars) and staging/final paths are checked to be
  inside the video root; the Flask app has no static source folder and
  unknown API paths return JSON 404.
- Audit events (`AuditLog`, exposed via `GET /audit` and the UI Audit page)
  cover setup, login (ok/failure/throttled), logout, password changes,
  user create/promote/demote/delete, settings, scans, uploads
  (create/complete/cancel/ingest/ingest_failed), engine actions and evictions.
  Audit details never contain passwords or bearer tokens.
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

- **Logs:** web/agent → stdout/stderr (Docker logs); files under
  `<data>/logs/`: `agent.log` (agent/reconciler/watchdog), `scan_worker.log`
  (scan/upload-ingestion child; also tails into the agent log on failures) and
  `engine-<port>.log` (MediaMTX). Scan logs are bounded and exposed via the
  scans API/UI. Audit events (`AuditLog`) cover setup, auth/login/logout/
  password, user changes, settings, scans (incl. `scan.stalled`), uploads
  (create/complete/cancel/ingest/ingest_failed), engine actions and evictions;
  `GET /audit?limit=&action=&actor=` (admin) and the UI Audit page
  (`/vms/audit`) expose them, newest first.
- **Scan worker and watchdog:** scans and upload ingestion run in a supervised
  child process (`python -m vms.scan_worker --data-dir <data>`) so a hanging
  filesystem call cannot block the agent's reconciler or running engines. The
  agent starts it with the daemon, restarts it after crashes (backoff 2, 4, 8,
  16, 30 s; 1 s after a stable ≥15 s run), and kills/restarts it when a running
  scan's `heartbeat_at` (or an ingesting upload's `updated_at`) is older than
  `SEASTART_SCAN_STALL_TIMEOUT` (default 600 s; `0` disables). A stalled scan
  is marked `failed`/`status=-1` with audit `scan.stalled`; a stalled upload
  ingestion is marked `failed` (audit `upload.ingest_failed`). Interrupted
  running/paused scans and `ingesting` uploads are requeued after a child
  crash or graceful agent shutdown; no `vms.scan_worker` orphan is left behind.
  `--no-scan` disables the worker entirely; `--once` runs one reconcile without
  starting it; `--keep-running` only skips stopping engines.
- **Health:** `GET /healthz` (public, liveness) and `GET /stats` /
  `GET /ffservers` (`agent_online` from a fresh heartbeat ≤ 15 s; stale
  snapshot → `stale` flags and the UI banner warns).
- **Trash:** deleted media is moved to `<video_root>/deleted/<id>-<timestamp>-<name>`
  and purged after `storage.trash_retention_days` (0 keeps forever) by the
  agent. Deletion failures leave the record intact.
- **Disk:** keep `storage.min_free_gb` free on the video filesystem; scans
  pause at file/probe boundaries on low disk and when governance blocks scans,
  and resume automatically. Upload creation is refused with 507
  `insufficient_space` when `size + min_free` would not fit. Missing-file
  records are only marked `missing` first and removed after
  `scan.missing_grace_seconds`; pruning is limited to records under the current
  `storage.video_root` and never runs when the root/marker is unavailable.
- **Scans and uploads:** automatic scans run only when `scan.auto_enabled` and
  the root marker exists; `GET /scans/schedule` shows the schedule. Queued
  uploads are ingested by the scan-worker child before scans. Staging files
  live in `<video_root>/.seastart-uploads`; abandoned sessions expire after
  `upload.session_retention_hours`, terminal history rows are pruned after
  7 days, and ingested videos are never auto-deleted by session expiry. Marker
  bootstrap policy: only a fresh library (zero RTSP rows) may auto-create
  `.seastart-root` from a manual scan/upload; with existing records a missing
  marker fails closed (manual scan error, upload 409) without pruning or
  creating it — see [Scans](#scans-automatic-incremental-sentinel-and-missing-file-grace).
- **Auth/session housekeeping:** expired `revoked_jti:*` entries and stale
  upload sessions are removed by the agent's periodic housekeeping; login
  throttle state expires with its 300 s window/lock.
- **Upgrades:** `vms.schema.ensure_schema()` creates missing tables and adds
  Phase-2/round-2 columns (`RTSP.file_size/mtime_ns/missing_since/updated_at`,
  `Scan.trigger/*_count/heartbeat_at`,
  `engine_instance.observed_generation`) via `ALTER TABLE` on existing SQLite
  databases at startup; no Alembic step is required. Run a manual scan or
  upload after upgrading to fingerprint legacy rows (they are adopted as
  unchanged when info+thumbnail exist). Existing libraries need
  `<video_root>/.seastart-root` on the healthy mount before the first manual
  scan/upload after upgrading if records already exist (auto-bootstrap is only
  for an empty library).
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
# Fast suite: settings/security/auth/API/library/engine/agent/scanner/
# scan-worker watchdog/heartbeat / governance/migration/uploads
# (no external processes except fake agent/scan-worker subprocesses)
make test
# or: /root/code/.venv/bin/python -m pytest tests/ -q -m "not e2e"

# End-to-end: real agent (+ its vms.scan_worker child) + MediaMTX + ffmpeg:
#  - install -> login -> scan -> pending/active -> ffprobe RTSP -> media auth
#    -> settings -> stop/start -> delete -> no orphans
#  - chunked upload (pause/resume/409 offset) -> complete -> ingest -> RTSP
#    ffprobe -> auto-scan external files -> sentinel guard (auto AND manual
#    scans fail closed for existing records; upload POST 409, no marker) ->
#    missing grace -> logout revocation -> self-password -> login throttle ->
#    audit -> no orphan scan_worker/MediaMTX/FFmpeg
make e2e
```

- Tests use a private temp `SEASTART_DATA_DIR`/`SEASTART_DB_PATH`/
  `SEASTART_VIDEO_ROOT` and a per-test fresh SQLite DB; they never touch the
  repo's `data/` or your videos. `SEASTART_TEST_KEEP=1` keeps the temp dir.
- E2E requires `ffprobe`/`ffmpeg` and a MediaMTX binary
  (`SEASTART_MEDIAMTX_BIN`, else `/root/code/.tools/mediamtx`, else
  `mediamtx` on `PATH`); it skips with a clear message when they are absent.
  It generates small H.264/AAC MP4s itself, picks free high ports dynamically
  (so it does not collide with a running instance or another test run), and
  cleans up agent/MediaMTX/FFmpeg processes; shutdown is checked for orphans
  (including the `vms.scan_worker` child) and closed RTSP ports. Orphan
  detection/cleanup matches only each run's unique temp data/video paths (never
  a static clip filename), so concurrent E2E runs do not flag each other. The
  upload/auto-scan/missing-grace/sentinel E2E sets `storage.min_free_gb=0`
  because test hosts may have little free disk.
- Layout: `tests/test_settings.py`, `tests/test_security.py`,
  `tests/test_auth_phase2.py`, `tests/test_api.py`, `tests/test_media_api.py`,
  `tests/test_uploads.py`, `tests/test_engine.py`, `tests/test_agent.py`,
  `tests/test_scanner.py`, `tests/test_scan_phase2.py`,
  `tests/test_scan_worker.py` (watchdog/heartbeat/child lifecycle),
  `tests/test_governance.py`, `tests/test_migration.py`, `tests/test_e2e.py`;
  shared helpers in `tests/helpers.py` (fake ffprobe/ffmpeg scripts for
  scan/upload tests), legacy fixtures in `tests/fixtures/legacy/`.
  `tests/test_e2e.py` is the only test that starts MediaMTX and real
  ffmpeg/ffprobe; the scan-worker tests spawn real `vms.agent` /
  `vms.scan_worker` child processes with fake media tools; the rest are
  in-process. `tests/ui/` is the optional standalone Playwright UI harness (not
  collected by pytest).
- The frontend build is verified separately: `cd web && npm ci --ignore-scripts
  && npm run build` (Node 20; webpack 3 via `--openssl-legacy-provider`).
- **Optional headless UI harness (in-repo):** `make ui-e2e` runs an 11-step
  Playwright browser flow against a real web+agent(+scan-worker) instance
  (login/avatar/nav, Scan auto UI + manual trigger, Settings new groups +
  advanced collapse, resumable Upload with pause/reload/resume/ingest/open in
  Videos, Users roles, self-password, Audit filters, expired-session redirect,
  Chinese locale sweep, 375px mobile layout, logout revocation + login
  throttle); `make ui-zh-smoke` runs the 3-check fresh-install zh/en + zh login
  smoke. Both are optional and **not** part of pytest / `make test` /
  `make e2e` / `make test-all` (not CI-gated by default; `UI_STRICT=1` makes
  missing prerequisites fail). They use a private temp fixture, clean up the
  agent gracefully (verifying its `vms.scan_worker` child and engine processes
  are gone), and print `SKIP` + exit 0 when optional prerequisites are missing.
  Prerequisites: Python Playwright 1.48 + Chromium (not in requirements-dev),
  built `web/dist`, ffmpeg/ffprobe and MediaMTX for `ui-e2e`. The harness
  lives in `tests/ui/` (`ui_e2e.py`, `ui_zh_smoke.py`, `README.md`) and is
  driven by `scripts/ui-e2e.sh`. Latest in-repo runs on this tree: **11/11**
  UI checks passed (0 JS page errors, only expected 401/403/429 network logs)
  and **3/3** zh-smoke checks passed. Details are in
  [tests/ui/README.md](tests/ui/README.md) and
  [docs/PHASE2_VERIFICATION.md](docs/PHASE2_VERIFICATION.md).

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
- **Scanning is periodic, not file-watching:** there is no inotify (and NFS
  does not provide it reliably). Auto-scan picks up changes on the next
  `scan.interval_seconds` tick; use a shorter interval or a manual scan for
  faster pickup. Automatic scans require the root marker and fail closed
  without pruning when it is missing. Manual scans/uploads may auto-create the
  marker only on a fresh library (zero RTSP rows); once records exist they fail
  closed without pruning when the marker is missing, so a vanished mount cannot
  be blessed by accident. Creating the marker manually on the healthy mount
  remains an explicit admin assertion; verify the mount before doing so.
- **Scan-worker watchdog limits:** stall detection is heartbeat-based
  (`Scan.heartbeat_at`/`UploadSession.updated_at` vs `SEASTART_SCAN_STALL_TIMEOUT`,
  default 600 s; 0 disables). A stalled scan is SIGKILLed and marked `failed`
  (not auto-retried; re-run after the filesystem recovers); a stalled upload
  ingestion is marked `failed` and must be re-uploaded or deleted. The worker
  is restarted ~2 s after a stall; crash restarts back off 2/4/8/16/30 s (1 s
  after a stable ≥15 s run). The agent and existing streams stay up while the
  child is restarted, but other queued scans/uploads wait for the restart.
  `--no-scan` disables scans and upload ingestion entirely; `--once` never
  starts the worker.
- **Missing-file semantics:** a record missing on a scan is only marked
  `missing` (`missing_since`) until the grace period has elapsed; the URL and
  assignment are kept. A record can be pinned forever while its file is gone
  if the grace is huge; set `scan.missing_grace_seconds=0` for disposable
  trees. Removed records delete their thumbnail; files under a previous
  `video_root` are never pruned.
- **Uploads:** admin-only in this phase (no viewer uploads); no multipart
  full-file POST. One `PATCH` at a time per session (a concurrent/stale chunk
  gets 409 `invalid_offset`); the browser splits files into chunks up to
  `chunk_size` (4 MiB). Optional sha256 is not computed by the UI unless
  supplied; checksum mismatch fails the session and keeps the part until the
  admin deletes it. Upload session metadata lives in the local `/data` DB;
  staged/final media must be on the same filesystem. Uploaded files become
  pending videos (assigned like scanned rows); ingestion does not create a
  `Scan` record. With existing records and a missing root marker, upload
  creation is refused (409) rather than auto-creating the marker; use
  `scan.require_root_marker=false` only if you accept an unmarked root.
- **Auth scope:** no HttpOnly refresh-token rotation, 2FA, email password
  reset or SSO. Login throttling is per (IP + username), backed by RuntimeState
  rows and not a global account lockout or general API rate limiter. Access
  tokens live in browser storage (existing SPA design), so use TLS. Audit
  records are ordinary DB rows (not tamper-evident/WORM).
- **i18n:** UI chrome, navigation, forms, errors/messages and the new pages are
  available in English and Chinese; the About page's bundled markdown content
  remains Chinese-only (documentation content, not application chrome).
- **NFS/SMB:** no built-in network client or dynamic mount management; mount
  at the OS/container level (see [NFS](#nfs--network-storage-and-auto-scan)).
  Root-squash exports require a matching non-root runtime user or a relaxed
  export; the default container is root. Test the marker, upload and scan as
  the real runtime UID before relying on it.
- Per-port MediaMTX means up to `max_instances` processes; keep the range and
  memory budget modest. Single-instance topology is a future option once URL
  compatibility can be dropped.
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
  security.py        setup token, JWT decorators (DB-checked), password policy,
                     logout/token revocation, input checks
  library.py         safe video-root/trash helpers, root marker, upload staging,
                     filename validation, search escaping
  agent.py           agent daemon: reconcile loop, flock, lifecycle, trash,
                     scan-worker supervision + stall watchdog, housekeeping
  scan_worker.py     supervised scan/upload-ingestion child process entrypoint
  engine/            MediaMTX config renderer/validator, API client, publisher
  ingest.py          shared md5/ffprobe/thumbnail analysis for scans + uploads
  governance.py      resource sampler + admission/levels snapshot
  scanner.py         scan/upload worker logic: upload ingestion, auto-scan
                     scheduling, root sentinel/bootstrap, incremental
                     fingerprints, missing grace, heartbeat, pause/cancel
  migrate_legacy.py  legacy ffserver/test.db -> new schema CLI
  views/             API blueprints (auth incl. /me/password/promote/throttle/
                     logout revocation, admin incl. /audit, rtsp, stat,
                     settings_api, scans incl. /scans/schedule, uploads, markdown)
web/                 Vue 2 + Element UI SPA (webpack 3; build -> web/dist);
                     Engines, Upload, Audit, Scan, Settings, Users pages
scripts/             docker-entrypoint.sh, dev.sh, ui-e2e.sh
tests/               pytest suite (unit/API/scan/scan-worker/upload/migration/
                     E2E) + tests/ui/ (optional Playwright harness) + legacy fixtures
docs/                IMPLEMENTATION_PLAN, PHASE2_PLAN, PHASE2_VERIFICATION,
                     OPTIMIZATION_REVIEW, engine evaluation, eval artifacts
Dockerfile, docker-compose.yml, .env.example, Makefile
```
