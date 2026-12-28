#!/usr/bin/env bash
# One-command local bootstrap: Python venv + dependencies, frontend build,
# MediaMTX binary. Safe to re-run.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

say() { printf '[setup] %s\n' "$*" >&2; }
fail() { printf '[setup] ERROR: %s\n' "$*" >&2; exit 1; }

PYTHON="${PYTHON:-python3}"
command -v "${PYTHON}" >/dev/null 2>&1 || fail "Python 3 not found"

if [ ! -x "${ROOT}/.venv/bin/python" ]; then
  say "creating virtual environment in .venv"
  "${PYTHON}" -m venv "${ROOT}/.venv" || fail "python3 -m venv failed"
fi
say "installing Python dependencies"
"${ROOT}/.venv/bin/python" -m pip install --disable-pip-version-check -r "${ROOT}/requirements-dev.txt"

command -v npm >/dev/null 2>&1 || fail "Node.js/npm not found (Node 22 LTS or 24 required)"
say "installing frontend dependencies (npm ci)"
(cd "${ROOT}/web" && npm ci --ignore-scripts --no-audit --no-fund)
say "building frontend (vite build)"
(cd "${ROOT}/web" && npm run build)

"${ROOT}/scripts/install-tools.sh"

cat >&2 <<'MSG'
[setup] Done.
[setup] Next steps:
  make dev          # development mode: web + agent on :3700 (local data/)
  make test         # test mode: fast pytest suite with isolated temp dirs
  make prod         # production mode on this host (gunicorn + agent)
  make docker-up    # production mode with Docker Compose
MSG
