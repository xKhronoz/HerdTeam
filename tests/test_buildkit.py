"""BuildKit recovery fixtures. The separate Linux workflow exercises a real Docker driver."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_team import WorkflowFixture, ht
from test_environment import maven_input, POM
from test_runtime import script

bk = ht.buildkit
env = ht.environment
MAVEN = "maven:3.9.12-eclipse-temurin-21"
JAVA = "example-jre:21"
BROKER = "example-broker:1"
IMAGE = "sha256:" + "1" * 64
STEP = "RUN --mount=type=cache,target=/root/.m2/repository,sharing=locked mvn -o verify\n"
BOM = "org/example/example-bom/1/example-bom-1.pom"


class BuildKitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = env.Store(self.root, self.root, "maven", env.DEFAULTS)
        self.input = self.root / "input"
        maven_input(self.input, "old")
        base = self.store.import_paths([self.input])
        self.plan = dict(cache=base["digest"], downloads=[BOM])

    def test_pinned_coordinates_only_and_no_report_supplied_url(self):
        self.assertEqual(bk.coordinates(POM.encode()), {BOM})
        for version in ("1-SNAPSHOT", "latest/../../other", "https://example.test", "LATEST"):
            self.assertFalse(bk.coordinates(POM.replace("<ver>1", "<ver>" + version).encode()))
        direct = POM.replace("<dependencyManagement>", "").replace("</dependencyManagement>", "")
        direct = direct.replace("<scope>import</scope>", "")
        self.assertEqual(bk.coordinates(direct.encode()), {BOM, BOM[:-3] + "jar"})
        self.assertEqual(bk.mounts(STEP), [bk.TARGET])
        self.assertEqual(bk.mounts(STEP.replace("sharing=", "id=other,sharing=")), ["other"])
        with self.assertRaises(ValueError):
            bk.mounts(STEP.replace("locked", "private"))

    def test_checksum_and_generation_guard_preserve_prior_cache(self):
        with patch.object(bk, "fetch", side_effect=[b"x", b"0" * 128]), self.assertRaisesRegex(ValueError, "Checksum"):
            bk.download(self.store, self.plan, lambda: None)
        self.assertEqual(len(self.store.generations()), 1)
        with patch.object(bk, "fetch", side_effect=[b"x", hashlib.sha512(b"x").hexdigest().encode()]) as fetch:
            digest = bk.download(self.store, self.plan, lambda: None)
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [BOM, BOM + ".sha512"])
        self.assertNotEqual(digest, self.plan["cache"])
        self.assertEqual([m["count"] for m in self.store.details(True)], [2, 1])
        with self.assertRaisesRegex(ValueError, "changed"):
            self.store.import_paths([self.input], extend=self.plan["cache"])

    def test_runtime_identity_only_from_last_stage(self):
        stages = "FROM builder\nUSER 999\nFROM runtime\n"
        self.assertIsNone(bk.runtime_user(stages + "# USER 1"))
        self.assertEqual(bk.runtime_user(stages + "user 10001:2000\n"), "10001:2000")
        self.assertEqual(bk.probes({"a": "10001", "b": "10001:10001"}), ["10001:10001"])
        self.assertEqual(bk.probes({"a": "app", "b": "$USER", "c": "0", "d": "1\nRUN bad", "e": None}),
                         ["65534:65534"])
        self.assertFalse(bk.matches({}, {}))

    def test_seed_only_verified_artifacts_no_project_context(self):
        target = ("/bin/docker", "unix:///example")
        plan = dict(self.plan, downloads=[], images={MAVEN: IMAGE}, builder=MAVEN,
                    namespace="herdteam-" + "a" * 32, mounts=[bk.TARGET], permissions=bk.PERMISSIONS,
                    runtime_users={"Dockerfile": "10001:10001"})
        def run(argv, **opts):
            self.assertIn("--network=none", argv)
            self.assertIn("--pull=false", argv)
            self.assertIn("--output=type=cacheonly", argv)
            self.assertIn("BUILDKIT_CACHE_MOUNT_NS=" + plan["namespace"], argv)
            self.assertEqual({p.name for p in opts["cwd"].iterdir()}, {"checksums", "repository"})
            self.assertIn("sha256sum", opts["input"])
            self.assertNotIn("COPY", opts["input"])
            self.assertIn("USER 10001:10001", opts["input"])
            self.assertIn("id=" + bk.TARGET + ",target=/probe,sharing=locked,ro", opts["input"])
            self.assertEqual(opts["cwd"].stat().st_mode & 0o777, 0o700)
            for path in opts["cwd"].rglob("*"):
                self.assertEqual(path.stat().st_mode & 0o777, 0o755 if path.is_dir() else 0o644)
            self.assertNotIn("BUILDX_BUILDER", opts["env"])
            return subprocess.CompletedProcess(argv, 0)
        with patch.object(env, "pull_target", return_value=target), patch.object(env, "inspect_for_pull", return_value=IMAGE), \
                patch.object(bk.subprocess, "run", side_effect=run) as runner:
            bk.seed(env, self.store, plan, target)
            runner.assert_called_once()
            with self.assertRaisesRegex(ValueError, "changed"):
                bk.seed(env, self.store, dict(plan, cache="stale"), target)


class BuildKitRecoveryTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.cli = self.base / "bin/docker"
        self.log = self.base / "commands"
        script(self.cli, 'echo "$*" >> "' + str(self.log) + '"\necho ' + IMAGE)
        self.target = (str(self.cli), "unix:///example")
        self.images = {tag: IMAGE for tag in (MAVEN, JAVA, BROKER)}
        for mock in (patch.object(ht.runtime_tools, "candidates", return_value=[]),
                     patch.object(env, "local_image", side_effect=self.images.get),
                     patch.object(env, "pull_target", return_value=self.target),
                     patch.object(env, "inspect_for_pull", side_effect=lambda target, tag: self.images.get(tag)),
                     patch.object(ht, "recovery_config", return_value=dict(env.DEFAULTS, retry_backoff_seconds=0)),
                     patch.object(ht.sys.stdin, "isatty", return_value=True)):
            mock.start()
            self.addCleanup(mock.stop)
        (self.repo / "pom.xml").write_text(POM)
        (self.repo / "Dockerfile").write_text(f"FROM {MAVEN} AS build\n" + STEP + f"FROM {JAVA}\nUSER 10001:10001\n")
        smoke = self.repo / "src/test/local"
        smoke.mkdir(parents=True)
        (smoke / "Dockerfile").write_text(f"FROM {BROKER} AS broker\nFROM {MAVEN}\n" + STEP)
        ht.git(self.repo, "add", "pom.xml", "Dockerfile", "src")
        ht.git(self.repo, "commit", "-m", "Build inputs")
        self.args.repairs = 0
        self.agents.qa = "blocked"
        self.team = ht.launch(self.args)
        self.sid = self.team.s["id"]
        self.store = env.Store(ht.STATE, self.repo, "maven", env.DEFAULTS)
        maven_input(self.base / "dependencies")
        self.store.import_paths([self.base / "dependencies"])
        with self.assertRaisesRegex(ht.Stop, "Needs approval"):
            self.team.execute()
        self.job = self.team.s["jobs"]["r0-qa"]
        self.sidecar = Path(self.job["brief"]).parent / "r0-qa" / ("runtime-" + self.job["probe_id"]) / "agent-check.json"
        ht.save(self.sidecar, dict(id=self.job["probe_id"], sha=self.job["sha"], docker="denied", runtime="ok"))
        os.utime(self.sidecar, (100, 100))
        self.path = Path(self.job["result"])
        self.report = dict(status="BLOCKED", sha=self.job["sha"], summary="Image build blocked by missing BuildKit Maven BOMs",
                           results=[dict(status="BLOCKED", failure_category="DEPENDENCY_MISSING",
                                         evidence="Base images inspected successfully after normal approval. BOMs absent.")])
        ht.save(self.path, self.report)
        self.team.s["recoveries"] = [dict(job="r0-qa", category="DEPENDENCY_MISSING", budget="dependency_retries",
                                          limit=2, attempt=i, sha=self.job["sha"], required=["Smoke test"], at=0)
                                     for i in (1, 2)]
        self.team.checkpoint()
        self.agents.qa = "pass"

    def test_no_setup_on_preview_cancel_automatic_or_denial(self):
        with patch.object(bk, "seed", side_effect=AssertionError), patch.object(bk, "fetch", side_effect=AssertionError), \
                patch("builtins.input", return_value="") as prompt:
            preview = ht.recover_job(self.team, "r0-qa", self.report, dry=True)
            self.assertEqual(preview["budget"], "buildkit_setup")
            self.assertEqual(preview["agent"]["docker"], "stale")
            self.assertEqual(preview["setup"]["buildkit"]["images"], self.images)
            self.assertEqual(preview["setup"]["buildkit"]["downloads"], [])
            self.assertFalse(ht.recover_job(self.team, "r0-qa", self.report, automatic=True))
            prompt.assert_not_called()
            with self.assertRaisesRegex(ht.Stop, "Cancelled"):
                ht.main(["recover", self.sid])
            with patch.object(ht.sys.stdin, "isatty", return_value=False), self.assertRaisesRegex(ht.Stop, "interactively"):
                ht.main(["recover", self.sid])
            ht.save(self.path, dict(self.report, summary="Docker socket permission denied"))
            with self.assertRaisesRegex(ht.Stop, "PERMISSION_REQUIRED"):
                ht.main(["recover", self.sid])
            prompt.assert_called_once()
        self.assertEqual(len(ht.existing(self.sid).s["recoveries"]), 2)

    def test_seed_failure_and_stale_handoff_spend_nothing(self):
        with patch("builtins.input", return_value="buildkit"), patch.object(bk, "seed", side_effect=ValueError("seed failed")):
            with self.assertRaisesRegex(ht.Stop, "seed failed"):
                ht.main(["recover", self.sid])
        def replace(prompt):
            ht.save(self.path, dict(self.report, summary="new report"))
            return "buildkit"
        with patch("builtins.input", side_effect=replace), patch.object(bk, "seed", side_effect=AssertionError), \
                self.assertRaisesRegex(ht.Stop, "Handoff changed"):
            ht.main(["recover", self.sid])
        state = ht.existing(self.sid).s
        self.assertEqual(state["jobs"]["r0-qa"], self.job)
        self.assertEqual(len(state["recoveries"]), 2)

    def test_approved_download_only_for_missing_smoke_image_and_bom(self):
        self.images[BROKER] = None
        maven_input(self.base / "old", "old")
        self.store.import_paths([self.base / "old"])
        def pull(target, tag):
            self.assertEqual((target, tag), (self.target, BROKER))
            self.images[tag] = IMAGE
            return IMAGE
        with patch.object(bk, "seed") as seed, patch.object(env, "pull_approved_image", side_effect=pull) as download, \
                patch.object(bk, "fetch", side_effect=[b"x", hashlib.sha512(b"x").hexdigest().encode()]) as fetch:
            with patch("builtins.input", return_value="buildkit"), self.assertRaisesRegex(ht.Stop, "Cancelled"):
                ht.main(["recover", self.sid])
            fetch.assert_not_called()
            download.assert_not_called()
            with patch("builtins.input", return_value="setup"), self.assertRaisesRegex(ht.Stop, "BuildKit prefix"):
                ht.main(["recover", self.sid])
            seed.assert_called_once()
            download.assert_called_once()
            self.assertEqual(fetch.call_args_list[0].args[0], BOM)
        receipt = ht.existing(self.sid).s["recoveries"][-1]["setup"]
        self.assertEqual(receipt["downloads"], [BOM])
        self.assertEqual(receipt["pulls"], {BROKER: IMAGE})

    def test_legacy_recovery_needs_fresh_probe_and_cannot_repeat(self):
        with patch.object(bk, "seed") as seed, patch("builtins.input", return_value="buildkit"), \
                self.assertRaisesRegex(ht.Stop, "BuildKit prefix"):
            ht.main(["recover", self.sid])
        seed.assert_called_once()
        team = ht.existing(self.sid)
        job = team.s["jobs"]["r0-qa"]
        self.assertEqual(team.s["retired"]["r0-qa"][0], self.job)
        self.assertEqual(ht.read(self.path), self.report)
        self.assertEqual(job["required_checks"], self.job["required_checks"])
        self.assertEqual(team.s["recoveries"][-1]["budget"], "buildkit_setup")
        info = ht.read(Path(job["brief"]))["environment"]
        namespace = info["buildkit"]["namespace"]
        self.assertEqual(job["sha"], self.job["sha"])
        self.assertIn("already used", ht.plan_buildkit(team, "r0-qa", ht.inspect_environment(team, env.DEFAULTS),
                                                     env.DEFAULTS)["hold"])
        subprocess.run(info["buildkit_prefix"] + " docker build .", shell=True, check=True, capture_output=True)
        subprocess.run(info["buildkit_prefix"] + " sh -c 'docker build -f smoke -'", shell=True,
                       check=True, capture_output=True)
        self.assertEqual(self.log.read_text().count("BUILDKIT_CACHE_MOUNT_NS=" + namespace), 2)
        self.assertEqual(self.log.read_text().count("BUILDKIT_SANDBOX_HOSTNAME=" + namespace), 2)
        with self.assertRaisesRegex(ht.Stop, "exact local images"):
            ht.main(["resume", self.sid])
        agent = dict(os.environ, PATH=str(self.cli.parent) + ":" + os.defpath, DOCKER_CONTEXT="default",
                     DOCKER_HOST="unix:///example")
        subprocess.check_output(shlex.split(info["runtime"]["preflight"]), env=agent)
        ht.main(["resume", self.sid])
        state = ht.existing(self.sid).s
        self.assertEqual(state["candidate"], self.job["sha"])
        self.assertEqual(state["repairs"], 0)
        review = ht.read(Path(state["jobs"]["r0-review"]["brief"]))["environment"]
        self.assertEqual(review["buildkit"]["namespace"], namespace)
        self.assertTrue(bk.matches(review["buildkit"], review))
        review["profiles"].append(dict(directory="tests/extra", repository=None,
                                       manifests={"Dockerfile": "new"}, base_images={}))
        self.assertFalse(bk.matches(review["buildkit"], review))

    def legacy_failure(self):
        plan = bk.prepare(env, self.team, ht.inspect_environment(self.team, env.DEFAULTS), env.DEFAULTS)
        plan.pop("permissions")
        plan.pop("runtime_users")
        plan["namespace"] = "herdteam-" + "0" * 32
        self.team.s["recoveries"].append(dict(self.team.s["recoveries"][-1], budget="buildkit_setup",
                                              setup=dict(buildkit=plan)))
        row = dict(check="Smoke test", command="docker build .", status="FAIL", exit=1,
                   evidence="UID 10001 confirmed cached lib/example.jar mode 0600 unreadable.")
        self.report = dict(summary="Packaging failed", status="FAIL", sha=self.job["sha"], results=[row])
        ht.save(self.path, self.report)
        ht.save(self.sidecar, dict(id=self.job["probe_id"], sha=self.job["sha"], docker="ok", runtime="ok"))
        self.job.update(phase="returned", reply=self.report)
        self.team.checkpoint()
        return plan

    def test_migrate_returned_failure_once_without_another_repair(self):
        old = self.legacy_failure()
        with patch.object(bk, "seed") as seed, patch("builtins.input", return_value="") as prompt:
            self.assertEqual(ht.packaging_retry(self.team.s), "r0-qa")
            preview = ht.recover_job(self.team, "r0-qa", self.report, dry=True)
            self.assertEqual(preview["category"], "DEPENDENCY_UNREADABLE")
            self.assertEqual(preview["budget"], "packaging_permissions")
            self.assertNotEqual(preview["setup"]["buildkit"]["namespace"], old["namespace"])
            self.assertFalse(ht.recover_job(self.team, "r0-qa", self.report, automatic=True))
            prompt.assert_not_called()
            with self.assertRaisesRegex(ht.Stop, "Cancelled"):
                ht.main(["recover", self.sid])
            seed.assert_not_called()
            prompt.return_value = "buildkit"
            seed.side_effect = ValueError("unreadable")
            with self.assertRaisesRegex(ht.Stop, "unreadable"):
                ht.main(["recover", self.sid])
            self.assertEqual(ht.existing(self.sid).s["jobs"]["r0-qa"], self.job)
            seed.side_effect = None
            with self.assertRaisesRegex(ht.Stop, "BuildKit prefix"):
                ht.main(["recover", self.sid])
        team = ht.existing(self.sid)
        self.assertEqual(ht.read(self.path), self.report)
        self.assertEqual(team.s["retired"]["r0-qa"][-1]["reply"], self.report)
        job = team.s["jobs"]["r0-qa"]
        self.assertEqual(job["sha"], self.job["sha"])
        self.assertEqual(team.s["recoveries"][-1]["budget"], "packaging_permissions")
        info = ht.read(Path(job["brief"]))["environment"]
        self.assertEqual(info["prior_qa"], [])
        self.assertEqual(info["buildkit"]["permissions"], bk.PERMISSIONS)
        subprocess.run(info["buildkit_prefix"] + " docker build --target=build .", shell=True, check=True)
        with self.assertRaisesRegex(ht.Stop, "BuildKit prefix"):
            ht.main(["resume", self.sid])
        subprocess.run(info["buildkit_prefix"] + " docker build .", shell=True, check=True)
        agent = dict(os.environ, PATH=str(self.cli.parent) + ":" + os.defpath, DOCKER_CONTEXT="default",
                     DOCKER_HOST="unix:///example")
        subprocess.check_output(shlex.split(info["runtime"]["preflight"]), env=agent)
        ht.main(["resume", self.sid])
        state = ht.existing(self.sid).s
        self.assertEqual(state["candidate"], self.job["sha"])
        self.assertEqual(state["repairs"], 0)
        job.update(phase="returned", reply=self.report)
        self.assertIsNone(ht.packaging_retry(team.s))

    def test_migration_rejects_defects_unrelated_holds_stale_inputs_and_disabled_budget(self):
        old = self.legacy_failure()
        row = self.report["results"][0]
        for change in (dict(evidence="NoClassDefFoundError"), dict(failure_category="PROVIDER_POLICY"),
                       dict(command="mvn test"), dict(check="other"), dict(exit=0)):
            with patch.dict(row, change):
                self.assertIsNone(ht.packaging_retry(self.team.s))
        with patch.dict(old, permissions=bk.PERMISSIONS):
            self.assertIsNone(ht.packaging_retry(self.team.s))
        with patch.dict(self.images, {JAVA: "sha256:" + "2" * 64}), self.assertRaisesRegex(ht.Stop, "Restore"):
            ht.main(["recover", self.sid])
        with patch.object(ht, "recovery_config", return_value=dict(env.DEFAULTS, dependency_retries=0)), \
                self.assertRaisesRegex(ht.Stop, "disabled"):
            ht.main(["recover", self.sid])
        ht.save(self.path, dict(self.report, summary="changed"))
        with self.assertRaisesRegex(ht.Stop, "matching legacy"):
            ht.main(["recover", self.sid])
        self.assertEqual(ht.existing(self.sid).s["jobs"]["r0-qa"], self.job)

    def test_only_matching_independent_evidence_is_offered(self):
        selection = {"java": "fixture"}
        info = dict(profiles=[], copies=[], sha="same", runtime=dict(status="ok", selection=selection))
        checks = ["Maven", "Broker smoke", "Package"]
        good = dict(check=checks[0], command="mvn -o test", status="OK", exit=0)
        rows = [good, dict(good, check=checks[1]), dict(good, check=checks[2], status="FAIL", exit=1)]
        job = dict(sha="same", required_checks=checks, environment_id=ht.profile_id(info),
                   runtime_id=env.digest(selection), reply=dict(results=rows))
        self.assertEqual(ht.packaging_evidence(job, info, checks), [good])
        for change in (dict(sha="other"), dict(required_checks=[]), dict(environment_id="old"), dict(runtime_id="old")):
            self.assertEqual(ht.packaging_evidence(dict(job, **change), info, checks), [])
