#!/usr/bin/env bash
# Supervise the SeaStar agent and FastAPI/uvicorn web server from the checkout.
#
#   scripts/run.sh dev        # development defaults; warns on missing optional tools
#   scripts/run.sh prod       # production defaults; fails fast on missing prerequisites
#   PYTHON=/path/to/python SEASTART_VIDEO_ROOT=/videos scripts/run.sh dev
set -euo pipefail

MODE="${1:-${SEASTART_ENV:-development}}"
case "${MODE}" in
  dev|development) MODE=dev ;;
  prod|production) MODE=prod ;;
  *) echo "usage: scripts/run.sh [dev|prod]" >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

if [ -n "${PYTHON:-}" ]; then
  PY="${PYTHON}"
elif [ -x "${ROOT}/.venv/bin/python" ]; then
  PY="${ROOT}/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

log() { echo "[${MODE}] $(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >&2; }
fail() { log "ERROR: $*"; exit 1; }

export SEASTART_ENV="${MODE}"
export SEASTART_DATA_DIR="${SEASTART_DATA_DIR:-${ROOT}/data}"
export SEASTART_VIDEO_ROOT="${SEASTART_VIDEO_ROOT:-${ROOT}/videos}"
export SEASTART_BE_PORT="${SEASTART_BE_PORT:-3700}"
if [ -z "${GUNICORN_WORKERS:-}" ]; then
  if [ "${MODE}" = prod ]; then GUNICORN_WORKERS=2; else GUNICORN_WORKERS=1; fi
fi
export GUNICORN_WORKERS
export GUNICORN_TIMEOUT="${GUNICORN_TIMEOUT:-120}"

if [ -z "${SEASTART_MEDIAMTX_BIN:-}" ]; then
  if [ -x "${ROOT}/.tools/mediamtx" ]; then
    export SEASTART_MEDIAMTX_BIN="${ROOT}/.tools/mediamtx"
  elif command -v mediamtx >/dev/null 2>&1; then
    export SEASTART_MEDIAMTX_BIN="$(command -v mediamtx)"
  elif [ -x "${ROOT}/../.tools/mediamtx" ]; then
    export SEASTART_MEDIAMTX_BIN="${ROOT}/../.tools/mediamtx"
  else
    export SEASTART_MEDIAMTX_BIN="mediamtx"
  fi
fi

missing=""
for tool in "${SEASTART_FFMPEG_BIN:-ffmpeg}" "${SEASTART_FFPROBE_BIN:-ffprobe}"; do
  command -v "${tool}" >/dev/null 2>&1 || missing="${missing} ${tool}"
done

if [ "${MODE}" = prod ]; then
  [ -f "${ROOT}/web/dist/index.html" ] || fail "web/dist is missing; run 'make web-build' or 'make setup' first"
  "${PY}" -c 'import fastapi, uvicorn, jwt, sqlalchemy, psutil, yaml, requests, gunicorn' 2>/dev/null \
    || fail "Python runtime dependencies are missing; run 'make setup' or pip install -r requirements.txt"
  [ -x "${SEASTART_MEDIAMTX_BIN}" ] || fail "MediaMTX binary not found; run 'scripts/install-tools.sh' or set SEASTART_MEDIAMTX_BIN"
  [ -z "${missing}" ] || fail "external binaries not found:${missing}"
  mkdir -p "${SEASTART_DATA_DIR}" "${SEASTART_VIDEO_ROOT}"
  [ -d "${SEASTART_VIDEO_ROOT}" ] || fail "video root is not a directory: ${SEASTART_VIDEO_ROOT}"
else
  if [ ! -x "${SEASTART_MEDIAMTX_BIN}" ] && ! command -v "${SEASTART_MEDIAMTX_BIN}" >/dev/null 2>&1; then
    log "warning: MediaMTX binary not found (${SEASTART_MEDIAMTX_BIN}); run scripts/install-tools.sh or set SEASTART_MEDIAMTX_BIN"
  fi
  [ -z "${missing}" ] || log "warning: missing external binaries:${missing}; scanning/streaming will fail"
  if [ ! -f "${ROOT}/web/dist/index.html" ]; then
    if command -v npm >/dev/null 2>&1 && [ -d "${ROOT}/web/node_modules" ]; then
      log "web/dist missing; building frontend (npm run build)"
      (cd "${ROOT}/web" && npm run build >&2)
    else
      log "warning: web/dist is missing; run 'make setup' or build web/ first"
    fi
  fi
  mkdir -p "${SEASTART_DATA_DIR}" "${SEASTART_VIDEO_ROOT}" || true
fi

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

log "python: ${PY}  data: ${SEASTART_DATA_DIR}  video_root: ${SEASTART_VIDEO_ROOT}  mediamtx: ${SEASTART_MEDIAMTX_BIN}"
"${PY}" -m vms.agent &
AGENT_PID=$!

if [ "${MODE}" = dev ] && [ "${SEASTART_WEB_MODE:-gunicorn}" = "uvicorn" ]; then
  log "starting uvicorn dev server on 0.0.0.0:${SEASTART_BE_PORT}"
  "${PY}" run.py &
else
  log "starting uvicorn workers on 0.0.0.0:${SEASTART_BE_PORT} (workers=${GUNICORN_WORKERS})"
  "${PY}" -m gunicorn \
    --bind "0.0.0.0:${SEASTART_BE_PORT}" \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers "${GUNICORN_WORKERS}" \
    --timeout "${GUNICORN_TIMEOUT}" \
    --graceful-timeout 15 \
    --access-logfile - \
    --error-logfile - \
    run:app &
fi
WEB_PID=$!

status=0
set +e
wait -n "${AGENT_PID}" "${WEB_PID}"
status=$?
set -e
log "a supervised process exited (status ${status}); shutting down"
shutdown
exit "${status}"
