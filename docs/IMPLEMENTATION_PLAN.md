# SeaStar mid-term implementation plan (branch `feat/midterm-control-plane-mediamtx`)

Status: **implemented on branch feat/midterm-control-plane-mediamtx** (validated by the pytest suite, headless SPA checks and the real agent + MediaMTX + FFmpeg E2E test; see README "Tests").

Implementation notes / deviations from the original contract:
- **Stopped instances are kept until explicit DELETE** (the UI has a Remove button); the agent does not auto-delete empty EngineInstance rows. Deleted rows have their config/process cleaned by the reconciler.
- **Scans** run in a single ScannerWorker thread inside the agent, not in Celery/Redis. The old worker/scan/sync/monitor modules, cron, pm2, build/ffserver and Redis compose file are removed.
- **MediaMTX topology**: one process per RTSP port; active-publisher memory is additionally capped by **ffserver.max_active_streams** (default 12) through a flock slot gate around each FFmpeg publisher (in addition to per-path maxReaders and instance/stream caps).
- **Auto eviction** is intentionally conservative: only idle instances (zero readers) are candidates; no priority field/UI yet (governance.evict_high_priority stays false/reserved). evict_at defaults to never. Auto-evicted instances are restored when the snapshot level returns to ok.
- A new **observed_generation** column on EngineInstance tracks which generation the running process reflects; restart requests bump generation and are applied by the agent.
- **Governance levels** use sustained thresholds + hysteresis/compliance bands; capacity full and the disk reserve are structural and enforced in observe mode too; other blocks only in manual/auto. CPU/mem/bandwidth percent thresholds are host-level advisory/admission signals; hard cgroup/tc limits remain deployment knobs.
- **Scanner** pauses at file/probe boundaries on admission block_scans or disk reserve, honors cancel/stopping, and resumes; one ffprobe JSON argv + one ffmpeg argv per file, md5 dedupe/reuse, bounded logs, throttled progress.
- **Legacy migration** preserves old RTSP IDs, ports and URLs when target is fresh (URL path = record id), imports users with existing hashes, scans, markdown and settings boot flag, and is idempotent only in the sense that it refuses a non-empty target unless --force (forced reruns skip already-imported rows). See `python -m vms.migrate_legacy --help`.
- Validation evidence: all tests green (settings/security/API/media/engine/governance/scanner/migration/E2E); SPA verified in a headless browser; Docker image was not built in this environment (disk limit) though Dockerfile/compose are updated and validated logically.

## 1. Goal

Turn seastart from a single-host prototype (ffserver + screen + Celery + fake UI controls) into an operable, secure, resource-aware single-node RTSP appliance:

- **Engine**: replace EOL ffserver with **MediaMTX** v1.22.1 + on-demand **FFmpeg** publishers.
- **Lifecycle**: desired state in DB + one supervised `vms.agent` process; start/stop/restart/drain, health, backoff, boot/crash reconciliation; API + UI.
- **Governance**: sampler, cached `/stats`, percentage thresholds, hysteresis, observe/manual/auto, admission, scan throttling, optional idle-instance eviction, disk reserve/trash retention.
- **Security**: one-time setup token, env/file JWT secret, admin role checks, all routes authenticated, authenticated media, no shell interpolation, no default credentials, no source disclosure.
- **UX**: real engine page, real Settings page, capacity banners, scan states, auth guards, media URLs with JWT.
- **Ops**: no Redis/Celery; two long-lived processes (web + agent); Docker/compose update; docs; tests.

Non-goals for this iteration: multi-node clustering, per-user RTSP credentials, in-app tc/cgroup enforcement (documented deployment knobs), WebRTC/HLS UI. RTSP URLs stay `rtsp://<public_ip>:<port>/<id>` by running **one MediaMTX instance per RTSP port group**.

## 2. Engine decision (verified; see docs/media-engine-evaluation.md)

PoC on this host (MediaMTX v1.22.1, FFmpeg 4.2.7, 2 vCPU):

- Config hot reload works automatically on file change (including atomic rename); adding/removing paths does not restart MediaMTX. Removing a path with an active reader disconnects only that reader; adding/default paths keeps existing readers (path 1 reader survived adding path 4 / removing idle path 2). Never write a config that transiently omits unchanged paths: always render full desired set atomically.
- `runOnDemand` starts FFmpeg when first reader requests a path; publisher exits ~2s after last reader. 20 readers share one publisher; ~44 Mbps aggregate; 0.086-0.257s path ready.
- MediaMTX ~28 MB RSS, CPU 1.4/2.2/4.6% of one core at 1/5/20 readers; FFmpeg publisher ~42 MB RSS, ~0.6% of one core. Each idle instance ~22-31 MB; 10 ports + active paths can reach 0.6-0.7 GB; add active-publisher admission/watermark (maxReads etc. are per path only) and deployment cgroup limits.
- MediaMTX/PoC logs warn "non monotonically increasing dts" at `-stream_loop -1` boundaries; playback completed in tests. Validate with target player/codec; v1 publishes `-c copy` (H.264/AAC recommended); transcode fallback not in v1.
- Per-port topology preserves URLs and lifecycle. Single shared MediaMTX is cheaper but breaks URLs; future option only.
- Security default in v1: MediaMTX API bound to 127.0.0.1; publishing/API allowed only from localhost; read allowed from any IP (matching old RTSP access; firewall recommended). App-level APIs are authenticated.

## 3. Runtime topology

- **web**: Flask/gunicorn, SPA static files (Flask if `web/dist` exists; nginx optional), reads/writes SQLite, never spawns/stops engine/scans.
- **agent**: separate `python -m vms.agent` process, singleton via `flock(data/agent.lock)`. Threads: reconcile loop (~1s), scan worker (DB queue), governance sampler, trash cleaner. Agent owns engine process lifecycle/configs and runs scans.
- **SQLite**: `SEASTART_DB_PATH` env, default `<repo>/data/db/seastart.db`; WAL, busy_timeout, foreign_keys. Legacy `test.db` unused.
- **Paths**: `SEASTART_DATA_DIR` env default `<repo>/data`; engine configs in `data/engines/<port>.yml`, logs in `data/logs`, thumbnails `data/thumbnail`, trash under `<video_root>/deleted`, lock files in data dir.
- **Deps** (requirements.txt): Flask 3.0.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.0.36, Flask-JWT-Extended 4.6.0, psutil 5.9.8, PyYAML 6.0.2, requests 2.32.3, gunicorn 22.0.0; dev: pytest 8.3.4. No Redis, Celery, flask-msearch, flask-cors, watchdog, paramiko. MediaMTX and ffmpeg/ffprobe are system binaries.
- Old `worker.py`, `scan.py`, `sync.py`, `monitor.py` removed; pm2 ff, cron, `start_worker.sh` removed from runtime; `/action` compatibility is DB-backed in Flask.

## 4. Data model (vms/models.py; SQLAlchemy 2 style, explicit to_dict in API)

`EngineInstance`:
`id` PK; `port` int UNIQUE; `api_port` int UNIQUE; `conf_name` text UNIQUE ("9100.yml"); `desired_state` ("running"|"stopped"|"draining"); `observed_state` ("stopped"|"starting"|"running"|"draining"|"stopping"|"failed"|"unknown"); `pid` int null; `process_started_at` float null; `generation` int default 0; `config_hash` text; `drain_started_at`, `drain_deadline` datetime; `started_at`, `stopped_at`; `last_error` text; `restart_count` int; `next_retry_at` datetime; `auto_evicted` bool; `created_at`, `updated_at`.

`RTSP` (legacy fields kept): `id, md5, rtsp, file, path, ff_conf, thumbnail, tags, info, comments, status, scan_id, date_added`; add `instance_id` nullable FK, `assignment_state` default "pending" ("pending"|"active"). Pending = no instance + empty rtsp/ff_conf. Active = assigned + URL. On assignment set `ff_conf="<port>.yml"`, `rtsp="rtsp://<public_ip>:<port>/<id>"`, state active.

`Scan`: `id, percentage, status (legacy NULL running, 1 success, -1 fail, 2 stop), md5, log`; add `state` ("queued"|"running"|"paused"|"stopping"|"success"|"failed"|"stopped"), `phase`, `cancel_requested` bool, `paused_reason`, `total_files`, `processed_files`, `error`, `started_at`, `finished_at`, `created_at`.

`User`: id, name UNIQUE, pwd, admin, `token_version` int default 0.
`SiteConfig`: existing key/value; `installed` flag; settings stored as keys `setting.<flat_key>` with JSON values.
`RuntimeState`: key PK, value JSON text, updated_at. Keys: `agent_heartbeat`, `settings_revision`, `governance_snapshot`.
`AuditLog`: id, created_at, actor, action, target, result, detail.
`Markdown`: unchanged.

Tables are created idempotently by `vms.schema.ensure_schema()` (db.create_all + SQLite PRAGMAs); no Alembic. Legacy migration is separate CLI `python -m vms.migrate_legacy`.

## 5. Settings (vms/settings.py)

Flat dotted keys. Defaults:

| group | key | default |
|---|---|---|
| network | network.public_ip | "127.0.0.1" |
| network | network.rtsp_port_start | 9100 |
| network | network.status_port_start | 10100 |
| network | network.egress_budget_mbps | 100.0 |
| ffserver | ffserver.max_instances | 10 |
| ffserver | ffserver.max_streams_per_instance | 10 |
| ffserver | ffserver.max_readers_per_stream | 16 |
| ffserver | ffserver.max_active_streams | 12 (active publishers; enforced via publisher gate slots) |
| ffserver | ffserver.drain_timeout_seconds | 10 |
| storage | storage.video_root | env SEASTART_VIDEO_ROOT or "/smb" |
| storage | storage.min_free_gb | 5.0 |
| storage | storage.trash_retention_days | 7 |
| alerts | alerts.{cpu,mem,disk,bw,clients}_{warn,crit}_pct | 80 / 90 |
| alerts | alerts.capacity_{warn,crit}_pct | 80 / 95 |
| governance | governance.mode | observe (observe|manual|auto) |
| governance | governance.sample_interval_s | 5 |
| governance | governance.sustain_s | 30 |
| governance | governance.recover_s | 300 |
| governance | governance.cooldown_s | 60 |
| governance | governance.hysteresis_pct | 5 |
| governance | governance.scan_pause_at | warn (never|warn|crit) |
| governance | governance.scan_probe_budget_per_min | 60 |
| governance | governance.scan_yield_ms | 500 |
| governance | governance.evict_at | never (never|crit) |
| governance | governance.evict_high_priority | false (reserved; no priority UI in v1) |

Validation: types/ranges; warn < crit; thresholds crit <= 99; capacity crit < 100; rtsp range [start, start+max_instances-1] and status range disjoint and not containing be_port; video_root absolute; public_ip non-empty, no scheme/slash/whitespace; enums. Revision increments on PUT; optional revision mismatch → 409. Hot settings: all read fresh by web/agent per use; `storage.video_root` applies to subsequent scans and only records under that root are pruned; port start applies to new instances.

Metrics semantics: CPU/mem/disk/bw with thresholds (host scope v1; cgroup/tc are deployment knobs). Disk = statvfs(video_root); bw = total non-loopback egress bytes delta over interval / egress_budget_mbps; mem = host memory percent; CPU = sampler `psutil.cpu_percent(interval=None)` with sample interval. clients = readers / max(active_paths * max_readers_per_stream, 1) * 100. capacity = active_streams / (max_instances*max_streams_per_instance). alerts: list of {code, severity, scope, value_pct, threshold_pct, message_key, params}.

Levels/hysteresis: per-gauge raw level from thresholds; global active level = max. Rising to warn/crit requires sustained `sustain_s` (>=100% immediately; capacity full bypasses sustain for capacity). Falling requires no gauge above active level and all relevant values below (threshold − hysteresis_pct) for `recover_s`. Levels persist in agent memory and snapshot; on agent restart start at raw level (no immediate eviction until cooldown). Agent records level since.

Modes:
- observe: compute/report levels/alerts/would_block; enforce only structural caps + disk min-free.
- manual: threshold blocks admitted (see below); no automatic eviction.
- auto: same blocks + may stop at most one idle instance per cooldown at active level >= threshold set by `governance.evict_at` (if "crit"); auto_evicted rows restored one per cooldown after level returns ok for recover_s and admission allows. Only instances with zero active readers may be auto-evicted; UI shows auto_evicted.
Blocks (manual/auto):
- block_new_instances = active_level >= 1; block_starts/restarts = active_level >= 2; block_new_streams = active_level >= 2 or capacity full; block_scans = active_level >= (warn if scan_pause_at=warn else crit if crit; false if never). capacity full is structural always.
- Structural admission always: total instance rows <= max_instances; paths per instance <= max_streams_per_instance; active streams <= max_instances*max_streams_per_instance; min_free_gb on video root; ports/status ports within range and unique. Pending rows wait when structural/admission blocks apply.
- Start/Stop semantics: stop/drain/cancel drain always allowed; API start/restart returns 409 resource_critical when block_starts or stale agent conditions.
- Scanning checks pause/block before each file/probe; paused state in DB; resumes when unblocked; cancel always honored.

## 6. Agent behaviour (vms/agent.py, vms/engine/mediamtx.py, vms/scanner.py, vms/governance.py)

- MediaMTX binary: `SEASTART_MEDIAMTX_BIN` (default `mediamtx`); FFmpeg/ffprobe env `SEASTART_FFMPEG_BIN`/`SEASTART_FFPROBE_BIN`.
- Per-instance config generated from DB, deterministic, validated with `mediamtx --validate-conf <file>` (if available) or sanity checked, atomic write (`temp+fsync+os.replace`); previous file kept if validation fails. MediaMTX watches the config; test atomic replace with actual binary in integration.
- Config skeleton: logLevel warn; logDestinations [stdout]; api true address 127.0.0.1:<api_port>; metrics false; rtsp true, rtspAddress :<port>, rtspTransports [tcp, udp]; rtmp/hls/webrtc/srt/moq/playback false; authInternalUsers: local any (publish, read, api) + all-IP any (read); pathDefaults: runOnDemand command, runOnDemandRestart false, runOnDemandStartTimeout 15s, runOnDemandCloseAfter 10s; paths each active id with `maxReaders: max_readers_per_stream`.
- Publisher command: `ffmpeg -nostdin -hide_banner -loglevel warning -re -stream_loop -1 -i <shlex.quote(file)> -c copy -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:<port>/<id>`. Need safe quoting test (filenames with spaces/quotes). (Use full path file in video_root.)
- Process launch: `[mediamtx_bin, conf_path]` via `subprocess.Popen(start_new_session=True)`, stdout/stderr to `data/logs/engine-<port>.log` appended; store pid + process_started_at (psutil create_time). On agent restart, adopt process only if exact conf path is in cmdline and create_time matches. Stop: SIGTERM to process group, wait 10s, SIGKILL; children (ffmpeg) also terminated by MediaMTX on SIGTERM (verified); clean orphans matching our config path.
- Reconcile loop: observe → desired transitions → health (HTTP API `/v3/paths/list`) → assign pending → render configs → update DB. Enable `starting` until API healthy; health failures/exit → failed/backoff (1,2,4,8,16,30,60s; max retries then failed; manual start resets). Startup/crash reconciliation; respect desired stopped/draining. Stop handling: keep stopped rows (they own URLs for assigned streams and the admin can explicitly DELETE a stopped empty row); agent removes only config/process for deleted rows and cleans orphan configs. Do not auto-delete EngineInstance rows; explicit DELETE /ffservers/<id> handles removed rows (UI has Remove). Auto-eviction per `5.
- Assignment: pending active RTSP rows sorted by id; assign to running instances with free paths, FIFO; URLs only after instance observed running. If none and total instance rows < max_instances and admission allows new instance and port available → create instance row (desired running, next port in range, api_port offset from status_port_start, generation 0, observed starting) — starts then next cycle assigns. If blocked/full, rows remain pending; add audit/log reason. URLs recomputed for active rows only at assignment; changing public_ip applies only to new assignments (document).
- Deletion: API moves file to `<video_root>/deleted/<id>-<timestamp>-<basename>` (unique), then deletes row; failures leave row intact and return error. Agent removes removed paths from configs. Never auto-delete active video except scanner removing missing-file records; trash purge only by retention.
- Scan worker: API inserts queued Scan; agent thread owns running scan (status legacy null; state queued→running→paused/stopping→success/failed/stopped). Validates video_root exists/readable else fail. Walk root, skip hidden/deleted dirs, supported extensions from `config.AVAILABLE_VIDEO_FORMATS`; skip existing path/file (status != -1); md5 via hashlib chunks; info via one ffprobe argv (JSON, timeout 20s); thumbnail ffmpeg argv (timeout 30s, output md5.png); create RTSP pending (no rtsp/ff_conf); rate limit token bucket (scan_probe_budget_per_min), yield (scan_yield_ms), pause at file/probe boundaries when blocked; cancel check; progress/DB updates ≤1/s; log bounded (≤32KB). After, prune DB rows under current root whose file is gone (delete rows; do not touch outside-root rows), cleanup invalid? no. End state success (status 1) / failed (-1) / stopped (2); errors logged & failed. Thumbnail failures logged but file still added.
- Governor: sample at sample_interval; compute metrics/levels/admission/alerts; snapshot stored at RuntimeState `governance_snapshot`; heartbeat `agent_heartbeat` each cycle; no blocking /stats. Agent should still work if settings invalid (fallback defaults, log).
- Logging: structured enough; audit actions (start/stop/restart/drain/evict/auto-restore/block? maybe sample).
- CLI: `python -m vms.agent`; optional `--once` for tests/reconcile; maybe `--no-scan`.

## 7. API (vms/views/*; JSON error shape {status:"fail", code, msg, data?}; auth error 401/403)

Auth:
- `GET /installed` public → {status, installed, setup_required, setup_token_required}.
- Setup token: env `SEASTART_SETUP_TOKEN` else file `data/setup_token.txt` (0600, generated if missing; print to stdout). Required for setup admin creation.
- `POST /user`: if `install` true and setup_required (zero users): validate setup_token, username>=3/password>=6, create admin, return `{status:"ok", data:{id, username, admin:true, token}}`; does not set installed. Else requires admin JWT: create user.
- `POST /login` → 200 {status, data:{id, token, username, admin}}; invalid 401.
- `GET /me` any auth → user summary.
- `GET /init_admin`: if setup_required → {status:"ok", data:{setup_required:true, admin_exists:false}}; else admin only → current admin summary (no hash). (Frontend may not need it.)
- `POST /finish` admin: installed=OK.
- `GET /sysinfo` admin: {status:"ok", config:{installed:"OK"|"", ip_address: public_ip, ff_port: rtsp_port_start}}; `POST /sysinfo` admin maps ip_address→network.public_ip, ff_port→network.rtsp_port_start via settings validation; installed key ignored.
- `GET /user` admin; `POST /user/<name>` admin (new password; bump token_version); `DELETE /user/<name>` admin (not self/last admin; bump/delete).
- `GET /logout?` keep `POST /logout` no auth (client drops token).
- JWT: identity=username, claims uid/admin/ver; admin_required checks DB; tokens invalid after password change/delete. Secret env `SEASTART_JWT_SECRET` or file `data/.jwt_secret` (0600, generated once). Expiry env `SEASTART_TOKEN_HOURS` default 8.
- Media: `/video/<id>` and `/thumbnail/<path>` require JWT in header or `?jwt=` query; no other unauth data routes. All others require JWT.
- Admin-only: all mutations except `PUT /rtsp/<id>` / `PUT /rtsps` tags+comments (any auth); scans start/stop; settings PUT; FFserver actions; user mgmt; finish; markdown mutations; video delete. Reads any auth.
- Remove Flask static source exposure; CORS disabled by default (same-origin) with optional env allowlist; security headers (nosniff, no-referrer for media maybe).
- Legacy `/init_db` removed; unknown routes JSON 404 for API paths.

FFserver:
- `GET /ffservers` any auth → `{status:"ok", revision, agent_online, capacity:{max_instances, instance_rows, live_instances, streams, streams_max, pending_streams, full}, items:[{id, port, api_port, filename, state, desired, pid, streams, readers, started_at, stopped_at, last_error, auto_evicted, cpu_pct, rss_bytes, generation}]}`. Include `agent_online = heartbeat fresh (≤15s)`; stale observed state shows unknown/offline? Keep DB state + agent_online; UI warns.
- `POST /ffservers/actions` admin body `{action, targets:[int], from_state?, drain_timeout?, request_id?}`; action start/stop/restart/drain/cancel_drain; validate; 202 `{status:"ok", revision, results:[{id, ok, state, desired, error?}]}`; 400 invalid; 404 targets missing; 409 state_conflict (from_state mismatch across any target; no changes), resource_critical (start/restart when admission.block_starts), agent_unavailable? use only if agent offline for drain? (prefer accepting).
  - start: stopped/failed → desired running; no-op for running/starting; draining → 409 state_conflict (use cancel_drain).
  - stop: any → desired stopped, clear deadline/auto_evicted; always allowed.
  - restart: any except draining? allowed running/starting/failed/stopped; desired running, generation+1; blocked 409 resource_critical if block_starts.
  - drain: running/starting → desired draining, drain_started_at=now, drain_deadline=now+timeout (setting default); else 409.
  - cancel_drain: desired draining and observed not stopping → desired running, clear deadline; else 409.
  - request_id idempotency: optional; store result in RuntimeState `op:<request_id>` for 10 min; same request returns same response (best-effort).
- `DELETE /ffservers/<id>` admin: only if observed stopped and zero streams; agent cleans row/config; 409 otherwise.
- Legacy `POST /ffserver` → 410 gone.

Stats:
- `GET /stats` any auth → above snapshot + legacy keys (`cpu_usage`, `mem_usage`, `disk_usage`, `disk_total`, `dis_total`, `ffserver_live`, `ffserver_all`, `rtsp`, `tags`) for old components. Typed fields as in plan `5. Include `scan` active summary, `governance` last action info, `capacity.builder??` no. Include `agent_online`/`stale`.

Scans:
- `POST /scans/start` admin; 409 scan_already_running; creates Scan(state=queued, percentage=0, status=null) + returns 202 with data.
- `POST /scans/stop` admin; finds scan state in queued/running/paused; if none 409 no_active_scan; sets cancel_requested=true, state="stopping" (agent scanner handles); 202 with scan.
- `GET /scans` any auth latest 10 desc (include log tail).
- `GET /scans/active` any auth active scan or null.
- `GET /scans/<id>` + legacy `GET /scan/<id>` any auth → Scan object or 404.
- Legacy `POST /action` admin: event_id 1 start (via scan service; duplicate 409 → status fail), 2 active status "Running"/"Stopped" from DB, 3 stop; fix all old bugs.
- Scan serialized: legacy fields + state, phase, cancel_requested, paused_reason, total_files, processed_files, started_at, finished_at, error.

Videos/tags/search:
- `GET /rtsps` / `/rtsps/<page>`: serialize; pending rows rtsp ""; add state "pending"/"active" (derived).
- `PUT /rtsps` batch tags/comments any auth; `POST /rtsps` batch delete admin using safe deletion helper; `GET /rtsp/<id>` any auth; `PUT /rtsp/<id>` tags/comments any auth; `DELETE /rtsp/<id>` admin; no unauth.
- `GET /md5/<md5>` any auth, `GET /tags`, `GET /tag/<tag>`, `GET /search` any auth. Implement search via SQL LIKE (no flask-msearch).
- `GET /video/<id>`, `GET /thumbnail/<path>` media auth.
- Markdown: GET any auth; POST/DELETE admin; identity lookup by username.

Settings:
- `GET /settings` admin → {status, values (flat), defaults, schema:[{key,type,default,min,max,options,group,apply,label?}], revision}.
- `PUT /settings` admin body {values:{...}, revision?}; partial merge; validate; 200 new values/revision; 422 errors; 409 revision_conflict. Unknown keys rejected.
- Legacy /sysinfo as above.

## 8. Frontend (web/src, old Vue 2 + Element UI kept)

- Same-origin API base: window.__SEASTART_API_BASE__ || window.location.origin; dev webpack proxy API paths to localhost:3700.
- Store: token, user {name, admin}; persist token/user; router requiresAuth/requiresAdmin guards; 401 clears token+redirect login, 403 message.
- Media URLs append ?jwt=<token>; thumbnails/video spec. Fix hard-coded :3700; Tags raw v-html XSS fixed via text rendering.
- FFserver page (/vms/ffservers linked in nav and still reachable from stat card): table (state/desired, port, streams, readers, pid, error/auto_evicted), actions start/stop/restart/drain/cancel drain; confirm for stop/restart/drain/stop-now; polling 2s; capacity/pending banner; disabled states; admin gating; empty/error states.
- Settings page: real form grouped Network & RTSP, FFserver capacity, Storage, Alerts, Resource governance; GET/PUT /settings; types/ranges; dirty/save/discard; 422 field errors; revision conflict; admin only; help text defaults/units/effective; no fake.
- Global banner: one shared stats poller in store/system; immediate fetch; shows alerts (capacity full, thresholds, stale, agent offline), warnings/critical; stat cards typed + legacy; colors/levels; 5s poll; pause when hidden; retry/backoff.
- Scan page: new /scans/start|stop; states; confirm; progress; logs; error handling; poll; no fake scanning state; i18n stop dialog (can be bilingual; keep simple).
- Install: setup token field; install admin → store token; step 2 public IP + RTSP port → PUT /settings; finish → finish endpoint; validation messages; no old ip_address/ff_port; after installed redirect login/home.
- Video/Tags/Search: auth media URLs; token; pending rows shown (rtsp empty); Tag details escaped; delete table still works (admin); fix hard-coded URLs; use baseURL; paging.
- Auth/User menu: user name, admin label, logout; admin-only nav items (settings/users/scan? scanning admin-only) hidden for non-admins; current auth guards.
- Build must succeed with available Node (install deps possibly with --ignore-scripts; convert Login scss to css if node-sass missing; use NODE_OPTIONS=--openssl-legacy-provider if webpack3). Document build. If old toolchain cannot build in environment, upgrade minimal build config (e.g. Vite + Vue 2.7) and report.

## 9. Deployment/docs/tests

- requirements.txt updated/pinned; requirements-dev.txt or include pytest; remove unused imports/packages.
- run.py: debug off by default; gunicorn entry; env port. README comprehensive: quickstart, env vars, setup token, running agent/web, frontend build, MediaMTX/ffmpeg prerequisites, Docker, migration, security, limitations, tests. scripts/dev.sh? optional.
- Dockerfile/compose: multi-stage or provide web/dist; ffmpeg + MediaMTX pinned install; no ffserver.tar/cron/screen; expose web/RTSP ports; run gunicorn + agent (supervisor or entrypoint trap); data/video volumes; env docs. Nginx config proxy if kept. Validate docker build if feasible.
- Remove legacy files: cron/pm2 ff, test/start_ff.py, test/kill_ff.py, ffserver configs, data/db/test.db, old worker/scan/sync/monitor, unused assets? (keep web assets). Move useful legacy fixtures to tests/fixtures. Remove committed default credentials. Clean .gitignore maybe.
- Tests (pytest): settings validation; security matrix (setup token, admin reset blocked, non-admin, media auth, source static gone); scanner (temp video dir, mocked or real ffprobe/ffmpeg if available; pending rows; cancel/pause; missing root); MediaMTX config renderer and command quoting; lifecycle state machine with fake engine binary (shell/Python fake process) or real MediaMTX if present; governance thresholds/hysteresis/admission; API integration; deletion safety; E2E script (agent+web+MediaMTX+ffmpeg) that installs, logs in, scans MP4, waits, ffprobes RTSP, checks thumbnail/media auth, deletes; if environment supports, run it.
- Final check: pytest all pass; frontend build; end-to-end; git status clean; commit(s) on branch; no leftover processes (agent, MediaMTX, ffmpeg, Flask/gunicorn).

## 10. Workstreams / ownership

- Lead: core scaffolding now: config.py, models.py, settings.py, security.py, schema.py, __init__.py, run.py, docs, integration, final tests/commits.
- backend-api: vms/views/* and route correctness; read plan and core; no models/settings/agent edits.
- backend-engine: vms/agent.py, vms/engine/mediamtx.py, vms/scanner.py, vms/governance.py, vms/migrate_legacy.py; no web/views/models/settings edits.
- frontend: web/src/**, web build config; API base etc.
- qa-deploy: tests/**, Dockerfile/compose/nginx, requirements, README first draft, cleanup legacy; verification.
If interface changes are needed, message Lead and affected teammate; update plan.