"""Local environment workflows with real worktrees and simulated provider handoffs."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from test_team import WorkflowFixture, ht

env = ht.environment


def maven_input(root, name="example-bom", content=b"<project/>"):
    file = root / "org/example" / name / "1" / f"{name}-1.pom"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    file.with_suffix(".pom.sha1").write_text(hashlib.sha1(content).hexdigest())
    (file.parent / "_remote.repositories").write_text(f"{file.name}>central=\n")
    return file


POM = """<project><properties><maven.compiler.release>21</maven.compiler.release>
<ver>1</ver></properties><dependencyManagement><dependencies><dependency>
<groupId>org.example</groupId><artifactId>example-bom</artifactId><scope>import</scope>
<version>$""" + """{ver}</version></dependency></dependencies></dependencyManagement></project>"""


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "project"
        self.source.mkdir()
        self.inputs = self.root / "input"
        self.file = maven_input(self.inputs)
        self.store = env.Store(self.root, self.source, "maven", env.DEFAULTS)

    def test_merge_isolation_and_reuse_across_sessions(self):
        extra = self.root / "extra"
        maven_input(extra, "second")
        (self.inputs / "settings.xml").write_text("private")
        (self.inputs / ".npmrc").write_text("private")
        first = self.store.import_paths([self.inputs, extra])
        self.assertEqual(len(first["files"]), 2)
        second = env.Store(self.root, self.source, "maven", env.DEFAULTS)
        self.assertEqual(second.import_paths([extra, self.inputs]), first)
        self.assertEqual(len(second.details()), 1)
        for dest in ("one", "two"):
            self.assertEqual(second.materialize(self.root / dest), first["digest"])
        rel = self.file.relative_to(self.inputs)
        (self.root / "one" / rel).write_text("changed")
        self.assertEqual((self.root / "two" / rel).read_bytes(), self.file.read_bytes())
        self.assertEqual(second.details(True)[0]["count"], 2)
        self.assertFalse((self.root / "two/settings.xml").exists())
        self.assertNotEqual(env.scope(self.source, "maven"), env.scope(self.root, "maven"))
        self.assertNotEqual(env.scope(self.source, "maven"), env.scope(self.source, "maven", "other"))

    def test_tamper_links_conflicts_and_expiry(self):
        self.store.import_paths([self.inputs])
        old = self.store.generations()[0]
        with patch.object(env.time, "time", return_value=9_999_999_999):
            self.assertIsNone(self.store.materialize(self.root / "expired"))
        bad = self.root / "bad"
        maven_input(bad, content=b"conflict")
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.store.import_paths([self.inputs, bad])
        self.file.write_text("bad")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.store.import_paths([self.inputs])
        self.file.unlink()
        self.file.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "linked"):
            self.store.import_paths([self.inputs])
        cached = old / "files" / self.file.relative_to(self.inputs)
        cached.chmod(0o600)
        cached.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "Invalid cached"):
            self.store.materialize(self.root / "invalid")
        self.assertFalse((self.root / "invalid").exists())

    def test_other_managers_and_limits(self):
        data = b"payload"
        sha = hashlib.sha512(data).hexdigest()
        for manager, name in (
                ("pip", "package-1-py3-none-any.whl"),
                ("gradle", "caches/modules-2/files-2.1/org.example/package/1/" + hashlib.sha1(data).hexdigest() + "/package.jar"),
                ("npm", f"_cacache/content-v2/sha512/{sha[:2]}/{sha[2:4]}/{sha[4:]}")):
            file = self.inputs / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
            store = env.Store(self.root, self.source, manager, env.DEFAULTS)
            self.assertEqual(len(store.import_paths([self.inputs])["files"]), 1)
        self.store.config = dict(env.DEFAULTS, cache_max_mb=1)
        maven_input(self.inputs, content=b"1" * (1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, "limit"):
            self.store.import_paths([self.inputs])

    def test_profile_pins_and_classifier(self):
        (self.source / "pom.xml").write_text(POM)
        (self.source / "Dockerfile").write_text("FROM maven:3.9.12-eclipse-temurin-21")
        with patch.object(env, "local_image", return_value="digest"):
            p = env.profiles({None: self.source})[0]
            self.assertEqual(p["boms"], ["org/example/example-bom/1/example-bom-1.pom"])
            self.assertEqual(p["java"], "21")
            (self.source / "pom.xml").write_text(POM + "\n")
            self.assertNotEqual(p["fingerprint"], env.profiles({None: self.source})[0]["fingerprint"])
        self.assertEqual(env.classify(dict(status="BLOCKED", summary="BOMs are absent")), "DEPENDENCY_MISSING")
        self.assertEqual(env.classify(dict(status="FAIL", failure_category="DEPENDENCY_MISSING")), "CODE_DEFECT")
        for kind in env.CATEGORIES:
            if kind not in ("CODE_DEFECT", "TEST_FAILURE"):
                self.assertEqual(env.classify(dict(status="BLOCKED", failure_category=kind)), kind)
        for value in (-1, 1000, True):
            with self.assertRaises(ValueError):
                env.settings({"recovery": {"environment_retries": value}})


class RecoveryTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        (self.repo / "pom.xml").write_text(POM)
        (self.repo / "Dockerfile").write_text("FROM maven:3.9.12-eclipse-temurin-21")
        ht.git(self.repo, "add", "pom.xml", "Dockerfile")
        tools = patch.object(ht.runtime_tools, "candidates", return_value=[])
        tools.start()
        self.addCleanup(tools.stop)
        image = patch.object(env, "local_image", return_value="sha256:" + "a" * 64)
        image.start()
        self.addCleanup(image.stop)
        ht.git(self.repo, "commit", "-m", "Build manifest")
        self.args.repairs = 0
        self.team = ht.launch(self.args)
        self.sid = self.team.s["id"]
        self.inputs = self.base / "trusted dependencies"
        self.artifact = maven_input(self.inputs)
        self.block = 1
        self.category = "DEPENDENCY_MISSING"
        submit = ht.Team.submit

        def simulate(team, job):
            submit(team, job)
            if job["role"] == "qa" and self.block:
                self.block -= 1
                ht.save(Path(job["result"]), dict(status="BLOCKED", summary="Maven BOM absent",
                                                  failure_category=self.category, sha=job["sha"]))
        fake = patch.object(ht.Team, "submit", simulate)
        fake.start()
        self.addCleanup(fake.stop)
        config = patch.object(ht, "recovery_config", return_value=dict(env.DEFAULTS, retry_backoff_seconds=0))
        config.start()
        self.addCleanup(config.stop)

    def cmd(self, command, *values):
        ht.main([command, self.sid, *values])

    def blocked(self):
        with self.assertRaisesRegex(ht.Stop, "recover"):
            self.team.execute()
        return self.team.s["jobs"]["r0-qa"]

    def test_recover_preserves_budget_results_and_verification(self):
        job = self.blocked()
        raw = Path(job["result"]).read_bytes()
        before = self.team.state.read_bytes()
        self.cmd("recover", "--dry-run")
        self.assertEqual(self.team.state.read_bytes(), before)
        self.cmd("cache", "import", "maven", str(self.inputs))
        self.cmd("recover")
        team = ht.existing(self.sid)
        self.assertEqual(team.s["repairs"], 0)
        self.assertEqual(team.s["candidate"], job["sha"])
        self.assertEqual(team.s["retired"]["r0-qa"][0], job)
        self.assertEqual(Path(job["result"]).read_bytes(), raw)
        self.assertNotIn("r1-lead", team.s["jobs"])
        self.assertIn("r0-security", team.s["jobs"])
        replacement = team.s["jobs"]["r0-qa"]
        self.assertEqual(replacement["attempt"], 2)
        self.assertEqual(replacement["required_checks"], job["required_checks"])
        info = ht.read(Path(replacement["brief"]))["environment"]
        copy = Path(info["copies"][0]["directory"])
        self.assertTrue((copy / self.artifact.relative_to(self.inputs)).exists())
        self.assertIn("OK", [row["status"] for row in env.register(team.s)])
        self.assertEqual(len(team.s["recoveries"]), 1)
        with self.assertRaises(ht.Stop):
            self.cmd("recover")

    def test_unchanged_dependency_does_not_spend_a_retry(self):
        self.cmd("cache", "import", str(self.inputs))
        with self.assertRaisesRegex(ht.Stop, "unchanged environment"):
            self.team.execute()
        self.assertNotIn("recoveries", ht.existing(self.sid).s)

    def test_new_dependency_is_eligible_on_resume(self):
        self.blocked()
        self.cmd("cache", "import", str(self.inputs))
        self.cmd("resume")
        self.assertTrue(ht.existing(self.sid).s["recoveries"][0]["automatic"])

    def test_transient_diagnostic_does_not_loop(self):
        self.block = 4
        self.category = "ENVIRONMENT_FAILURE"
        with self.assertRaisesRegex(ht.Stop, "unchanged environment"):
            self.team.execute()
        self.assertEqual(len(ht.existing(self.sid).s["recoveries"]), 1)

    def test_automatic_recovery_and_same_input_check_reuse(self):
        self.category = "ENVIRONMENT_FAILURE"
        self.cmd("cache", "import", str(self.inputs))
        self.team.execute()
        self.assertTrue(self.team.s["recoveries"][0]["automatic"])
        self.assertIn("candidate", self.team.s)
        self.assertEqual(len(self.team.s["verified_checks"]), 1)
        self.assertEqual(len([b for b in self.agents.briefs if b["role"] == "qa"]), 2)

    def test_bounded_retries_pause_and_keep_reports(self):
        self.cmd("cache", "import", str(self.inputs))
        self.category = "FLAKY_TEST"
        self.block = 5
        with self.assertRaisesRegex((ValueError, ht.Stop), "budget"):
            self.team.execute()
        s = ht.existing(self.sid).s
        self.assertEqual(len(s["recoveries"]), 1)
        self.assertEqual(len(s["retired"]["r0-qa"]), 1)
        self.assertNotIn("release", s["jobs"])
        self.assertEqual(ht.run_status(ht.existing(self.sid)), "blocked")

    def test_permission_policy_and_stale_candidate_rejected(self):
        job = self.blocked()
        self.cmd("cache", "import", str(self.inputs))
        path = Path(job["result"])
        previous = ht.read(path)
        for kind in ("PERMISSION_REQUIRED", "PROVIDER_POLICY", "PROVIDER_QUOTA", "UNKNOWN"):
            ht.save(path, dict(previous, failure_category=kind))
            with self.assertRaises(ht.Stop):
                self.cmd("recover")
        ht.save(path, dict(previous, sha="stale"))
        with self.assertRaisesRegex(ht.Stop, "Wrong recovery"):
            self.cmd("recover")
        ht.save(path, previous)
        (self.team.tree / "untracked").touch()
        with self.assertRaisesRegex(ht.Stop, "Unexpected edits"):
            self.cmd("recover")

    def test_legacy_report_import_requires_trust_and_rechecks_sha(self):
        job = self.blocked()
        s = self.team.s
        old = dict(role="qa", sha=job["sha"], reply=dict(status="OK", sha=job["sha"],
                   results=[dict(command="maven offline clean verify", evidence=str(self.inputs))]))
        s["jobs"]["past"] = old
        _, notes = env.history(s, job["sha"])
        self.assertEqual(notes[0]["source"], "past")
        self.assertEqual(env.history(s, "other"), ([], []))
        self.team.checkpoint()
        with patch.object(env, "history", return_value=([str(self.inputs)], [])), \
                patch.object(ht.sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="no"):
            with self.assertRaisesRegex(ht.Stop, "Cancelled"):
                self.cmd("recover")
        self.assertNotIn("recoveries", ht.existing(self.sid).s)
        with patch.object(env, "history", return_value=([str(self.inputs)], [])), \
                patch.object(ht.sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="import"):
            self.cmd("recover")
        self.assertIn("candidate", ht.existing(self.sid).s)

    def test_maven_evidence_is_bound_to_commit_runtime_plan_and_cache(self):
        job = self.blocked()
        self.cmd("cache", "import", str(self.inputs))
        with patch.object(env, "offline_verify", return_value=dict(exit=0, tests=15, log_sha256="output")) as run:
            self.cmd("verification", "maven")
            self.cmd("verification", "maven")
            self.assertEqual(run.call_count, 1)
        saved = ht.existing(self.sid).s["verified_checks"][-1]
        self.assertEqual(saved["sha"], job["sha"])
        self.assertEqual(saved["job"], "Maven clean verify")
        self.assertNotIn("candidate", ht.existing(self.sid).s)
        for key in ("sha", "runtime", "required", "environment", "command"):
            self.assertFalse(ht.matching_receipt(saved, {key: "changed"}))
        self.cmd("recover")
        replacement = ht.existing(self.sid).s["jobs"]["r0-qa"]
        info = ht.read(Path(replacement["brief"]))["environment"]
        self.assertIn(saved, info["verified_checks"])
        self.assertEqual(replacement["reply"]["status"], "OK")

    def test_review_environment_retry_keeps_full_qa(self):
        self.block = 0
        prior = ht.Team.submit
        def review(team, job):
            prior(team, job)
            if job["role"] == "review" and job["attempt"] == 1:
                ht.save(Path(job["result"]), dict(status="BLOCKED", sha=job["sha"],
                        failure_category="ENVIRONMENT_FAILURE", summary="Temporary build tool failure"))
        with patch.object(ht.Team, "submit", review):
            self.team.execute()
        self.assertEqual(len([b for b in self.agents.briefs if b["role"] == "qa"]), 1)
        self.assertEqual(self.team.s["jobs"]["r0-review"]["attempt"], 2)
        self.assertIn("candidate", self.team.s)
        self.assertEqual(self.team.s["repairs"], 0)

    def test_maven_sandbox_has_no_host_mounts_or_remote_pull(self):
        plan = env.profiles({None: self.repo})[0]
        real = env.subprocess.run
        sha = ht.git(self.repo, "rev-parse", "HEAD")
        def process(args, **kwargs):
            if args[0] != "docker":
                return real(args, **kwargs)
            for option in ("--network=none", "--pull=never", "--read-only", "--cap-drop=ALL"):
                self.assertIn(option, args)
            self.assertNotIn("-v", args)
            self.assertNotIn("--mount", args)
            self.assertIn(plan["image_id"], args)
            kwargs["stdout"].write(b"Tests run: 8, Failures: 0, Errors: 0, Skipped: 0\n")
            return env.subprocess.CompletedProcess(args, 0)
        with patch.object(env.subprocess, "run", process):
            result = env.offline_verify(self.repo, plan, sha, self.inputs)
        self.assertEqual(result["tests"], 8)

    def test_cache_controls_and_session_knowledge(self):
        self.cmd("knowledge", "add", "Use isolated fixtures")
        self.cmd("cache", "import", str(self.inputs))
        for cmd in ("env", "knowledge", "cache", "recovery", "verification"):
            with patch("builtins.print") as out:
                self.cmd(cmd, "--json")
                json.loads(out.call_args.args[0])
        self.cmd("cache", "verify")
        self.cmd("cache", "clean", "--dry-run")
        with patch("builtins.input", return_value="no"), self.assertRaises(ht.Stop):
            self.cmd("cache", "clean")
        self.block = 0
        self.team.execute()
        self.assertEqual(self.agents.briefs[0]["environment"]["operator_notes"][0]["text"], "Use isolated fixtures")
        with patch("builtins.input", return_value="clean " + self.sid):
            self.cmd("cache", "clean")
        self.assertFalse(env.Store(ht.STATE, self.repo, "maven", env.DEFAULTS).details())
