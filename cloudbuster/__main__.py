"""Startet Grower-Cloudbuster und öffnet die Einrichtung im Browser."""
from __future__ import annotations

import argparse
import logging
import secrets
import socket
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from . import __version__
from .hub import Hub
from .server import build
from .store import Store, default_folder


def my_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))           # es wird nichts gesendet, nur die eigene Adresse bestimmt
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main() -> None:
    p = argparse.ArgumentParser(prog="grower-cloudbuster", description="Grow-Geräte ohne Cloud steuern")
    p.add_argument("--port", type=int, default=4200)
    p.add_argument("--lan", action="store_true", help="auch für Handy und andere Geräte im Heimnetz öffnen (mit Zugangscode)")
    p.add_argument("--data", type=Path, help="Ordner für Einstellungen und Verlauf")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(asctime)s %(name)s %(message)s")
    store = Store(a.data or default_folder())
    if not store.config["code"]:
        store.config["code"] = secrets.token_hex(5)
        store.save()
    print(f"Grower-Cloudbuster {__version__}\n  Hier am Rechner:  http://localhost:{a.port}")
    if not a.lan:
        print(f"  Zugangscode für Fernzugriff: {store.config['code']}")
    if a.lan:
        print(f"  Im Heimnetz:      http://{my_address()}:{a.port}\n  Zugangscode:      {store.config['code']}")
    print("  Beenden:          Strg + C", flush=True)

    async def app():
        application = build(Hub(store))
        if not a.no_browser:
            async def show(_app):
                webbrowser.open(f"http://localhost:{a.port}")
            application.on_startup.append(show)
        return application
    try:
        web.run_app(app(), host=None if a.lan else ["127.0.0.1", "::1"], port=a.port, print=None, access_log=None)
    except OSError as e:
        sys.exit(f"Port {a.port} ist belegt. Anderer Port: grower-cloudbuster --port 4201\n({e})")


if __name__ == "__main__":
    main()
