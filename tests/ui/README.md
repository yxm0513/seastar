# Standalone Playwright UI harness (optional; not pytest)

`tests/ui/` contains two standalone Python Playwright programs that exercise the
admin SPA against a real SeaStar web process:

| File | What it checks | Backend needed |
|---|---|---|
| `ui_e2e.py` | 11 UI acceptance checks: login/local-initials avatar/nav rename, Scan auto UI (status/next/last/sentinel/trigger/count chips + manual scan), Settings Scan/Uploads groups + advanced collapse, real chunked upload (pause → reload shows Incomplete → resume → ingest → Open in Videos + active RTSP row), Users roles (create User/Admin, promote/demote), self-password (fresh token, old token 401), Audit filters + JSON detail, expired-session redirect back to the preserved route, Chinese locale sweep, 375px mobile overflow checks, logout revocation + login throttle (429) | web + agent + MediaMTX + ffmpeg (fresh temp env) |
| `ui_zh_smoke.py` | Chinese/English fresh-install wizard labels, then zh login + invalid-credential message (3 checks) | web only (fresh temp env) |

They are **not pytest tests**: their names do not start with `test_`, and
`tests/ui/conftest.py` sets `collect_ignore_glob = ["*"]`, so `pytest tests/`,
`make test`, `make test-all` and `make e2e` never collect them. The harness is
optional and **not CI-gated by default**; see "Optional CI" below.

## Quick start

```bash
# One-time (or whenever web sources change):
make web-build            # cd web && npm run build (Node 20; see web/package.json)

# Full 11-step UI E2E against a real web + agent + MediaMTX + ffmpeg stack:
make ui-e2e

# Fresh-install zh/en + zh login smoke (web only, no agent):
make ui-zh-smoke
```

Direct invocation (the runner is the same):

```bash
./scripts/ui-e2e.sh e2e          # or: make ui-e2e
./scripts/ui-e2e.sh zh-smoke     # or: make ui-zh-smoke
./scripts/ui-e2e.sh --help
PYTHON=/path/to/backend-python ./scripts/ui-e2e.sh e2e
UI_PYTHON=/path/to/python-with-playwright ./scripts/ui-e2e.sh e2e
```

The runner derives the repo root from its own location, so it can be invoked
from any working directory. It never touches `data/` or a running dev stack:
every run uses a private `mktemp` fixture, private ports and temp videos.

## Prerequisites

Required for both modes:

- `bash`, `curl`, `mktemp` (Linux-style tools; cleanup fallbacks use `pkill`/`pgrep` when present).
- A **backend Python** with the runtime + test deps: `make install-dev` / `pip install -r requirements-dev.txt`.
  Auto-detected from `PYTHON`, `UI_BACKEND_PYTHON`, `.venv/bin/python`, `../.venv/bin/python`, `python3`.
  `make ui-e2e` passes the same `PYTHON` the Makefile already resolves.
- A **Python Playwright** interpreter with the Chromium browser:
  ```bash
  python3 -m pip install "playwright==1.48.0"   # any 1.4x with a Chromium build works
  python3 -m playwright install chromium        # on a bare CI image: playwright install --with-deps chromium
  ```
  Playwright is intentionally **not** in `requirements-dev.txt` (optional browser tooling).
  Auto-detected from `UI_PYTHON`, `python3`, `python`, `.venv/bin/python`, `../.venv/bin/python`.
  The runner launches Chromium once with `--no-sandbox`; if it cannot start, it reports SKIP.
- A built frontend `web/dist/index.html` (`make web-build`, Node 20 + `npm ci --ignore-scripts`).
  If `web/dist/index.html` is missing and `npm` is on PATH, the runner builds it automatically;
  set `UI_BUILD_WEB=1` to force a rebuild.

Additional for `e2e` mode:

- `ffmpeg` and `ffprobe` on PATH (or `SEASTART_FFMPEG_BIN` / `SEASTART_FFPROBE_BIN`).
- MediaMTX: `SEASTART_MEDIAMTX_BIN`, or `mediamtx` on PATH, or `../.tools/mediamtx` / `.tools/mediamtx`
  (repo-relative fallbacks; the repo does not ship the binary).

On this environment the pieces are already present: backend Python in
`/root/code/.venv`, Playwright 1.48 + Chromium for `python3`, ffmpeg/ffprobe
on PATH and MediaMTX at `/root/code/.tools/mediamtx` (auto-detected as
`../.tools/mediamtx`). On a clean checkout, install the prerequisites above.

## What runs where

```
scripts/ui-e2e.sh          portable runner (prerequisites, mktemp fixture, lifecycle, cleanup)
tests/ui/ui_e2e.py         11-step Playwright UI E2E (spawned by the runner; env-driven)
tests/ui/ui_zh_smoke.py    install/login zh/en smoke (spawned by the runner; env-driven)
tests/ui/conftest.py       pytest collection guard (collect_ignore_glob)
tests/ui/README.md         this file
```

The runner owns all process lifecycle; the Python files only drive the browser
and the API on `UI_BASE_URL`. You can run a Python file directly against an
already-prepared external instance by setting the env vars in the table below.

## Environment overrides

| Variable | Default | Meaning |
|---|---|---|
| `PYTHON` / `UI_BACKEND_PYTHON` | auto | Python used for `run.py` / `vms.agent` and setup API calls |
| `UI_PYTHON` | auto | Python that imports `playwright` and launches Chromium |
| `UI_BE_PORT` | `13850` (e2e), `13860` (zh-smoke) | web port; must be free |
| `UI_RTSP_PORT_START` | `19200` | first RTSP port for engine instances (e2e) |
| `UI_STATUS_PORT_START` | `19270` | first engine status API port (e2e) |
| `SEASTART_FFMPEG_BIN` / `SEASTART_FFPROBE_BIN` | `ffmpeg` / `ffprobe` | clip generation + engine probes (e2e) |
| `SEASTART_MEDIAMTX_BIN` | auto | MediaMTX binary (e2e) |
| `UI_ADMIN_PASSWORD` | `Str0ngPass!2026` | admin password used in the temp fixture |
| `UI_NEW_PASSWORD` | `Str0ngPass!2027` | new password set by the self-password check |
| `UI_VIEWER_PASSWORD` | `ViewerPass!2026` | password for the temp viewer/ops users |
| `UI_SETUP_TOKEN` | `smoke-token` | one-time setup token for the temp fixture |
| `UI_JWT_SECRET` | 40×`s` | JWT secret for the temp fixture (test only) |
| `UI_ARTIFACT_DIR` | `<fixture>/artifacts` | **keep** screenshots in this directory (not deleted with the fixture) |
| `UI_KEEP_TMP=1` | off | keep the temp fixture directory (DB, logs, videos) for debugging |
| `UI_BUILD_WEB=1` | off | force `npm run build` in `web/` before running |
| `UI_STRICT=1` | off | missing optional prerequisites fail with exit 3 instead of printing SKIP and exiting 0 |
| `UI_BASE_URL` | set by runner | base URL used by the Python scripts when invoked directly |

Default ports are fixed so parallel runs need different `UI_BE_PORT` /
`UI_RTSP_PORT_START` / `UI_STATUS_PORT_START` values; an occupied port fails
clearly with instructions.

## Coverage and expected output

`ui_e2e.py` prints one `PASS <step>` / `FAIL <step>` line per check:

1. login: local initials avatar (`AD`, no external CDN), role-aware nav (Engines/Upload/Audit), no `FFservers` label
2. Scan page: Auto-scan card (On, interval, next/last, root-marker guard), auto trigger tag + count chips, manual scan trigger + unchanged chip
3. Settings: new Scan/Uploads groups and labels, advanced fields hidden until "Show advanced settings (12)", reveal/hide
4. Upload: real ~12.7 MB CBR clip, throttled chunk PATCH, Pause leaves a mid-file server offset, reload shows Incomplete from `GET /uploads`, selecting the same file resumes, completes, `Ingested`, Open in Videos, backend row becomes `active` with `rtsp://`
5. Users: self row protected, create viewer (User), create opsuser with Administrator checkbox (Admin), promote/demote with confirm + API verification
6. Self password: wrong current rejected inline (no redirect), correct change stores fresh token, old token 401, new token 200
7. Audit: action-prefix `auth.` filter, actor `admin` filter, reset, expandable JSON detail
8. Expired session: poisoned stored token → 401 → `/login?expired=1&redirect=/vms/audit`, expired notice, re-login lands back on `/vms/audit`
9. Chinese locale: nav, Engines, Scan auto, Settings groups/labels/advanced, Upload, Video headers, Users localized (zh banner when present), then back to English
10. Mobile 375px: home/scan/upload/settings/users no horizontal overflow; settings inputs stack
11. Logout calls `POST /logout` and revokes the old jti (old token 401); mobile login fits; 6th failed login shows the throttled (429) message

At the end it prints JS page-error count, console-error breakdown (only
expected 401/403/429 resource logs are filtered), `CONSOLE_CHECK=PASS|FAIL`,
`ARTIFACTS=<dir>` and `E2E2_RESULT=PASS|FAIL`.

`ui_zh_smoke.py` prints `PASS install zh labels`, `PASS install en labels`,
`PASS login zh + invalid-credential message`, then `ZH_SMOKE=PASS|FAIL`.
It creates the admin via `POST /user` + `POST /finish` after checking the zh/en
install wizard labels, so it must run against a fresh uninstalled fixture (the
runner guarantees this).

The runner also prints the initial auto-scan rows and tails of
`<fixture>/agent.log` and `<fixture>/logs/scan_worker.log` (scans and upload
ingestion run in the `vms.scan_worker` child; scan messages are in the worker
log, not `agent.log`).

Runtime on the development host: about 10–20 s for `zh-smoke` (web only) and
about 1–2 minutes for the full `e2e` run (fixtures, agent + scan_worker
startup, auto scan, 12.7 MB upload, ingest, engine start and browser checks),
plus any frontend build time. Timings are dominated by the browser checks and
the 12.7 MB throttled upload; `e2e` waits up to ~100 s for the initial auto
scan and up to ~90 s for upload ingest to allow for helper process startup.

## Artifacts, logs and screenshots

- Everything lives in the per-run `mktemp` directory (`seastart-ui.XXXXXX`):
  `db/app.db`, `videos/` (auto clip, upload clip, `.seastart-root` marker),
  `engines/`, `thumbnail/`, `logs/` (`scan_worker.log`), `web.log`,
  `agent.log`, `scans.json`, `ui.out`, `artifacts/` (PNGs).
- By default screenshots are **deleted with the fixture** at exit. Set
  `UI_ARTIFACT_DIR=/path/to/dir` to keep them (PNGs such as
  `01-home.png` … `15-login-zh.png`); the directory is created if missing and
  is never removed by the harness. `UI_KEEP_TMP=1` keeps the whole fixture
  (including logs/DB) and prints its path.
- No repository files are modified by a normal run; the only write outside the
  temp directory is an optional frontend build into `web/dist` when it is
  missing or `UI_BUILD_WEB=1`.

## Cleanup and the `vms.scan_worker` child

The agent now runs scans and upload ingestion in a supervised child process
`python -m vms.scan_worker --data-dir <fixture data dir>` and writes its logs to
`<LOG_DIR>/scan_worker.log`. The runner stops and verifies everything in this
order on exit (including Ctrl-C and failures):

1. **Graceful** `SIGTERM` to the agent, waiting up to ~6 s. The agent stops its
   MediaMTX/ffmpeg children and the scan worker on shutdown.
2. Fallback kill of the agent's own **process group** (the agent is started via
   `setsid` when available), so a lingering scan worker/engine cannot survive a
   failed graceful stop.
3. Fallback scan of `/proc/*/environ` for `SEASTART_DATA_DIR=<fixture>` and
   `SIGKILL` of any matches (scoped to this run; catches a reparented scan_worker
   even though its argv would normally identify it too).
4. Fallback `pkill`/`pgrep` scoped to the fixture path:
   `pkill -f <fixture>` (this matches `vms.scan_worker --data-dir <fixture>` and
   any MediaMTX/ffmpeg argv); also explicit `<fixture>/engines/` and
   `<fixture>/videos/` patterns for MediaMTX/ffmpeg. Only this run's unique
   `mktemp` path is targeted, never a global `vms.agent`/`scan_worker` pattern.
5. Stops the web process, waits, then runs a final `pgrep -f <fixture>`
   verification pass and prints `cleanup: no fixture/scan_worker processes remain`
   (or a WARNING with PIDs if something could not be killed).
6. Removes the temp fixture unless `UI_KEEP_TMP=1`; external `UI_ARTIFACT_DIR`
   contents are left untouched.

The helper functions (`pkill`/`pgrep`/setsid) are only used as fallbacks and are
skipped gracefully when absent; `/proc` scanning is Linux-specific.

## Exit codes and skip behaviour

| Code | Meaning |
|---|---|
| `0` | All checks passed — or a clear `SKIP: ...` was printed because an optional prerequisite is missing (Playwright/Chromium/ffmpeg/ffprobe/MediaMTX/npm with no dist) |
| `1` | One or more UI checks failed (or console-check failed); logs/artifacts hints are printed |
| `2` | Setup/environment failure: missing backend Python or curl, occupied port, frontend build failure, web/agent not ready, initial auto scan timeout, admin/settings setup failure |
| `3` | Strict skip only (`UI_STRICT=1` makes a missing optional prerequisite fail instead of skipping) |

The Makefile targets propagate the runner's result as a make error (make itself
exits 2 when a recipe fails; the runner's 1/2/3 is shown in the `make`/`ui-e2e`
output). Missing optional browser tooling never breaks the backend test suite
because these scripts are not part of pytest.

## Optional CI (not enabled by default)

The default gates remain `make test`, `make e2e` and `make test-all` (pytest).
If a CI job is added later, run it separately, e.g.:

```bash
npm --prefix web ci --ignore-scripts --no-audit --no-fund && make web-build
python3 -m pip install "playwright==1.48.0"
python3 -m playwright install --with-deps chromium
# ffmpeg/ffprobe from the base image; provide MediaMTX via SEASTART_MEDIAMTX_BIN
UI_STRICT=1 make ui-e2e
UI_STRICT=1 make ui-zh-smoke
```

`UI_STRICT=1` turns missing prerequisites into a non-zero (3) result so an
optional job does not silently pass when the browser stack is absent. A
reasonable job timeout is 10 minutes.

## Notes / limitations

- Chromium runs headless with `--no-sandbox`; this is an admin-UI acceptance
  harness, not a media-playback or audio/video sync test. RTSP/ffprobe, media
  auth, chunk-resume server semantics, scan-worker watchdog/heartbeat and other
  backend behaviour are covered by the pytest suites (`make test`, `make e2e`).
- The UI script uses the API (same origin) to verify server state (upload
  offset/ingest/active RTSP row, user roles, scan rows) in addition to DOM checks.
- Default ports are fixed; override them for parallel runs. The fixture requires
  the test-only passwords above (8+ chars, not in the common-password list).
- Extending the harness: add a `step(...)` block in `tests/ui/ui_e2e.py` and
  keep all generated files inside `ARTIFACT_DIR` / the runner's temp fixture;
  do not add hard-coded repo or `/tmp` paths.
