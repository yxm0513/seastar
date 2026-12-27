#!/bin/sh
# SeaStar publisher admission gate.
# Usage: publisher_gate.sh SLOTS_DIR FFMPEG_BIN [ffmpeg args...]
# Reads SLOTS_DIR/max (number of concurrent publishers allowed), acquires one
# flock slot, then execs ffmpeg with the lock fd held.  If all slots are busy,
# exits 75 so MediaMTX rejects the waiting reader instead of spawning another
# publisher (each FFmpeg publisher costs ~40MB RSS).
set -u
SLOTS_DIR="$1"
shift
[ -d "$SLOTS_DIR" ] || mkdir -p "$SLOTS_DIR" 2>/dev/null || true
MAX=$(cat "$SLOTS_DIR/max" 2>/dev/null || echo 1)
case "$MAX" in ''|*[!0-9]*) MAX=1 ;; esac
[ "$MAX" -ge 1 ] || MAX=1
if command -v flock >/dev/null 2>&1; then
  i=0
  while [ "$i" -lt "$MAX" ]; do
    exec 9>"$SLOTS_DIR/slot-$i.lock"
    if flock -n 9; then
      exec "$@"
    fi
    exec 9>&-
    i=$((i + 1))
  done
else
  # macOS has no flock(1); use fcntl.flock(2) via Python and keep the inherited
  # fd open across exec so the lock is held for the publisher's lifetime.
  PY="${PYTHON:-python3}"
  i=0
  while [ "$i" -lt "$MAX" ]; do
    "$PY" -c '
import fcntl, os, shutil, sys
lock, prog, *args = sys.argv[1:]
fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(75)
os.set_inheritable(fd, True)
if "/" not in prog:
    prog = shutil.which(prog) or prog
os.execv(prog, [prog] + args)
' "$SLOTS_DIR/slot-$i.lock" "$@"
    rc=$?
    [ "$rc" -ne 75 ] && exit "$rc"
    i=$((i + 1))
  done
fi
echo "publisher slots exhausted ($MAX active)" >&2
exit 75
