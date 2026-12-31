# SeaStar

SeaStar is a self-hosted video library and on-demand RTSP console. It indexes videos from a managed folder (or receives browser uploads), organizes them with tags and comments, and publishes them as `rtsp://<host>:<port>/<video_id>` streams through MediaMTX and FFmpeg.

## What you can do

- **Manage the library**: scan a folder or upload in resumable chunks, browse thumbnails and video metadata, search, tag, comment, download and delete. Deleting moves files to a trash folder instead of destroying them.
- **On-demand RTSP**: FFmpeg publishers start only while a client is watching and stop when nobody is connected, saving CPU and bandwidth.
- **Manage engines**: MediaMTX instances are created and filled automatically per RTSP port. From **Engines** you can start, stop, restart, drain or merge them. Merging moves streams to another running engine and warns that RTSP URLs will change; empty instances are reclaimed after a grace period.
- **Pick the advertised address**: first-run setup and **Settings → Network & RTSP** list available local IPv4 addresses for selection or allow typing a hostname. Changing the address rewrites every stored RTSP URL immediately.
- **Accounts and security**: first-run setup token, administrator and regular roles, optional self-service registration, login throttling, token invalidation on password change or logout, and an audit log.
- **Alerts and governance**: the alert center shows active alerts, lets admins mark them handled and keeps history; resource governance runs in observe, manual or auto mode.
- **Languages and themes**: Simplified Chinese, Traditional Chinese and English (Simplified Chinese by default), plus Prisma and Grafbase themes switchable from the header.

## Roles

- **Administrator**: manages users and registration policy, system settings, scans and uploads, media deletion, engine controls and merging, alert handling, and audit logs.
- **Regular user**: browses and searches the library, views and copies RTSP URLs, edits tags and comments on existing videos, and views alerts.

## Deployment notes

- State, secrets, the SQLite database, thumbnails and engine configuration live under `SEASTART_DATA_DIR` (default `./data` locally, `/data` in Docker).
- Video files live under `storage.video_root` (default `/smb` in Docker, mounted from `./videos`).
- RTSP clients connect to `rtsp://<public_ip>:<port>/<video_id>`.
- Easiest deployment: run `./scripts/quickstart.sh` (or `make quickstart`). It creates `.env`, detects the host IP, starts the container and prints the console URL plus the setup token.
- Put the service behind HTTPS/TLS when exposing it outside a trusted network. RTSP ports are not individually authenticated; restrict them with firewall rules if needed. Configure `SEASTART_CORS_ORIGINS` only when a separate browser origin must call the API.
