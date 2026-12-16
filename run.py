"""Development entrypoint.  Production uses gunicorn run:app (same app object)."""
from __future__ import annotations

import logging
import os

from vms import app, config
from vms import utils


def start():
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    if debug:
        raise SystemExit("Refusing to run with debug=True; use gunicorn or FLASK_DEBUG=0")
    utils.setup_log(file=False)
    app.run(host=os.environ.get("SEASTART_BIND", "0.0.0.0"), port=config.BE_PORT, debug=False, threaded=True)


if __name__ == "__main__":
    start()
