# Phase 2 verification report (QA)

Date: 2026-12-17 · Branch: `feat/midterm-control-plane-mediamtx` · Task: task-14
Companion docs: [PHASE2_PLAN.md](PHASE2_PLAN.md) (build contract),
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) (Phase 1), [README.md](../README.md)
(operating manual; the primary Phase-2 doc).

## Automated test suite

Command: `/root/code/.venv/bin/python -m pytest tests/ -q`
Result: **366 passed** (~80-90 s; includes both real E2E tests). Fast subset:
`pytest tests/ -q -m "not e2e"` → **364 passed**. Re-verified after the
frontend i18n pass and the final backend/UI edits (17:52–18:00).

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
| `test_scan_phase2.py` | 21 | root sentinel (manual creates / auto requires / no pruning on failure / marker-vanish abort / symlink+dir rejected), missing grace mark→recover→remove, incremental unchanged/changed/in-place update, legacy fingerprints, staging skip, auto scheduling (startup/interval/no-overlap/manual doesn't reset/thread loop), `/scans/schedule`, trigger/counts + missing state via API |
| `test_uploads.py` | 13 | upload create validation/errors/marker/target uniqueness, chunk pause/resume/offset reconciliation, size/content-type bounds, complete+sha256 success/mismatch/retry, list/get, delete by state, ingestion (ingested row, md5 dedupe, link existing row, failure + audit, interrupted requeue), agent housekeeping (expired uploads, old history, JWT revocations) |
| `test_migration.py` | 6 | legacy fixture import (users/hashes, 23 scans, 92 RTSP ids+URLs preserved, 10 instances), non-empty refusal + `--force`, desired/public-ip, missing DB, unmapped pending row; Phase-2 columns default safely |
| `test_governance.py` | 23 | (resource-owned, unchanged) snapshot shape/alerts/admission, hysteresis, freshness, thread |
| `test_e2e.py` | 2 | real agent + MediaMTX + ffmpeg end-to-end (below) |

### Real E2E (both pass, ~60 s together)

Ports are chosen dynamically per test (random free high ports) so the tests do
not collide with a development instance or other runs; host disk reserve is
disabled in E2E (`storage.min_free_gb=0`) because the test host has little free
disk.

1. **`test_full_e2e_flow`** — install admin → settings → agent online → manual
   scan of a generated H.264/AAC clip → pending row → instance running →
   `ffprobe` of `rtsp://127.0.0.1:<port>/<id>` (h264 320x240) → thumbnail/video
   auth via header and `?jwt=` → hot settings update → stop (RTSP port closes)
   → start (same URL works) → delete (file moved to trash, path removed from
   config, old URL stops serving) → SIGTERM agent → no orphan
   MediaMTX/FFmpeg, port closed.
2. **`test_phase2_e2e_upload_auto_scan_missing_grace_sentinel_auth`** — chunked
   upload with simulated pause/resume (split into 3 `PATCH`es, refresh
   `GET /uploads/<id>` + list, stale offset → 409 `invalid_offset` with
   authoritative offset, continue, complete with sha256) → agent ingests
   (`state=ingested`, `video_id`) → pending → active → `ffprobe` RTSP h264 →
   media auth → auto-scan picks up two externally written files
   (`trigger=auto`, `added_count=2`, existing uploaded row unchanged/not
   re-linked) → remove root marker + a file, auto scan fails with
   `.seastart-root` error and prunes/marks nothing → restore marker/file →
   manual scan marks the removed file `missing` (URL/assignment kept, grace
   3600) → set `missing_grace_seconds=0` → next scan removes it
   (`removed_count=1`) → create viewer, logout revokes its token
   (`token_revoked`), self-password wrong-current 403, weak 422, valid change
   returns fresh token + revokes old, old password rejected → 5 failed logins
   then 429 `too_many_attempts` + `Retry-After` → `GET /audit` shows
   `auth.password_change`, `auth.logout`, `auth.login` (incl. throttled) →
   SIGTERM agent → no orphans/ports.

### Headless UI verification (out-of-tree Playwright)

Performed by the frontend workstream and independently re-run by QA against a
real web + agent instance on an isolated environment (`:13850`, RTSP `:19200`,
API `:19270`, temp `/tmp/seastart-p2-ui`, Chromium via Playwright 1.48 on
`/usr/bin/python3`).

- Result: **12/12 UI checks PASS**, `E2E2_RESULT=PASS`, **0 JS page errors**,
  10 console errors all expected network 4xx (403 wrong-current password, 401
  expired/logout, 429 login throttle). 15 screenshots captured (including
  `p2-14-install-zh.png` / `p2-15-login-zh.png`). QA re-ran the harness after
  the final i18n pass (12/12, rc=0); the runner cleaned up its fixture, browser
  and ports.
- Chinese-locale checks: the 12th in-app step sweeps nav, Engines, Scan auto,
  Settings groups/advanced, Upload, Video headers and Users in Chinese, then
  switches back to English. A separate fresh-install smoke
  (`p2_zh_run.sh`/`p2_zh_smoke.py`) verifies zh/en install labels and the zh
  login invalid-credential message: **3/3 PASS**, 0 JS errors, 0 unexpected
  console errors, cleanup done. Only the About page's markdown docs content
  remains Chinese-only.
- Checks: login/initials avatar/admin nav (Engines/Upload/Audit, no FFservers
  label); Scan auto status/next/last/sentinel hint, trigger tags, count chips,
  manual trigger; Settings Scan/Uploads groups + advanced collapse; Upload page
  real 12.7 MB chunked upload → pause (server offset) → reload shows
  Incomplete → resume same file → Ingested → Open in Videos (active RTSP row);
  Users self-row protection, create user/admin, promote/demote with confirmation
  (API verified); self-password wrong-current inline 403 + successful change
  with fresh token and old-token 401; Audit action/actor filters + reset + JSON
  detail; expired token → `/login?expired=1&redirect=/vms/audit` and return to
  the preserved route; Chinese locale sweep; 375px mobile
  (home/scan/upload/settings/users no horizontal overflow, settings inputs
  stack, login fits); logout calls the API (jti revoked, old token 401) and 6th
  failed login shows the throttled message.
- The harness (`p2-run.sh`/`p2_e2e.py`) and screenshots live outside the
  committed repo and are not CI-gated; the pytest/E2E suite above is the
  committed automated gate. Runner cleans up its own web/agent/MediaMTX/FFmpeg
  and browser; QA's re-run left UI ports and processes clean.
- Frontend build: `cd web && npm run build` (Node 20, webpack 3 via
  `--openssl-legacy-provider`) exits 0 with 0 webpack errors; `web/dist` is
  the final i18n build (18:00). The i18n pass localized FFserver
  confirms/toasts, Video/Tags labels, SystemBanner, Stat subtexts and the
  Install wizard; unused `Admin.vue`/`Nav.vue`/`Logout.vue` were removed and
  `unwrap` is shared from `web/src/utils/api.js`.

## Environment notes / remaining risks

- **Docker image not built** in this environment (disk limit, ~0.6–0.9 GB free;
  a Phase-1 attempt pulled a node base image and was aborted). Dockerfile /
  compose are unchanged in Phase 2 (no new runtime dependency: upload,
  throttling, audit and scan features use the existing Python/ffmpeg/MediaMTX
  stack); the Phase-1 caveat stands. `docker-compose config -q` is valid.
- **No new Python dependencies** were added; requirements.txt/requirements-dev.txt
  are unchanged. No new env vars are required; Phase-2 settings are stored in
  SQLite (new defaults apply automatically to upgraded DBs via
  `schema.ensure_schema()`).
- **E2E test host assumptions:** ffmpeg/ffprobe + MediaMTX binary present;
  dynamic high ports; `storage.min_free_gb=0` (otherwise the host's <1 GB free
  space correctly blocks scans with the disk reserve); `governance.mode=observe`.
  Both E2E tests skip cleanly if binaries are missing.
- **Browser automation** is not committed (see above); a CI environment would
  need to add Playwright + the harness if UI flows must be gated.
- **Upgrade path:** legacy data still imports via `python -m vms.migrate_legacy`
  (RTSP ids/URLs preserved; new columns default to not-fingerprinted / manual /
  zero counts; `upload_session` table created empty). First scan/upload adopts
  legacy rows. Migration does not create the root marker; the first manual scan
  or upload does, or create `.seastart-root` deliberately.
- **NFS caveat:** a manual scan (or upload init) is an explicit admin assertion
  and may create the marker in an empty mountpoint; with
  `missing_grace_seconds=0` that can prune records if the share is unmounted.
  Prefer auto-scan + a marker on the export, or verify the mount before manual
  scans. Documented in README's NFS section.
- **Throttle:** per (IP, username), stored in RuntimeState with a 300 s window /
  300 s lock; it is not a global account lockout or generic API rate limiter.

## QA-owned changes

- Tests: `tests/helpers.py`, `tests/conftest.py` (unchanged this phase),
  `tests/test_settings.py`, `tests/test_security.py`, `tests/test_api.py`,
  `tests/test_scanner.py` updates; new `tests/test_auth_phase2.py`,
  `tests/test_scan_phase2.py`, `tests/test_uploads.py`,
  `tests/test_migration.py` additions, `tests/test_e2e.py` extension.
  Unused imports/locals cleaned across `tests/*.py` (`python -m pyflakes`
  clean).
- Docs: this report and README Phase-2 sections (auth/password/logout/throttle,
  scans/auto/incremental/sentinel/grace, uploads API/UI, NFS, settings, tests,
  limitations, repo layout).
- No core/views/web edits by QA. No commits made.
