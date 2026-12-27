## Streamify: A tool for RTSP streaming from files

Manage video files and expose them as RTSP streams through a modern web console.

![image](misc/logo.jpg)

### Local deployment (macOS / Linux)

Tested on Apple Silicon (arm64), Python 3.14, Node 22.12+.

```bash
cp .env.example .env          # adjust ports / media directory if needed

# 1. Install dependencies
make install                  # Python venv + npm packages

# 2. Build frontend & start backend (single process serves API + UI)
make local                    # http://127.0.0.1:3700

# Or run frontend with hot reload (backend still on :3700)
make web-dev                  # http://127.0.0.1:8000
```

Default credentials come from `test/test.db`: `admin` / `admin`.

### Configuration

All environment settings live in `.env` (see `.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `STREAMIFY_BE_PORT` | `3700` | Backend HTTP port |
| `STREAMIFY_IP` | `127.0.0.1` | IP embedded into generated RTSP URLs |
| `STREAMIFY_MEDIA` | `./data/media` | Directory scanned for video files |
| `STREAMIFY_FF_PORT_START` | `9100` | First RTSP port for ffserver |
| `STREAMIFY_JWT_SECRET` | dev default | JWT signing key |
| `STREAMIFY_DEBUG` | `0` | Flask debug mode |

> **ffserver note:** `ffserver` was removed after FFmpeg 4 and the bundled binary
> at `~/bin/ffserver` is x86_64. On Apple Silicon install Rosetta 2
> (`softwareupdate --install-rosetta`) or replace ffserver with a maintained
> RTSP server such as `mediamtx`. The web console and API work regardless.

### End-to-end verification & screenshots

With the backend running on `:3700`:

```bash
make e2e                      # node test/e2e.mjs
```

This runs API checks plus a full browser flow (login → dashboard → tabs →
settings) and writes PNG screenshots and a PDF report to `reports/`:

- `reports/01-login.png`
- `reports/02-dashboard.png`
- `reports/03-ffserver-tab.png`
- `reports/04-media-library.png`
- `reports/05-scan.png`
- `reports/06-tags.png`
- `reports/07-settings.png`
- `reports/e2e-report.pdf`
- `reports/e2e-results.json`

### Docker

`build/Dockerfile` requires `build/ffserver.tar` (not included in the repo) and
uses `network_mode: host`; see the deployment notes for building a Linux image.
