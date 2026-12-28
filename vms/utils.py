"""Shared logging setup for the FastAPI dev entrypoint, agent and scan worker."""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from vms import config


def setup_logging(log_name=None, stream=None):
    """Configure root logging; optionally also write a rotating file under LOG_DIR."""
    config.ensure_dirs()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    sh = logging.StreamHandler(stream or sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)
    if log_name:
        try:
            fh = RotatingFileHandler(
                str(config.LOG_DIR / f"{log_name}.log"), maxBytes=5 * 1024 * 1024, backupCount=3
            )
            fh.setFormatter(fmt)
            root.addHandler(fh)
        except OSError:
            pass
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
