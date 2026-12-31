# API reference

All API endpoints use JSON. Except for public endpoints (`/installed`, `/login`, `/register`, `/healthz`), requests require `Authorization: Bearer <token>` and most write operations require an administrator token. Successful responses normally return `{"status":"ok", ...}`; errors return `{"status":"fail","code":"...","msg":"..."}` (often with `errors`).

## Authentication and accounts

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/installed` | Public | Installation and registration state (`installed`, `setup_required`, `registration_enabled`) |
| POST | `/login` | Public | Sign in with `username` and `password`; returns a JWT |
| POST | `/register` | Public (when enabled) | Self-service account creation; creates a regular user |
| POST | `/logout` | Bearer | Revoke the current token |
| GET | `/me` | User | Current account |
| POST | `/me/password` | User | Change own password (`current_password`, `new_password`) |

## User management (admin)

| Method | Path | Description |
|---|---|---|
| GET | `/user` | List accounts |
| POST | `/user` | Create account (`username`, `password`, `admin`) |
| PATCH | `/user/<name>` | Change role (`admin`) |
| POST | `/user/<name>` | Reset password |
| DELETE | `/user/<name>` | Delete account |

## Media library

| Method | Path | Description |
|---|---|---|
| GET | `/rtsps` or `/rtsps/<page>` | List all videos or a paginated slice |
| GET | `/rtsp/<id>` | Video detail |
| PUT | `/rtsps` | Batch update `tags`/`comments` |
| PUT | `/rtsp/<id>` | Update single video |
| DELETE | `/rtsp/<id>` | Move file to trash and delete record (admin) |
| GET | `/tags`, `/tag/<tag>` | Tag groups / videos with a tag |
| GET | `/search?q=&page=` | Search library |
| GET | `/md5/<md5>` | Videos sharing a content hash |
| GET | `/video/<id>` | Stream/download media file (Bearer or `?jwt=`) |
| GET | `/thumbnail/<name>` | Thumbnail image (Bearer or `?jwt=`) |

## Scans and uploads (admin write)

| Method | Path | Description |
|---|---|---|
| GET | `/scans`, `/scans/active`, `/scans/<id>`, `/scans/schedule` | Scan history and schedule |
| POST | `/scans/start`, `/scans/stop` | Start or stop scans |
| POST | `/uploads` | Create a resumable upload session |
| GET | `/uploads`, `/uploads/<id>` | List or inspect upload sessions |
| PATCH | `/uploads/<id>` | Append a chunk (`Upload-Offset`, `application/octet-stream`) |
| POST | `/uploads/<id>/complete` | Complete and queue ingestion |
| DELETE | `/uploads/<id>` | Cancel/delete session |

## Engines, settings, stats, audit

| Method | Path | Description |
|---|---|---|
| GET | `/engine-instances` | Engine instances, capacity, agent liveness (legacy `/ffservers` still works) |
| POST | `/engine-instances/actions` | `start` / `stop` / `restart` / `drain` / `cancel_drain` / `merge` |
| DELETE | `/engine-instances/<id>` | Delete stopped engine instance |
| GET | `/settings/interfaces` | Local IPv4 addresses, suggested address and current `network.public_ip` (admin) |
| GET/PUT | `/settings` | Read/update typed settings (admin); include `revision` on update |
| GET | `/stats` | Cached system metrics and capacity |
| GET | `/audit` | Audit log (admin) |
| GET | `/alerts` | Alert center: active, handled and resolved alerts |
| POST | `/alerts/<id>/ack`, `/alerts/<id>/unack` | Mark handled / reopen (admin) |

## System

| Method | Path | Description |
|---|---|---|
| GET | `/sysinfo` | Legacy admin summary |
| GET | `/healthz` | Liveness probe |
