"""Project-owned Podman publication and explicit resource management."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

BMFORGE_COMPONENT = {"id": "bmforge.containerization", "spec_version": "0.2.0"}
ROOT = Path(__file__).resolve().parent.parent
REGISTRY = "registry.lab.osoyalce.com"
RUNBOOK = "docs/container.md"
CERTS = Path.home() / ".config/containers/certs.d" / REGISTRY
RECEIPTS = Path.home() / ".local/state/bmconhub/publications"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def recipe(root):
    cfg = json.loads((root / "container.json").read_text())
    require(set(cfg) == {"project", "repository", "platform", "test", "smoke", "config", "database"},
            "Use the documented container.json keys")
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", cfg["project"]),
            "Expected a GitHub owner/project")
    require(re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", cfg["repository"]),
            "Expected a lowercase image repository")
    require(cfg["platform"] in ("linux/amd64", "linux/arm64"), "Unsupported target platform")
    for key in ("test", "smoke"):
        require(isinstance(cfg[key], list) and cfg[key] and
                all(isinstance(x, str) and x for x in cfg[key]), f"Invalid {key} argument list")
    require(isinstance(cfg["config"], dict), "Expected a non-secret config object")
    db = cfg["database"]
    if db is not None:
        require(set(db) == {"name", "host", "account_host"} and
                re.fullmatch(r"[a-z][a-z0-9]{0,62}", db["name"]) and
                db["name"] not in {"mysql", "sys", "test"} and
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", db["host"]) and
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./%-]*", db["account_host"]),
                "Expected a dedicated database, server and account host")
    return cfg


def run(*args, cwd=None, capture=False, timeout=120):
    result = subprocess.run(args, cwd=cwd, text=True, check=True, timeout=timeout,
                            stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def checkout(project, tag, src):
    run("git", "clone", "--depth", "1", "--branch", tag, "--",
        f"https://github.com/{project}.git", src)
    commit = run("git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}", cwd=src, capture=True)
    require(run("git", "rev-parse", "HEAD", cwd=src, capture=True) == commit and
            not run("git", "status", "--porcelain", cwd=src, capture=True),
            "Checkout must be clean and match the release tag")
    for name in (RUNBOOK, "Containerfile", "container.json"):
        path = src / name
        require(path.is_file() and path.resolve() == path, f"Missing regular release file {name}")
    return commit


def registry_status(repo, tag):
    return run("curl", "-q", "-sS", "--max-time", "30", "--cacert", CERTS / "ca.crt",
               "--cert", CERTS / "client.cert", "--key", CERTS / "client.key",
               "-H", "Accept: application/vnd.oci.image.manifest.v1+json, "
               "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution."
               "manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json",
               "-I", "-o", "/dev/null", "-w", "%{http_code}",
               f"https://{REGISTRY}/v2/{repo}/manifests/{tag}", capture=True)


def publish(local, tag, recorder):
    require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag), "Invalid release tag")
    require(recorder and Path(recorder).is_absolute() and Path(recorder).is_file()
            and os.access(recorder, os.X_OK),
            "Set BMCONHUB_RECORDER to the absolute path of the executable record-publication")
    project, repo = local["project"], local["repository"]
    image = f"{REGISTRY}/{repo}:{tag}"
    receipt = RECEIPTS / repo / tag
    receipt.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (receipt / "publish.lock").open("a") as lock, tempfile.TemporaryDirectory() as work:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        src = Path(work) / "src"
        commit = checkout(project, tag, src)
        cfg = recipe(src)
        require((project, repo) == (cfg["project"], cfg["repository"]),
                "Release project or repository differs from local publication target")
        epoch = run("git", "show", "-s", "--format=%ct", commit, cwd=src, capture=True)
        inputs = f"{project}\n{commit}\n{cfg['platform']}\n{epoch}\n"
        saved, digest_file = receipt / "build-inputs", receipt / "digest"
        if saved.exists():
            require(saved.read_text() == inputs, "Release conflicts with saved build inputs")
        status = registry_status(repo, tag)
        if status == "404":
            require(not digest_file.exists(), "Registry tag missing despite an existing push receipt")
            # Keep test-generated files out of the image and the recorder's checkout.
            tests = Path(work) / "tests"
            shutil.copytree(src, tests, symlinks=True)
            run(*cfg["test"], cwd=tests, timeout=1800)
            iid = Path(work) / "image-id"
            run("podman", "build", "--iidfile", iid, "--format", "oci", "--platform", cfg["platform"],
                "--timestamp", epoch, "--label", f"org.opencontainers.image.source=https://github.com/{project}",
                "--label", f"org.opencontainers.image.version={tag}", "--label",
                f"org.opencontainers.image.revision={commit}", "-t", image, ".", cwd=src, timeout=1800)
            built = iid.read_text().strip()
            require(re.fullmatch(r"(sha256:)?[0-9a-f]{64}", built), "Invalid image ID")
            run("podman", "run", "--rm", "--read-only", "--network", "none", built, *cfg["smoke"])
            saved.write_text(inputs)
            (receipt / "podman-version.txt").write_text(run("podman", "version", capture=True) + "\n")
            require(registry_status(repo, tag) == "404", "Registry tag changed during build")
            run("podman", "push", "--cert-dir", CERTS, "--digestfile", digest_file,
                built, f"docker://{image}", timeout=1800)
        else:
            require(status == "200", f"Registry lookup failed with HTTP {status}")
            require(saved.is_file() and digest_file.is_file(),
                    "Existing tag has no matching receipt. Reconcile before retrying")
        digest = digest_file.read_text().strip()
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "Invalid push receipt")
        reference = f"{REGISTRY}/{repo}@{digest}"
        run("podman", "pull", "--cert-dir", CERTS, reference, timeout=900)
        # The BMConHub CLI checks the live tag digest before writing provenance.
        run(recorder, "--checkout", src, "--repository", repo, "--tag", tag,
            "--digest", digest, "--github-project", project, "--runbook", RUNBOOK)
        print(reference)


def sql(client, statement):
    # Keep SQL and all credentials out of the process argument list.
    return subprocess.run(client, input=statement + ";\n", text=True, check=True,
                          stdout=subprocess.PIPE, timeout=60).stdout.strip()


def database_plan(db, dba, identity, remove, creating_login=False):
    """Validate ownership before any change. Grant only after credential provisioning."""
    require(dba and dba.is_absolute() and dba.resolve() == dba and dba.is_file()
            and dba.stat().st_uid == os.geteuid() and dba.stat().st_mode & 0o777 == 0o600, "Supply a private, operator-owned --dba-file")
    client = ["mariadb", f"--defaults-file={dba.resolve()}", "--protocol=tcp",
              f"--host={db['host']}", "--ssl-verify-server-cert", "--batch", "--skip-column-names"]
    name, host = db["name"], db["account_host"]
    account = f"'{name}'@'{host}'"
    schema = sql(client, "SELECT DEFAULT_CHARACTER_SET_NAME, DEFAULT_COLLATION_NAME "
                 f"FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='{name}'")
    statements = []
    marker = f"`{name}`.bmforge_owner"
    if schema:
        actual = sql(client, f"SELECT HEX(owner_id) FROM {marker}")
        require(actual == identity.encode().hex().upper(), "Database ownership mismatch")
        if not remove:
            require(schema == "utf8mb4\tutf8mb4_unicode_ci", "Database collation mismatch")
    elif not remove:
        statements.extend([
            f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci",
            f"CREATE TABLE {marker} (owner_id VARBINARY(2048) NOT NULL) "
            "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci",
            f"INSERT INTO {marker} VALUES (UNHEX('{identity.encode().hex()}'))",
        ])
    criteria = f"User='{name}' AND Host='{host}'"
    grant = sql(client, f"SELECT 1 FROM mysql.db WHERE {criteria} AND Db='{name}'")
    require(schema or not grant, "Unowned database grants exist")
    if remove:
        if grant:
            statements.append(f"REVOKE ALL PRIVILEGES ON `{name}`.* FROM {account}")
        if schema:
            statements.append(f"DROP DATABASE `{name}`")
    else:
        require(creating_login or sql(client, f"SELECT 1 FROM mysql.user WHERE {criteria}") == "1",
                "Missing dedicated MariaDB login. Provision its credential first")
        statements.append(f"GRANT SELECT, INSERT, UPDATE, DELETE ON `{name}`.* TO {account}")
    return client, statements


def resources(cfg, action, dba_file, *, check, creating_login=False):
    remove = action == "uninstall"
    repo, db = cfg["repository"], cfg["database"]
    root = Path.home() / ".local/share/bmcontainers" / repo
    identity = json.dumps([cfg["project"], repo, db], sort_keys=True)
    marker = root / ".bmforge-owner"
    conf, data = root / "conf", root / "data"
    settings = conf / f"{repo}.json"
    require(root.resolve() == root and not root.is_symlink(), "Refusing redirected resource path")
    if dba_file:
        require(db, "Unexpected --dba-file for a filesystem-only project")
        require(not dba_file.absolute().is_relative_to(root)
                and not dba_file.resolve().is_relative_to(root),
                "Credentials must live outside the provisioned tree")
    if action == "upgrade":
        require(root.exists(), "No installation to upgrade")
    if root.exists():
        require(marker.is_file() and not marker.is_symlink() and marker.read_text() == identity,
                f"Unowned resource directory {root}")
        if remove:
            # A bind mount can share the parent device. Check mount points before rmtree.
            target = str(root).replace("\\", "\\134").replace(" ", "\\040")
            for line in Path("/proc/self/mountinfo").read_text().splitlines():
                mount = line.split()[4]
                require(mount != target and not mount.startswith(target + "/"),
                        f"Unmount resources before removal: {mount}")
        else:
            for path in (conf, data, settings):
                require(not path.is_symlink(), f"Refusing symlink {path}")
            require(all(not path.exists() or path.is_dir() for path in (conf, data)) and
                    (not settings.exists() or settings.is_file()), "Invalid configuration or data path")
    if db and action != "upgrade":
        client, statements = database_plan(db, dba_file, identity, remove, creating_login)
        print(f"Database {db['name']} on {db['host']} as {db['name']}@{db['account_host']}")
        for statement in statements:
            print("  ", statement.split(" VALUES")[0])
    print(f"{'Would ' if check else ''}{action} {root}", flush=True)
    if check or action == "upgrade":
        return
    if db:
        for statement in statements:
            sql(client, statement)
    if remove:
        if root.exists():
            shutil.rmtree(root)
        return
    if not root.exists():
        root.mkdir(parents=True, mode=0o700)
        marker.write_text(identity)
    root.chmod(0o700)
    for path in (conf, data):
        path.mkdir(mode=0o700, exist_ok=True)
        path.chmod(0o700)
    if not settings.exists():
        with settings.open("x") as stream:
            json.dump(cfg["config"], stream, indent=2)
            stream.write("\n")
    settings.chmod(0o600)


def main():
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    publisher = actions.add_parser("publish", help="Build and publish an existing GitHub release")
    publisher.add_argument("tag")
    action = actions.add_parser("provision", help="Prepare resources for an existing login")
    action.add_argument("--check", action="store_true", help="Read-only preflight")
    action.add_argument("--dba-file", type=Path, help="Private MariaDB client options")
    args = parser.parse_args()
    os.umask(0o077)
    cfg = recipe(ROOT)
    if args.action == "publish":
        publish(cfg, args.tag, os.getenv("BMCONHUB_RECORDER"))
    else:
        resources(cfg, args.action, args.dba_file, check=args.check)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Container operation failed: {error}")
