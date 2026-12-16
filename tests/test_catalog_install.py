import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from bmconhub.interface.publisher_credentials import PublisherStore
from scripts import catalog_install as install
from scripts.catalog_database import Database, READER_GRANTS, WRITER_GRANTS, password_hash


class CatalogInstallation(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.tmp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.writer_file = self.tmp / "publisher.json"
        self.secret = {}
        self.cluster = Mock(context="lab", namespace="bmconhub")
        self.cluster.workload.return_value = None
        self.cluster.get.side_effect = lambda kind, name: self.secret.get((kind.lower(), name))
        self.cluster.create.side_effect = self.create
        self.db = Mock()
        self.db.inspect.return_value = None
        self.stack.enter_context(patch.object(install, "Cluster", return_value=self.cluster))
        self.admin = self.stack.enter_context(patch.object(install, "Database", return_value=self.db))
        self.gid = self.stack.enter_context(patch.object(install, "group_gid", return_value=1700100))
        self.args = ["--dba-user", "operator", "--reader-host", "10.1.0.0/255.255.255.0",
                     "--writer-host", "sally.lab.osoyalce.com", "--writer-file", str(self.writer_file),
                     "--ca", "/etc/ssl/certs/ca-certificates.crt"]
        self.release = ["--tag", "v1", "--digest", "sha256:" + "a"*64]

    def create(self, kind, name, **fields):
        if kind == "Secret":
            fields = {"data": {k: base64.b64encode(v.encode()).decode() for k,v in fields["stringData"].items()}}
        self.secret[kind.lower(), name] = {"kind": kind, **fields}

    def test_retry_reuses_secrets_and_checks_are_read_only(self):
        install.lifecycle("install", self.args + self.release + ["--check"])
        self.cluster.create.assert_not_called()
        self.db.sql.assert_not_called()
        self.assertFalse(self.writer_file.exists())
        self.db.ensure.side_effect = RuntimeError("interrupted after retaining credentials")
        with self.assertRaises(RuntimeError):
            install.lifecycle("install", self.args + ["--provision-only"])
        saved = self.writer_file.read_bytes()
        secret = self.secret["secret", install.SECRET]
        self.db.ensure.side_effect = None
        install.lifecycle("install", self.args + self.release)
        self.assertEqual(self.writer_file.read_bytes(), saved)
        self.assertIs(self.secret["secret", install.SECRET], secret)
        self.assertEqual(self.writer_file.stat().st_mode & 0o777, 0o600)
        self.db.verify_writer.assert_called_once()
        manifest, host = self.cluster.rollout.call_args.args
        self.assertIn("supplementalGroups: [1700100]", manifest)
        self.assertIn("runAsUser: 65532", manifest)
        self.assertIn('secretName: "bmconhub-metadata-reader"', manifest)
        self.assertIn("DB_CREDENTIALS_DIR", manifest)
        self.assertNotIn("secretKeyRef", manifest)
        self.assertNotIn(json.loads(saved)["DB_PASSWORD"], manifest)
        self.assertEqual(host, self.args[3])

    def test_gid_mismatch_aborts_before_provision(self):
        self.gid.side_effect = [1700100, 1700200]
        with self.assertRaisesRegex(ValueError, "GIDs"):
            install.lifecycle("install", self.args + self.release)
        self.admin.assert_not_called()
        self.cluster.create.assert_not_called()

    def test_credential_inspection_never_provisions(self):
        install.catalog_credentials(["status", *self.args])
        with self.assertRaisesRegex(ValueError, "ConfigMap missing"):
            install.catalog_credentials(["verify", *self.args])
        self.cluster.create.assert_not_called()
        self.cluster.require.assert_not_called()
        self.cluster.workload.assert_not_called()
        self.db.sql.assert_not_called()
        self.assertFalse(self.writer_file.exists())
        install.catalog_credentials(["provision", *self.args])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            install.catalog_credentials(["verify", *self.args])
        self.db.inspect.side_effect = lambda user, host, password, grants: {table: set() for table in grants}
        self.cluster.reset_mock()
        self.db.reset_mock()
        install.catalog_credentials(["verify", *self.args])
        self.db.verify_writer.assert_called_once()
        self.cluster.require.assert_not_called()
        self.cluster.create.assert_not_called()
        self.db.ensure.assert_not_called()

    def test_upgrade_and_uninstall_do_not_provision_or_read_secrets(self):
        self.cluster.get.side_effect = lambda kind, name: {"kind": "Namespace"} if kind == "namespace" else None
        self.cluster.workload.return_value = {"spec": {"template": {"metadata": {"annotations": {
            "bmconhub/group": "ipa-catalog", "bmconhub/db-host": "custom.db",
            "bmconhub/db-port": "3307", "bmconhub/reader-host": "wintermute",
            "bmconhub/reader-secret": "reader-b"}}}}}
        install.lifecycle("upgrade", self.release)
        manifest, host = self.cluster.rollout.call_args.args
        self.assertEqual(host, "wintermute")
        self.assertIn('secretName: "reader-b"', manifest)
        self.assertIn('"custom.db"', manifest)
        self.assertIn('"3307"', manifest)
        install.lifecycle("uninstall", [])
        self.assertEqual(self.cluster.run.call_count, 2)
        self.assertTrue(all(c.args[0] == "namespace" for c in self.cluster.get.call_args_list))
        self.admin.assert_not_called()
        self.cluster.create.assert_not_called()

    def test_explicit_vault_never_writes_publisher_file(self):
        contents = {}
        def ipa(operation, option, path):
            if operation == "vault-archive":
                contents["saved"] = path.read_bytes()
            else:
                path.write_bytes(contents.get("saved", b""))
        with patch.object(PublisherStore, "vault_command", side_effect=ipa):
            args = self.args[:6] + self.args[8:] + ["--writer-vault", "catalog-on-sally", "--provision-only"]
            install.lifecycle("install", args)
            saved = contents["saved"]
            install.lifecycle("install", args)
            self.assertEqual(contents["saved"], saved)
            self.assertFalse(self.writer_file.exists())

    def test_conflicting_trust_is_never_overwritten(self):
        self.secret["namespace", "bmconhub"] = {"kind": "Namespace"}
        self.secret["configmap", install.CA_MAP] = {"data": {"ca.crt": "a different CA"}}
        with self.assertRaisesRegex(ValueError, "ConfigMap differs"):
            install.lifecycle("install", self.args + self.release)
        self.db.sql.assert_not_called()
        self.cluster.create.assert_not_called()

    def test_socket_directory_rule_names_the_ipa_group(self):
        directory = self.tmp / "socket-dir"
        directory.mkdir(mode=0o700)
        rule = self.tmp / "tmpfiles.conf"
        # Exercise the isolated rule lifecycle without modifying host accounts.
        self.gid.return_value = directory.stat().st_gid or 1700100
        real_stat = directory.stat()
        expected_stat = os.stat_result((0o42750, real_stat.st_ino, real_stat.st_dev, 1, real_stat.st_uid,
                                        self.gid.return_value, 0, 0, 0, 0))
        original_stat = Path.stat
        def stat_for(path, *args, **kwargs):
            return expected_stat if path == directory else original_stat(path, *args, **kwargs)
        with patch.object(install, "TMPFILES", rule), patch.object(install, "SOCKET", directory/"socket"), \
             patch.object(os, "geteuid", return_value=0), patch.object(install, "command") as run, \
             patch.object(Path, "stat", stat_for):
            install.socket_group(["--check"])
            self.assertFalse(rule.exists())
            run.assert_not_called()
            install.socket_group([])
            self.assertIn("2750 caddy bmconhub-catalog-readers", rule.read_text())
            run.assert_called_once()
            rule.write_text("# managed elsewhere")
            with self.assertRaisesRegex(ValueError, "Unexpected existing"):
                install.socket_group([])


class RetainedCredentials(unittest.TestCase):
    def test_unsafe_file_and_store_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "writer")
            store = PublisherStore(path)
            path.write_text("not a credential")
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "private"):
                store.read()
            path.chmod(0o600)
            with self.assertRaisesRegex(ValueError, "Invalid"):
                store.read()
            link = Path(tmp, "link")
            link.symlink_to(path)
            with self.assertRaisesRegex(ValueError, "private"):
                PublisherStore(link).read()

    def test_ticket_path_uses_no_dba_file_and_rejects_native_login(self):
        with patch("scripts.catalog_database.command", side_effect=["", "gssapi"]) as run:
            db = Database("db.example", 3306, Path("/ca"), None, "operator")
            self.assertIn("--no-defaults", db.admin)
            self.assertIn("--ssl-verify-server-cert", db.transport)
            self.assertEqual(run.call_args_list[0].args[0], ["klist", "-s"])
        with patch("scripts.catalog_database.command", side_effect=["", "mysql_native_password"]):
            with self.assertRaisesRegex(ValueError, "not mapped"):
                Database("db.example", 3306, Path("/ca"), None, "operator")

    def test_existing_account_drift_is_not_repaired(self):
        db = Database.__new__(Database)
        row = "mysql_native_password\t" + password_hash("original") + "\tANY\n"
        db.sql = Mock(return_value=row)
        for password in (None, "not-original"):
            with self.assertRaises(ValueError):
                db.ensure("reader", "node", password, READER_GRANTS)
        db.sql.side_effect = [row, "GRANT ALL PRIVILEGES ON `bmconhub`.* TO `reader`@`node`"]
        with self.assertRaisesRegex(ValueError, "Unexpected grants"):
            db.ensure("reader", "node", "original", READER_GRANTS)
        self.assertFalse(any("ALTER USER" in c.args[0] or "CREATE USER" in c.args[0] for c in db.sql.call_args_list))


@unittest.skipUnless(os.environ.get("BMCONHUB_TEST_PROVISION_DBA"), "requires dedicated disposable DBA fixture")
class RealProvisioning(unittest.TestCase):
    def test_native_accounts_login_grants_and_retry(self):
        db = Database(os.environ["DB_HOST"], int(os.environ["DB_PORT"]), Path(os.environ["DB_CA"]),
                      Path(os.environ["BMCONHUB_TEST_PROVISION_DBA"]), None)
        host = "127.0.0.1"
        for user, grants in (("bm_fixture_writer", WRITER_GRANTS), ("bm_fixture_reader", READER_GRANTS)):
            self.assertIsNone(db.inspect(user, host, None, grants))
            self.addCleanup(db.sql, f"DROP USER IF EXISTS '{user}'@'{host}';")
            db.ensure(user, host, "fixture-secret", grants)
            db.ensure(user, host, "fixture-secret", grants)
            self.assertFalse(any(db.inspect(user, host, "fixture-secret", grants).values()))
            with self.assertRaisesRegex(ValueError, "differs"):
                db.ensure(user, host, "mismatch", grants)
            db.verify_writer(user, host, "fixture-secret")

    def test_sally_provisions_schema_separate_accounts_and_named_maintainer(self):
        # Real SQL and publisher login; replace only the remote cluster boundary.
        from types import SimpleNamespace
        db = Database(os.environ["DB_HOST"], int(os.environ["DB_PORT"]), Path(os.environ["DB_CA"]),
                      Path(os.environ["BMCONHUB_TEST_PROVISION_DBA"]), None)
        with tempfile.TemporaryDirectory() as tmp:
            store = PublisherStore(Path(tmp, "writer.json"))
            host = "127.0.0.1"
            args = SimpleNamespace(db_host=os.environ["DB_HOST"], db_port=int(os.environ["DB_PORT"]),
                                   ca=os.environ["DB_CA"], reader_user="bm_test_pod", reader_host=host,
                                   reader_secret="test-reader", writer_user="bm_test_sally", writer_host=host,
                                   maintainer=[("bm_test_editor", host)], check=False)
            db.sql(f"CREATE USER 'bm_test_editor'@'{host}' REQUIRE SSL")
            for user in ("bm_test_editor", args.reader_user, args.writer_user):
                self.addCleanup(db.sql, f"DROP USER IF EXISTS '{user}'@'{host}'")
            objects = {}
            cluster = Mock(namespace="bmconhub")
            def create(kind, name, **fields):
                if kind == "Secret":
                    objects[name] = {"data": {k: base64.b64encode(v.encode()).decode()
                                              for k, v in fields["stringData"].items()}}
            cluster.create.side_effect = create
            cluster.get.side_effect = lambda kind, name: objects.get(name)
            install.provision(args, cluster, db, store, False)
            credential = store.read()
            install.provision(args, cluster, db, store, True)
            self.assertEqual(store.read(), credential)
            self.assertEqual(cluster.create.call_count, 2)  # namespace and reader Secret only once
            for user, grants, password in (
                    (args.reader_user, READER_GRANTS, install.reader_password(objects[args.reader_secret], args.reader_user)),
                    (args.writer_user, WRITER_GRANTS, credential["DB_PASSWORD"])):
                self.assertFalse(any(db.inspect(user, host, password, grants).values()))
            self.assertIn("catalog_image", db.sql(f"SHOW GRANTS FOR 'bm_test_editor'@'{host}'"))
