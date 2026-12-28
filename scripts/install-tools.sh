#!/usr/bin/env bash
# Download the pinned MediaMTX binary into .tools/mediamtx (checksum-verified).
# Usage: scripts/install-tools.sh [--force]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS_DIR="${SEASTART_TOOLS_DIR:-${ROOT}/.tools}"
VERSION="v1.22.1"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

say() { printf '[tools] %s\n' "$*" >&2; }
fail() { say "ERROR: $*"; exit 1; }

if [ -x "${TOOLS_DIR}/mediamtx" ] && [ "${FORCE}" != "1" ]; then
  say "MediaMTX already installed: ${TOOLS_DIR}/mediamtx ($(${TOOLS_DIR}/mediamtx --version 2>/dev/null | head -1 || true))"
else
  os="$(uname -s)"
  arch="$(uname -m)"
  case "${os}" in
    Darwin) platform="darwin" ;;
    Linux) platform="linux" ;;
    *) fail "unsupported OS: ${os} (supported: Linux, macOS)" ;;
  esac
  case "${arch}" in
    arm64|aarch64) asset_arch="arm64" ;;
    x86_64|amd64) asset_arch="amd64" ;;
    *) fail "unsupported architecture: ${arch}" ;;
  esac
  case "${platform}_${asset_arch}" in
    darwin_amd64) sum="f6b1df4e97b18c1e0ca1a76e4f687c2afcb78b4c49521680565b28262204ad51" ;;
    darwin_arm64) sum="eb73011e3fc8ad2e709bf962e7101417cfcf700d465125d55686bbe6a50e85ce" ;;
    linux_amd64) sum="654fefeaefacec7af6b439ab918cddef24189111a50a6df23ee29aa0c0c31d13" ;;
    linux_arm64) sum="8e87db9faa4f875a1edbae708cfc817ded30ea24a0a249a7f30ae46015d53bf7" ;;
  esac
  asset="mediamtx_${VERSION}_${platform}_${asset_arch}.tar.gz"
  url="https://github.com/bluenviron/mediamtx/releases/download/${VERSION}/${asset}"
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/seastart-tools.XXXXXX")"
  trap 'rm -rf "${tmp}"' EXIT

  command -v curl >/dev/null 2>&1 || fail "curl is required to download MediaMTX"
  mkdir -p "${TOOLS_DIR}"
  say "downloading ${asset} (${VERSION})"
  curl -fsSL --retry 3 --connect-timeout 15 -o "${tmp}/${asset}" "${url}" || fail "download failed: ${url}"

  if command -v sha256sum >/dev/null 2>&1; then
    actual="$(sha256sum "${tmp}/${asset}" | awk '{print $1}')"
  else
    actual="$(shasum -a 256 "${tmp}/${asset}" | awk '{print $1}')"
  fi
  [ "${actual}" = "${sum}" ] || fail "checksum mismatch for ${asset}: expected ${sum}, got ${actual}"
  tar -xzf "${tmp}/${asset}" -C "${tmp}" mediamtx || fail "could not extract mediaMTX archive"
  install -m 0755 "${tmp}/mediamtx" "${TOOLS_DIR}/mediamtx"
  say "installed ${TOOLS_DIR}/mediamtx (${VERSION})"
fi

missing=""
for tool in ffmpeg ffprobe; do
  command -v "${tool}" >/dev/null 2>&1 || missing="${missing} ${tool}"
done
if [ -n "${missing}" ]; then
  say "WARNING: missing external binaries:${missing}"
  case "$(uname -s)" in
    Darwin) say "Install with: brew install ffmpeg" ;;
    *) say "Install with your package manager, e.g.: sudo apt-get install -y ffmpeg" ;;
  esac
else
  say "ffmpeg/ffprobe found: $(command -v ffmpeg) / $(command -v ffprobe)"
fi
