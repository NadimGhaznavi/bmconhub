"""Metadata lives in MariaDB. Each request owns its TLS connection."""
from contextlib import closing
import os
from pathlib import Path

import pymysql
from pymysql.constants import CLIENT

from bmconhub.constants.DCatalog import DCatalog
from bmconhub.entity.publication import Publication


class TLSConnection(pymysql.connections.Connection):
    def _request_authentication(self):
        # PyMySQL 1.1 can otherwise fall back to a non-TLS handshake.
        if not self.ssl or not self.server_capabilities & CLIENT.SSL:
            raise pymysql.OperationalError("Catalog database must offer TLS")
        return super()._request_authentication()


class Metadata:
    def connect(self, settings=None):
        settings = os.environ if settings is None else settings
        if "DB_CREDENTIALS_DIR" in settings:
            directory = Path(settings["DB_CREDENTIALS_DIR"])
            if not directory.is_absolute():
                raise ValueError("DB_CREDENTIALS_DIR must be an absolute path")
            user = (directory / "username").read_text(encoding="utf-8")
            password = (directory / "password").read_text(encoding="utf-8")
            if not user or not password:
                raise ValueError("Incomplete catalog credential mount")
        else:
            # Existing manual deployments and the recorder use explicit settings.
            user, password = settings["DB_USER"], settings["DB_PASSWORD"]
        return TLSConnection(
            host=settings.get("DB_HOST", DCatalog.DB_HOST),
            port=int(settings.get("DB_PORT", 3306)), database=DCatalog.DATABASE,
            user=user, password=password,
            ssl_ca=settings.get("DB_CA", DCatalog.TLS_CA), ssl_verify_cert=True, ssl_verify_identity=True,
            connect_timeout=DCatalog.TIMEOUT, read_timeout=DCatalog.TIMEOUT, write_timeout=DCatalog.TIMEOUT,
            charset="utf8mb4",
        )

    def read(self, *, repository=None, lookup_digest=False):
        with closing(self.connect()) as db, db.cursor() as cur:
            clause = " WHERE repository=%s" if repository else ""
            args = (repository,) if repository else ()
            cur.execute("SELECT repository, description, owner, notes FROM catalog_image" + clause, args)
            images = {name: (description, owner, notes) for name, description, owner, notes in cur.fetchall()}
            if not repository and not lookup_digest:
                return images, {}
            cur.execute("SELECT repository, tag, digest, github_project, git_commit, runbook_path FROM catalog_release"
                        + clause, args)
            releases = {}
            for fields in cur.fetchall():
                publication = Publication(*fields)
                releases[publication.repository, publication.tag] = publication
            return images, releases

    def health(self):
        with closing(self.connect()) as db, db.cursor() as cur:
            cur.execute("SELECT 1 FROM catalog_image, catalog_release LIMIT 0")
