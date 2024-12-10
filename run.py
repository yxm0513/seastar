import logging
from vms import utils, config, app, init_db

debug = True
test = False

def start():
    logging.info("vms started.")
    app.run(host="0.0.0.0", port=config.be_port, debug=debug)


if __name__ == "__main__":
    utils.setup_log(file=False)
    if test:
        init_db()
    else:
        start()
