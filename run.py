import logging
from vms import utils
from vms import config
from vms import app

debug = True

def start():
    logging.info("vms started.")
    app.run(host="0.0.0.0", port=config.be_port, debug=debug)


if __name__ == "__main__":
    utils.setup_log(file=False)
    start()
