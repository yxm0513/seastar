#!/usr/bin/env bash
# Local development runner: builds nothing, starts the agent and the FastAPI web
# server from the checkout.  Good enough to try the appliance without Docker.
#
#   scripts/dev.sh                 # start web + agent, Ctrl-C stops both
#   PYTHON=/path/to/python scripts/dev.sh
#   SEASTART_VIDEO_ROOT=/path/to/videos scripts/dev.sh
#
# Frontend: either build once with `make web-build` (FastAPI serves web/dist) or
# run `cd web && npm run dev` (Vite dev server on :8000, proxies /__api to the
# backend on SEASTART_BE_PORT).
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

export SEASTART_ENV="${SEASTART_ENV:-development}"
export SEASTART_DATA_DIR="${SEASTART_DATA_DIR:-${ROOT}/data}"
export SEASTART_VIDEO_ROOT="${SEASTART_VIDEO_ROOT:-${ROOT}/videos}"
export SEASTART_BE_PORT="${SEASTART_BE_PORT:-3700}"

if [ -z "${SEASTART_MEDIAMTX_BIN:-}" ]; then
  if command -v mediamtx >/dev/null 2>&1; then
    export SEASTART_MEDIAMTX_BIN="$(command -v mediamtx)"
  elif [ -x "${ROOT}/.tools/mediamtx" ]; then
    export SEASTART_MEDIAMTX_BIN="${ROOT}/.tools/mediamtx"
  elif [ -x "${ROOT}/../.tools/mediamtx" ]; then
    export SEASTART_MEDIAMTX_BIN="${ROOT}/../.tools/mediamtx"
  else
    export SEASTART_MEDIAMTX_BIN="mediamtx"
  fi
fi
if ! command -v "${SEASTART_MEDIAMTX_BIN}" >/dev/null 2>&1; then
  echo "[dev] warning: MediaMTX binary not found (${SEASTART_MEDIAMTX_BIN}); run scripts/install-tools.sh or set SEASTART_MEDIAMTX_BIN" >&2
fi
command -v "${SEASTART_FFMPEG_BIN:-ffmpeg}" >/dev/null 2>&1 || echo "[dev] warning: ffmpeg not found; scanning/streaming will fail" >&2
command -v "${SEASTART_FFPROBE_BIN:-ffprobe}" >/dev/null 2>&1 || echo "[dev] warning: ffprobe not found; scanning will fail" >&2

if [ ! -f "${ROOT}/web/dist/index.html" ]; then
  if command -v npm >/dev/null 2>&1 && [ -d "${ROOT}/web/node_modules" ]; then
    echo "[dev] web/dist missing; building frontend (npm run build)" >&2
    (cd "${ROOT}/web" && npm run build >&2)
  else
    echo "[dev] warning: web/dist is missing; run 'make setup' or build web/ first" >&2
  fi
fi

mkdir -p "${SEASTART_DATA_DIR}" "${SEASTART_VIDEO_ROOT}" || true

AGENT_PID=""
WEB_PID=""
STOPPING=0

log() { echo "[dev] $(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >&2; }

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

log "mode: ${SEASTART_ENV}  python: ${PY}"
log "data: ${SEASTART_DATA_DIR}  video_root: ${SEASTART_VIDEO_ROOT}  mediamtx: ${SEASTART_MEDIAMTX_BIN}"

"${PY}" -m vms.agent &
AGENT_PID=$!

if [ "${SEASTART_WEB_MODE:-gunicorn}" = "uvicorn" ]; then
  log "starting uvicorn dev server on 0.0.0.0:${SEASTART_BE_PORT}"
  "${PY}" run.py &
else
  log "starting uvicorn workers on 0.0.0.0:${SEASTART_BE_PORT}"
  "${PY}" -m gunicorn \
    --bind "0.0.0.0:${SEASTART_BE_PORT}" \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers "${GUNICORN_WORKERS:-1}" \
    --timeout "${GUNICORN_TIMEOUT:-120}" \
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
