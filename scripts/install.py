#!/usr/bin/env python3
"""Install the BMConHub registry backend; shared Caddy and K3s configuration stays operator-owned."""

import argparse
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile


BMFORGE_COMPONENT = {"id": "bmforge.installation", "spec_version": "0.2.0"}

PROJECT_NAME = "BMConHub"
COPY_TREES = ("deploy/caddy", "deploy/distribution", "deploy/k3s", "deploy/quadlet")
COPY_FILES = ("bmconhub/constants/DBMConHub.py", "scripts/sync-registry")
DISK = Path("/exports/disk1")
UNIT = Path("/etc/containers/systemd/bmconhub-registry.container")
SERVICE = "bmconhub-registry.service"
CONFIG = "conf/registry.yml"
GENERATOR_PATHS = tuple(Path(folder, 'podman-system-generator') for folder in (
    '/usr/lib/systemd/system-generators', '/usr/local/lib/systemd/system-generators',
    '/etc/systemd/system-generators', '/run/systemd/system-generators', '/lib/systemd/system-generators'))
ROLE_FILE = "conf/installation.json"
GENERATED = "quadlet/bmconhub-registry.container"
ROLES = ("primary", "replica")
MANIFEST = ".installation-manifest.json"
VERSION_MARKER = ".deployment-version"


def relative_path(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("Managed paths must be strings")
    path = PurePosixPath(name)
    if not name or path.is_absolute() or '..' in path.parts or path.as_posix() != name or name == '.':
        raise ValueError(f"Invalid managed path: {name}")
    if name in (MANIFEST, VERSION_MARKER):
        raise ValueError(f"Reserved bookkeeping path: {name}")
    return name


def reject_symlinks(path: Path) -> None:
    for candidate in (path, *path.parents):
        if candidate.is_symlink():
            raise ValueError(f"Refusing a symbolic link in deployment path: {candidate}")


class Installation:
    def __init__(self, checkout: Path, *, destination: Path | None = None,
                 run=None) -> None:
        self.checkout = checkout.resolve()
        self.run = run or subprocess.run
        self.version_file = f"{PROJECT_NAME.lower()}/constants/D{PROJECT_NAME}.py"
        spec = importlib.util.spec_from_file_location('cmdb_checker', self.checkout / 'scripts/check-cmdb.py')
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)
        self.metadata = checker.validate((self.checkout / self.version_file).read_text(),
                                         PROJECT_NAME, self.version_file)
        self.destination = Path(destination if destination is not None else self.metadata['BASE_DIR']).absolute()
        reject_symlinks(self.destination)
        if (self.checkout.is_relative_to(self.destination)
                or self.destination.is_relative_to(self.checkout)):
            raise ValueError("Run deployment from a separate checkout outside the installation")

    def installed_files(self) -> list[str] | None:
        manifest = self.destination / MANIFEST
        reject_symlinks(manifest)
        if not manifest.exists():
            if self.destination.exists():
                raise ValueError("Installation directory exists without an ownership manifest; inspect it before proceeding")
            return None
        data = json.loads(manifest.read_text())
        if (not isinstance(data, dict) or data.get('project') != PROJECT_NAME
                or not isinstance(data.get('files'), list)):
            raise ValueError("Installation ownership manifest does not match this project")
        names = [relative_path(name) for name in data['files']]
        if (len(names) != len(set(names))
                or self.version_file not in names and not (not names and data.get('removed') is True)):
            raise ValueError("Installation ownership manifest has invalid files")
        for name in [*names, VERSION_MARKER]:
            path = self.destination / name
            reject_symlinks(path)
            if path.exists() and not path.is_file():
                raise ValueError(f"Managed file is no longer a regular file: {path}")
        return names

    def source_files(self) -> list[str]:
        names = {relative_path(name) for name in COPY_FILES}
        for name in COPY_TREES:
            folder = self.checkout / relative_path(name)
            reject_symlinks(folder)
            if not folder.is_dir():
                raise ValueError(f"Missing source directory: {name}")
            for path in folder.rglob('*'):
                if '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
                    continue
                reject_symlinks(path)
                if path.is_file():
                    names.add(relative_path(path.relative_to(self.checkout).as_posix()))
        if self.version_file not in names:
            raise ValueError("Deployment must include readable CMDB constants")
        for name in names:
            source = self.checkout / name
            reject_symlinks(source)
            if not source.is_file():
                raise ValueError(f"Missing source file: {name}")
            target = self.destination / name
            reject_symlinks(target)
            if target.exists() and not target.is_file():
                raise ValueError(f"Managed file target is not a regular file: {target}")
        return sorted(names)

    def atomic_write(self, path: Path, content: bytes, mode: int = 0o644) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        for directory in (path.parent, *path.parent.parents):
            if directory == self.destination.parent:
                break
            directory.chmod(0o755)
        descriptor, name = tempfile.mkstemp(prefix='.bmforge-install-', dir=path.parent)
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(content)
                os.fchmod(stream.fileno(), mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def remove_files(self, names: list[str]) -> None:
        for name in names:
            path = self.destination / name
            path.unlink(missing_ok=True)
            for directory in path.parents:
                if directory == self.destination:
                    break
                try:
                    directory.rmdir()
                except OSError:
                    break

    def apply(self, action: str, role: str | None, *, check: bool = False) -> None:
        previous = self.installed_files()
        if action == 'uninstall' and not previous:
            print("No managed installation.")
            return
        if action == 'upgrade' and not previous:
            raise ValueError("No installation to upgrade")
        role_path = self.destination / ROLE_FILE
        generated = self.destination / GENERATED
        reject_symlinks(role_path)
        reject_symlinks(self.destination / CONFIG)
        reject_symlinks(generated)
        reject_symlinks(UNIT.parent)
        if previous and role_path.exists():
            saved = json.loads(role_path.read_text())['role']
            if role and role != saved:
                raise ValueError("Uninstall before changing roles")
            role = saved
        if action != 'uninstall' and role not in ROLES:
            raise ValueError("Choose --role primary or --role replica for installation")
        linked = UNIT.is_symlink() and UNIT.readlink() == generated
        if (UNIT.exists() or UNIT.is_symlink()) and not (linked and previous):
            raise ValueError(f"Refusing to replace unowned Quadlet: {UNIT}")
        required = ['systemctl'] if action == 'uninstall' else ['systemctl', 'podman', 'curl']
        for exe in required:
            if not shutil.which(exe):
                raise ValueError(f"Required command not found: {exe}")
        if action != 'uninstall':
            if not any(os.access(path, os.X_OK) for path in GENERATOR_PATHS):
                raise ValueError("Podman's Quadlet system generator is missing")
            if not DISK.is_mount():
                raise ValueError(f"Registry disk is not mounted: {DISK}")
            store = DISK / 'bmconhub-registry'
            reject_symlinks(store)
            if store.exists() and not store.is_dir():
                raise ValueError(f"Invalid registry data directory: {store}")
            sources = self.source_files()
            names = sorted([*sources, ROLE_FILE, CONFIG, GENERATED])
            for name in set(names) - set(previous or ()):
                if (self.destination / name).exists():
                    raise ValueError(f"Would overwrite unowned file: {name}")
        if check:
            print(f"{action}: checks passed; no changes.")
            return
        if action == 'uninstall':
            if linked:
                state = self.run(['systemctl', 'show', '--property=LoadState', '--value', SERVICE],
                                 check=False, capture_output=True, text=True)
                if state.stdout.strip() != 'not-found':
                    self.run(['systemctl', 'stop', SERVICE], check=True)
                UNIT.unlink()
            self.run(['systemctl', 'daemon-reload'], check=True)
            self.remove_files(previous)
            (self.destination / VERSION_MARKER).unlink(missing_ok=True)
            (self.destination / MANIFEST).unlink()
            try:
                self.destination.rmdir()
            except OSError:
                self.write_manifest([], removed=True)
            print("Removed registry backend; data and external configuration retained.")
            return
        self.write_manifest(sorted(set(previous or ()) | set(names)))
        self.atomic_write(role_path, (json.dumps({'role': role}) + '\n').encode())
        for name in sources:
            if name != self.version_file:
                source = self.checkout / name
                self.atomic_write(self.destination / name, source.read_bytes(),
                                  0o755 if os.access(source, os.X_OK) else 0o644)
        replica = role == 'replica'
        config = (self.destination / 'deploy/distribution/config.yml.in').read_text()
        config = config.replace('@READ_ONLY@', 'true' if replica else 'false')
        config = config.replace('@PURGE_UPLOADS@', 'false' if replica else 'true')
        self.atomic_write(self.destination / CONFIG, config.encode())
        template = (self.destination / 'deploy/quadlet/bmconhub-registry.container.in').read_text()
        self.atomic_write(generated, template.replace('@MOUNT_MODE@', 'ro' if replica else 'rw').encode())
        store.mkdir(exist_ok=True)
        UNIT.parent.mkdir(exist_ok=True, parents=True)
        if not linked:
            UNIT.symlink_to(generated)
        self.run(['systemctl', 'daemon-reload'], check=True)
        self.run(['systemctl', 'restart', SERVICE], check=True)
        probe = self.run(['curl', '--noproxy', '*', '--fail', '--silent', '--show-error',
                          '--retry', '10', '--retry-connrefused', '--retry-delay', '1',
                          '--max-time', '5', 'http://127.0.0.1:52000/v2/'],
                         capture_output=True, text=True, check=True)
        if probe.stdout.strip() != '{}':
            raise ValueError("Distribution /v2/ did not return the expected API response")
        self.remove_files(sorted(set(previous or ()) - set(names)))
        self.atomic_write(self.destination / self.version_file, (self.checkout / self.version_file).read_bytes())
        self.write_manifest(names)
        self.atomic_write(self.destination / VERSION_MARKER, (self.metadata['VERSION'] + '\n').encode())
        print(f"{role} registry backend ready.")

    def write_manifest(self, names: list[str], *, removed: bool = False) -> None:
        record = {'project': PROJECT_NAME, 'files': names, 'removed': removed}
        self.atomic_write(self.destination / MANIFEST, (json.dumps(record, indent=2) + '\n').encode())


def main() -> None:
    if sys.argv[2:3] in (["catalog"], ["catalog-socket"]):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from scripts.catalog_install import catalog_credentials, lifecycle, socket_group
        try:
            if sys.argv[1:3] == ["credentials", "catalog"]:
                catalog_credentials(sys.argv[3:])
            elif sys.argv[2] == "catalog":
                lifecycle(sys.argv[1], sys.argv[3:])
            elif sys.argv[1] == "install":
                socket_group(sys.argv[3:])
            else:
                raise ValueError("Use install.sh catalog-socket to configure the host group")
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            raise SystemExit(f"Catalog {sys.argv[1]} failed: {error}") from None
        return
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="For the K3s catalog use: %(prog)s ACTION catalog --help")
    parser.add_argument('action', choices=('install', 'upgrade', 'uninstall'))
    parser.add_argument('profile', nargs='?', choices=('container-resources',),
                        help="Manage the invoking user's container resource directory instead of the native backend")
    parser.add_argument('--role', choices=ROLES, help="Required on first install")
    parser.add_argument('--check', action='store_true', help="Check prerequisites without changes")
    parser.add_argument('--dba-file', type=Path, help="Private client options for a declared dedicated login")
    parser.add_argument('--decommission', action='store_true',
                        help="On uninstall, confirm retirement of credentials owned by this profile")
    args = parser.parse_args()
    if args.decommission and args.action != 'uninstall':
        parser.error('--decommission requires uninstall')
    if args.profile and args.role:
        parser.error('--role is for the native registry only')
    if not args.profile and not args.check and os.geteuid() != 0:
        parser.error('Run as root (except --check/--help)')
    try:
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root))
        from scripts import credentials
        database = None
        if args.profile:
            from scripts import container_tool
            cfg = container_tool.recipe(root)
            if cfg['repository'] != credentials.PROJECT:
                raise ValueError('Container recipe and credential manifest target different projects')
            database = cfg['database']

            def resources(check):
                container_tool.resources(cfg, args.action, args.dba_file, check=check,
                                         creating_login=check and args.action == 'install')
        else:
            credentials.FILE_ROOT = Path('/etc') / credentials.PROJECT / 'credentials'
            installation = Installation(root)
            if args.dba_file and args.dba_file.resolve().is_relative_to(installation.destination):
                raise ValueError('Store operator credentials outside the native installation')

            def resources(check):
                installation.apply(args.action, args.role, check=check)

        mode = {'install': 'provision', 'upgrade': 'verify',
                'uninstall': 'revoke' if args.decommission else 'retain'}[args.action]
        resources(True)
        steps = credentials.prepare(mode, args.dba_file, expected_database=database)
        if args.check:
            return
        if args.decommission:
            credentials.confirm('decommission')
        if mode == 'provision':
            for step in steps:
                step()
        resources(False)
        if mode == 'revoke':
            for step in steps:
                step()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Deployment failed: {error}\n")


if __name__ == '__main__':
    main()
