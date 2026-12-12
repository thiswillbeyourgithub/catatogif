# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru"]
# ///
"""Serve ``site/`` locally the way the VPS caddy does.

Same Content-Security-Policy, security headers and cache policy as production
(``app_config.security_headers`` and ``app_config.cache_control``, the functions the
Caddy snippet is generated from), so a script or style the CSP would block in
production is blocked here too. ``/app-config.js`` is answered with analytics off
instead of a 404, so the pages load as they do once deployed.

Usage::

    uv run scripts/dev_server.py            # http://127.0.0.1:8000/
    uv run scripts/dev_server.py --port 8080 --host 0.0.0.0   # reachable from a phone

``scripts/tour_walk.py`` imports ``make_server`` to run the same server in a thread.

Written by Claude Code (Opus 5.5).
"""
import functools
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import click
from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_config import cache_control, security_headers  # noqa: E402

SITE_DIR = Path(__file__).resolve().parent.parent / "site"
APP_CONFIG = b"// Served by scripts/dev_server.py: analytics off.\nwindow.__APP_CONFIG__ = {};\n"


class Handler(SimpleHTTPRequestHandler):
    """Static files of ``site/`` plus the production headers."""

    def end_headers(self) -> None:
        for name, value in security_headers("").items():
            self.send_header(name, value)
        self.send_header("Cache-Control", cache_control(self.path.split("?", 1)[0]))
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802 (http.server's naming)
        if self.path.split("?", 1)[0] != "/app-config.js":
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript; charset=utf-8")
        self.send_header("Content-Length", str(len(APP_CONFIG)))
        self.end_headers()
        self.wfile.write(APP_CONFIG)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 (http.server's signature)
        logger.debug(f"{self.address_string()} {format % args}")


def make_server(host: str = "127.0.0.1", port: int = 8000, site_dir: Path = SITE_DIR) -> ThreadingHTTPServer:
    """
    A server for ``site_dir``, not yet started (``serve_forever``).

    Parameters
    ----------
    host : str
        Interface to listen on.
    port : int
        Port, 0 for any free one (read it back from ``server.server_address``).
    site_dir : Path
        Directory served at ``/``.
    """
    return ThreadingHTTPServer((host, port), functools.partial(Handler, directory=str(site_dir)))


@click.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="0.0.0.0 to reach it from another device.")
@click.option("--port", default=8000, show_default=True, type=int)
def main(host: str, port: int) -> None:
    """Serve site/ with the production headers until Ctrl-C."""
    server = make_server(host=host, port=port)
    logger.info(f"Serving {SITE_DIR} on http://{host}:{server.server_address[1]}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
