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
  from a persisted discovery cursor/streaming batches. NFS hard-mount stalls can
  still block the scanner thread on filesystem syscalls; a separate scan
  subprocess with a watchdog is the next hardening step.
- Frontend: the residual hardcoded English found in the first UI pass (Engines
  confirm/toast strings, Video/Tags labels, SystemBanner sentences, Install
  wizard) was localized in a follow-up pass (382 literal keys, 0 missing/en-zh
  diffs, 12/12 Playwright checks); About.md documentation content remains
  Chinese-only (not UI chrome). Video.vue remains the largest component and
  could be split by feature.
- Test files are comprehensive; a few helper utilities repeat small setup
  patterns, acceptable for test readability.

## Verification after this pass

- Final full suite + both E2E tests: **366 passed** (see
  docs/PHASE2_VERIFICATION.md and README Tests), re-run after these changes.
- Frontend production build verified after cleanup (0 webpack errors);
  Playwright UI harness: 12/12 checks, 0 JS page errors (harness lives outside
  the repo and is documented as non-CI-gated).
