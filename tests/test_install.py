import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.source = self.home / "project with spaces"
        self.source.mkdir()
        for name in ["install.sh", "herdteam", "herd_environment.py", "herd_runtime.py", "herd_buildkit.py", "herd_cleanup.py", "team.json"]:
            shutil.copy2(ROOT / name, self.source / name)
        shutil.copytree(ROOT / "skills", self.source / "skills")
        self.prefix = self.home / "custom prefix"
        self.bin = self.prefix / "bin/herdteam"
        self.dest = self.prefix / "share/herdr-team"
        self.env = dict(os.environ, HERDTEAM_PREFIX=str(self.prefix), HOME=str(self.home),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.script("install")

    def script(self, *args, check=True):
        return subprocess.run(["sh", self.source / "install.sh", *args], env=self.env, cwd=self.home,
                              check=check, text=True, capture_output=True)

    def cli(self, *args, check=True):
        env = self.env.copy()
        env.pop("HERDTEAM_PREFIX")
        return subprocess.run([self.bin, *args], env=env, cwd=self.home,
                              check=check, text=True, capture_output=True)

    def backups(self):
        return list(self.dest.parent.glob("herdr-team-backup.*/installation"))

    def test_every_role_has_complete_local_skills(self):
        config = json.loads((self.dest / "team.json").read_text())
        names = {name for role in config["roles"].values() for name in role["skills"]}
        self.assertEqual(names, {p.name for p in (self.dest / "skills").iterdir() if p.is_dir()})
        for name in names:
            folder = self.source / "skills" / name
            self.assertIn("name: " + name + "\n", (folder / "SKILL.md").read_text())
            for f in folder.rglob("*"):
                if f.is_file() and "__pycache__" not in f.parts:
                    self.assertEqual((self.dest / f.relative_to(self.source)).read_bytes(), f.read_bytes())

    def test_uninstall_preserves_config_and_state(self):
        state = self.prefix / "state/herdr-team/run.json"
        state.parent.mkdir(parents=True)
        state.write_text("keep")
        (self.dest / "team.json").write_text("customized")
        self.script("uninstall")
        self.assertFalse(self.bin.is_symlink())
        self.assertFalse(self.dest.exists())
        self.assertEqual(state.read_text(), "keep")
        self.assertEqual([(p / "team.json").read_text() for p in self.backups()], ["customized"])
        self.script("uninstall")
        self.script()
        self.assertTrue(self.bin.is_file())

    def test_cli_uninstall_without_source(self):
        shutil.rmtree(self.source)
        self.cli("uninstall")
        self.assertFalse(self.bin.is_symlink())
        self.assertTrue((self.backups()[0] / "skills/unslop/LICENSE").is_file())

    def test_refuses_another_launcher(self):
        self.bin.unlink()
        self.bin.symlink_to(self.prefix / "unrelated")
        for action in ["install", "upgrade", "uninstall"]:
            self.assertNotEqual(self.script(action, check=False).returncode, 0)
        self.assertTrue(self.bin.is_symlink())
        self.assertTrue(self.dest.is_dir())

    def test_idempotent_install(self):
        self.script()
        self.script("install")
        self.script("upgrade", "--local")
        self.assertFalse(self.backups())

    def test_cli_upgrade_keeps_overrides_and_accepts_new_defaults(self):
        local = self.dest / "team.json"
        config = json.loads(local.read_text())
        config["roles"]["lead"]["effort"] = "medium"
        local.write_text(json.dumps(config))
        path = self.source / "team.json"
        new = json.loads(path.read_text())
        new["roles"]["lead"]["mission"] = "new default"
        new["roles"]["lead"]["effort"] = "xhigh"
        path.write_text(json.dumps(new))
        self.cli("upgrade", "--local")
        merged = json.loads(local.read_text())["roles"]["lead"]
        self.assertEqual(merged["effort"], "medium")
        self.assertEqual(merged["mission"], "new default")
        self.assertEqual(json.loads((self.backups()[0] / "team.json").read_text()), config)
        self.cli("upgrade", "--local")
        self.assertEqual(len(self.backups()), 1)

    def test_legacy_upgrade(self):
        for name in (".source", ".defaults.json", "install.sh"):
            (self.dest / name).unlink()
        shutil.rmtree(self.dest / "skills/devcontainer-setup")
        config = json.loads((self.dest / "team.json").read_text())
        config["roles"]["backend"]["effort"] = "medium"
        (self.dest / "team.json").write_text(json.dumps(config))
        self.script("upgrade")
        self.assertTrue((self.dest / "skills/devcontainer-setup/assets/template/.dockerignore").is_file())
        self.assertEqual(json.loads((self.dest / "team.json").read_text()), config)
        self.cli("uninstall")

    def test_invalid_source_keeps_previous_installation(self):
        target = Path("skills/handoff/SKILL.md")
        (self.source / target).unlink()
        self.assertNotEqual(self.cli("upgrade", "--local", check=False).returncode, 0)
        self.assertTrue((self.dest / target).is_file())
        self.assertFalse(self.backups())
        self.cli("--help")

    def test_reject_symlink_in_skill(self):
        (self.source / "skills/unslop/external").symlink_to(self.home)
        self.assertNotEqual(self.script("upgrade", "--local", check=False).returncode, 0)
        self.assertFalse((self.dest / "skills/unslop/external").exists())

    def test_offline_fast_forward_and_installer_reload(self):
        def git(repo, *args):
            return subprocess.run(["git", "-C", repo, "-c", "user.name=Test",
                                   "-c", "user.email=test@example.invalid", *args],
                                  check=True, env=self.env, capture_output=True)
        git(self.source, "init", "-q", "-b", "main")
        git(self.source, "add", ".")
        git(self.source, "commit", "-qm", "Initial checkout")
        upstream = self.home / "upstream"
        git(self.home, "clone", "-q", self.source, upstream)
        marker = upstream / "skills/unslop/version.txt"
        marker.write_text("updated")
        installer = upstream / "install.sh"
        installer.write_text(installer.read_text().replace('print("Run herdteam doctor',
                                                            'print("Updated installer. Run herdteam doctor'))
        git(upstream, "add", ".")
        git(upstream, "commit", "-qm", "Updated installer and skill")
        git(self.source, "remote", "add", "origin", "https://github.com/xKhronoz/HerdTeam.git")
        # Run a real pull against a temporary upstream. No network protocols are allowed.
        shim = self.home / "tools/git"
        shim.parent.mkdir()
        shim.write_text("""#!/bin/sh
if [ "$3" = pull ]; then
    [ "$4" = --ff-only ] && [ "$5" = origin ] && [ "$6" = main ] || exit 2
    exec "$REAL_GIT" -C "$2" pull --ff-only "$LOCAL_REMOTE" main
fi
exec "$REAL_GIT" "$@"
""")
        shim.chmod(0o700)
        self.env.update(REAL_GIT=shutil.which("git"), LOCAL_REMOTE=str(upstream),
                        PATH=str(shim.parent) + os.pathsep + self.env["PATH"], GIT_ALLOW_PROTOCOL="file")
        dirty = self.source / "local.txt"
        dirty.write_text("keep")
        self.assertNotEqual(self.cli("upgrade", check=False).returncode, 0)
        self.assertEqual(dirty.read_text(), "keep")
        dirty.unlink()
        result = self.cli("upgrade")
        self.assertIn("Updated installer", result.stdout)
        self.assertEqual((self.dest / "skills/unslop/version.txt").read_text(), "updated")

    def test_upgrade_respects_a_different_remote(self):
        subprocess.run(["git", "init", "-q", "-b", "main", self.source], env=self.env, check=True)
        subprocess.run(["git", "-C", self.source, "remote", "add", "origin", "example.invalid/another"],
                       env=self.env, check=True)
        run = self.cli("upgrade", check=False)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("--local", run.stderr)
        self.cli("upgrade", "--local")
        self.assertFalse(self.backups())

    def test_custom_presets_and_default_survive_upgrade(self):
        path = self.dest / "team.json"
        config = json.loads(path.read_text())
        config.update(default_preset="office", presets={"office": {
            "reserve": 35, "roles": {"frontend": {"kind": "codex", "model": "sol", "effort": "medium"}}}})
        path.write_text(json.dumps(config))
        self.cli("upgrade", "--local")
        self.assertEqual(json.loads(path.read_text()), config)
        self.assertIn("New sessions · office", self.cli("preset").stdout)

    def test_per_role_routing_survives_upgrade(self):
        path = self.dest / "team.json"
        config = json.loads(path.read_text())
        config["roles"]["frontend"].update(kind="codex", model="sol", effort="high", fallback="agy")
        config["routing"] = {"max_fallbacks": 2, "cross_provider": True}
        path.write_text(json.dumps(config))
        self.cli("upgrade", "--local")
        self.assertEqual(json.loads(path.read_text()), config)
        self.assertIn("--provider", self.cli("resume", "--help").stdout)
        self.assertIn("team", self.cli("--help").stdout)
