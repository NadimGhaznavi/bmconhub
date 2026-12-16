"""Catalog lifecycle, invoked by the BMConHub install/upgrade/uninstall wrappers."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import tempfile

from bmconhub.constants.DCatalog import DCatalog
from bmconhub.entity.publication import DIGEST, TAG
from bmconhub.interface.publisher_credentials import DEFAULT_FILE, PublisherStore
from scripts.catalog_database import Database, READER_GRANTS, WRITER_GRANTS, account, command

ROOT = Path(__file__).resolve().parents[1]
APP = "bmconhub-catalog"
NODES = ("wintermute", "neuromancer")
GROUP = "bmconhub-catalog-readers"
SECRET = "bmconhub-metadata-reader"
CA_MAP = "bmconhub-ca"
DB_HOST = DCatalog.DB_HOST
TMPFILES = Path("/etc/tmpfiles.d/bmconhub-catalog.conf")
SOCKET = Path(DCatalog.SOCKET)


def dns_label(value):
    if len(value) > 63 or not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", value):
        raise ValueError("Invalid Kubernetes name")
    return value


def group_gid(group, node=None):
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,63}", group):
        raise ValueError("Invalid POSIX group name")
    prefix = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", node] if node else []
    record = command([*prefix, "getent", "group", group], label=f"Resolve group {group} on {node or 'this host'}")
    fields = record.strip().split(":")
    if len(fields) != 4 or fields[0] != group or not fields[2].isdigit() or not 0 < int(fields[2]) < 2**32-1:
        raise ValueError(f"Expected a named, non-root POSIX group: {group}")
    return int(fields[2])


def socket_group(argv):
    parser = argparse.ArgumentParser(description="Configure the existing Caddy inventory socket group on this registry host.")
    parser.add_argument("--group", default=GROUP)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    gid = group_gid(args.group)
    print(f"{socket.gethostname()}: {SOCKET.parent} group {args.group} ({gid})")
    line = f"d {SOCKET.parent} 2750 caddy {args.group} -\n"
    if TMPFILES.is_symlink() or TMPFILES.exists() and not re.fullmatch(
            rf"d {SOCKET.parent} 2750 caddy [a-zA-Z0-9_-]+ -\n?", TMPFILES.read_text()):
        raise ValueError(f"Unexpected existing tmpfiles rule: {TMPFILES}")
    if SOCKET.parent.is_symlink() or SOCKET.is_symlink() or SOCKET.exists() and not SOCKET.is_socket():
        raise ValueError("Unexpected inventory socket path")
    if not shutil.which("systemd-tmpfiles"):
        raise ValueError("systemd-tmpfiles is required on registry hosts")
    if args.check:
        return
    if os.geteuid() != 0:
        raise ValueError("Configuring the local Caddy directory requires root")
    with tempfile.NamedTemporaryFile(dir=TMPFILES.parent, mode="w", delete=False) as tmp:
        tmp.write(line)
        os.fchmod(tmp.fileno(), 0o644)
    try:
        os.replace(tmp.name, TMPFILES)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    command(["systemd-tmpfiles", "--create", str(TMPFILES)], label="Create group-owned inventory directory")
    mode = SOCKET.parent.stat()
    if mode.st_gid != gid or stat.S_IMODE(mode.st_mode) != 0o2750:
        raise ValueError("Inventory directory ownership or mode differs from the tmpfiles rule")
    if SOCKET.exists():
        os.chown(SOCKET, -1, gid)
        SOCKET.chmod(0o660)


class Cluster:
    def __init__(self, context, namespace):
        self.context = context or command(["kubectl", "config", "current-context"], label="Select K3s context").strip()
        self.namespace = dns_label(namespace)
        self.cli = ["kubectl", "--context", self.context, "--namespace", self.namespace]

    def run(self, *args, data=None, label="K3s operation"):
        return command([*self.cli, *args], data=data, label=label, timeout=195)

    def get(self, kind, name):
        result = self.run("get", kind, name, "--ignore-not-found", "-o", "json", label=f"Inspect {kind}/{name}")
        return json.loads(result) if result.strip() else None

    def require(self, verb, resource, *options):
        self.run("auth", "can-i", verb, resource, *options, "--quiet",
                 label=f"Check K3s permission: {verb} {resource} in {self.namespace}")

    def create(self, kind, name, **fields):
        obj = dict(apiVersion="v1", kind=kind, metadata={"name": name}, **fields)
        self.run("create", "-f", "-", data=json.dumps(obj), label=f"Create {kind}/{name}")

    def workload(self, kind):
        obj = self.get(kind, APP)
        if obj:
            selector = obj["spec"]["selector"]
            if kind == "deployment":
                selector = selector["matchLabels"]
            if selector != {"app": APP}:
                raise ValueError(f"Refusing to change unrelated {kind}/{APP}")
        return obj

    def rollout(self, manifest, reader_host):
        self.run("apply", "-f", "-", data=manifest, label="Apply catalog Deployment and Service")
        self.run("rollout", "status", "deployment/" + APP, "--timeout=180s", label="Catalog rollout")
        # Authenticate from the real pod egress, not Sally, and exercise both read grants.
        probe = """from contextlib import closing
import sys, urllib.request
from bmconhub.interface.metadata import Metadata
with closing(Metadata().connect()) as db, db.cursor() as cur:
    cur.execute("SELECT CURRENT_USER(), SUBSTRING_INDEX(USER(), '@', 1)")
    effective, username = cur.fetchone()
    if effective != username + '@' + sys.argv[1]:
        sys.exit(1)
    cur.execute('SELECT repository FROM catalog_image LIMIT 0')
    cur.execute('SELECT digest FROM catalog_release LIMIT 0')
urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=15).close()
"""
        self.run("exec", "deployment/" + APP, "--", "python", "-c", probe, reader_host,
                 label="Catalog pod reader login, both table grants and registry health")


def reader_password(secret, username):
    if secret is None:
        return None
    try:
        values = secret["data"]
        user = base64.b64decode(values["username"], validate=True).decode()
        password = base64.b64decode(values["password"], validate=True).decode()
    except (KeyError, ValueError):
        raise ValueError("Reader Secret has invalid credential fields; not replacing it") from None
    if user != username or not password:
        raise ValueError("Reader Secret does not match the requested account; not replacing it")
    return password


def provision(args, cluster, db, store, has_namespace, *, credential_action=None):
    reader = reader_password(cluster.get("secret", args.reader_secret) if has_namespace else None, args.reader_user)
    saved = store.read()
    writer_settings = dict(DB_HOST=args.db_host, DB_PORT=str(args.db_port), DB_USER=args.writer_user, DB_CA=str(args.ca))
    if saved and any(saved[key] != val for key, val in writer_settings.items()):
        raise ValueError("Publisher credential belongs to different settings; not replacing it")
    writer = saved["DB_PASSWORD"] if saved else None
    reader_missing = db.inspect(args.reader_user, args.reader_host, reader, READER_GRANTS)
    writer_missing = db.inspect(args.writer_user, args.writer_host, writer, WRITER_GRANTS)
    if credential_action in ("status", "verify"):
        ready = True
        for role, retained, missing in (("reader", reader, reader_missing), ("publisher", writer, writer_missing)):
            matches = bool(retained) and missing is not None and not any(missing.values())
            print(f"{role}: {'credential and grants match' if matches else 'incomplete'}")
            ready = ready and matches
        if credential_action == "verify":
            if not ready:
                raise ValueError("Catalog credential delivery or SQL grants are incomplete")
            db.verify_writer(args.writer_user, args.writer_host, writer)
        return
    for user, host in args.maintainer:
        if not db.sql(f"SELECT 1 FROM mysql.user WHERE User='{user}' AND Host='{host}';").strip():
            raise ValueError(f"Named maintainer {user}@{host} is not an existing MariaDB identity")

    if not has_namespace:
        cluster.require("create", "namespaces")
    if reader is None:
        cluster.require("create", "secrets")
    if args.check:
        for role, credential, missing in (("reader", reader, reader_missing), ("publisher", writer, writer_missing)):
            print(f"{role}: {'reuse' if credential else 'generate'} credential; "
                  + ("create SQL login" if missing is None else
                     "complete scoped grants" if any(missing.values()) else "SQL login and grants match"))
        if writer and writer_missing is not None and not any(writer_missing.values()):
            db.verify_writer(args.writer_user, args.writer_host, writer)
        print("Provisioning preflight passed; no credentials, grants or cluster resources changed.")
        return
    if not has_namespace:
        cluster.create("Namespace", cluster.namespace)
    if reader is None:
        reader = secrets.token_hex(32)
        cluster.create("Secret", args.reader_secret, type="Opaque",
                       stringData={"username": args.reader_user, "password": reader})
    if writer is None:
        writer = secrets.token_hex(32)
        store.create(dict(writer_settings, DB_PASSWORD=writer))
        if store.read() != dict(writer_settings, DB_PASSWORD=writer):
            raise ValueError("Publisher credential was not retained; database unchanged")
    db.sql((ROOT / "deploy/catalog/schema.sql").read_text())
    db.ensure(args.reader_user, args.reader_host, reader, READER_GRANTS)
    db.ensure(args.writer_user, args.writer_host, writer, WRITER_GRANTS)
    for user, host in args.maintainer:
        db.sql("SET SESSION sql_mode=CONCAT_WS(',', NULLIF(@@sql_mode,''), 'NO_AUTO_CREATE_USER');\n"
               f"GRANT SELECT, INSERT, UPDATE ON bmconhub.catalog_image TO {account(user, host, scoped=False)};")
    db.verify_writer(args.writer_user, args.writer_host, writer)


def arguments(action, argv):
    parser = argparse.ArgumentParser(prog=f"scripts/{action}.sh catalog", description=__doc__)
    parser.add_argument("--context", help="K3s context (default: current context)")
    parser.add_argument("--namespace", default="bmconhub")
    parser.add_argument("--check", action="store_true")
    if action != "uninstall":
        parser.add_argument("--group", help="FreeIPA POSIX reader group")
        parser.add_argument("--tag")
        parser.add_argument("--digest")
    if action == "install":
        parser.add_argument("--provision-only", action="store_true", help="Prepare credentials before first publication")
        parser.add_argument("--db-host", default=DB_HOST)
        parser.add_argument("--db-port", default=3306, type=int)
        parser.add_argument("--ca", default=Path(DCatalog.TLS_CA), type=Path)
        admin = parser.add_mutually_exclusive_group(required=True)
        admin.add_argument("--dba-file", type=Path, help="Private MariaDB client option file")
        admin.add_argument("--dba-user", help="MariaDB login mapped to the operator's Kerberos ticket")
        parser.add_argument("--reader-user", default="bmconhub_reader")
        parser.add_argument("--reader-secret", default=SECRET)
        parser.add_argument("--reader-host", required=True, help="MariaDB account host matching pod egress")
        parser.add_argument("--writer-host", required=True, help="MariaDB account host matching Sally")
        parser.add_argument("--writer-user", default="bmconhub_publisher")
        backend = parser.add_mutually_exclusive_group()
        backend.add_argument("--writer-file", type=Path, default=DEFAULT_FILE)
        backend.add_argument("--writer-vault", help="Existing private FreeIPA user vault on Sally")
        parser.add_argument("--maintainer", action="append", default=[], metavar="USER@HOST")
    args = parser.parse_args(argv)
    if action != "uninstall" and not getattr(args, "provision_only", False):
        if not TAG.fullmatch(args.tag or "") or not DIGEST.fullmatch(args.digest or ""):
            parser.error("supply the released --tag and verified sha256 --digest")
    return args


def catalog_credentials(argv):
    parser = argparse.ArgumentParser(prog="scripts/credentials.sh catalog",
                                     description="Inspect or provision the catalog's separate reader and publisher.")
    parser.add_argument("operation", choices=("status", "verify", "provision"))
    operation = parser.parse_args(argv[:1]).operation
    lifecycle("install", ["--provision-only", *argv[1:]], credential_action=operation)


def lifecycle(action, argv, *, credential_action=None):
    args = arguments(action, argv)
    cluster = Cluster(args.context, args.namespace)
    print(f"Catalog {action}: context={cluster.context} namespace={cluster.namespace}")
    # Normal upgrades and removals need only namespaced workload access.
    has_namespace = action != "install" or bool(cluster.get("namespace", cluster.namespace))
    inspect_workload = has_namespace and not getattr(args, "provision_only", False)
    deployed = cluster.workload("deployment") if inspect_workload else None
    service = cluster.workload("service") if inspect_workload else None
    if action == "uninstall":
        for kind, obj in (("deployments.apps", deployed), ("services", service)):
            if obj:
                cluster.require("delete", f"{kind}/{APP}")
        if not args.check:
            for kind, obj in (("deployment", deployed), ("service", service)):
                if obj:
                    cluster.run("delete", kind, APP)
        print("Uninstall scope: catalog workload and Service only; retain credentials, namespace and database.")
        return
    annotations = (deployed or {}).get("spec", {}).get("template", {}).get("metadata", {}).get("annotations", {})
    group = args.group or annotations.get("bmconhub/group", GROUP)
    if not getattr(args, "provision_only", False):
        print(f"Image={DCatalog.REGISTRY}/bmconhub:{args.tag}@{args.digest}")
        for kind, obj in (("deployments.apps", deployed), ("services", service)):
            if obj:
                cluster.require("patch", f"{kind}/{APP}")
            else:
                cluster.require("create", kind)
        cluster.require("create", "pods", "--subresource=exec")
        gids = {node: group_gid(group, node) for node in NODES}
        if len(set(gids.values())) != 1:
            raise ValueError(f"Reader group GIDs do not agree: {gids}")
        gid = gids[NODES[0]]
        print(f"Socket group={group} gid={gid} on {' and '.join(NODES)}")
    if action == "install":
        account(args.reader_user, args.reader_host)
        account(args.writer_user, args.writer_host)
        if args.reader_user == args.writer_user:
            raise ValueError("Reader and publisher must be separate accounts")
        args.maintainer = [entry.rsplit("@", 1) for entry in args.maintainer]
        for entry in args.maintainer:
            if len(entry) != 2 or entry[0] in (args.reader_user, args.writer_user):
                raise ValueError("Maintainers must be separate named USER@HOST accounts")
            account(*entry, scoped=False)
        dns_label(args.reader_secret)
        if not re.fullmatch(r"[A-Za-z0-9.:-]+", args.db_host) or not 1 <= args.db_port <= 65535:
            raise ValueError("Invalid database endpoint")
        args.ca = args.ca.absolute()
        ca = args.ca.read_text()
        if "PRIVATE KEY" in ca:
            raise ValueError("CA bundle must not contain a private key")
        ssl.create_default_context(cadata=ca)
        print(f"Database={args.db_host}:{args.db_port}/bmconhub CA={args.ca}; "
              f"reader={args.reader_user}@{args.reader_host}, publisher={args.writer_user}@{args.writer_host}")
        store = PublisherStore(args.writer_file, args.writer_vault)
        if not args.writer_vault and store.path.resolve().is_relative_to(ROOT):
            raise ValueError("Publisher credentials must be outside the checkout")
        config = cluster.get("configmap", CA_MAP) if has_namespace else None
        if config and config.get("data", {}).get("ca.crt") != ca:
            raise ValueError("Existing CA ConfigMap differs; reconcile trust explicitly")
        inspecting = credential_action in ("status", "verify")
        if inspecting and not config:
            print("Catalog CA delivery: missing")
            if credential_action == "verify":
                raise ValueError("Catalog CA ConfigMap missing")
        elif not config:
            cluster.require("create", "configmaps")
        db = Database(args.db_host, args.db_port, args.ca, args.dba_file, args.dba_user)
        with store.provisioning_lock():
            provision(args, cluster, db, store, has_namespace, credential_action=credential_action)
        if inspecting:
            return
        if not args.check and not config:
            cluster.create("ConfigMap", CA_MAP, data={"ca.crt": ca})
        if args.provision_only:
            return
        reader_host, reader_secret, db_host, db_port = args.reader_host, args.reader_secret, args.db_host, args.db_port
    else:
        if not deployed or not annotations.get("bmconhub/reader-host"):
            raise ValueError("No provisioned catalog Deployment: use install catalog to adopt a manual installation")
        reader_host = annotations["bmconhub/reader-host"]
        reader_secret = annotations["bmconhub/reader-secret"]
        db_host, db_port = annotations["bmconhub/db-host"], annotations["bmconhub/db-port"]
        print(f"Retain database={db_host}:{db_port}/bmconhub and CA ConfigMap={CA_MAP}; no DBA access")
    # JSON scalars are valid YAML. Do not interpolate retained annotation values as YAML syntax.
    values = {"GROUP": group, "SOCKET_GID": gid, "DB_HOST": db_host, "DB_PORT": str(db_port),
              "READER_SECRET": reader_secret, "READER_HOST": reader_host}
    manifest = (ROOT / "deploy/catalog/k3s.yaml.in").read_text()
    for key, value in values.items():
        manifest = manifest.replace("@" + key + "@", json.dumps(value))
    manifest = manifest.replace("@RELEASE_TAG@", args.tag).replace("@MANIFEST_DIGEST@", args.digest)
    if not args.check:
        cluster.rollout(manifest, reader_host)
        print(f"Catalog {args.tag} verified through the running pod.")
