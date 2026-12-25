import json
import socketserver
import tempfile
import threading
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import Mock

from pymysql import OperationalError

from bmconhub.activity.catalog import Catalog
from bmconhub.constants.DText import DText
from bmconhub.entity.publication import Publication
from bmconhub.interface.registry import Registry
from bmconhub.server.catalog import PACKAGE, Server

TOP = "sha256:" + "1" * 64
PLATFORM = "sha256:" + "2" * 64
CONFIG = "sha256:" + "3" * 64
OLD = "sha256:" + "4" * 64
REPO = "lab/widget"
PUB = Publication(REPO, "v2", TOP, "example/widget", "a" * 40, "docs/build.md")


class PublicationTests(unittest.TestCase):
    def test_full_git_ids_in_runbook_links(self):
        for length in (40, 64):
            commit = "01ab" * (length // 4)
            entry = Publication(REPO, "v2", TOP, "example/widget", commit, "docs/build.md")
            self.assertEqual(entry.runbook_url, f"https://github.com/example/widget/blob/{commit}/docs/build.md")

    def test_reject_incomplete_or_invalid_ids(self):
        for commit in ["0" * n for n in (0, 12, 39, 41, 63, 65)] + ["A" * 64, "a" * 63 + "z"]:
            with self.subTest(commit=commit), self.assertRaises(ValueError):
                Publication(REPO, "v2", TOP, "example/widget", commit, "docs/build.md")


class Distribution(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.paths.append(self.path)
        status, data, headers = self.server.routes.get(self.path, (404, {}, {}))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, *args):
        pass


class CatalogFlow(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        path = str(tmp / "registry.sock")
        upstream = self.stack.enter_context(socketserver.UnixStreamServer(path, Distribution))
        upstream.paths = []
        self.routes = upstream.routes = {
            "/v2/_catalog?n=1": (200, {"repositories": [REPO]}, {}),
            "/v2/_catalog?n=100": (200, {"repositories": [REPO]}, {"Link": '</v2/_catalog?last=widget>; rel="next"'}),
            "/v2/_catalog?last=widget": (200, {"repositories": ["unrecorded"]}, {}),
            f"/v2/{REPO}/tags/list?n=100": (200, {"tags": ["v2"]}, {"Link": f'</v2/{REPO}/tags/list?last=v2>; rel="next"'}),
            f"/v2/{REPO}/tags/list?last=v2": (200, {"tags": ["v3"]}, {}),
            "/v2/unrecorded/tags/list?n=100": (200, {"tags": None}, {}),
            f"/v2/{REPO}/manifests/v2": (200, {"manifests": [{"digest": PLATFORM}]}, {"Docker-Content-Digest": TOP}),
            f"/v2/{REPO}/manifests/{PLATFORM}": (200, {"config": {"digest": CONFIG}}, {"Docker-Content-Digest": PLATFORM}),
        }
        self.routes[f"/v2/{REPO}/manifests/v3"] = self.routes[f"/v2/{REPO}/manifests/v2"]
        self.start(upstream)
        self.metadata = Mock()
        self.metadata.read.return_value = ({REPO: ("utility <script>", "ops", "notes")}, {(REPO, "v2"): PUB})
        catalog = Catalog(Registry(path), self.metadata)
        self.server = self.stack.enter_context(Server(("127.0.0.1", 0), catalog, "wintermute"))
        self.start(self.server)

    def start(self, server):
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
        thread.start()
        self.stack.callback(thread.join)
        self.stack.callback(server.shutdown)

    def request(self, path, method="GET"):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conn.request(method, path)
            response = conn.getresponse()
            return response.status, response.read().decode()
        finally:
            conn.close()

    def test_registry_is_authority_and_values_are_escaped(self):
        status, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("unrecorded", body)
        self.assertIn("utility &lt;script&gt;", body)
        self.assertNotIn("unrecorded", self.request("/?q=utility")[1])
        body = self.request("/?repo=lab/widget")[1]
        self.assertIn(PUB.runbook_url, body)
        self.assertIn("Provenance not recorded", body)
        self.assertIn("podman pull", body)
        self.assertEqual(self.request("/?repo=absent")[0], 404)

    def test_k3s_incident_by_index_platform_and_config(self):
        for digest in (TOP, PLATFORM, CONFIG):
            for prefix in ("", "registry.lab.osoyalce.com/lab/widget@", "containerd://",
                           "docker-pullable://registry.lab.osoyalce.com/lab/widget@"):
                with self.subTest(digest=digest, prefix=prefix):
                    status, body = self.request("/?q=" + prefix + digest)
                    self.assertEqual(status, 200)
                    self.assertIn(PUB.runbook_url, body)
                    self.assertIn(TOP, body)

    def test_moved_tag_and_historical_digest(self):
        changed = Publication(REPO, "v2", OLD, PUB.github_project, PUB.git_commit, PUB.runbook_path)
        self.metadata.read.return_value = ({}, {(REPO, "v2"): changed})
        body = self.request("/?repo=lab/widget")[1]
        self.assertIn("Tag digest differs", body)
        self.assertNotIn(changed.runbook_url, body)
        body = self.request("/?q=" + OLD)[1]
        self.assertIn("not verified in this registry view", body)
        self.assertIn(changed.runbook_url, body)

    def test_failures_and_recovery(self):
        self.metadata.read.side_effect = self.metadata.health.side_effect = OperationalError("private detail")
        status, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("unrecorded", body)
        self.assertIn("Metadata unavailable", body)
        self.assertNotIn("private detail", body)
        self.assertEqual(self.request("/health")[0], 503)
        self.metadata.health.side_effect = None
        self.assertEqual(self.request("/health")[0], 200)
        self.routes["/v2/_catalog?n=100"] = (403, {}, {})
        status, body = self.request("/")
        self.assertEqual(status, 503)
        self.assertNotIn("No matching images", body)

    def test_http_contract(self):
        self.assertEqual(self.request("/", "HEAD"), (200, ""))
        self.assertEqual(self.request("/", "POST")[0], 501)
        self.assertEqual(self.request("/../schema.sql")[0], 404)
        self.assertEqual(self.request("/catalog.css")[0], 200)
        self.assertEqual(set(json.loads((PACKAGE/"locales/en.json").read_text())), set(DText))
        self.assertIn('lang="en"', self.request("/?lang=fr")[1])
