"""BMConHub read-only catalog HTTP entry point."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
from pathlib import Path
import signal
from urllib.parse import parse_qs, urlsplit

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from bmconhub.activity.catalog import Catalog
from bmconhub.constants.DBMConHub import DBMConHub
from bmconhub.constants.DCatalog import DCatalog
from bmconhub.constants.DText import DText
from bmconhub.interface.Localizer import Localizer
from bmconhub.interface.metadata import Metadata
from bmconhub.interface.registry import Registry

BMFORGE_COMPONENT = {"id": "bmforge.http-server", "spec_version": "0.5.1"}
PACKAGE = Path(__file__).resolve().parents[1]
ASSETS = {
    "/catalog.css": ("text/css; charset=utf-8", PACKAGE / "server/catalog.css"),
    "/copy.js": ("text/javascript; charset=utf-8", PACKAGE / "server/copy.js"),
    "/logo.png": ("image/png", PACKAGE.parent / "pages/images/bmconhub-logo.png"),
}


class Handler(BaseHTTPRequestHandler):
    timeout = DCatalog.TIMEOUT

    def reply(self, status, mime, data):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/health":
            report = self.server.catalog.health()
            self.reply(200 if report["status"] == "ok" else 503, "application/json", json.dumps(report).encode())
        elif url.path in ASSETS:
            mime, path = ASSETS[url.path]
            self.reply(200, mime, path.read_bytes())
        elif url.path == "/":
            params = parse_qs(url.query)
            query = params.get("q", [""])[0].strip()
            selected = params.get("repo", [""])[0]
            loc = self.server.localizer
            locale = loc.select(explicit=params.get("lang", [None])[0],
                                accept_language=self.headers.get("Accept-Language", ""))
            view = self.server.catalog.browse(query, selected)
            html = self.server.template.render(
                **view, query=query, selected=selected, node=self.server.node, registry=DCatalog.REGISTRY,
                locale=locale, languages=loc.languages, text=DText, t=lambda k, **v: loc.text(k, locale=locale, **v),
            )
            status = 503 if view["registry_error"] else 404 if view["missing"] else 200
            self.reply(status, "text/html; charset=utf-8", html.encode())
        else:
            self.send_error(404)

    do_HEAD = do_GET


class Server(ThreadingHTTPServer):
    def __init__(self, address, catalog, node):
        self.catalog = catalog
        self.node = node
        self.localizer = Localizer(PACKAGE / "locales")
        env = Environment(loader=FileSystemLoader(PACKAGE / "server/templates"), undefined=StrictUndefined,
                          autoescape=select_autoescape(["html"]))
        self.template = env.get_template("catalog.html")
        super().__init__(address, Handler)


def main():
    _, host, port = next(row for row in DBMConHub.CMDB_NETWORK if row[0] == "catalog")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=IPv4Address, default=host)
    parser.add_argument("--port", type=int, default=port)
    parser.add_argument("--registry-socket", default=DCatalog.SOCKET)
    parser.add_argument("--node", default="localhost")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")

    def stop(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    catalog = Catalog(Registry(args.registry_socket), Metadata())
    with Server((str(args.host), args.port), catalog, args.node) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
