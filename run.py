"""Development entrypoint.  Production uses gunicorn run:app (same app object)."""
from __future__ import annotations

import os

import uvicorn

from vms import app, config, utils


def start():
    utils.setup_logging()
    uvicorn.run(
        app,
        host=os.environ.get("SEASTART_BIND", "0.0.0.0"),
        port=config.BE_PORT,
        log_level="info",
        access_log=True,
    )


if __name__ == "__main__":
    start()
