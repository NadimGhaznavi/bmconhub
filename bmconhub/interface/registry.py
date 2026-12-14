"""Read Distribution metadata through the node's restricted Caddy socket."""
from http.client import HTTPConnection, HTTPException
import json
import re
import socket
from urllib.parse import urlsplit

from bmconhub.constants.DCatalog import DCatalog
from bmconhub.entity.publication import DIGEST, REPOSITORY, TAG


class RegistryError(Exception):
    pass


ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json", "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


class SocketConnection(HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=DCatalog.TIMEOUT)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class Registry:
    def __init__(self, socket_path=DCatalog.SOCKET):
        self.socket_path = socket_path

    def request(self, path, *, missing_ok=False):
        connection = SocketConnection(self.socket_path)
        try:
            connection.request("GET", path, headers={"Accept": ACCEPT})
            response = connection.getresponse()
            if missing_ok and response.status == 404:
                return None, response.headers
            if response.status != 200:
                raise RegistryError(f"Registry returned HTTP {response.status}")
            raw = response.read(DCatalog.MAX_RESPONSE + 1)
            if len(raw) > DCatalog.MAX_RESPONSE:
                raise RegistryError("Registry response too large")
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise RegistryError("Invalid registry response")
            return result, response.headers
        except (OSError, HTTPException, ValueError) as exc:
            raise RegistryError("Cannot read registry metadata") from exc
        finally:
            connection.close()

    def pages(self, path, key, pattern):
        target = f"{path}?n={DCatalog.PAGE_SIZE}"
        seen = set()
        values = set()
        while target:
            if target in seen:
                raise RegistryError("Repeated registry pagination link")
            seen.add(target)
            page, headers = self.request(target, missing_ok=(key == "tags"))
            if page is None:
                break
            items = page.get(key)
            if key == "tags" and key in page and items is None:
                items = []
            if not isinstance(items, list) or not all(isinstance(x, str) and pattern.fullmatch(x) for x in items):
                raise RegistryError("Invalid registry listing")
            values.update(items)
            link = headers.get("Link")
            if not link:
                break
            match = re.fullmatch(r'<([^>]+)>;\s*rel="?next"?', link.strip())
            if not match:
                raise RegistryError("Invalid pagination link")
            next_url = urlsplit(match[1])
            if next_url.path != path or not next_url.query:
                raise RegistryError("Unexpected pagination path")
            # Never connect to a host named in an upstream Link header.
            target = f"{path}?{next_url.query}"
        return sorted(values)

    def repositories(self):
        return self.pages("/v2/_catalog", "repositories", REPOSITORY)

    def tags(self, repository):
        return self.pages(f"/v2/{repository}/tags/list", "tags", TAG)

    def manifest(self, repository, reference):
        body, headers = self.request(f"/v2/{repository}/manifests/{reference}", missing_ok=True)
        if body is None:
            return None
        digest = headers.get("Docker-Content-Digest", "")
        if not DIGEST.fullmatch(digest):
            raise RegistryError("Missing or invalid manifest digest")
        if DIGEST.fullmatch(reference) and reference != digest:
            raise RegistryError("Digest-addressed manifest did not match its reference")
        config = body.get("config", {})
        children = body.get("manifests", [])
        if not isinstance(config, dict) or not isinstance(children, list) or not all(
            isinstance(child, dict) and isinstance(child.get("digest"), str)
            and DIGEST.fullmatch(child["digest"]) for child in children
        ):
            raise RegistryError("Invalid manifest descriptors")
        return digest, body

    def health(self):
        page, _ = self.request("/v2/_catalog?n=1")
        if not isinstance(page.get("repositories"), list):
            raise RegistryError("Catalog unavailable")
