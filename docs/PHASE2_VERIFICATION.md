# Phase 2 verification report (QA)

Date: 2026-12-17 (Phase 2) · updated 2026-12-18 (optimization round 2) ·
Branch: `feat/midterm-control-plane-mediamtx` · Tasks: task-14, task-17
Companion docs: [PHASE2_PLAN.md](PHASE2_PLAN.md) (build contract),
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) (Phase 1),
[OPTIMIZATION_REVIEW.md](OPTIMIZATION_REVIEW.md) (round-2 hardening notes),
[README.md](../README.md) (operating manual; the primary doc).

## Optimization round 2 verification (2026-12-18, task-17)

Backend hardening in this round: scan/upload ingestion moved into a supervised
child process (`vms.scan_worker`, launched as
`python -m vms.scan_worker --data-dir <DATA_DIR>`, `Scan.heartbeat_at` + schema
upgrade), an agent stall watchdog/restart policy, and a stricter marker
bootstrap policy. Full suite on this tree: **387 passed** (~104 s; includes
both real E2E tests; fast subset 385). `pyflakes tests/*.py` clean.

| Area | Automated coverage |
|---|---|
| Heartbeat + schema | `test_scan_phase2.py::test_scan_heartbeat_recorded_advanced_and_exposed` (written at scan start, advances between files, exposed via model/API/list, column + upgrade list), `test_scan_worker.py::test_scan_heartbeat_schema_upgrade_and_model`, `test_migration.py` (imported history heartbeat NULL), API heartbeat assertions |
| Watchdog decisions | `test_scan_worker.py`: `test_find_stalled_work_scan_and_upload` (fallbacks, timeout 0 disables, non-running ignored), `test_mark_stalled_work_scan_and_upload` (failed/-1/error/log/audits, terminal rows untouched), `test_supervise_kills_stalled_scan_child_and_restarts_after_backoff`, `test_supervise_kills_stalled_upload_ingestion_child` (real fake child, SIGKILL + 2 s restart), `test_supervise_requeues_on_child_exit_and_backs_off` (2 s after quick exit, 1 s after stable ≥15 s), `test_graceful_stop_requeues_running_scan_and_ingesting_upload`, `test_scan_stall_timeout_env_and_constructor` |
| Real agent child lifecycle | `test_scan_worker.py`: `test_real_agent_starts_and_stops_scan_worker` (cmdline `vms.scan_worker --data-dir <data>`, `scan_worker.log`, graceful exit, no orphan), `test_real_agent_no_scan_and_once_start_no_worker`, `test_real_agent_restarts_scan_worker_after_crash`, `test_real_agent_graceful_shutdown_requeues_running_scan` (running scan + heartbeat → SIGTERM → queued → restarted agent completes it), `test_real_agent_watchdog_kills_stalled_scan_and_restarts` (`SEASTART_SCAN_STALL_TIMEOUT=2` + 30 s fake ffprobe → failed/status -1/`scan.stalled`, old child+ffprobe gone, new child), `test_real_agent_watchdog_fails_stalled_upload_ingestion` (ingesting upload → failed/`upload.ingest_failed`, no RTSP row, worker restarted) |
| Marker bootstrap policy | `test_scan_phase2.py`: `test_library_marker_bootstrap_allowed_only_when_zero_rtsp_rows`, rewritten `test_manual_scan_creates_marker_and_auto_scan_requires_it` (fresh library only), `test_existing_records_without_marker_manual_and_auto_fail_without_pruning` (grace 0; auto + manual fail, no marker, no prune/mark/add; admin-created marker unblocks), `test_require_root_marker_false_bypasses_with_existing_records` (manual + auto, no marker created); `test_uploads.py`: `test_create_upload_with_existing_records_and_missing_marker_fails` (409 `root_unavailable`, no marker/session/staging; removing all records re-enables bootstrap), `test_create_upload_existing_records_allowed_after_marker_created`, `test_create_upload_require_root_marker_false_bypasses_marker_policy`. Existing tests that pre-create rows now mark the root explicitly (`test_scanner.py`, `test_scan_phase2.py`). |
| E2E | Both tests assert the `vms.scan_worker` child is running after agent online and that no scan-worker/MediaMTX/FFmpeg orphan remains after SIGTERM (`_scan_worker_procs` + unique data-dir/video-root orphan match; no static clip filename is used, so parallel runs stay isolated). The Phase-2 sentinel step additionally asserts, with records present + marker removed: a manual scan fails closed (`records exist` / `.seastart-root` / manual auto-bootstrap error, no pruning/marking, no marker) and `POST /uploads` returns 409 `root_unavailable` without marker/session/part side effects; then restores the marker/victim and continues missing-grace/auth checks. Both tests ~35 s together. |
| In-repo UI harness | `make ui-e2e`: **11/11** PASS, 0 JS page errors, only expected 401/403/429 console entries, `E2E2_RESULT=PASS`; `make ui-zh-smoke`: **3/3** PASS, `ZH_SMOKE=PASS`; cleanup prints `no fixture/scan_worker processes remain`; `pytest --collect-only tests/ui` collects nothing (not part of pytest). QA re-ran both on the round-2 tree. |

## Automated test suite

Command: `/root/code/.venv/bin/python -m pytest tests/ -q`
Result (round 2, final tree): **387 passed** (~104 s; includes both real E2E
tests). Fast subset: `pytest tests/ -q -m "not e2e"` → **385 passed**.
(Phase-2 baseline before round 2 was 366 passed; see the round-2 section above
for the added watchdog/heartbeat/bootstrap coverage.)

| File | Tests | Focus |
|---|---:|---|
| `test_settings.py` | 114 | typed settings, new `scan.*`/`upload.*` groups, group order, ranges, cross-field rules, corrupted storage |
| `test_security.py` | 79 | secrets/setup token, JWT revocation/expiry, password policy (8-256, common list, username equality), headers/CORS/source exposure |
| `test_auth_phase2.py` | 13 | self-password (`POST /me/password`), promote/demote (both 409 guards, token_version), login throttle (5×401 then 429 + Retry-After), logout `jti` revocation, purge, `GET /audit` filters/limits/escaping, auth matrix for new endpoints |
| `test_api.py` | 44 | setup/login/users, settings API (incl. new groups), ffservers actions/admission/idempotency/delete, scans + legacy `/action`, stats/governance snapshot, SPA routing, legacy `/ffserver` 410, `/init_db` 404 |
| `test_media_api.py` | 12 | video/tag/search/markdown APIs, media auth (header + `?jwt`), traversal, trash/deletion safety, batch delete |
| `test_engine.py` | 11 | MediaMTX config renderer, deterministic output, shell-safe publisher command, publisher gate (flock slots), atomic config write, real `--validate-conf` |
| `test_agent.py` | 14 | assignment/creation regression (no duplicate instance while starting), capacity/FIFO, max_instances, admission blocks, port picking, backoff cap, heartbeat, auto-evict/restore |
| `test_scanner.py` | 14 | base scan behavior, md5 reuse, cancel/pause/resume, argv safety, probe pacing, legacy grace=0 prune (updated for `vms.ingest` seams), compatibility-seam delegation (`_md5_file`/`_run_argv`/`_now`) |
| `test_scan_phase2.py` | 25 | root sentinel/bootstrap (fresh library manual creates; auto requires; existing records: manual+auto fail closed without pruning, no marker; marker-vanish abort; `require_root_marker=false` bypass; symlink+dir rejected), missing grace mark→recover→remove, incremental unchanged/changed/in-place update, legacy fingerprints, heartbeat recorded/advanced/exposed, staging skip, auto scheduling (startup/interval/no-overlap/manual doesn't reset/thread loop), `/scans/schedule`, trigger/counts + missing state via API |
| `test_uploads.py` | 16 | upload create validation/errors/marker/target uniqueness, round-2 bootstrap policy (existing records + missing marker 409 no side effects; marker-created retry; `require_root_marker=false` bypass), chunk pause/resume/offset reconciliation, size/content-type bounds, complete+sha256 success/mismatch/retry, list/get, delete by state, ingestion (ingested row, md5 dedupe, link existing row, failure + audit, interrupted requeue), agent housekeeping (expired uploads, old history, JWT revocations) |
| `test_migration.py` | 6 | legacy fixture import (users/hashes, 23 scans, 92 RTSP ids+URLs preserved, 10 instances), non-empty refusal + `--force`, desired/public-ip, missing DB, unmapped pending row; Phase-2 columns default safely |
| `test_governance.py` | 23 | (resource-owned, unchanged) snapshot shape/alerts/admission, hysteresis, freshness, thread |
| `test_scan_worker.py` | 14 | round 2: heartbeat schema, watchdog decision unit tests (fake child), crash/backoff requeue, graceful stop requeue, real `vms.agent` subprocess lifecycle (start/stop child, `--no-scan`/`--once`, crash restart, graceful requeue, real stalled scan + stalled upload ingestion) |
| `test_e2e.py` | 2 | real agent + scan-worker child + MediaMTX + ffmpeg end-to-end (below) |

### Real E2E (both pass, ~35 s together)

Ports are chosen dynamically per test (random free high ports) so the tests do
not collide with a development instance or other runs; host disk reserve is
disabled in E2E (`storage.min_free_gb=0`) because the test host has little free
disk. Orphan detection/cleanup matches only the run's unique temp
`data_dir`/`video_root` paths (no static clip-filename marker), so two pytest
runs executing E2E concurrently cannot flag each other's ffmpeg/thumbnail/
publisher processes; a leftover static marker (`e2e clip.mp4`) caused exactly
that false positive in one concurrent run and was removed.

1. **`test_full_e2e_flow`** — install admin → settings → agent online → manual
   scan of a generated H.264/AAC clip → pending row → instance running →
   `ffprobe` of `rtsp://127.0.0.1:<port>/<id>` (h264 320x240) → thumbnail/video
   auth via header and `?jwt=` → hot settings update → stop (RTSP port closes)
   → start (same URL works) → delete (file moved to trash, path removed from
   config, old URL stops serving) → SIGTERM agent → no orphan
   `vms.scan_worker`/MediaMTX/FFmpeg, port closed. The scan-worker child is
   asserted running after agent online.
2. **`test_phase2_e2e_upload_auto_scan_missing_grace_sentinel_auth`** — chunked
   upload with simulated pause/resume (split into 3 `PATCH`es, refresh
   `GET /uploads/<id>` + list, stale offset → 409 `invalid_offset` with
   authoritative offset, continue, complete with sha256) → agent ingests
   (`state=ingested`, `video_id`) → pending → active → `ffprobe` RTSP h264 →
   media auth → auto-scan picks up two externally written files
   (`trigger=auto`, `added_count=2`, existing uploaded row unchanged/not
   re-linked) → remove root marker + a file, auto scan fails with
   `.seastart-root` error and prunes/marks nothing → with records present and
   marker missing, a manual scan also fails closed (`records exist` +
   `.seastart-root`, no prune/mark, no marker) and `POST /uploads` returns 409
   `root_unavailable` with no marker/session/part side effects → restore
   marker/file → manual scan marks the removed file `missing` (URL/assignment
   kept, grace 3600) → set `missing_grace_seconds=0` → next scan removes it
   (`removed_count=1`) → create viewer, logout revokes its token
   (`token_revoked`), self-password wrong-current 403, weak 422, valid change
   returns fresh token + revokes old, old password rejected → 5 failed logins
   then 429 `too_many_attempts` + `Retry-After` → `GET /audit` shows
   `auth.password_change`, `auth.logout`, `auth.login` (incl. throttled) →
   SIGTERM agent → no `vms.scan_worker`/MediaMTX/FFmpeg orphans, ports closed.

### Headless UI verification (in-repo Playwright harness)

The former out-of-tree harness now lives in the repo and is optional/standalone:
`tests/ui/` (`ui_e2e.py`, `ui_zh_smoke.py`, `conftest.py` collection guard,
`README.md`), driven by `scripts/ui-e2e.sh` and exposed as
`make ui-e2e` / `make ui-zh-smoke`. It is **not** collected by pytest and is
not part of `make test`/`make e2e`/`make test-all`; it runs a real
web+agent(+scan-worker) instance on a private temp fixture with isolated ports
and cleans up its agent/child/browser.

- Result on the round-2 tree: `make ui-e2e` → **11/11 UI checks PASS**,
  `E2E2_RESULT=PASS`, `CONSOLE_CHECK=PASS`, **0 JS page errors**, only expected
  network 4xx console entries (403 wrong-current password, 401 expired/logout,
  429 login throttle). `make ui-zh-smoke` → **3/3 PASS**, `ZH_SMOKE=PASS`, 0 JS
  / 0 unexpected console errors. Cleanup reported
  `no fixture/scan_worker processes remain`; no ports/agents/fixture dirs were
  left behind. QA re-ran both commands on the final tree (round 2) — green.
- Coverage (11 e2e checks): login/initials avatar/admin nav
  (Engines/Upload/Audit, no FFservers label); Scan auto status/next/last/
  sentinel hint, trigger tags, count chips, manual trigger; Settings
  Scan/Uploads groups + advanced collapse; Upload page real 12.7 MB chunked
  upload → pause (server offset) → reload shows Incomplete → resume same file
  → Ingested → Open in Videos (active RTSP row); Users self-row protection,
  create user/admin, promote/demote with confirmation (API verified);
  self-password wrong-current inline 403 + successful change with fresh token
  and old-token 401; Audit action/actor filters + reset + JSON detail; expired
  token → `/login?expired=1&redirect=/vms/audit` and return to the preserved
  route; Chinese locale sweep (nav/Engines/Scan/Settings/Upload/Video/Users,
  then back to English); 375px mobile (home/scan/upload/settings/users no
  horizontal overflow, settings inputs stack, login fits); logout calls the API
  (jti revoked, old token 401) and the 6th failed login shows the throttled
  message.
- zh-smoke (3 checks): fresh-install zh labels, install en labels, zh login
  invalid-credential message. Only the About page's markdown docs content
  remains Chinese-only (not UI chrome).
- Details/prerequisites/optional-CI usage: [tests/ui/README.md](../tests/ui/README.md).
  Prerequisites: Python Playwright 1.48 + Chromium (deliberately not in
  requirements-dev), built `web/dist` (auto-built if missing), ffmpeg/ffprobe
  and MediaMTX for `ui-e2e`; the script prints `SKIP` + exit 0 when optional
  prerequisites are missing (`UI_STRICT=1` makes that non-zero). Screenshots go
  to a temp artifact dir and are removed with the fixture unless
  `UI_ARTIFACT_DIR` is set (13 PNGs for e2e, 2 for zh-smoke).
- Cleanup: graceful agent SIGTERM stops the `vms.scan_worker` child and engines;
  fallbacks use the agent process group, a `/proc` env scan for the fixture data
  dir, and `pkill -f <fixture>` (matches `vms.scan_worker --data-dir <fixture>`
  and MediaMTX/ffmpeg argv) before removing the temp dir; a final
  `pgrep -f <fixture>` verification prints the cleanup line.
- Frontend build: `cd web && npm run build` (Node 20, webpack 3 via
  `--openssl-legacy-provider`) exits 0 with 0 webpack errors; `web/dist` is
  current for the round-2 tree. The i18n pass localized FFserver
  confirms/toasts, Video/Tags labels, SystemBanner, Stat subtexts and the
  Install wizard; unused `Admin.vue`/`Nav.vue`/`Logout.vue` were removed,
  `unwrap` is shared from `web/src/utils/api.js`, and round 2 split the
  Video.vue dialogs into `web/src/components/app/video/` (VideoDetailDrawer,
  VideoEditDialog, VideoBatchDialogs) with no harness/API change.

## Environment notes / remaining risks

- **Docker image not built** in this environment (disk limit, ~0.6–0.9 GB free;
  a Phase-1 attempt pulled a node base image and was aborted). Dockerfile /
  compose are unchanged in Phase 2 and round 2 (no new runtime dependency: the
  scan/upload worker is another process of the same Python app started by the
  agent `python -m vms.agent`; upload, throttling, audit and scan features use
  the existing Python/ffmpeg/MediaMTX stack); the Phase-1 caveat stands.
  `docker-compose config -q` is valid.
- **No new required Python dependencies or env vars** were added;
  requirements.txt/requirements-dev.txt are unchanged. Phase-2 settings are
  stored in SQLite (new defaults apply automatically to upgraded DBs via
  `schema.ensure_schema()`). Round 2 adds the optional env knob
  `SEASTART_SCAN_STALL_TIMEOUT` (default 600 s; `0` disables the watchdog)
  and creates `Scan.heartbeat_at` via the same schema upgrade. The optional UI
  harness needs Playwright 1.48 + Chromium, deliberately not in
  requirements-dev.
- **E2E test host assumptions:** ffmpeg/ffprobe + MediaMTX binary present;
  dynamic high ports; `storage.min_free_gb=0` (otherwise the host's <1 GB free
  space correctly blocks scans with the disk reserve); `governance.mode=observe`.
  Both E2E tests skip cleanly if binaries are missing. The agent now also
  spawns the `vms.scan_worker` child; both E2E tests assert it starts and is
  gone (no orphan) after SIGTERM.
- **Browser automation:** the Playwright harness is now in-repo
  (`tests/ui/`, `make ui-e2e` / `make ui-zh-smoke`) but remains optional and
  not CI-gated by default (not collected by pytest, not in
  `make test`/`e2e`/`test-all`). A CI job can opt in with
  `UI_STRICT=1 make ui-e2e` / `UI_STRICT=1 make ui-zh-smoke` after installing
  Playwright/Chromium; see [tests/ui/README.md](../tests/ui/README.md).
- **Upgrade path:** legacy data still imports via `python -m vms.migrate_legacy`
  (RTSP ids/URLs preserved; new columns default to not-fingerprinted / manual /
  zero counts / `heartbeat_at=NULL`; `upload_session` table created empty).
  First scan/upload adopts legacy rows. Migration does not create the root
  marker: for an existing library (records present) create
  `<video_root>/.seastart-root` on the healthy mount before the first manual
  scan/upload, otherwise they fail closed (auto-bootstrap is only for zero
  RTSP rows).
- **NFS / mount-loss caveat (updated in round 2):** marker auto-bootstrap is
  only possible for a fresh library (zero RTSP rows), so an unmounted empty
  mountpoint with existing records cannot be blessed by a manual scan or
  upload: both fail closed (no prune/mark, no marker) and auto scans never
  create a marker. Creating the marker manually remains an explicit admin
  assertion and should only be done after verifying the mount. With
  `scan.require_root_marker=false` the guard is disabled entirely (scans and
  upload creation proceed without a marker and never create one), so an empty
  unmounted root would be scanned as empty — accept that risk explicitly.
  Hard-hanging NFS syscalls are bounded by the scan-worker watchdog (worker
  SIGKILLed/restarted after `SEASTART_SCAN_STALL_TIMEOUT`, scan/upload marked
  failed, nothing pruned; the agent and streams stay up).
- **Scan-worker watchdog limits:** a stalled scan is marked `failed` and is not
  auto-retried (re-run once the filesystem recovers); a stalled upload
  ingestion is marked `failed` and must be re-uploaded or deleted. Restart is
  ~2 s after a stall; crash restarts back off 2/4/8/16/30 s (1 s after a stable
  ≥15 s run). `--no-scan` disables scans and upload ingestion;
  `--once` never starts the worker. During a worker restart other queued
  scans/uploads wait.
- **Throttle:** per (IP, username), stored in RuntimeState with a 300 s window /
  300 s lock; it is not a global account lockout or generic API rate limiter.

## QA-owned changes

- Phase 2 (task-14): `tests/helpers.py`, `tests/conftest.py` (unchanged this
  phase), `tests/test_settings.py`, `tests/test_security.py`,
  `tests/test_api.py`, `tests/test_scanner.py` updates; new
  `tests/test_auth_phase2.py`, `tests/test_scan_phase2.py`,
  `tests/test_uploads.py`, `tests/test_migration.py` additions,
  `tests/test_e2e.py` extension. Unused imports/locals cleaned across
  `tests/*.py` (`python -m pyflakes` clean).
- Optimization round 2 (task-17): new `tests/test_scan_worker.py` (14 tests:
  heartbeat schema, watchdog decision logic with a fake child, crash/backoff
  requeue, graceful stop requeue, six real `vms.agent` subprocess lifecycle
  tests incl. stalled scan and stalled upload ingestion); `tests/helpers.py`
  exposes `heartbeat_at` in `scan_dict`; `tests/test_scan_phase2.py` marker
  policy rewrites/additions + heartbeat test; `tests/test_uploads.py` bootstrap
  policy tests; `tests/test_scanner.py` marker setup for pre-created rows;
  `tests/test_migration.py` heartbeat default; `tests/test_e2e.py` scan-worker
  orphan checks + sentinel manual/upload assertions.
- Docs: this report, README (architecture, scans/watchdog/bootstrap, uploads,
  NFS, settings, operations, tests incl. in-repo UI harness, limitations, repo
  layout), and round-2 notes appended to
  [OPTIMIZATION_REVIEW.md](OPTIMIZATION_REVIEW.md).
- No core/views/web edits by QA. The in-repo UI harness (`tests/ui/`,
  `scripts/ui-e2e.sh`, Makefile `ui-e2e`/`ui-zh-smoke`) and the Video.vue
  dialog split were implemented by the frontend workstream; QA only ran and
  documented them. No commits made.
