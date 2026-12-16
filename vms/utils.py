"""Small shared utilities (logging setup, time helpers)."""
from __future__ import annotations

import logging
import sys
import time


def setup_log(file=False):
    """Configure root logging for local/dev runs.

    Gunicorn/agent setups configure their own logging; this helper is only used
    by run.py and ad-hoc scripts. Avoid module-global debug levels on import.
    """
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(logging.INFO if not file else logging.DEBUG)
        return
    formatter = logging.Formatter("%(asctime)-15s %(levelname)s %(name)s: %(message)s")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def now():
    return time.time()
