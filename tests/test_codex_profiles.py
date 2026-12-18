"""Local Codex launch arguments and policy holds. No provider accounts or live agents."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_team import WorkflowFixture, ht


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, CODEX_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(ht.codex_file_profiles.cache_clear)
        self.role = dict(kind="codex", selected="gpt-6.3-astra", effort="high")

    def test_file_profiles_detected_by_capability_and_legacy_tables_ignored(self):
        for help_text, modern in [("--profile <CONFIG_PROFILE_V2>", True),
                                  ("--profile <NAME> Layer $CODEX_HOME/<name>.config.toml", True),
                                  ("--profile <CONFIG_PROFILE> --config", False), ("--config", False)]:
            ht.codex_file_profiles.cache_clear()
            with self.subTest(help_text=help_text), patch.object(ht, "cli_help", return_value=help_text) as probe:
                args = ht.flags(self.role, self.home)
                self.assertEqual("--profile" in args, modern)
                self.assertEqual('model_reasoning_effort="high"' in args, not modern)
                self.assertEqual(ht.flags(self.role, self.home), args)
                probe.assert_called_once_with("codex")

    def test_profiles_are_atomic_per_effort_and_never_change_base_settings(self):
        base = self.home / "config.toml"
        base.write_text('model_reasoning_effort = "low"\n')
        old = base.read_bytes()
        with patch.object(ht, "codex_file_profiles", return_value=True), ThreadPoolExecutor(6) as pool:
            for level in ht.EFFORTS:
                role = dict(self.role, effort=level)
                launches = list(pool.map(lambda _: ht.flags(role, self.home, tree=self.home, auto=True), range(8)))
                self.assertTrue(all(args == launches[0] for args in launches))
                args = launches[0]
                self.assertIn("--approve-for-me", args)
                self.assertFalse(any("model_reasoning_effort" in arg for arg in args))
                name = args[args.index("--profile") + 1]
                path = self.home / (name + ".config.toml")
                self.assertEqual(path.read_text(), f'model_reasoning_effort = "{level}"\n')
                self.assertEqual(path.stat().st_mode & 0o077, 0)
                inode = path.stat().st_ino
                ht.flags(role, self.home)
                self.assertEqual(path.stat().st_ino, inode)
        self.assertEqual(base.read_bytes(), old)
        self.assertEqual(len(list(self.home.iterdir())), len(ht.EFFORTS) + 1)

    def test_conflict_symlink_and_invalid_effort_fail_closed(self):
        with patch.object(ht, "codex_file_profiles", return_value=True):
            path = self.home / "herdteam-effort-high.config.toml"
            path.write_text('model = "personal"\n')
            with self.assertRaisesRegex(ht.Stop, "Conflicting"):
                ht.flags(self.role, self.home)
            self.assertEqual(path.read_text(), 'model = "personal"\n')
            path.unlink()
            target = self.home / "other"
            target.write_text('model_reasoning_effort = "high"\n')
            path.symlink_to(target)
            with self.assertRaisesRegex(ht.Stop, "Conflicting"):
                ht.flags(self.role, self.home)
            with self.assertRaisesRegex(ht.Stop, "Invalid"):
                ht.flags(dict(self.role, effort="../bad"), self.home)
            self.assertTrue(path.is_symlink())

    def test_no_profile_needed_for_agy_or_defaults(self):
        with patch.object(ht, "codex_file_profiles", side_effect=AssertionError):
            for spec in (dict(self.role, kind="agy"), dict(self.role, selected=""), dict(self.role, effort=None)):
                self.assertNotIn("--profile", ht.flags(spec, self.home))
        self.assertFalse(list(self.home.iterdir()))


class PolicyTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.team = self.launch_cli("run", "--provider", "codex", "check")
        self.sid = self.team.s["id"]
        self.key = "r5-review"
        self.team.dispatch(self.key, "review", self.team.s["base"], {})
        self.job = self.team.s["jobs"][self.key]
        self.path = Path(self.job["result"])
        self.good = ht.read(self.path)
        self.denied = dict(self.good, status="BLOCKED", blocker="provider_policy", summary="Review incomplete.")

    def test_explicit_policy_report_holds_until_validated_replacement(self):
        self.assertIn("provider_policy", ht.read(Path(self.job["brief"]))["rules"])
        ht.save(self.path, self.denied)
        with self.assertRaisesRegex(ht.Stop, "provider policy"):
            self.team.collect(self.key)
        resumed = ht.existing(self.sid)
        self.assertEqual(ht.run_status(resumed), "blocked")
        self.assertIn("provider policy", " ".join(resumed.diagnostics()))
        self.assertIn("Policy", ht.Dashboard(resumed).verdict(self.job)[0])
        with patch("builtins.print") as output:
            ht.main(["providers", self.sid, "--json"])
        self.assertEqual(json.loads(output.call_args.args[0])["jobs"][self.key]["blocker"], "provider_policy")
        ht.save(self.path, dict(self.denied, status="OK"))
        with self.assertRaisesRegex(ht.Stop, "requires status BLOCKED"):
            resumed.collect(self.key)
        ht.save(self.path, dict(self.good, sha="wrong"))
        with self.assertRaisesRegex(ht.Stop, "Wrong result SHA"):
            resumed.collect(self.key)
        ht.save(self.path, self.good)
        self.assertEqual(resumed.collect(self.key), self.good)
        self.assertNotIn("policy_blocked", resumed.s["jobs"][self.key])
        self.assertEqual(len(self.agents.briefs), 1)

    def test_policy_signal_survives_closed_tab_and_does_not_consume_quota_or_fallback(self):
        self.path.unlink()
        record = {"status": {"state": "idle"}, "error": {"code": "content_policy_violation"},
                  "records": {"usage": {"code": "quota_exhausted"}}}
        ht.main(["retry", self.sid, self.key])
        with patch.object(ht, "herdr", return_value={"agent": record}), self.assertRaisesRegex(ht.Stop, "provider policy"):
            self.team.collect(self.key)
        self.assertFalse(ht.quotas())
        resumed = ht.existing(self.sid)
        resumed.s["jobs"][self.key]["reroute"] = True
        with patch.object(resumed, "agent_record", return_value={}), patch.object(resumed, "released", return_value=True):
            with self.assertRaisesRegex(ht.Stop, "provider policy"):
                resumed.collect(self.key)
            self.assertFalse(resumed.s.get("retired"))
            with self.assertRaisesRegex(ht.Stop, "provider policy"):
                ht.main(["reassign", self.sid, self.key, "agy"])
            ht.main(["retry", self.sid, self.key])
            resumed.collect(self.key)
        self.assertEqual(len(self.agents.briefs), 2)
        self.assertEqual(resumed.s["jobs"][self.key]["route"]["kind"], "codex")

    def test_policy_is_not_inferred_from_untrusted_text_or_idle(self):
        record = {"state": "idle", "message": "content_policy_violation", "argv": ["safety_blocked"]}
        self.assertIsNone(ht.blocked_reason(record))
        self.path.unlink()
        with patch.object(ht, "herdr", return_value={"agent": record}):
            hint = " ".join(self.team.diagnostics())
        self.assertIn("provider safety notice", hint)
        self.assertIn("/help agents", hint)
        self.assertNotIn("policy_blocked", self.job)
        self.assertIsNone(ht.quota_signal({"error": {"code": "content_filter"},
                                           "status": {"code": "rate_limited"}}, self.team.roles["review"], 1))

    def test_late_policy_report_stops_closed_reviewer_recovery(self):
        self.path.unlink()
        resumed = ht.existing(self.sid)
        def close(job):
            ht.save(self.path, self.denied)
            return True
        with patch.object(resumed, "released", side_effect=close):
            spec, why = resumed.choose_route(self.key, "review", {}, {}, closed_review=True)
        self.assertIsNone(spec)
        self.assertIn("provider policy", why)
        self.assertNotIn(self.key, resumed.s.get("retired", {}))
        self.assertTrue(ht.existing(self.sid).s["jobs"][self.key]["policy_blocked"])

    def test_automatic_fallback_cannot_transfer_a_policy_hold(self):
        ht.save(self.path, self.denied)
        self.team.s["mode"] = "mixed"
        self.team.roles["review"]["fallback"] = "agy"
        self.team.checkpoint()
        ht.main(["wait", self.sid, "codex", "60"])
        with patch.object(self.team, "released", return_value=True), self.assertRaisesRegex(ht.Stop, "provider policy"):
            self.team.collect(self.key)
        self.assertEqual(len(self.agents.briefs), 1)
        self.assertFalse(self.team.s.get("fallbacks"))

    def test_invalid_policy_report_cannot_pin_a_different_candidate(self):
        ht.save(self.path, dict(self.denied, sha="wrong"))
        with self.assertRaisesRegex(ht.Stop, "candidate SHA"):
            self.team.collect(self.key)
        self.assertNotIn("policy_blocked", self.job)
