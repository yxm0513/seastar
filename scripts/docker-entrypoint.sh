#!/usr/bin/env bash
# Container entrypoint: set image paths, then supervise web + agent via scripts/run.sh.
# If either process exits, run.sh stops the other and the container exits so
# Docker can restart it (restart: unless-stopped).
set -euo pipefail

cd /app
export PYTHON="${PYTHON:-python}"
export SEASTART_DATA_DIR="${SEASTART_DATA_DIR:-/data}"
export SEASTART_VIDEO_ROOT="${SEASTART_VIDEO_ROOT:-/smb}"
export SEASTART_MEDIAMTX_BIN="${SEASTART_MEDIAMTX_BIN:-/usr/local/bin/mediamtx}"
export SEASTART_FFMPEG_BIN="${SEASTART_FFMPEG_BIN:-/usr/bin/ffmpeg}"
export SEASTART_FFPROBE_BIN="${SEASTART_FFPROBE_BIN:-/usr/bin/ffprobe}"
export SEASTART_BE_PORT="${SEASTART_BE_PORT:-3700}"

exec ./scripts/run.sh prod
