#!/usr/bin/env bash
# Container entrypoint: set image paths, then supervise web + agent via scripts/run.sh.
# If either process exits, run.sh stops the other and the container exits so
# Docker can restart it (restart: unless-stopped).
set -euo pipefail

cd /app
export PYTHON="${PYTHON:-python}"
export SEASTAR_DATA_DIR="${SEASTAR_DATA_DIR:-/data}"
export SEASTAR_VIDEO_ROOT="${SEASTAR_VIDEO_ROOT:-/smb}"
export SEASTAR_MEDIAMTX_BIN="${SEASTAR_MEDIAMTX_BIN:-/usr/local/bin/mediamtx}"
export SEASTAR_FFMPEG_BIN="${SEASTAR_FFMPEG_BIN:-/usr/bin/ffmpeg}"
export SEASTAR_FFPROBE_BIN="${SEASTAR_FFPROBE_BIN:-/usr/bin/ffprobe}"
export SEASTAR_BE_PORT="${SEASTAR_BE_PORT:-3700}"

exec ./scripts/run.sh prod
