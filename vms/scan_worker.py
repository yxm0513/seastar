"""Dedicated scan / upload-ingestion worker process.

Run by the agent as a child process so a hard-hanging filesystem call (for
example an unresponsive NFS mount) can be killed and restarted by the agent
watchdog without taking the reconciler down.  The worker is also runnable
directly for debugging:

    python -m vms.scan_worker
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading

from vms import utils


def main(argv=None):
    # --data-dir is informational (the env var is authoritative); the agent passes
    # it so the child's command line identifies its instance for ops/orphan checks.
    parser = argparse.ArgumentParser(description="SeaStar scan / upload-ingestion worker")
    parser.add_argument("--data-dir", default=os.environ.get("SEASTART_DATA_DIR", ""))
    parser.parse_args(argv)
    utils.setup_logging("scan_worker", stream=sys.stderr)
    log = logging.getLogger("seastar.scan_worker")
    stop = threading.Event()

    def _sig(signum, _frame):
        log.info("scan worker received signal %s; stopping", signum)
        stop.set()

    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)

    from vms import app
    from vms.scanner import ScannerWorker

    log.info("scan worker starting pid=%s", os.getpid())
    ScannerWorker(app, stop_event=stop).run()
    log.info("scan worker stopped pid=%s", os.getpid())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        logging.getLogger("seastar.scan_worker").exception("scan worker crashed")
        sys.exit(1)
