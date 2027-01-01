# syntax=docker/dockerfile:1
#
# SeaStar mid-term appliance image: FastAPI (uvicorn workers) + SeaStar agent
# (MediaMTX supervisor, FFmpeg publishers, scanner, governor) in one container.
#
#   build:  docker build -t seastar:midterm .
#   run:    docker compose up -d --build     (see docker-compose.yml / .env.example)
#
# Stages:
#   web-build  Node 22 + Vite -> web/dist (served by FastAPI; no nginx needed)
#   mediamtx   pinned MediaMTX release, checksum-verified
#   runtime    python:3.12-slim + ffmpeg/ffprobe + util-linux (flock) + tini
#
# MediaMTX and ffmpeg/ffprobe are external binaries (see README "Requirements").
# The image intentionally contains no legacy media server, cron, screen, Redis or Celery.

ARG PYTHON_IMAGE=python:3.12-slim
ARG NODE_IMAGE=node:22-bookworm-slim

# ---------------------------------------------------------------------------
# 1. Frontend build (Vue 3 + Vite 8, Node 22)
# ---------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS web-build
WORKDIR /src/web

# No native install scripts are required for the production bundle.
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

COPY web/ ./
RUN npm run build && test -f dist/index.html

# ---------------------------------------------------------------------------
# 2. MediaMTX (pinned; update version + sha256 together)
# ---------------------------------------------------------------------------
FROM debian:bookworm-slim AS mediamtx
ARG MEDIAMTX_VERSION=v1.22.1
ARG TARGETARCH
ARG TARGETVARIANT
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN set -eux; \
    arch="${TARGETARCH:-$(dpkg --print-architecture)}"; \
    case "${arch}" in \
      amd64)         asset=amd64; sha256=654fefeaefacec7af6b439ab918cddef24189111a50a6df23ee29aa0c0c31d13 ;; \
      arm64)         asset=arm64; sha256=8e87db9faa4f875a1edbae708cfc817ded30ea24a0a249a7f30ae46015d53bf7 ;; \
      arm|armhf) \
        if [ "${TARGETVARIANT:-v7}" = "v6" ]; then \
          asset=armv6; sha256=155b735ab2edd9b17941be97ccdb47bc4471aeb0fa0f499db441c4b1f50d4fb3; \
        else \
          asset=armv7; sha256=59d3229af50547ee05d47f6ed4e5853b033676b820434f8a392f2fcde8ab4a7f; \
        fi ;; \
      *) echo "unsupported architecture: ${arch}" >&2; exit 1 ;; \
    esac; \
    url="https://github.com/bluenviron/mediamtx/releases/download/${MEDIAMTX_VERSION}/mediamtx_${MEDIAMTX_VERSION}_linux_${asset}.tar.gz"; \
    echo "Downloading ${url}"; \
    curl -fsSL --retry 3 --connect-timeout 15 -o /tmp/mediamtx.tar.gz "${url}"; \
    echo "${sha256}  /tmp/mediamtx.tar.gz" | sha256sum -c -; \
    mkdir -p /out; \
    tar -xzf /tmp/mediamtx.tar.gz -C /tmp mediamtx; \
    install -m 0755 /tmp/mediamtx /out/mediamtx; \
    rm -rf /tmp/mediamtx /tmp/mediamtx.tar.gz

# ---------------------------------------------------------------------------
# 3. Runtime
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ENV HOME=/data \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SEASTAR_ENV=production \
    SEASTAR_DATA_DIR=/data \
    SEASTAR_VIDEO_ROOT=/smb \
    SEASTAR_MEDIAMTX_BIN=/usr/local/bin/mediamtx \
    SEASTAR_FFMPEG_BIN=/usr/bin/ffmpeg \
    SEASTAR_FFPROBE_BIN=/usr/bin/ffprobe \
    GUNICORN_WORKERS=2 \
    GUNICORN_THREADS=4 \
    GUNICORN_TIMEOUT=120

# ffmpeg provides both ffmpeg (publisher/thumbnails) and ffprobe (scan metadata).
# util-linux provides flock, used by the agent's active-publisher admission gate.
# tini is PID 1: forwards signals and reaps orphaned children.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg util-linux tini ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && command -v ffmpeg && command -v ffprobe && command -v flock

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY vms/ ./vms/
COPY run.py ./
COPY scripts/ ./scripts/
COPY --from=web-build /src/web/dist ./web/dist
COPY --from=mediamtx /out/mediamtx /usr/local/bin/mediamtx

RUN chmod +x /app/scripts/docker-entrypoint.sh /app/scripts/run.sh \
 && mkdir -p /data /smb \
 && python -m compileall -q /app/vms /app/run.py \
 && test -f /app/web/dist/index.html \
 && groupadd --system --gid 10001 seastar \
 && useradd --system --uid 10001 --gid seastar --no-create-home seastar \
 && chown -R seastar:seastar /app /data /smb

USER seastar:seastar

# SQLite DB, engine configs/logs, thumbnails, secrets live under /data.
# The video library (storage.video_root) lives under /smb.
VOLUME ["/data", "/smb"]

# Web UI/API port. RTSP ports 9100-9109 are published by docker-compose
# (the range follows settings network.rtsp_port_start / engines.max_instances).
EXPOSE 3700 9100 9101 9102 9103 9104 9105 9106 9107 9108 9109

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('SEASTAR_BE_PORT','3700')+'/healthz', timeout=3)"

ENTRYPOINT ["/usr/bin/tini", "--", "/app/scripts/docker-entrypoint.sh"]
