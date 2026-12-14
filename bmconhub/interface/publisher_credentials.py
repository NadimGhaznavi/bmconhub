"""Sally's retained publication credential. Never source it as shell code."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile


DEFAULT_FILE = Path.home() / ".config/bmconhub/publisher.json"


def private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError(f"Expected a private, account-owned regular file: {path}")


class PublisherStore:
    def __init__(self, path=DEFAULT_FILE, vault=None):
        self.path = Path(path).absolute()
        self.vault = vault

    def vault_command(self, operation, option, path):
        result = subprocess.run(["ipa", operation, self.vault, option, str(path)],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError(f"{operation} failed: check the IPA ticket, vault name and permissions")

    def read(self):
        if self.vault:
            with tempfile.TemporaryDirectory() as directory:
                target = Path(directory, "payload")
                self.vault_command("vault-retrieve", "--out", target)
                raw = target.read_bytes()
                if not raw:  # A newly created standard IPA vault contains empty data.
                    return None
        else:
            self.check_directory()
            try:
                private_file(self.path)
            except FileNotFoundError:
                return None
            raw = self.path.read_bytes()
        try:
            values = json.loads(raw)
            if not isinstance(values, dict) or not all(isinstance(values.get(k), str) and values[k]
                    for k in ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_CA")):
                raise ValueError
        except (UnicodeError, ValueError):
            raise ValueError("Invalid publisher credential; not replacing it") from None
        return values

    def check_directory(self):
        # The credential must not be replaceable by another user, even if its
        # own mode is 0600. Follow the real ancestor chain, including symlinks.
        for directory in self.path.parent.resolve().parents:
            if directory.exists():
                info = directory.stat()
                if info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX:
                    raise ValueError("Publisher store has an unsafe parent directory")
        if self.path.parent.exists():
            info = self.path.parent.stat()
            if info.st_uid != os.geteuid() or info.st_mode & 0o022:
                raise ValueError("Publisher directory must be account-owned and not writable by others")

    @contextmanager
    def provisioning_lock(self):
        # The publisher on Sally is the sole provisioner of this user-scoped store.
        # Lock the existing home inode, even for a previously empty IPA vault.
        fd = os.open(Path.home(), os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def create(self, values):
        raw = json.dumps(values).encode()
        if self.vault:
            with tempfile.TemporaryDirectory() as directory:
                target = Path(directory, "payload")
                target.write_bytes(raw)
                self.vault_command("vault-archive", "--in", target)
            return
        self.check_directory()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, self.path)  # Atomic and never replaces a retained file.
            parent = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
