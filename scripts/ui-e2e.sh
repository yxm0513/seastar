#!/usr/bin/env bash
# Standalone Playwright UI acceptance harness (optional; NOT part of pytest).
#
# Usage:
#   scripts/ui-e2e.sh e2e        full 11-step UI E2E against real web + agent + MediaMTX
#   scripts/ui-e2e.sh zh-smoke   fresh-install zh/en labels + zh login smoke (web only)
#   scripts/ui-e2e.sh --help
#
# Paths are derived from this script's location, so it can be run from anywhere.
# Every run gets a private mktemp fixture (DB, videos, engine configs, logs);
# the fixture is removed on exit. Use UI_KEEP_TMP=1 to keep it for debugging and
# UI_ARTIFACT_DIR=<dir> to keep screenshots.
#
# Environment overrides (all optional unless noted):
#   PYTHON / UI_BACKEND_PYTHON   Python with backend deps (default: auto-detect .venv, python3)
#   UI_PYTHON                    Python with Playwright (default: first python that imports playwright)
#   SEASTART_FFMPEG_BIN          ffmpeg (e2e mode; default: ffmpeg on PATH)
#   SEASTART_FFPROBE_BIN         ffprobe (e2e mode; default: ffprobe on PATH)
#   SEASTART_MEDIAMTX_BIN        mediamtx (e2e mode; default: mediamtx on PATH, ../.tools/mediamtx or .tools/mediamtx)
#   UI_BE_PORT                   web port (default 13850 e2e / 13860 zh-smoke)
#   UI_RTSP_PORT_START           first RTSP port (default 19200, e2e only)
#   UI_STATUS_PORT_START         first status port (default 19270, e2e only)
#   UI_ADMIN_PASSWORD / UI_NEW_PASSWORD / UI_VIEWER_PASSWORD / UI_SETUP_TOKEN
#   UI_ARTIFACT_DIR              keep screenshots in this directory
#   UI_BUILD_WEB=1               force 'npm run build' before running
#   UI_STRICT=1                  treat missing optional prerequisites as failure (exit 3) instead of skip
#   UI_KEEP_TMP=1                keep the temp fixture directory after exit
#
# Cleanup: graceful agent SIGTERM (stops its scan_worker child + engines), then
# fallbacks scoped to the temp fixture: agent process group, /proc environment
# scan, pkill/pgrep on the fixture path (catches 'vms.scan_worker --data-dir
# <fixture>' and MediaMTX/ffmpeg), and a final pgrep verification pass.
#
# Exit codes: 0 = pass (or clear SKIP), 1 = UI checks failed, 2 = setup/env failure, 3 = strict skip.
# Requirements: bash, curl, mktemp; e2e also needs ffmpeg/ffprobe/MediaMTX; both need
# Python Playwright + Chromium and a built web/dist (auto-built with npm if missing).
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="e2e"
case "${1:-e2e}" in
  e2e|full) MODE="e2e" ;;
  zh-smoke|zh) MODE="zh-smoke" ;;
  -h|--help) awk 'NR > 1 && /^#/ {sub(/^# ?/, ""); print; next} NR > 1 && !/^#/ {exit}' "$0"; exit 0 ;;
  *) echo "unknown mode: ${1:-} (use e2e, zh-smoke or --help)" >&2; exit 2 ;;
esac

say() { printf '[ui-e2e] %s\n' "$*" >&2; }
skip() {
  say "SKIP: $*"
  if [ "${UI_STRICT:-0}" = "1" ]; then exit 3; fi
  exit 0
}
fail() { say "FAIL: $*"; exit 2; }

# --- prerequisite discovery -------------------------------------------------
resolve_bin() {
  local v="${1:-}" f
  [ -n "$v" ] || return 1
  if [ -x "$v" ]; then printf '%s\n' "$v"; return 0; fi
  f="$(command -v "$v" 2>/dev/null || true)"
  if [ -n "$f" ]; then printf '%s\n' "$f"; return 0; fi
  return 1
}

pick_python() {
  local kind="$1" cand py
  local -a cands
  if [ "$kind" = "backend" ]; then
    cands=("${UI_BACKEND_PYTHON:-}" "${PYTHON:-}" "$ROOT/.venv/bin/python" "$ROOT/../.venv/bin/python" "python3" "python")
  else
    cands=("${UI_PYTHON:-}" "python3" "python" "$ROOT/.venv/bin/python" "$ROOT/../.venv/bin/python")
  fi
  for cand in "${cands[@]}"; do
    [ -n "$cand" ] || continue
    if [ -x "$cand" ]; then py="$cand"; else py="$(command -v "$cand" 2>/dev/null || true)"; fi
    [ -n "${py:-}" ] || continue
    if [ "$kind" = "backend" ]; then
      if "$py" -c 'import flask, flask_jwt_extended, flask_sqlalchemy, psutil, yaml' >/dev/null 2>&1; then
        printf '%s\n' "$py"; return 0
      fi
    else
      if "$py" -c 'import playwright' >/dev/null 2>&1; then
        printf '%s\n' "$py"; return 0
      fi
    fi
  done
  return 1
}

command -v curl >/dev/null 2>&1 || skip "curl not found"

if ! BACKEND_PY="$(pick_python backend)"; then
  fail "no Python with backend dependencies found (set PYTHON=/path/to/python; see 'make install-dev')"
fi
if ! UI_PY="$(pick_python ui)"; then
  skip "Python Playwright not found (pip install playwright && playwright install chromium; or set UI_PYTHON)"
fi
if ! "$UI_PY" - >/dev/null 2>&1 <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox"])
    b.close()
PY
then
  skip "Playwright Chromium could not be launched (run: $UI_PY -m playwright install chromium; or set UI_PYTHON)"
fi

# --- mode-specific binaries -------------------------------------------------
FFMPEG=""; FFPROBE=""; MEDIAMTX=""
if [ "$MODE" = "e2e" ]; then
  FFMPEG="$(resolve_bin "${SEASTART_FFMPEG_BIN:-ffmpeg}" || true)"
  FFPROBE="$(resolve_bin "${SEASTART_FFPROBE_BIN:-ffprobe}" || true)"
  if [ -n "${SEASTART_MEDIAMTX_BIN:-}" ]; then
    MEDIAMTX="$(resolve_bin "$SEASTART_MEDIAMTX_BIN" || true)"
  else
    for cand in mediamtx "$ROOT/../.tools/mediamtx" "$ROOT/.tools/mediamtx"; do
      MEDIAMTX="$(resolve_bin "$cand" || true)"
      [ -n "$MEDIAMTX" ] && break
    done
  fi
  [ -n "$FFMPEG" ] || skip "ffmpeg not found (set SEASTART_FFMPEG_BIN)"
  [ -n "$FFPROBE" ] || skip "ffprobe not found (set SEASTART_FFPROBE_BIN)"
  [ -n "$MEDIAMTX" ] || skip "MediaMTX not found (set SEASTART_MEDIAMTX_BIN, put mediamtx on PATH, or place ../.tools/mediamtx)"
fi

# --- temp fixture -----------------------------------------------------------
TMP="$(mktemp -d "${TMPDIR:-/tmp}/seastart-ui.XXXXXX")" || fail "mktemp failed"
if [ -n "${UI_ARTIFACT_DIR:-}" ]; then
  ARTIFACT_DIR="$UI_ARTIFACT_DIR"
else
  ARTIFACT_DIR="$TMP/artifacts"
fi
mkdir -p "$ARTIFACT_DIR" "$TMP/videos" "$TMP/engines" "$TMP/thumbnail" "$TMP/logs" "$TMP/db"

WEB=""; AGENT=""; AGENT_PGID=""; PLAYWRIGHT_PID=""
SELF_PGID="$(ps -o pgid= -p $$ 2>/dev/null | tr -d ' ' || true)"

cleanup() {
  trap - EXIT INT TERM
  # 1) Graceful agent stop: the agent owns engine processes and (Phase-2
  #    optimization) its scan_worker child. Give it time to stop them cleanly.
  if [ -n "$AGENT" ] && kill -0 "$AGENT" 2>/dev/null; then
    kill -TERM "$AGENT" 2>/dev/null || true
    for _ in $(seq 1 30); do kill -0 "$AGENT" 2>/dev/null || break; sleep 0.2; done
  fi
  # 2) Fallback: kill the agent's own process group (setsid) so a lingering
  #    scan_worker / MediaMTX / ffmpeg child cannot survive if the agent did not
  #    reap it or was SIGKILLed first.
  if [ -n "$AGENT_PGID" ] && [ "$AGENT_PGID" != "$SELF_PGID" ]; then
    kill -TERM -- "-$AGENT_PGID" 2>/dev/null || true
    sleep 0.2
    kill -KILL -- "-$AGENT_PGID" 2>/dev/null || true
  fi
  # 3) Fallback: any process whose environment points at this fixture. This is
  #    what catches 'python -m vms.scan_worker' (its argv has no fixture path)
  #    even if it was reparented before cleanup. Scoped to SEASTART_DATA_DIR=$TMP.
  if [ -n "$TMP" ] && [ -d /proc ]; then
    local own p pid envf
    own=" $$ "
    p=$$
    while [ -n "$p" ] && [ "$p" != "0" ] && [ "$p" != "1" ]; do
      own="${own}${p} "
      p="$(awk '/^PPid:/{print $2}' "/proc/$p/status" 2>/dev/null || true)"
    done
    for envf in /proc/[0-9]*/environ; do
      pid="${envf#/proc/}"; pid="${pid%/environ}"
      case "$own" in *" $pid "*) continue ;; esac
      if tr '\0' '\n' < "$envf" 2>/dev/null | grep -Fxq "SEASTART_DATA_DIR=$TMP"; then
        kill -KILL "$pid" 2>/dev/null || true
      fi
    done
  fi
  # 4) pkill fallback scoped to this fixture's temp dir. The scan worker is
  #    launched as 'python -m vms.scan_worker --data-dir <fixture>' and
  #    MediaMTX/ffmpeg argv contains the fixture config/video paths, so this
  #    catches leftovers even if the environment was lost or they were
  #    reparented after the agent exited.
  if [ -n "$TMP" ] && command -v pkill >/dev/null 2>&1; then
    pkill -TERM -f "$TMP" 2>/dev/null || true
    pkill -TERM -f "$TMP/engines/" 2>/dev/null || true
    pkill -TERM -f "$TMP/videos/" 2>/dev/null || true
    sleep 0.3
    pkill -KILL -f "$TMP" 2>/dev/null || true
    pkill -KILL -f "$TMP/engines/" 2>/dev/null || true
    pkill -KILL -f "$TMP/videos/" 2>/dev/null || true
  fi
  # 5) Web server.
  if [ -n "$WEB" ] && kill -0 "$WEB" 2>/dev/null; then
    kill -TERM "$WEB" 2>/dev/null || true
    for _ in $(seq 1 20); do kill -0 "$WEB" 2>/dev/null || break; sleep 0.2; done
    kill -KILL "$WEB" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
  # 5b) Verify no fixture process (agent, scan_worker, MediaMTX, ffmpeg) is
  #     left; do one final scoped kill/pgrep pass and report.
  if [ -n "$TMP" ] && command -v pgrep >/dev/null 2>&1; then
    leftover="$(pgrep -f "$TMP" 2>/dev/null | tr '\n' ' ' || true)"
    if [ -n "$leftover" ]; then
      say "cleanup: terminating remaining fixture processes: $leftover"
      if command -v pkill >/dev/null 2>&1; then pkill -KILL -f "$TMP" 2>/dev/null || true; fi
      sleep 0.3
      leftover="$(pgrep -f "$TMP" 2>/dev/null | tr '\n' ' ' || true)"
    fi
    if [ -n "$leftover" ]; then
      say "WARNING: fixture processes still present (PIDs: $leftover); run 'pkill -f $TMP' manually"
    else
      say "cleanup: no fixture/scan_worker processes remain"
    fi
  fi
  # 6) Temp fixture (kept only when UI_KEEP_TMP=1). Artifacts in an external
  #    UI_ARTIFACT_DIR are never touched here.
  if [ -n "$TMP" ] && [ -d "$TMP" ]; then
    if [ "${UI_KEEP_TMP:-0}" = "1" ]; then
      say "fixture kept at $TMP"
    else
      rm -rf "$TMP"
    fi
  fi
  if [ -n "${UI_ARTIFACT_DIR:-}" ] && [ -d "${UI_ARTIFACT_DIR:-}" ]; then
    say "artifacts kept at $UI_ARTIFACT_DIR"
  fi
  say "cleanup done"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# --- ports ------------------------------------------------------------------
port_in_use() {
  "$BACKEND_PY" - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.settimeout(0.4)
try:
    in_use = s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0
finally:
    s.close()
sys.exit(0 if in_use else 1)
PY
}
check_port_free() {
  if port_in_use "$2"; then
    fail "port $2 ($1) is already in use; set UI_BE_PORT / UI_RTSP_PORT_START / UI_STATUS_PORT_START to free ports"
  fi
}
if [ "$MODE" = "e2e" ]; then
  BE_PORT="${UI_BE_PORT:-13850}"
  RTSP_PORT="${UI_RTSP_PORT_START:-19200}"
  STATUS_PORT="${UI_STATUS_PORT_START:-19270}"
  check_port_free "web" "$BE_PORT"
  check_port_free "RTSP" "$RTSP_PORT"
  check_port_free "status API" "$STATUS_PORT"
  BASE="http://127.0.0.1:$BE_PORT"
else
  BE_PORT="${UI_BE_PORT:-13860}"
  check_port_free "web" "$BE_PORT"
  BASE="http://127.0.0.1:$BE_PORT"
fi

# --- web build (served by Flask from web/dist) -------------------------------
DIST_INDEX="$ROOT/web/dist/index.html"
if [ ! -f "$DIST_INDEX" ] || [ "${UI_BUILD_WEB:-0}" = "1" ]; then
  if command -v npm >/dev/null 2>&1; then
    say "building frontend (web/dist missing or UI_BUILD_WEB=1) with npm..."
    if ! ( cd "$ROOT/web" && npm run build >"$TMP/build-web.log" 2>&1 ); then
      tail -30 "$TMP/build-web.log" >&2 || true
      fail "frontend build failed; run 'make web-build' (Node 20 recommended) and retry"
    fi
  else
    skip "web/dist/index.html is missing and npm is not available; run 'make web-build' first"
  fi
fi
[ -f "$DIST_INDEX" ] || fail "web/dist/index.html missing after build"

# --- shared env / credentials ------------------------------------------------
ADMIN_PASS="${UI_ADMIN_PASSWORD:-Str0ngPass!2026}"
NEW_PASS="${UI_NEW_PASSWORD:-Str0ngPass!2027}"
VIEWER_PASS="${UI_VIEWER_PASSWORD:-ViewerPass!2026}"
SETUP_TOKEN="${UI_SETUP_TOKEN:-smoke-token}"
JWT_SECRET="${UI_JWT_SECRET:-ssssssssssssssssssssssssssssssssssssssss}"

COMMON_ENV=(SEASTART_DATA_DIR="$TMP" SEASTART_DB_PATH="$TMP/db/app.db" SEASTART_VIDEO_ROOT="$TMP/videos" SEASTART_SETUP_TOKEN="$SETUP_TOKEN" SEASTART_JWT_SECRET="$JWT_SECRET" SEASTART_BE_PORT="$BE_PORT")
MEDIA_ENV=(SEASTART_MEDIAMTX_BIN="$MEDIAMTX" SEASTART_FFMPEG_BIN="$FFMPEG" SEASTART_FFPROBE_BIN="$FFPROBE" SEASTART_LOG_DIR="$TMP/logs" SEASTART_ENGINE_CONF_DIR="$TMP/engines" SEASTART_THUMBNAIL_DIR="$TMP/thumbnail")

wait_web() {
  for _ in $(seq 1 100); do
    sleep 0.3
    curl -s -m 2 "$BASE/installed" >/dev/null 2>&1 && return 0
  done
  return 1
}

print_service_logs() {
  echo "--- agent log tail ---" >&2
  tail -15 "$TMP/agent.log" 2>/dev/null >&2 || true
  echo "--- scan_worker log tail (scans/uploads run in the child) ---" >&2
  tail -15 "$TMP/logs/scan_worker.log" 2>/dev/null >&2 || true
}

# --- mode: zh-smoke (fresh web only, no agent) -------------------------------
if [ "$MODE" = "zh-smoke" ]; then
  env "${COMMON_ENV[@]}" "$BACKEND_PY" run.py >"$TMP/web.log" 2>&1 &
  WEB=$!
  disown "$WEB" 2>/dev/null || true
  if ! wait_web; then
    tail -25 "$TMP/web.log" >&2 || true
    fail "web did not become ready at $BASE"
  fi
  say "web ready; running zh/en install+login smoke"
  UI_BASE_URL="$BASE" UI_ADMIN_PASSWORD="$ADMIN_PASS" UI_SETUP_TOKEN="$SETUP_TOKEN" UI_ARTIFACT_DIR="$ARTIFACT_DIR" \
    "$UI_PY" "$ROOT/tests/ui/ui_zh_smoke.py" >"$TMP/ui.out" 2>&1
  UI_EXIT=$?
  cat "$TMP/ui.out"
  if [ -n "${UI_ARTIFACT_DIR:-}" ] && [ -d "$ARTIFACT_DIR" ]; then
    say "screenshots kept in $ARTIFACT_DIR"
  fi
  if [ "$UI_EXIT" != "0" ]; then
    echo "--- web log tail ---" >&2
    tail -20 "$TMP/web.log" >&2 || true
  fi
  exit "$UI_EXIT"
fi

# --- mode: e2e ----------------------------------------------------------------
say "fixture: $TMP"
# Test clips: a small auto-scan clip and a ~12.7MB CBR clip for chunked upload.
if ! "$FFMPEG" -hide_banner -loglevel error -y -f lavfi -i testsrc=size=320x240:rate=15:duration=2 -f lavfi -i sine=frequency=440:duration=2 -c:v libx264 -preset ultrafast -pix_fmt yuv420p -g 15 -c:a aac -b:a 64k -movflags +faststart "$TMP/videos/auto-clip.mp4"; then
  fail "ffmpeg failed to generate the auto-scan fixture clip ($FFMPEG)"
fi
if ! "$FFMPEG" -hide_banner -loglevel error -y -f lavfi -i testsrc2=size=1280x720:rate=30:duration=8 -f lavfi -i sine=frequency=440:duration=8 -c:v libx264 -preset ultrafast -b:v 12M -minrate 12M -maxrate 12M -bufsize 12M -x264-params nal-hrd=cbr -pix_fmt yuv420p -g 30 -c:a aac -b:a 96k -movflags +faststart "$TMP/upload-clip.mp4"; then
  fail "ffmpeg failed to generate the upload fixture clip ($FFMPEG)"
fi
say "upload fixture bytes=$(stat -c%s "$TMP/upload-clip.mp4" 2>/dev/null || stat -f%z "$TMP/upload-clip.mp4")"
touch "$TMP/videos/.seastart-root"

env "${COMMON_ENV[@]}" "${MEDIA_ENV[@]}" "$BACKEND_PY" run.py >"$TMP/web.log" 2>&1 &
WEB=$!
disown "$WEB" 2>/dev/null || true
if ! wait_web; then
  tail -25 "$TMP/web.log" >&2 || true
  fail "web did not become ready at $BASE"
fi
say "web ready; creating admin + settings"

# Admin, settings (auto-scan on, observe governance, uploads on), finish.
TOKEN="$(TMP="$TMP" BASE="$BASE" RTSP_PORT="$RTSP_PORT" STATUS_PORT="$STATUS_PORT" SETUP_TOKEN="$SETUP_TOKEN" ADMIN_PASS="$ADMIN_PASS" "$BACKEND_PY" - <<'PY'
import json, os, sys, urllib.request

base = os.environ["BASE"]
tmp = os.environ["TMP"]


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        method=method,
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


resp = call("POST", "/user", {
    "install": True,
    "setup_token": os.environ["SETUP_TOKEN"],
    "username": "admin",
    "password": os.environ["ADMIN_PASS"],
})
token = resp["data"]["token"]
values = {
    "network.public_ip": "127.0.0.1",
    "network.rtsp_port_start": int(os.environ["RTSP_PORT"]),
    "network.status_port_start": int(os.environ["STATUS_PORT"]),
    "ffserver.max_instances": 2,
    "ffserver.max_streams_per_instance": 4,
    "ffserver.max_readers_per_stream": 4,
    "ffserver.max_active_streams": 2,
    "ffserver.drain_timeout_seconds": 3,
    "storage.video_root": tmp + "/videos",
    "storage.min_free_gb": 0.0,
    "governance.mode": "observe",
    "governance.sample_interval_s": 2,
    "governance.sustain_s": 0,
    "scan.auto_enabled": True,
    "scan.on_startup": True,
    "scan.interval_seconds": 30,
    "scan.require_root_marker": True,
    "scan.missing_grace_seconds": 3600,
    "upload.enabled": True,
    "upload.max_file_size_gb": 20,
    "upload.session_retention_hours": 24,
}
call("PUT", "/settings", {"revision": 0, "values": values}, token)
call("POST", "/finish", {}, token)
print(token)
PY
)" || { tail -25 "$TMP/web.log" >&2 || true; fail "admin/settings setup API calls failed"; }
[ -n "$TOKEN" ] || fail "setup returned no token"

# Start the agent in its own session/process group (setsid) so cleanup can
# stop agent + scan_worker + engines as one group if graceful stop fails.
USED_SETSID=0
if command -v setsid >/dev/null 2>&1; then USED_SETSID=1; fi
if [ "$USED_SETSID" = "1" ]; then
  setsid env "${COMMON_ENV[@]}" "${MEDIA_ENV[@]}" "$BACKEND_PY" -m vms.agent >"$TMP/agent.log" 2>&1 &
else
  env "${COMMON_ENV[@]}" "${MEDIA_ENV[@]}" "$BACKEND_PY" -m vms.agent >"$TMP/agent.log" 2>&1 &
fi
AGENT=$!
disown "$AGENT" 2>/dev/null || true
if [ "$USED_SETSID" = "1" ]; then
  AGENT_PGID="$(ps -o pgid= -p "$AGENT" 2>/dev/null | tr -d ' ' || true)"
  case "$AGENT_PGID" in ''|*[!0-9]*) AGENT_PGID="" ;; esac
  if [ "$AGENT_PGID" = "$SELF_PGID" ]; then AGENT_PGID=""; fi
fi

ONLINE=0
for _ in $(seq 1 120); do
  sleep 0.5
  if curl -s "$BASE/ffservers" -H "Authorization: Bearer $TOKEN" | grep -q '"agent_online":true'; then ONLINE=1; break; fi
done
if [ "$ONLINE" != "1" ]; then
  print_service_logs
  fail "agent did not come online (see logs above)"
fi
say "agent online; waiting for initial auto scan"

AUTO_OK=0
for _ in $(seq 1 200); do
  sleep 0.5
  curl -s "$BASE/scans" -H "Authorization: Bearer $TOKEN" >"$TMP/scans.json"
  if "$BACKEND_PY" -c 'import json, sys; d=json.load(open(sys.argv[1])).get("data", []); sys.exit(0 if any(s.get("trigger")=="auto" and s.get("state") in ("success","failed") for s in d) else 1)' "$TMP/scans.json"; then
    AUTO_OK=1; break
  fi
done
"$BACKEND_PY" -c 'import json, sys; d=json.load(open(sys.argv[1])).get("data", []); print("scan rows:", [(s.get("id"), s.get("trigger"), s.get("state"), s.get("added_count"), (s.get("error") or "")[:80]) for s in d[:3]])' "$TMP/scans.json" 2>/dev/null || true
if [ "$AUTO_OK" != "1" ]; then
  print_service_logs
  fail "initial auto scan did not finish (see scan_worker log above)"
fi
say "auto scan done; running Playwright UI E2E"

UI_BASE_URL="$BASE" UI_ADMIN_PASSWORD="$ADMIN_PASS" UI_NEW_PASSWORD="$NEW_PASS" UI_VIEWER_PASSWORD="$VIEWER_PASS" \
  UI_UPLOAD_FILE="$TMP/upload-clip.mp4" UI_UPLOAD_NAME="upload-clip.mp4" UI_ARTIFACT_DIR="$ARTIFACT_DIR" \
  "$UI_PY" "$ROOT/tests/ui/ui_e2e.py" >"$TMP/ui.out" 2>&1
UI_EXIT=$?
cat "$TMP/ui.out"
echo "--- agent log tail ---"
tail -12 "$TMP/agent.log" 2>/dev/null || true
echo "--- scan_worker log tail ---"
tail -12 "$TMP/logs/scan_worker.log" 2>/dev/null || true
if [ "$UI_EXIT" != "0" ]; then
  echo "--- web log tail ---" >&2
  tail -20 "$TMP/web.log" >&2 || true
fi
if [ -d "$ARTIFACT_DIR" ]; then
  if [ -n "${UI_ARTIFACT_DIR:-}" ]; then
    say "screenshots kept in $ARTIFACT_DIR"
  else
    say "screenshots: $(find "$ARTIFACT_DIR" -maxdepth 1 -name '*.png' 2>/dev/null | sort | xargs -r -n1 basename | tr '\n' ' ')"
    say "set UI_ARTIFACT_DIR=/some/dir to keep screenshots after cleanup"
  fi
fi
exit "$UI_EXIT"
