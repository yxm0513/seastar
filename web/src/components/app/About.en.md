# SeaStar

SeaStar is a self-hosted video library and on-demand RTSP streaming console. It indexes video files from a managed folder, organizes them with tags and comments, and publishes any selected video as an RTSP stream through MediaMTX and FFmpeg.

## Core features

- **Media library**: scan or upload videos, browse thumbnails and metadata, search, tag, comment, download and delete.
- **On-demand RTSP**: MediaMTX engine instances are started on demand, one per configured port, with FFmpeg publishers launched only while a stream has readers.
- **Resumable uploads**: large files are uploaded in chunks with pause/resume support and optional SHA-256 verification.
- **Scheduling and safety**: manual and automatic incremental scans, missing-file grace period, and a root sentinel marker that prevents an unmounted storage path from being pruned.
- **Accounts and access control**: first-run setup token, administrator and regular user roles, optional self-service registration, login throttling, token revocation on logout and password change, and an audit log.
- **Operations**: typed runtime settings with revision checks, an alert center (active alerts, acknowledgement and history), resource governance levels, backups through the data directory, and single-container Docker deployment.

## Roles

- **Administrator**: manages users, registration policy, system settings, alert handling, engines, scans, uploads, deletion, and audit logs.
- **Regular user**: browses and searches the library, edits tags and comments for existing videos, and views documents.

## Deployment notes

- State, secrets, SQLite database, thumbnails and engine configuration live under `SEASTART_DATA_DIR` (default `./data` locally, `/data` in Docker).
- Video files live under the configured library root (`storage.video_root`, default `/smb` in Docker).
- RTSP clients connect to `rtsp://<public_ip>:<port>/<video_id>`.
- Put the service behind TLS when exposing it outside a trusted network; configure `SEASTART_CORS_ORIGINS` only if a separate browser origin must call the API.
