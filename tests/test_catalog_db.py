"""Optional real-MariaDB check against an operator-supplied disposable schema."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import unittest
from uuid import uuid4

from bmconhub.entity.publication import Publication
from bmconhub.interface.metadata import Metadata


@unittest.skipUnless(os.environ.get("BMCONHUB_TEST_CATALOG_DB") == "1", "requires a disposable TLS MariaDB")
class DatabaseFlow(unittest.TestCase):
    def test_record_retry_conflict_and_lookup(self):
        record = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/record-publication"))["record"]
        name = "test/" + uuid4().hex
        release = Publication(name, "v1", "sha256:" + "1"*64, "example/app", "a"*40, "docs/runbook.md")
        catalog = Metadata()
        with closing(catalog.connect()) as db:
            try:
                record(db, release)
                record(db, release)
                with self.assertRaisesRegex(ValueError, "not overwritten"):
                    record(db, Publication(name, "v1", "sha256:" + "2"*64, release.github_project,
                                           release.git_commit, release.runbook_path))
                catalog.health()
                self.assertEqual(catalog.read(repository=name)[1][name, "v1"], release)
            finally:
                with db.cursor() as cur:
                    cur.execute("DELETE FROM catalog_release WHERE repository=%s", (name,))
                db.commit()


def verify_incident_lookup(test, work, registry, primary_port, manifest_hash):
    """Sally's operator command → verified mTLS manifest → MariaDB → browser lookup."""
    from http.client import HTTPConnection
    import subprocess
    import threading
    from unittest.mock import patch
    from bmconhub.activity.catalog import Catalog
    from bmconhub.constants.DCatalog import DCatalog
    from bmconhub.server.catalog import Server

    script = Path(__file__).resolve().parents[1] / "scripts/record-publication"
    main = runpy.run_path(str(script))["main"]
    checkout = work / "checkout"
    checkout.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(checkout), *args], text=True).strip()

    git("init", "-q")
    git("remote", "add", "origin", "https://github.com/example/demo.git")
    (checkout / "BUILD.md").write_text("Fixture build runbook")
    git("add", "BUILD.md")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture")
    git("tag", "v1")
    certs = work / "publisher"
    certs.mkdir()
    for source, dest in [("ca.crt", "ca.crt"), ("sally.crt", "client.cert"), ("sally.key", "client.key")]:
        (certs / dest).symlink_to(work / source)
    digest = "sha256:" + manifest_hash
    args = [str(script), "--checkout", str(checkout), "--repository", "demo", "--tag", "v1",
            "--github-project", "example/demo", "--runbook", "BUILD.md", "--cert-dir", str(certs), "--digest"]
    # Exercise the recorder's provisioned file path rather than ambient DB credentials.
    from bmconhub.interface.publisher_credentials import PublisherStore
    writer_file = work / "publisher.json"
    PublisherStore(writer_file).create({k: os.environ[k] for k in ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_CA")})
    args[1:1] = ["--writer-file", str(writer_file)]
    with patch.object(DCatalog, "REGISTRY", f"localhost:{primary_port}"):
        with patch("sys.argv", args + ["sha256:" + "0"*64]), test.assertRaises(SystemExit):
            main()
        with patch("sys.argv", args + [digest]):
            main()
    try:
        with Server(("127.0.0.1", 0), Catalog(registry, Metadata()), "wintermute") as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with closing(HTTPConnection(*server.server_address, timeout=5)) as conn:
                    conn.request("GET", "/?q=" + digest)
                    response = conn.getresponse()
                    test.assertEqual(response.status, 200)
                    test.assertIn(f"https://github.com/example/demo/blob/{git('rev-parse', 'HEAD')}/BUILD.md",
                                  response.read().decode())
            finally:
                server.shutdown()
                thread.join()
    finally:
        with closing(Metadata().connect()) as db, db.cursor() as cur:
            cur.execute("DELETE FROM catalog_release WHERE repository='demo' AND tag='v1' AND digest=%s "
                        "AND git_commit=%s", (digest, git("rev-parse", "HEAD")))
            db.commit()
