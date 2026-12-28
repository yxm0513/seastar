"""Development entrypoint.  Production uses gunicorn run:app (same app object)."""
from __future__ import annotations

import os

import uvicorn

from vms import app, config
from vms import utils


def start():
    if os.environ.get("SEASTART_DEBUG") == "1":
        raise SystemExit("Refusing to run with debug=True; use gunicorn or SEASTART_DEBUG=0")
    utils.setup_log(file=False)
    uvicorn.run(
        app,
        host=os.environ.get("SEASTART_BIND", "0.0.0.0"),
        port=config.BE_PORT,
        log_level="info",
        access_log=True,
    )


if __name__ == "__main__":
    start()
