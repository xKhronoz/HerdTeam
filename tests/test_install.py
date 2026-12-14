import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.prefix = Path(temp.name) / "custom prefix"
        self.bin = self.prefix / "bin/herdteam"
        self.dest = self.prefix / "share/herdr-team"
        self.env = dict(os.environ, HERDTEAM_PREFIX=str(self.prefix))
        self.script("install.sh")

    def script(self, name, check=True):
        return subprocess.run(["sh", ROOT / name], env=self.env, check=check, text=True, capture_output=True)

    def test_bundled_skill(self):
        for name in ("SKILL.md", "agents/openai.yaml"):
            rel = Path("skills/incremental-commits") / name
            self.assertEqual((self.dest / rel).read_bytes(), (ROOT / rel).read_bytes())

    def test_uninstall_preserves_config_and_state(self):
        state = self.prefix / "state/herdr-team/run.json"
        state.parent.mkdir(parents=True)
        state.write_text("keep")
        (self.dest / "team.json").write_text("customized")
        self.script("uninstall.sh")
        self.assertFalse(self.bin.is_symlink())
        self.assertFalse(self.dest.exists())
        self.assertEqual(state.read_text(), "keep")
        backups = list(self.dest.parent.glob("herdr-team-backup.*/installation/team.json"))
        self.assertEqual([p.read_text() for p in backups], ["customized"])
        self.script("uninstall.sh")
        self.script("install.sh")
        self.assertTrue(self.bin.is_file())

    def test_uninstall_refuses_another_launcher(self):
        self.bin.unlink()
        self.bin.symlink_to(self.prefix / "unrelated")
        self.assertNotEqual(self.script("uninstall.sh", check=False).returncode, 0)
        self.assertTrue(self.bin.is_symlink())
        self.assertTrue(self.dest.is_dir())
