#!/usr/bin/env bash
# One-command Docker quickstart: generate .env, detect LAN IP, start SeaStar.
#
#   ./scripts/quickstart.sh
#
# Uses the prebuilt GHCR image; falls back to a local build when the image is
# unavailable (e.g. offline or before the first release).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

say() { printf '[quickstart] %s\n' "$*" >&2; }
fail() { printf '[quickstart] ERROR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "Docker not found; install Docker Desktop or Docker Engine."
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 not found; upgrade Docker."
docker info >/dev/null 2>&1 || fail "Docker daemon is not running; start Docker Desktop or the docker service."

detect_ip() {
  local ip=""
  if command -v ipconfig >/dev/null 2>&1; then
    ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
  fi
  if [ -z "${ip}" ] && command -v hostname >/dev/null 2>&1; then
    ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
  fi
  if [ -z "${ip}" ] && command -v ip >/dev/null 2>&1; then
    ip="$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}' | head -1)"
  fi
  printf '%s' "${ip:-127.0.0.1}"
}

mkdir -p "${ROOT}/videos"

if [ ! -f .env ]; then
  say "creating .env from .env.example"
  cp .env.example .env
  ip="$(detect_ip)"
  awk -v ip="${ip}" '/^SEASTAR_PUBLIC_IP=/ { print "SEASTAR_PUBLIC_IP=" ip; next } { print }' .env > .env.tmp
  mv .env.tmp .env
  say "detected SEASTAR_PUBLIC_IP=${ip}"
fi

if ! docker compose pull 2>/dev/null; then
  say "prebuilt image unavailable; building locally from source"
  docker compose build
fi

say "starting SeaStar"
docker compose up -d

PORT="$(awk -F= '/^SEASTAR_BE_PORT=/ {print $2}' .env | tail -1)"
PORT="${PORT:-3700}"
PUBLIC_IP="$(awk -F= '/^SEASTAR_PUBLIC_IP=/ {print $2}' .env | tail -1)"
PUBLIC_IP="${PUBLIC_IP:-127.0.0.1}"

say "waiting for /healthz"
ready=0
for _ in $(seq 1 60); do
  if docker compose exec -T seastar python -c \
      "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('SEASTAR_BE_PORT','3700')+'/healthz', timeout=2)" \
      >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done

if [ "${ready}" != "1" ]; then
  fail "healthcheck did not pass; inspect 'docker compose logs seastar'"
fi

TOKEN="$(docker compose exec -T seastar cat /data/setup_token.txt 2>/dev/null | tr -d '\r\n' || true)"

cat <<MSG

SeaStar is running.

  Console:     http://${PUBLIC_IP}:${PORT}
  RTSP:        rtsp://${PUBLIC_IP}:9100/<id>
  Video folder: ${ROOT}/videos  (drop files here, then scan)
MSG
if [ -n "${TOKEN}" ]; then
  cat <<MSG
  Setup token: ${TOKEN}
MSG
else
  cat <<MSG
  Setup token: docker compose logs seastar | grep -i 'setup token'
MSG
fi
cat <<MSG

  Logs:        docker compose logs -f seastar
  Stop:        docker compose down

MSG
