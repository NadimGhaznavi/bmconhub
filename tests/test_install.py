from contextlib import ExitStack
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import install


class RegistryLifecycle(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        work = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.base = work / 'prod'
        self.disk = work / 'disk1'
        self.disk.mkdir()
        self.unit = work / 'units' / 'bmconhub-registry.container'
        stack.enter_context(patch.multiple(install, DISK=self.disk, UNIT=self.unit,
                                          GENERATOR_PATHS=[Path('/bin/true')]))
        self.mount = stack.enter_context(patch.object(Path, 'is_mount', return_value=True))
        self.executables = stack.enter_context(patch.object(shutil, 'which', return_value='/bin/true'))
        self.run = Mock(return_value=subprocess.CompletedProcess([], 0, stdout='{}'))
        self.inst = install.Installation(Path(__file__).resolve().parents[1], destination=self.base, run=self.run)

    def test_lifecycle_preserves_roles_and_data(self):
        for role in install.ROLES:
            self.inst.apply('install', role, check=True)
            self.assertFalse(self.base.exists())
            self.inst.apply('install', role)
            data = self.disk / 'bmconhub-registry' / 'existing-blob'
            data.touch()
            self.assertTrue(self.unit.is_symlink())
            mode = 'ro' if role == 'replica' else 'rw'
            self.assertIn(f':/var/lib/registry:{mode},Z', self.unit.read_text())
            self.inst.apply('upgrade', None)
            self.assertIn(role, (self.base/install.ROLE_FILE).read_text())
            self.assertEqual((self.base/install.VERSION_MARKER).read_text().strip(), self.inst.metadata['VERSION'])
            self.inst.apply('uninstall', None)
            self.inst.apply('uninstall', None)
            self.assertFalse(self.base.exists())
            self.assertFalse(self.unit.is_symlink())
            self.assertTrue(data.exists())

    def test_preflight_and_failed_start(self):
        for check in (True, False):
            self.executables.return_value = None
            with self.assertRaisesRegex(ValueError, 'command not found'):
                self.inst.apply('install', 'primary', check=check)
            self.executables.return_value = '/bin/true'
            self.mount.return_value = False
            with self.assertRaisesRegex(ValueError, 'not mounted'):
                self.inst.apply('install', 'primary', check=check)
            self.mount.return_value = True
            self.assertFalse(self.base.exists())
        self.run.return_value.stdout = 'wrong service'
        with self.assertRaisesRegex(ValueError, 'API response'):
            self.inst.apply('install', 'primary')
        self.assertFalse((self.base/install.VERSION_MARKER).exists())
        self.run.return_value.stdout = '{}'
        self.inst.apply('install', 'primary')
        installed_version = self.inst.metadata['VERSION']
        self.inst.metadata['VERSION'] = installed_version + '-test'
        self.run.side_effect = subprocess.CalledProcessError(1, 'systemctl')
        with self.assertRaises(subprocess.CalledProcessError):
            self.inst.apply('upgrade', None)
        self.assertEqual((self.base/install.VERSION_MARKER).read_text().strip(), installed_version)
