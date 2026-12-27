import logging
import os
from vms import utils, config, app, init_db

debug = os.environ.get('STREAMIFY_DEBUG', '0') == '1'
test = False


def start():
    logging.info("Streamify starting on port %s (media: %s)", config.be_port, config.smb)
    app.run(host="0.0.0.0", port=config.be_port, debug=debug, threaded=True)


if __name__ == "__main__":
    utils.setup_log(file=False)
    if test:
        init_db()
    else:
        start()
