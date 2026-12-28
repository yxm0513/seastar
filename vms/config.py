"""Runtime base configuration for SeaStar.

Only bootstrap/path/secret settings live here. User-facing behavior (ports,
limits, thresholds, storage root, ...) lives in the typed settings service
(vms.settings) and is stored in the database so it can be changed at runtime.

Environment variables
---------------------
SEASTART_DATA_DIR          base data directory (default: <repo>/data)
SEASTART_DB_PATH           SQLite path (default: <data>/db/seastart.db)
SEASTART_VIDEO_ROOT        default video root used by the settings schema
SEASTART_JWT_SECRET        JWT signing secret (else file in data dir)
SEASTART_SETUP_TOKEN       one-time setup token (else generated file)
SEASTART_TOKEN_HOURS       access token lifetime, default 8
SEASTART_BE_PORT / be_port backend web port, default 3700
SEASTART_MEDIAMTX_BIN      MediaMTX binary, default "mediamtx"
SEASTART_FFMPEG_BIN        ffmpeg binary, default "ffmpeg"
SEASTART_FFPROBE_BIN       ffprobe binary, default "ffprobe"
SEASTART_SCAN_STALL_TIMEOUT  seconds without scan/ingest progress before the agent
                            kills and restarts the scan worker (default 600; 0 disables)
"""
from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SEASTART_DATA_DIR", str(BASE_DIR / "data"))).expanduser().resolve()
DB_PATH = Path(os.environ.get("SEASTART_DB_PATH", str(DATA_DIR / "db" / "seastart.db"))).expanduser().resolve()
ENGINE_CONF_DIR = Path(os.environ.get("SEASTART_ENGINE_CONF_DIR", str(DATA_DIR / "engines"))).expanduser().resolve()
LOG_DIR = Path(os.environ.get("SEASTART_LOG_DIR", str(DATA_DIR / "logs"))).expanduser().resolve()
THUMBNAIL_DIR = Path(os.environ.get("SEASTART_THUMBNAIL_DIR", str(DATA_DIR / "thumbnail"))).expanduser().resolve()
TRASH_DIR_NAME = "deleted"
DEFAULT_VIDEO_ROOT = os.environ.get("SEASTART_VIDEO_ROOT", "/smb")
DEFAULT_PUBLIC_IP = os.environ.get("SEASTART_PUBLIC_IP", "127.0.0.1")
BE_PORT = int(os.environ.get("SEASTART_BE_PORT", os.environ.get("be_port", "3700")))
FE_PORT = int(os.environ.get("SEASTART_FE_PORT", os.environ.get("fe_port", "8000")))

# Deployment mode: development | test | production. This only records the
# runtime intent for logs/diagnostics; behaviour differences come from the
# launcher (scripts/dev.sh, scripts/prod.sh, Docker, pytest fixture).
_ENV_ALIASES = {
    "dev": "development", "develop": "development", "development": "development",
    "test": "test", "testing": "test",
    "prod": "production", "production": "production",
}


def env_mode():
    raw = os.environ.get("SEASTART_ENV", "development").strip().lower()
    if not raw:
        return "development"
    mode = _ENV_ALIASES.get(raw)
    if mode is None:
        log.warning("unknown SEASTART_ENV=%r; falling back to development", raw)
        return "development"
    return mode


APP_ENV = env_mode()
IS_PRODUCTION = APP_ENV == "production"

def scan_stall_timeout():
    """Seconds a scan/ingest worker may go without progress before it is killed."""
    try:
        value = float(os.environ.get("SEASTART_SCAN_STALL_TIMEOUT", "600"))
    except (TypeError, ValueError):
        value = 600.0
    return max(0.0, value)


AVAILABLE_VIDEO_FORMATS = [
    "mp4", "avi", "ts", "mkv", "flv", "mov", "264", "m4v", "webm", "mpg", "mpeg",
]
# kept as a legacy alias for code that still imports config.smb
smb = DEFAULT_VIDEO_ROOT

SETUP_TOKEN_FILE = DATA_DIR / "setup_token.txt"
JWT_SECRET_FILE = DATA_DIR / ".jwt_secret"


def ensure_dirs() -> None:
    for path in (DATA_DIR, DB_PATH.parent, ENGINE_CONF_DIR, LOG_DIR, THUMBNAIL_DIR):
        path.mkdir(parents=True, exist_ok=True)


def _write_secret_file(path: Path, value: str) -> None:
    """Write a secret with mode 0600, never clobbering a non-empty file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        try:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(value)
        except FileExistsError:
            stored = path.read_text(encoding="utf-8").strip()
            if stored:
                return
            # empty/corrupt file (e.g. interrupted write): replace it
            fd = os.open(str(path), os.O_WRONLY | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(value)
        try:
            os.chmod(str(path), 0o600)
        except OSError:
            pass
    except OSError as exc:  # pragma: no cover - unusual read-only data dirs
        log.warning("could not persist secret %s: %s", path, exc)


def _read_or_create_secret(path: Path, env_name: str, nbytes: int = 32, prefix: str = "") -> str:
    value = os.environ.get(env_name)
    if value:
        return value.strip()
    try:
        if path.exists():
            stored = path.read_text(encoding="utf-8").strip()
            if stored:
                return stored
    except OSError:
        pass
    value = prefix + secrets.token_urlsafe(nbytes)
    _write_secret_file(path, value)
    return value


def get_jwt_secret() -> str:
    return _read_or_create_secret(JWT_SECRET_FILE, "SEASTART_JWT_SECRET", nbytes=32)


def get_setup_token() -> str:
    """Return the one-time setup token.

    Prefer env var; otherwise read or create data/setup_token.txt (mode 0600).
    The token is only required while no user exists.
    """
    env_value = os.environ.get("SEASTART_SETUP_TOKEN")
    if env_value:
        return env_value.strip()
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if SETUP_TOKEN_FILE.exists():
            stored = SETUP_TOKEN_FILE.read_text(encoding="utf-8").strip()
            if stored:
                return stored
        token = secrets.token_urlsafe(12)
        _write_secret_file(SETUP_TOKEN_FILE, token)
        # another process may have won the race; return what is on disk
        stored = SETUP_TOKEN_FILE.read_text(encoding="utf-8").strip()
        return stored or token
    except OSError as exc:  # pragma: no cover
        log.warning("could not persist setup token: %s", exc)
        return ""


def jwt_token_hours() -> float:
    try:
        return float(os.environ.get("SEASTART_TOKEN_HOURS", "8"))
    except ValueError:
        return 8.0


def mediamtx_bin() -> str:
    return os.environ.get("SEASTART_MEDIAMTX_BIN", "mediamtx")


def ffmpeg_bin() -> str:
    return os.environ.get("SEASTART_FFMPEG_BIN", "ffmpeg")


def ffprobe_bin() -> str:
    return os.environ.get("SEASTART_FFPROBE_BIN", "ffprobe")


def cors_origins() -> list:
    raw = os.environ.get("SEASTART_CORS_ORIGINS", "").strip()
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]
