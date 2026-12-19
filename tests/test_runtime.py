"""Exercise the supervisor and job launcher with local fixture executables."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_team import WorkflowFixture, ht
from test_environment import POM

rt = ht.runtime_tools
env = ht.environment
PLANS = [dict(tools=["maven", "docker"], java="21")]
IMAGE = "example-jre:21.1"
DIGEST = "sha256:" + "1" * 64


def script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def tools(root):
    java, maven = root / "java home", root / "maven home"
    script(java / "bin/java", """echo 'openjdk version "21.0.6"' >&2""")
    script(java / "bin/javac", "echo javac 21.0.6")
    script(maven / "bin/mvn", """
if [ "$1" = "-version" ]; then
    echo 'Apache Maven 3.9.12'
    echo 'Java version: 21.0.6'
    exit 0
fi
printf '%s\\n' "$JAVA_HOME" "$MAVEN_HOME" "$M2_HOME" "$PATH" "$@"
""")
    return {"java": java, "maven": maven}


class ToolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "work dir"
        self.tools = tools(self.root)
        settings = patch.dict(os.environ, {"HERDTEAM_JAVA_HOME": str(self.tools["java"]),
                                           "HERDTEAM_MAVEN_HOME": str(self.tools["maven"]),
                                           "DOCKER_CONTEXT": "default", "DOCKER_HOST": "unix:///unavailable"})
        settings.start()
        self.addCleanup(settings.stop)

    def discover(self, sources=()):
        return rt.discover(PLANS, "fixture", sources)

    def test_validate_versions_and_reject_tampering(self):
        runtime = self.discover()
        self.assertEqual(runtime["versions"], dict(java="21.0.6", javac="21.0.6", mvn="3.9.12"))
        self.assertEqual(self.discover([self.root])["status"], "missing")
        compiler = self.tools["java"] / "bin/javac"
        script(compiler, "echo javac 17")
        self.assertEqual(self.discover()["status"], "mismatch")
        with self.assertRaisesRegex(ValueError, "changed"):
            rt.process_env(runtime["selection"])
        compiler.unlink()
        compiler.symlink_to("java")
        self.assertIsNone(rt.identity(self.tools["java"], "java"))

    def test_no_silent_scratch_execution_or_wrong_jvm(self):
        proposed = {kind: rt.identity(home, kind) for kind, home in self.tools.items()}
        with patch.object(rt, "candidates", return_value=[]), patch.object(rt, "suggested_homes", return_value=proposed):
            with patch.object(rt, "probe", side_effect=AssertionError):
                self.assertEqual(self.discover()["suggestions"], proposed)
            script(self.tools["maven"] / "bin/mvn", "echo 'Apache Maven 3.9.10'; echo 'Java version: 17'")
            self.assertEqual(rt.discover(PLANS, "fixture", [], approved=proposed)["status"], "missing")
        self.assertEqual(self.discover()["status"], "mismatch")

    def test_job_preflight_in_agent_environment_and_private_offline_build(self):
        brief = dict(environment={}, instructions="")
        key = "r3-qa"
        repository = self.root / "private cache"
        info = dict(sha={"repo": "abc"}, runtime=self.discover(),
                    copies=[dict(manager="maven", directory=str(repository))])
        probe = ht.install_launcher(self.root, key, brief, info)
        job = dict(probe_id=probe, brief=str(self.root / (key + ".brief.json")), sha=info["sha"])
        self.assertEqual(ht.agent_capabilities(job)["runtime"], "unconfirmed")
        command = shlex.split(brief["environment"]["runtime"]["launcher"])
        script(self.root / "bin/docker", "echo 'permission denied' >&2; exit 1")
        agent = dict(os.environ, PATH=str(self.root / "bin") + ":" + os.defpath)
        def run(*args):
            return subprocess.check_output([*command, *args], text=True, env=agent)
        self.assertEqual(json.loads(run("check"))["runtime"], "ok")
        self.assertEqual(ht.agent_capabilities(job), dict(runtime="ok", docker="denied"))
        for stale in (dict(job, sha="wrong"), dict(job, probe_id="other")):
            self.assertEqual(ht.agent_capabilities(stale)["runtime"], "unconfirmed")
        java, maven = (str(self.tools[k]) for k in ("java", "maven"))
        output = run("mvn", "clean", "verify").splitlines()
        self.assertEqual(output[:3], [java, maven, maven])
        self.assertTrue(output[3].startswith(java + "/bin:" + maven + "/bin:"))
        self.assertEqual(output[4:], ["-o", "-Dmaven.repo.local=" + str(repository), "clean", "verify"])
        script(self.tools["java"] / "bin/java", "exit 1")
        self.assertEqual(json.loads(run("check"))["runtime"], "mismatch")

    def test_blocked_rows_and_permission_priority(self):
        report = dict(status="BLOCKED", summary="Docker socket permission denied")
        self.assertEqual(env.classify(report), "PERMISSION_REQUIRED")
        report.update(results=[dict(status="BLOCKED", failure_category="RUNTIME_MISSING", evidence="No JDK")])
        self.assertEqual(env.classify(report), "RUNTIME_MISSING")
        self.assertTrue(env.docker_denied(report))
        report["results"].append(dict(status="BLOCKED", failure_category="PROVIDER_POLICY"))
        self.assertEqual(env.classify(report), "PROVIDER_POLICY")
        self.assertEqual(env.classify(dict(report, status="FAIL")), "CODE_DEFECT")
        self.assertEqual(env.classify(dict(report, results=None)), "PERMISSION_REQUIRED")

    def test_production_image_needs_exact_tag_and_cannot_use_maven_cache(self):
        dockerfile = "ARG RUNTIME_IMAGE=" + IMAGE + "\nFROM build:21 AS build\nFROM $" + "{RUNTIME_IMAGE}\n"
        self.assertEqual(env.base_images(dockerfile), ["build:21", IMAGE])
        self.assertEqual(env.base_images("FROM --bad\nFROM $(command)\nFROM scratch"), [])
        report = dict(status="BLOCKED", summary="Production image is unavailable locally",
                      results=[dict(status="OK", failure_category="PERMISSION_REQUIRED"),
                               dict(status="BLOCKED", failure_category="DEPENDENCY_MISSING",
                                    evidence=IMAGE + " tag absent locally")])
        info = dict(profiles=[dict(base_images={"build:21": DIGEST, IMAGE: None})], caches=[])
        self.assertEqual(env.classify(report), "DEPENDENCY_MISSING")
        with self.assertRaisesRegex(ValueError, IMAGE):
            env.check_recovery(report, info)
        info["profiles"][0]["base_images"][IMAGE] = DIGEST
        self.assertEqual(env.check_recovery(report, info), "DEPENDENCY_MISSING")
        report["results"][1]["evidence"] = IMAGE + "1 tag absent locally"
        with self.assertRaisesRegex(ValueError, "exact Dockerfile"):
            env.check_recovery(report, info)



class RuntimeRecoveryTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.tools = tools(self.base / "installed")
        self.proposals = {k: rt.identity(v, k) for k, v in self.tools.items()}
        for mock in (patch.object(rt, "candidates", return_value=[]),
                     patch.object(rt, "suggested_homes", return_value=self.proposals),
                     patch.object(env, "local_image", return_value=DIGEST),
                     patch.object(ht, "recovery_config", return_value=dict(env.DEFAULTS, retry_backoff_seconds=0))):
            mock.start()
            self.addCleanup(mock.stop)
        (self.repo / "pom.xml").write_text(POM)
        (self.repo / "Dockerfile").write_text("FROM " + IMAGE)
        ht.git(self.repo, "add", "pom.xml", "Dockerfile")
        ht.git(self.repo, "commit", "-m", "Build inputs")
        self.args.repairs = 0
        self.agents.qa = "blocked"
        team = ht.launch(self.args)
        with self.assertRaisesRegex(ht.Stop, "Needs approval"):
            team.execute()
        self.sid = team.s["id"]
        self.job = team.s["jobs"]["r0-qa"]
        for key in ("probe_id", "runtime_id", "recovery_signature"):
            self.job.pop(key, None)
        self.report = Path(self.job["result"])
        ht.save(self.report, dict(status="BLOCKED", sha=self.job["sha"],
                                  summary="No host JDK or Maven and Docker socket permission denied",
                                  results=[dict(status="BLOCKED", failure_category="RUNTIME_MISSING")]))
        team.s["recoveries"] = [dict(job="r0-qa", category="RUNTIME_MISSING", budget="environment_retries",
                                     limit=2, attempt=i, sha=self.job["sha"], required=["Smoke test"], at=0)
                                for i in (1, 2)]
        team.checkpoint()
        self.agents.qa = "pass"

    def test_legacy_migration_needs_consent_and_successful_agent_probe(self):
        original = self.report.read_bytes()
        with self.assertRaisesRegex(ht.Stop, "agent access denied"):
            ht.main(["resume", self.sid])
        with patch.object(ht.sys.stdin, "isatty", return_value=True), patch("builtins.input") as confirm:
            ht.main(["recover", self.sid, "--dry-run"])
            confirm.assert_not_called()
            confirm.return_value = "cancel"
            with self.assertRaisesRegex(ht.Stop, "Cancelled"):
                ht.main(["recover", self.sid])
            self.assertEqual(len(ht.existing(self.sid).s["recoveries"]), 2)
            confirm.return_value = "trust"
            with self.assertRaisesRegex(ht.Stop, "runtime preflight"):
                ht.main(["recover", self.sid])
        state = ht.existing(self.sid).s
        self.assertNotIn("candidate", state)
        event = state["recoveries"][-1]
        self.assertEqual(event["budget"], "provisioned_runtime")
        self.assertEqual(event["previous_agent"]["docker"], "denied")
        job = state["jobs"]["r0-qa"]
        self.assertEqual(job["required_checks"], self.job["required_checks"])
        self.assertEqual(job["sha"], self.job["sha"])
        command = ht.read(Path(job["brief"]))["environment"]["runtime"]["preflight"]
        subprocess.check_output(shlex.split(command), env=dict(os.environ, DOCKER_CONTEXT="unconfirmed"))
        ht.main(["resume", self.sid])
        state = ht.existing(self.sid).s
        self.assertEqual(state["repairs"], 0)
        self.assertEqual(state["candidate"], self.job["sha"])
        self.assertEqual(state["retired"]["r0-qa"][0], self.job)
        self.assertEqual(self.report.read_bytes(), original)
        self.assertEqual(len(state["recoveries"]), 3)

    def test_cached_builder_does_not_substitute_for_production_runtime(self):
        ht.save(self.report, dict(status="BLOCKED", sha=self.job["sha"], summary="Production image unavailable",
                                  results=[dict(status="BLOCKED", failure_category="DEPENDENCY_MISSING",
                                                evidence=IMAGE + " tag absent locally")]))
        with patch.object(env, "local_image", return_value=None), self.assertRaisesRegex(ht.Stop, IMAGE):
            ht.main(["recover", self.sid])
        self.assertEqual(len(ht.existing(self.sid).s["recoveries"]), 2)
        with self.assertRaisesRegex(ht.Stop, "exact local images"):
            ht.main(["recover", self.sid])
        job = ht.existing(self.sid).s["jobs"]["r0-qa"]
        command = ht.read(Path(job["brief"]))["environment"]["runtime"]["preflight"]
        agent = dict(os.environ, PATH=str(self.base / "bin") + ":" + os.defpath, DOCKER_CONTEXT="default",
                     DOCKER_HOST="unix:///example")
        for digest in ("sha256:" + "2" * 64, DIGEST):
            script(self.base / "bin/docker", "echo " + digest)
            subprocess.check_output(shlex.split(command), env=agent)
            if digest != DIGEST:
                with self.assertRaisesRegex(ht.Stop, "exact local images"):
                    ht.main(["resume", self.sid])
        ht.main(["resume", self.sid])
        state = ht.existing(self.sid).s
        self.assertEqual(state["recoveries"][-1]["images"], {IMAGE: DIGEST})
        self.assertEqual(state["candidate"], self.job["sha"])
        self.assertEqual(state["repairs"], 0)
