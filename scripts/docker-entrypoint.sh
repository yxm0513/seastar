#!/usr/bin/env bash
# Container entrypoint: supervise the SeaStar agent and the gunicorn web server.
#
# Both processes are long-lived and share the SQLite DB under /data.  If either
# one exits, the other is asked to stop and the container exits so Docker can
# restart it (restart: unless-stopped).  SIGTERM/SIGINT from `docker stop` are
# forwarded to both; the agent drains/stops MediaMTX instances before exit.
set -euo pipefail

cd /app

export SEASTART_DATA_DIR="${SEASTART_DATA_DIR:-/data}"
export SEASTART_VIDEO_ROOT="${SEASTART_VIDEO_ROOT:-/smb}"
export SEASTART_MEDIAMTX_BIN="${SEASTART_MEDIAMTX_BIN:-/usr/local/bin/mediamtx}"
export SEASTART_FFMPEG_BIN="${SEASTART_FFMPEG_BIN:-/usr/bin/ffmpeg}"
export SEASTART_FFPROBE_BIN="${SEASTART_FFPROBE_BIN:-/usr/bin/ffprobe}"
export SEASTART_BE_PORT="${SEASTART_BE_PORT:-3700}"

AGENT_PID=""
WEB_PID=""
STOPPING=0

log() { echo "[entrypoint] $(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >&2; }

shutdown() {
  if [ "${STOPPING}" = "1" ]; then
    return 0
  fi
  STOPPING=1
  trap - TERM INT
  log "stopping web (pid ${WEB_PID:-none}) and agent (pid ${AGENT_PID:-none})"
  if [ -n "${WEB_PID}" ]; then kill -TERM "${WEB_PID}" 2>/dev/null || true; fi
  if [ -n "${AGENT_PID}" ]; then kill -TERM "${AGENT_PID}" 2>/dev/null || true; fi
  # Give the agent time to stop MediaMTX/FFmpeg; compose uses stop_grace_period 30s.
  if [ -n "${WEB_PID}" ]; then wait "${WEB_PID}" 2>/dev/null || true; fi
  if [ -n "${AGENT_PID}" ]; then wait "${AGENT_PID}" 2>/dev/null || true; fi
}

trap shutdown TERM INT

log "starting agent (data=${SEASTART_DATA_DIR}, video_root=${SEASTART_VIDEO_ROOT})"
python -m vms.agent &
AGENT_PID=$!

log "starting gunicorn on 0.0.0.0:${SEASTART_BE_PORT}"
gunicorn \
  --bind "0.0.0.0:${SEASTART_BE_PORT}" \
  --worker-class gthread \
  --workers "${GUNICORN_WORKERS:-2}" \
  --threads "${GUNICORN_THREADS:-4}" \
  --timeout "${GUNICORN_TIMEOUT:-120}" \
  --graceful-timeout 15 \
  --access-logfile - \
  --error-logfile - \
  run:app &
WEB_PID=$!

# Wait for either process to exit, then shut the other one down.
status=0
set +e
wait -n "${AGENT_PID}" "${WEB_PID}"
status=$?
set -e
log "a supervised process exited (status ${status}); shutting down"

# Capture which pid died for the message, then stop the sibling.
if ! kill -0 "${AGENT_PID}" 2>/dev/null; then
  log "agent exited"
fi
if ! kill -0 "${WEB_PID}" 2>/dev/null; then
  log "web exited"
fi
shutdown
exit "${status}"
