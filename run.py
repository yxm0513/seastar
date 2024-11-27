import logging
from app import utils
from app import config
from app import app

debug = True


def start():
    logging.info("app started.")
    app.run(host="0.0.0.0", port=config.be_port, debug=debug)


if __name__ == "__main__":
    utils.setup_log(file=False)
    start()
