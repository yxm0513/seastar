#!/usr/bin/env bash
# Local production runner: supervises the SeaStar agent and FastAPI/uvicorn web server
# with production defaults. For containerized production prefer Docker Compose.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

if [ -n "${PYTHON:-}" ]; then
  PY="${PYTHON}"
elif [ -x "${ROOT}/.venv/bin/python" ]; then
  PY="${ROOT}/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

export SEASTART_ENV="production"
export SEASTART_DATA_DIR="${SEASTART_DATA_DIR:-${ROOT}/data}"
export SEASTART_VIDEO_ROOT="${SEASTART_VIDEO_ROOT:-${ROOT}/videos}"
export SEASTART_BE_PORT="${SEASTART_BE_PORT:-3700}"
export GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
export GUNICORN_THREADS="${GUNICORN_THREADS:-4}"
export GUNICORN_TIMEOUT="${GUNICORN_TIMEOUT:-120}"

log() { echo "[prod] $(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >&2; }
fail() { log "ERROR: $*"; exit 1; }

[ -f "${ROOT}/web/dist/index.html" ] || fail "web/dist is missing; run 'make web-build' or 'make setup' first"
"${PY}" -c 'import fastapi, uvicorn, jwt, sqlalchemy, psutil, yaml, requests, gunicorn' 2>/dev/null \
  || fail "Python runtime dependencies are missing; run 'make setup' or pip install -r requirements.txt"

if [ -z "${SEASTART_MEDIAMTX_BIN:-}" ]; then
  if [ -x "${ROOT}/.tools/mediamtx" ]; then
    export SEASTART_MEDIAMTX_BIN="${ROOT}/.tools/mediamtx"
  elif command -v mediamtx >/dev/null 2>&1; then
    export SEASTART_MEDIAMTX_BIN="$(command -v mediamtx)"
  else
    fail "MediaMTX binary not found; run 'scripts/install-tools.sh' or set SEASTART_MEDIAMTX_BIN"
  fi
fi
[ -x "${SEASTART_MEDIAMTX_BIN}" ] || fail "MediaMTX binary is not executable: ${SEASTART_MEDIAMTX_BIN}"
command -v "${SEASTART_FFMPEG_BIN:-ffmpeg}" >/dev/null 2>&1 || fail "ffmpeg not found; set SEASTART_FFMPEG_BIN"
command -v "${SEASTART_FFPROBE_BIN:-ffprobe}" >/dev/null 2>&1 || fail "ffprobe not found; set SEASTART_FFPROBE_BIN"

mkdir -p "${SEASTART_DATA_DIR}" "${SEASTART_VIDEO_ROOT}"
[ -d "${SEASTART_VIDEO_ROOT}" ] || fail "video root is not a directory: ${SEASTART_VIDEO_ROOT}"

AGENT_PID=""
WEB_PID=""
STOPPING=0
shutdown() {
  if [ "${STOPPING}" = "1" ]; then return 0; fi
  STOPPING=1
  trap - TERM INT
  log "stopping web (pid ${WEB_PID:-none}) and agent (pid ${AGENT_PID:-none})"
  [ -n "${WEB_PID}" ] && kill -TERM "${WEB_PID}" 2>/dev/null || true
  [ -n "${AGENT_PID}" ] && kill -TERM "${AGENT_PID}" 2>/dev/null || true
  [ -n "${WEB_PID}" ] && wait "${WEB_PID}" 2>/dev/null || true
  [ -n "${AGENT_PID}" ] && wait "${AGENT_PID}" 2>/dev/null || true
}
trap shutdown TERM INT

log "mode: production  python: ${PY}"
log "data: ${SEASTART_DATA_DIR}  video_root: ${SEASTART_VIDEO_ROOT}  mediamtx: ${SEASTART_MEDIAMTX_BIN}"

"${PY}" -m vms.agent &
AGENT_PID=$!

log "starting uvicorn workers on 0.0.0.0:${SEASTART_BE_PORT} (workers=${GUNICORN_WORKERS}, threads=${GUNICORN_THREADS})"
"${PY}" -m gunicorn \
  --bind "0.0.0.0:${SEASTART_BE_PORT}" \
  --worker-class uvicorn.workers.UvicornWorker \
  --workers "${GUNICORN_WORKERS}" \
  --timeout "${GUNICORN_TIMEOUT}" \
  --graceful-timeout 15 \
  --access-logfile - \
  --error-logfile - \
  run:app &
WEB_PID=$!

status=0
set +e
wait -n "${AGENT_PID}" "${WEB_PID}"
status=$?
set -e
log "a supervised process exited (status ${status}); shutting down"
shutdown
exit "${status}"
