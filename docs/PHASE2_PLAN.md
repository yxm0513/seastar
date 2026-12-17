# Phase 2 plan: auth/UX, safe auto-scan, resumable uploads, NFS hardening

Status: **implemented and verified** on branch `feat/midterm-control-plane-mediamtx` (follow-up to commit 7b7cf22). Scope: implement the recommendations from the review, test everything end-to-end, then review/remove duplicate code. See [PHASE2_VERIFICATION.md](PHASE2_VERIFICATION.md) for the test/UI matrix and [OPTIMIZATION_REVIEW.md](OPTIMIZATION_REVIEW.md) for the duplicate/dead-code review.

Implementation notes: all auth/account items (password min 8 + common/username checks, self password, promote/demote guards, 5-fail/300s throttle, logout JWT jti revocation, audit API/UI) are in. Scans support manual + periodic auto scheduling (off by default), incremental fingerprints, root sentinel, missing grace, counts, and upload ingestion priority; inotify is intentionally not used (NFS). Uploads are admin-only, chunked/resumable, checksum-optional, staged under video_root/.seastart-uploads, then atomically finalized and ingested. NFS is mount-level with fstab/systemd/Compose/UID guidance; no dynamic mounts. Frontend adds Upload/Audit pages, scan auto UI, scan/upload settings groups, advanced collapse, login expiry/self-password/role management, local avatar, Engines naming, responsive layout and new i18n. Residual known gaps are listed in README Limitations and OPTIMIZATION_REVIEW.

## 1. Auth / account / operations

- Password policy: `security.password_ok` requires 8–256 chars and rejects a small common-password list; optional username equality check in handlers. Frontend forms and tests updated (old tests expecting 6-char passwords must change).
- Self-service password: `POST /me/password` (login required) body `{current_password, new_password}` → verifies current, updates hash, bumps token_version, returns a fresh token in `{status:"ok", data:{token, user}}`; old tokens invalid. Audit `auth.password_change`.
- Admin promote/demote: `PATCH /user/<username>` (admin) body `{admin: bool}`; cannot demote self or the last admin; bumps token_version; return user. UI Users page: "Administrator" checkbox on create and a promote/demote action; backend already accepts `admin` on create.
- Login throttling: 5 failures per (remote IP + username) in 300s → lock for 300s; 429 `too_many_attempts` with Retry-After; successful login clears counter; audit login success/failure (never log passwords). Generic invalid_credentials response.
- Logout revocation: access JWTs carry jti; `POST /logout` optionally verifies the bearer token and records `revoked_jti:<jti>` in RuntimeState until exp; JWTManager `token_in_blocklist_loader` rejects revoked tokens (401 `token_revoked`). Logout without/invalid token still returns 200. Agent housekeeping prunes expired revocations.
- Audit API: `GET /audit?limit=100&action=&actor=` admin-only → `{status:"ok", data:[{id, created_at, actor, action, target, result, detail}]}` newest first; limit 1..500; action prefix/exact filter; detail JSON decoded when possible.
- Frontend auth UX: 401 interceptor preserves current route in `redirect`, redirects to `/login?expired=1`; login shows "登录已过期，请重新登录" and returns to route; self-password dialog in user menu; local initials avatar (no external CDN); logout calls POST /logout; error messages; no fake admin toasts; install rules min 8.
- Optional later (not this phase): HttpOnly refresh-token rotation, 2FA, email reset, full SSO. Documented in README security notes.

## 2. Safe incremental / automatic scan

Schema additions:
- `RTSP`: `file_size BIGINT`, `mtime_ns BIGINT`, `missing_since DATETIME`, `updated_at DATETIME`. `state` property: "missing" if missing_since else "active"/"pending". Expose in to_dict.
- `Scan`: `trigger` (manual|auto, default manual), `added_count`, `updated_count`, `missing_count`, `removed_count`, `unchanged_count` (defaults 0); expose in to_dict.
- New `UploadSession` table (below).
- Schema upgrade: `vms.schema.ensure_schema()` adds missing columns with ALTER TABLE for existing DBs (SQLite) after create_all.
- Settings (new group order: network, ffserver, storage, scan, upload, alerts, governance):
  - `scan.auto_enabled` bool default false
  - `scan.interval_seconds` int default 600 (30..86400)
  - `scan.on_startup` bool default true
  - `scan.require_root_marker` bool default true
  - `scan.missing_grace_seconds` int default 3600 (0..604800)
  - `upload.enabled` bool default true
  - `upload.max_file_size_gb` int default 20 (1..1024)
  - `upload.session_retention_hours` int default 24 (1..168)
- Sentinel: `<video_root>/.seastart-root` marker (helper in vms/library.py: root_marker_path/has_root_marker/ensure_root_marker). If require_root_marker is true and missing:
  - manual scan trigger or upload init may create the marker (admin assertion) and continue;
  - auto scan fails with a clear error and MUST NOT prune/mark missing anything.
  - Marker read failure / root missing/unreadable → scan fails, no pruning.
- Missing files: never delete solely because one scan misses them when mount could be transient:
  - mark `missing_since = utcnow()` first time, count missing; keep record/URL/assignment.
  - if `missing_grace_seconds == 0`: remove immediately (compat).
  - else remove only after missing_since + grace has elapsed; remove record + thumbnail; count removed.
  - if file returns: clear missing_since, count unchanged/updated; no URL churn.
  - prune only records whose path is under the current video_root; outside-root records untouched.
- Incremental fingerprint:
  - store size+mtime_ns; skip heavy work for existing rows whose size and mtime match (count unchanged); missing_since cleared if returned.
  - rows without fingerprints (legacy): record fingerprints; if info+thumbnail exist, skip heavy (unchanged), else process.
  - changed files (size/mtime changed): recompute md5/info/thumbnail, update existing RTSP row in place (same id/URL/assignment); count updated; drop old thumbnail if replaced by a different md5.
- Scanner refactor: shared ingest helper (vms/ingest.py) used by scan and upload ingestion: md5, duplicate md5 reuse, ffprobe JSON, thumbnail, timeout/argv safety, token pacing. Scanner keeps pause/cancel/scan states/read loops.
- Auto-scan scheduling in ScannerWorker:
  - when idle and scan.auto_enabled: use RuntimeState `scan_schedule` {next_auto_at, last_auto_scan_at}; if missing: run immediately when scan.on_startup else schedule now+interval; when due create Scan(trigger="auto", state="queued", status=None) and set next_auto_at=now+interval; never overlap an active scan; manual scans do not reset schedule.
  - expose `GET /scans/schedule` any auth → `{status:"ok", data:{auto_enabled, interval_seconds, on_startup, require_root_marker, next_auto_at, last_auto_scan_at}}` (derived with settings + RuntimeState).
  - UI Scan page shows auto status, next/last run, manual trigger, counts added/updated/missing/removed/unchanged, trigger; hints to enable auto-scan (link to Settings) and sentinel errors.
- API /scans/start sets trigger=manual. /scans serialization includes new fields. Existing /action remains.
- NFS docs: host/systemd/fstab NFSv4.2 mount, Compose bind mount, UID/GID vs root_squash, marker creation, periodic scan (no inotify over NFS), mount-loss behavior; no dynamic NFS mounting in UI. Dockerfile may remain root by default; document `user:` and UID ownership. Agent housekeeping stays on the same Data dir.

## 3. Resumable uploads

- Model `UploadSession`: id (uuid hex PK), filename, target_name, staging filename/path, size, offset, chunk_size (default 4 MiB), sha256 expected optional, state (uploading|queued|ingesting|ingested|failed|cancelled|expired), error, video_id, created_by, created_at, updated_at, completed_at. final_path derivable from target_name under video_root.
- Staging dir: `<video_root>/.seastart-uploads/<id>.part` (hidden; scanner skips dot dirs). Final file: `<video_root>/<target_name>`; target_name sanitized basename, unique-suffixed on collision. Admin-only API (no viewer upload in this phase).
- Endpoints (blueprint uploads.py, admin JWT):
  - `POST /uploads` body `{filename, size}` → validate upload.enabled, ext in available formats, size 1..max GB, root exists/writable, free space ≥ size + min_free reserve, marker ensured; create UUID, target name, staging; 200 `{status:"ok", data: session}` (offset 0, chunk_size).
  - `GET /uploads` list all sessions newest first (and reconcile offset with actual part size for uploading sessions); `GET /uploads/<id>`.
  - `PATCH /uploads/<id>` raw body + header `Upload-Offset` (Content-Type application/octet-stream): must equal current offset and part file size; chunk 1..chunk_size bytes; total ≤ size; append, fsync, update offset; 200 `{status:"ok", data:{id, offset, size, state}}`; mismatch → 409 code `invalid_offset` data `{offset, size}`; wrong state → 409; size exceeded → 413/422.
  - `POST /uploads/<id>/complete` optional `{sha256}`: verify offset == size, part exists; optional sha256 verify; rename part to final unique path (atomic same-FS), state=queued; 200 session. Checksum mismatch → 422 `checksum_mismatch` and state failed (part kept for inspection? keep part; admin can delete).
  - `DELETE /uploads/<id>`: cancel/delete session + staging; if state queued and final file exists and not ingested, remove final file; if ingested, just drop session history; if ingesting → 409.
  - Errors JSON standard; audit upload.create/complete/ingest_failed/cancel.
- Agent ingestion (ScannerWorker): process UploadSession state=queued before scans (or after current scan) → state=ingesting → ingest final file (shared ingest helper; no Scan row) → pending RTSP row created (or link existing row if auto-scan already indexed same path/file) → state=ingested, video_id; failure → state=failed, error. Agent housekeeping expires uploading sessions older than upload.session_retention_hours (delete staging) and revoked-jti entries.
- Settings group "upload" rendered in Settings; UI Upload page:
  - Route `/vms/upload`, nav admin-only "上传/Upload"; drag/drop + file picker; queue; sequential chunks; progress, pause/resume, cancel, retry; reload/resume via GET /uploads (incomplete sessions listed; selecting same filename+size resumes at server offset); checksum optional not required UI; states uploading/queued/ingesting/ingested/failed; link to video after ingest; clear errors (auth, too large, disk, unsupported format).
  - Use axios with raw ArrayBuffer, chunk_size from server; handle 409 invalid_offset by GET session and continue; do not use full-file multipart.
- NFS uploads: staging and final on the same NFS mount; same uid/gid/permissions caveats; disk reserve still checked.

## 4. UI / i18n / style polish

- Rename navigation/page title "FFservers" → "引擎/Engines" (流媒体引擎); keep API paths.
- Self password dialog; local initials avatar; user menu items; login expired/redirect messaging; admin user create with role + promote/demote; disable self/last-admin actions.
- New Upload page and Audit page (`/vms/audit`, admin-only; list audit logs, filters action/actor, refresh).
- Scan page updated for auto-scan/trigger/counts/sentinel errors; Settings new scan/upload groups and collapsed "Advanced" section.
- Complete zh/en i18n for all new UI labels and major existing hardcoded English; ensure language switch works; Chinese default? existing.
- Responsive/mobile: nav wraps/scrolls, tables horizontal scroll, setting forms stack, login card centered; test 375px and 1280px in headless browser.
- Confirmations: show stream/reader counts where available; consistent state tags. Audit/task UI. Loading/empty/error states consistent.

## 5. Tests / E2E / docs

- Update tests for password min 8, new groups/fields, missing grace/sentinel, trigger/counts, auth endpoints/logout revocation/throttle/promote, audit, uploads API, auto-scan scheduling, incremental changed/unchanged.
- E2E real agent+MediaMTX+ffmpeg:
  - existing install→scan→stream→stop/start→delete flow;
  - upload chunked (simulate pause/resume by splitting chunks + GET offset), complete, wait ingest/active, ffprobe URL;
  - auto-scan: enable auto with short interval, add external file, wait Scan(trigger=auto) imports it; missing grace: remove external file, manual scan keeps it as missing, then set grace 0 or wait and confirm removal; sentinel: remove marker with records, auto scan must fail without pruning; restore marker;
  - logout revocation + password change via API;
  - no orphan processes/ports.
- Headless UI E2E with Playwright: login/self-password, admin promote/demote, upload page real upload/ingest, scan auto UI, audit page, settings new fields, mobile viewport basic check; zero console errors.
- Docs: README auth, NFS, scan automation, uploads (API/UI), update limitations; docs/PHASE2 notes; migration unaffected. Docker compose remains.

## 6. Optimization / duplicate code review

After green tests, review and fix:
- Shared constants/state lists across views/agent/scanner/governance; dead helpers/unused imports; duplicated freshness logic between views/_helpers.py and governance.py; duplicated quarantine/missing logic; ingest duplication; frontend repeated status/format helpers; generated files/caches not committed; docs consistency.
- Deliver a short summary of findings/fixes and final full test counts + E2E/UI runs.

## Ownership (advisory)

- Lead: models.py, settings.py, schema.py, library.py, scanner.py, ingest.py, agent.py housekeeping, security.py/__init__.py auth plumbing, integrations/review/commit.
- backend-api (ops-security): vms/views/auth.py, vms/views/admin.py (audit), vms/views/uploads.py, vms/views/scans.py/stat.py changes for new fields/schedule if needed; use Lead security helpers.
- frontend: web/src/** + build config; all UI items above; headless tests.
- QA: tests/** updates, E2E, README/docs, final verification.
