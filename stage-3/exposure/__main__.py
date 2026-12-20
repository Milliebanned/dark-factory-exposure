"""Start the service: PORT to listen on, DATA_DIR for the database."""

import os
import signal
import sys

from . import limits
from .server import Server
from .service import Service


def main():
    limits.cap_memory()
    directory = os.environ.get("DATA_DIR", "/data")
    os.makedirs(directory, exist_ok=True)
    service = Service(os.path.join(directory, "exposure.db"))
    server = Server(("0.0.0.0", int(os.environ.get("PORT", "8080"))), service)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    server.serve_forever()


if __name__ == "__main__":
    main()
