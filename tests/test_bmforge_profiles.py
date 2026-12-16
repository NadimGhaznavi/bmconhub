"""Check operator entry points without contacting a registry, cluster or vault."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts import container_tool


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


class BMForgeProfiles(unittest.TestCase):
    def test_tagged_build_contract(self):
        cfg = container_tool.recipe(ROOT)
        self.assertEqual(cfg["project"], "NadimGhaznavi/bmconhub")
        self.assertEqual(cfg["repository"], "bmconhub")
        self.assertIsNone(cfg["database"])  # Shared publication metadata is not an owned resource.
        self.assertTrue((ROOT / container_tool.RUNBOOK).is_file())
        self.assertTrue((ROOT / cfg["test"][-1]).is_file())
        assets = ROOT / ".agents/skills/bmforge-containerization/assets/scripts"
        for name in ("container_tool.py", "publish-container.sh", "provision.sh"):
            self.assertEqual((SCRIPTS / name).read_bytes(), (assets / name).read_bytes())

    def test_resource_profile_and_decommission_after_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {**os.environ, "HOME": tmp}
            state = home / ".local/share/bmcontainers/bmconhub"

            def invoke(name, *args, answer="", succeeds=True):
                result = subprocess.run([SCRIPTS / (name + ".sh"), *args], cwd=home, env=env,
                                        input=answer, text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode == 0, succeeds, result.stderr)

            invoke("credentials", "verify")
            invoke("install", "container-resources", "--check")
            invoke("provision", "--check")
            self.assertFalse(state.exists())
            invoke("install", "container-resources")
            settings = state / "conf/bmconhub.json"
            settings.write_text(json.dumps({"operator": "kept"}))
            invoke("provision")
            invoke("upgrade", "container-resources")
            self.assertEqual(json.loads(settings.read_text()), {"operator": "kept"})
            invoke("uninstall", "container-resources", "--decommission", answer="wrong\n", succeeds=False)
            invoke("uninstall", "container-resources", "--check")
            self.assertTrue(settings.is_file())
            invoke("uninstall", "container-resources")
            self.assertFalse(state.exists())
            invoke("uninstall", "container-resources", "--decommission", "--check")
            invoke("uninstall", "container-resources", "--decommission", answer="bmconhub\n")
            self.assertFalse(state.exists())
            state.mkdir()
            invoke("uninstall", "container-resources", succeeds=False)
            self.assertTrue(state.is_dir())
