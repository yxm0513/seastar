# Optimization / duplicate-code review (Phase 2)

Reviewed after the Phase-2 features were implemented and tested. Scope: backend
duplication/dead code, scanner performance, frontend dead files/repeated helpers,
and docs/test hygiene. This is a review of opportunities, not a claim that every
possible refactor was performed.

## Changes made in this pass

1. **Shared ingestion module (vms/ingest.py)**
   - md5, argv-safe subprocess execution with timeout/process-group kill, single
     ffprobe JSON call, thumbnail generation, and md5-based metadata reuse now
     live in one module used by both scan ingestion and upload ingestion.
   - ScannerWorker retains thin _md5_file / _run_argv / _now seams for tests and
     backwards compatibility; they delegate to the shared helpers rather than
     duplicating implementations.
2. **Single snapshot-freshness implementation**
   - governance.governance_status() / governance.fresh_admission() are now
     authoritative (including malformed timestamp handling and the stale flag).
     views/_helpers.py exposes thin wrappers for existing imports, so scanner,
     agent, /stats, /scans and tests share one interpretation of a fresh snapshot.
3. **Deduplicated request-body helper**
   - The identical _optional_body() helper in views/scans.py and
     views/uploads.py moved to views/_helpers.optional_body().
4. **Dead code / unused imports removed**
   - Removed models.init_test_data (a stub that created admin/admin), unused
     library.unique_target_basename / upload_session_offset, utils.now, and
     unused imports in core modules. pyflakes vms and pyflakes tests/*.py are clean.
5. **Scanner database index**
   - Added composite index ix_rtsp_path_file on RTSP(path, file) for per-file
     existence/fingerprint lookups during scans; schema upgrade creates it with
     CREATE INDEX IF NOT EXISTS on existing SQLite DBs.
6. **Agent robustness/cleanup**
   - Housekeeping is context-safe, expires stale upload sessions, prunes old
     terminal upload history, and purges expired JWT revocations; upload
     ingestion is requeued on worker startup if a previous agent died while
     ingesting; owned engine configs are kept on graceful shutdown so the next
     agent does not need to re-render unchanged configs.
7. **Assignment/stream-count race**
   - When streams are assigned in a reconcile, the target instance's
     stream_count is now updated in the same transaction as the RTSP rows, so
     /ffservers can never report an active stream assignment with streams=0
     (this was exposed as a flaky E2E timing assertion and is fixed).
8. **Frontend cleanup**
   - Removed unused components admin/Admin.vue, admin/Nav.vue, auth/Logout.vue;
     replaced the external CDN avatar with local initials; upload transport
     lives in utils/uploader.js; consolidated API response unwrap() into
     utils/api.js (used by Upload, Audit, Users, Uploader instead of per-component
     copies); no backend imports from frontend.

## Duplication/optimization findings left as intentional or follow-up

- views/uploads.py::_reserve_target_name overlaps conceptually with upload
  filename uniqueness, but keeps an explicit reservation table for concurrent
  upload sessions; unifying would need passing reserved-name state into a shared
  helper. Low value, moderate risk.
- views/_helpers.agent_status and governance.governance_status both read
  RuntimeState, but describe different snapshots (heartbeat vs governance);
  sharing the tiny epoch parser is possible but not worth coupling the modules.
- views/stat.py synthesizes fallback level strings while governance.py owns real
  levels; the fallback is needed only when the agent has not produced a snapshot
  yet (agent-offline display).
- ScannerWorker builds the candidate file list in memory for progress totals.
  Fine for typical libraries; very large libraries (100k+ files) would benefit
  from a persisted discovery cursor/streaming batches. NFS hard-mount stalls
  are now mitigated by running scans/upload ingestion in a supervised child
  process with a heartbeat watchdog (round 2 below); a persistent discovery
  cursor/per-file batching remains future work.
- Frontend: the residual hardcoded English found in the first UI pass (Engines
  confirm/toast strings, Video/Tags labels, SystemBanner sentences, Install
  wizard) was localized in a follow-up pass (382 literal keys, 0 missing/en-zh
  diffs, 11/11 in-repo Playwright checks); About.md documentation content
  remains Chinese-only (not UI chrome). Video.vue was split in round 2 into
  presentational dialog children under `web/src/components/app/video/`; the
  table/state/API logic stays in Video.vue.
- Test files are comprehensive; a few helper utilities repeat small setup
  patterns, acceptable for test readability.

## Verification after round 1

- Full suite + both E2E tests: **366 passed** (see
  docs/PHASE2_VERIFICATION.md and README Tests).
- Frontend production build verified after cleanup (0 webpack errors);
  Playwright UI harness at that point: 11/11 checks (then still out-of-tree;
  moved in-repo in round 2 — see below).

## Round 2 changes (2026-12-18)

1. **Supervised scan/upload-ingestion worker process + watchdog**
   - Scans and upload ingestion now run in a dedicated child process,
     `vms/scan_worker.py` (`python -m vms.scan_worker --data-dir <DATA_DIR>`,
     own session, log `<data>/logs/scan_worker.log`), launched and supervised by
     `vms/agent.py`. A hard-hanging filesystem call can therefore stall the
     worker without wedging the agent's reconciler or running engines.
   - `Scan.heartbeat_at` (nullable, added by `schema.ensure_schema()` on
     existing DBs, exposed in `to_dict()`/scan APIs) is written at scan start
     and as the scan walks/processes files; stalled upload ingestion is detected
     via `UploadSession.updated_at`.
   - Agent watchdog (`SEASTART_SCAN_STALL_TIMEOUT`, default 600 s, `0` disables;
     `Agent(scan_stall_timeout=...)` overrides): a running scan whose
     `heartbeat_at`/`started_at`/`created_at` is older than the timeout, or an
     `ingesting` upload whose `updated_at` is older, gets its worker
     SIGKILLed (process group + ffprobe/ffmpeg descendants); the scan is marked
     `failed`/`status=-1` with a `scan worker stalled:` error and audit
     `scan.stalled`, or the upload is marked `failed` with an
     `upload ingestion stalled:` error and audit `upload.ingest_failed`; the
     worker is restarted after 2 s.
   - Unexpected child exit: running/paused scans and `ingesting` uploads are
     requeued; the worker restarts with backoff 2, 4, 8, 16, 30 s (1 s after a
     stable run of ≥15 s). Graceful agent shutdown SIGTERMs the child, waits up
     to 6 s, then kills the process tree if needed, requeues interrupted work
     and leaves no orphan. `--no-scan` and `--once` never start a worker;
     `--keep-running` only skips stopping engines. E2E orphan detection catches
     the child because its cmdline contains `--data-dir <DATA_DIR>`, and it
     matches only each run's unique temp data/video paths (a static clip-name
     marker was removed after it produced a cross-run false positive when two
     pytest runs executed E2E concurrently).
2. **Stricter marker bootstrap policy**
   - `library.marker_bootstrap_allowed()` is true only when there are **zero
     RTSP rows** (any row, including pending or `status=-1`, counts).
   - Manual scans and `POST /uploads` may auto-create `.seastart-root` only on
     such a fresh library. With existing records and a missing marker: a manual
     scan fails closed (`state=failed`, `status=-1`, error mentions
     `records exist`/`.seastart-root`; no marker, no mark/prune even with
     `missing_grace_seconds=0`, no new rows) and `POST /uploads` returns 409
     `root_unavailable` with a message mentioning `.seastart-root`/records and
     creates no marker, session, staging dir/part or row (the marker check runs
     after filename/size/sha256, root, writability and free-space validation).
     Automatic scans still never create the marker (fresh or existing library).
   - `scan.require_root_marker=false` bypasses the marker requirement for scans
     (manual/auto) and upload creation and never creates a marker as a side
     effect. A marker must be a regular file (symlink/directory rejected);
     admins create it on the healthy mount with `touch <video_root>/.seastart-root`.
3. **In-repo Playwright UI harness (optional, not pytest)**
   - The former out-of-tree harness moved into `tests/ui/` (`ui_e2e.py`,
     `ui_zh_smoke.py`, collection-guard `conftest.py`, `README.md`), driven by
     `scripts/ui-e2e.sh` and exposed as `make ui-e2e` / `make ui-zh-smoke`
     (Makefile `ui-e2e`/`ui-zh-smoke`; help awk also fixed for digit targets).
     It is not collected by pytest and not part of `make test`/`e2e`/`test-all`;
     it prints `SKIP` + exit 0 when optional prerequisites (Playwright 1.48 +
     Chromium, built `web/dist`, ffmpeg/ffprobe, MediaMTX) are missing, with
     `UI_STRICT=1` for CI opt-in. Coverage is 11 e2e checks (the earlier
     "12 checks" was a miscount) + 3 zh-smoke checks; screenshots go to a temp
     artifact dir unless `UI_ARTIFACT_DIR` is set. Cleanup now stops the agent
     gracefully and verifies its `vms.scan_worker` child and engines are gone.
4. **Time/epoch helper consolidation**
   - Epoch parsing now lives once in `governance.coerce_epoch()` /
     `governance.epoch_of()`; `views/_helpers.py` imports those instead of
     keeping its own copy (the agent keeps a small local `_epoch` for model
     datetimes and the watchdog/window math). This is covered indirectly by the
     existing agent/governance/stats tests.
5. **Frontend cleanup**
   - Video.vue dialogs were split into presentational children under
     `web/src/components/app/video/` (`VideoDetailDrawer.vue`,
     `VideoEditDialog.vue`, `VideoBatchDialogs.vue`); Video.vue keeps the
     table/state/API logic. No harness/API change; build exits 0 and the
     in-repo harness re-ran green (11/11 + 3/3).

## Remaining findings / follow-ups after round 2

- **Login throttle** is per (IP, username) with a 300 s window/lock, not a
  global account lockout or a generic API rate limiter.
- **Very large libraries:** the scan worker still builds the candidate list in
  memory for progress totals; a persisted discovery cursor / streaming batches
  remains future work. NFS hard-hangs are now bounded by the worker watchdog
  (kill/restart, scan marked failed, nothing pruned), but the scan is not
  auto-retried (a persistent cursor/resume would allow that).
- **Stalled work semantics:** stalled scans are marked failed (not auto-retried);
  stalled upload ingestion sessions are marked failed and must be re-uploaded
  or deleted. Restarting the worker briefly pauses the queue (~2 s after a
  stall; crash backoff up to 30 s).
- **Docker image** is still not built in this QA environment (disk limit);
  Dockerfile/compose are unchanged and need no new dependency for round 2. The
  optional env knob `SEASTART_SCAN_STALL_TIMEOUT` is documented in README but
  not (yet) listed in `.env.example`; the Makefile `test` help text still
  lists only the older test areas — both are cosmetic follow-ups.
- **Docs/i18n:** About.md documentation content remains Chinese-only (not UI
  chrome); UI chrome/forms/messages are en+zh. The optional UI harness is
  in-repo but not CI-gated by default (opt in with `UI_STRICT=1`).

## Verification after round 2

- Full suite + both E2E tests: **387 passed** (~104 s; 385 non-E2E + 2 E2E),
  including new `tests/test_scan_worker.py` (14 tests) and marker-policy /
  heartbeat coverage in `test_scan_phase2.py` (25), `test_uploads.py` (16);
  `pyflakes tests/*.py` clean. See `docs/PHASE2_VERIFICATION.md`.
- `make ui-e2e`: **11/11** checks PASS, `E2E2_RESULT=PASS`, 0 JS page errors,
  only expected 401/403/429 console entries; `make ui-zh-smoke`: **3/3** PASS,
  `ZH_SMOKE=PASS`; cleanup verified no fixture/`scan_worker` processes remain.
- Frontend production build after the Video.vue split and i18n pass: exit 0
  (0 webpack errors), `web/dist` current.
