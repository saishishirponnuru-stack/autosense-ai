"""Serve one loopback instance without taking over an occupied port."""

import errno
import socket
import sys

import uvicorn

from ..config import load_settings
from ..errors import AutoSenseError
from .app import create_app


def main() -> None:
    try:
        port = load_settings("offline").port
    except AutoSenseError as exc:
        sys.exit(f"{exc.code}: {exc.message}")
    host = "127.0.0.1"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind((host, port))
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) in (10013, 10048):
                sys.exit(
                    f"Cannot bind {host}:{port}. The port may already be in use or reserved. "
                    f"If AutoSense AI is already running, open http://{host}:{port}/. "
                    "Otherwise set AUTOSENSE_PORT to an unused port and restart. No process was stopped."
                )
            sys.exit(f"Could not bind the local listener (OS error {exc.errno}).")
        config = uvicorn.Config(
            create_app(port),
            host=host,
            port=port,
            workers=1,
            proxy_headers=False,
            access_log=False,
            server_header=False,
        )
        print(f"AutoSense AI: http://{host}:{port}/", file=sys.stderr, flush=True)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
