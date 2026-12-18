"""No live accounts or provider calls. Transport tests use disposable CLI executables."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from test_team import ht, WorkflowFixture


def agy(fraction=0, reset=1050, weekly=0.8, week_reset=2000, third=1):
    return {"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": [
        {"name": "Gemini Models", "buckets": [
            {"id": "gemini-5h", "window": "5h", "remaining_fraction": fraction, "reset_time": reset},
            {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": weekly, "reset_time": week_reset}]},
        {"name": "Other", "buckets": [{"id": "3p-5h", "remaining_fraction": third}]}]}}}


def codex(used=100, reset=1050):
    return {"rateLimits": {"limitId": "codex", "primary": {
        "usedPercent": used, "resetsAt": reset, "windowDurationMins": 300}, "secondary": None}}


class TransportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bin = Path(directory.name)
        env = patch.dict(os.environ, PATH=str(self.bin), HERDTEAM_USAGE="auto")
        env.start()
        self.addCleanup(env.stop)
        for key in ("HOME", "STATE"):
            mock = patch.object(ht, key, self.bin)
            mock.start()
            self.addCleanup(mock.stop)

    def cli(self, name, script):
        path = self.bin / name
        path.write_text(f"#!{ht.sys.executable}\nimport json,sys,time\n" + script)
        path.chmod(0o700)

    def test_agy_command_sanitized_output_and_json(self):
        payload = agy(0.4, "2030-01-01T00:00:00Z")
        payload["email"] = "private"
        self.cli("agy", 'assert sys.argv[1:] == ["usage", "--json"]\nprint(json.dumps(' + repr(payload) + '))')
        with patch("builtins.print") as output:
            ht.main(["usage", "--provider", "agy", "--json"])
        result = json.loads(output.call_args.args[0])["usage"]
        self.assertEqual(set(result), {"agy"})
        row = result["agy"]["groups"]["gemini"]["windows"]["5h"]
        self.assertEqual(row["remaining"], 40)
        self.assertEqual(row["reset"], 1893456000)
        self.assertNotIn("private", (self.bin / "usage-agy.json").read_text())

    def test_codex_handshake_and_interleaved_notifications(self):
        self.cli("codex", """
assert sys.argv[1:] == ["app-server", "--listen", "stdio://"]
assert json.loads(input())["method"] == "initialize"
print(json.dumps({"id":1, "result":{}}), flush=True)
assert json.loads(input()) == {"method":"initialized"}
assert json.loads(input())["method"] == "account/rateLimits/read"
print(json.dumps({"method":"account/rateLimits/updated","params":{}}))
print(json.dumps({"id":99, "error":{"message":"unrelated"}}))
print(json.dumps({"id":2, "result":{"accountId":"private", "rateLimits":{"limitId":"codex",
 "primary":{"usedPercent":71, "windowDurationMins":10080, "resetsAt":1900000000}}}}), flush=True)
""")
        result = ht.usage_snapshot("codex")
        self.assertEqual(result["groups"]["codex"]["windows"]["weekly"]["remaining"], 29)
        self.assertNotIn("private", (self.bin / "usage-codex.json").read_text())

    def test_failure_timeout_malformed_and_unsupported_have_no_quota_effect(self):
        for body in ('print("broken")', 'print("{}")', 'print("x"*1000100)', 'time.sleep(10)',
                     'print("sensitive",file=sys.stderr); sys.exit(2)'):
            self.cli("agy", body)
            with patch.object(ht, "USAGE_TIMEOUT", 0.3):
                snapshot = ht.usage_snapshot("agy", refresh=True)
                self.assertEqual(snapshot["status"], "unavailable")
                self.assertFalse(snapshot["groups"])
                self.assertNotIn("sensitive", json.dumps(snapshot))
        self.assertEqual(ht.usage_snapshot("codex")["status"], "unavailable")


class UsageTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.clock = [1000.]
        for mock in (patch.dict(os.environ, HERDTEAM_USAGE="auto", HERDTEAM_AGY_GROUP=""),
                     patch.object(ht, "time", Mock(time=lambda: self.clock[0], monotonic=time.monotonic))):
            mock.start()
            self.addCleanup(mock.stop)
        self.values = {"agy": agy(), "codex": codex()}
        ht.read_usage.side_effect = lambda p: self.values[p]
        self.frontend = {"kind": "agy", "selected": "gemini-test"}
        self.lead = {"kind": "codex", "selected": "gpt-test"}

    def test_group_selection_and_latest_reset(self):
        self.values["agy"] = agy(weekly=0)
        self.assertEqual(ht.usage_limit(self.frontend)["reset"], 2000)
        for model in ("claude-test", "gpt-test", ""):
            self.assertIsNone(ht.usage_limit(dict(self.frontend, selected=model)))
        with patch.dict(os.environ, HERDTEAM_AGY_GROUP="gemini"):
            self.assertIsNotNone(ht.usage_limit({"kind": "agy"}))
        self.assertEqual(ht.read_usage.call_count, 1)

    def test_missing_is_unknown_and_zero_count_is_exhausted(self):
        self.values["agy"] = agy(None, None)
        self.assertIsNone(ht.usage_limit(self.frontend))
        self.values["agy"]["command"]["data"]["groups"][0]["buckets"][0]["remaining_amount"] = 0
        ht.usage_snapshot("agy", refresh=True)
        self.assertIsNone(ht.usage_limit(self.frontend)["reset"])
        for _ in range(3):
            self.clock[0] += 60
            hold = ht.usage_limit(self.frontend)
        self.assertIsNone(hold["next_check"])

    def test_reset_requires_refresh_and_positive_evidence(self):
        self.assertEqual(ht.usage_limit(self.frontend)["reset"], 1050)
        self.clock[0] = 1049
        self.assertTrue(ht.usage_limit(self.frontend))
        ht.read_usage.assert_called_once_with("agy")
        self.clock[0] = 1050
        with patch.object(ht, "read_usage", side_effect=TimeoutError):
            self.assertTrue(ht.usage_limit(self.frontend))
        self.values["agy"] = agy(None)
        self.clock[0] += 60
        self.assertTrue(ht.usage_limit(self.frontend))
        self.values["agy"] = agy(1)
        self.clock[0] += 60
        self.assertIsNone(ht.usage_limit(self.frontend))

    def test_codex_multiple_pools_and_reordered_windows(self):
        self.values["codex"]["rateLimitsByLimitId"] = {
            "codex": {"primary": {"usedPercent": 100, "windowDurationMins": 10080, "resetsAt": 4000},
                      "secondary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": 1050}},
            "other": {"primary": {"usedPercent": 25}}}
        self.assertEqual(ht.usage_limit(self.lead)["reset"], 4000)
        self.assertIsNone(ht.usage_limit(dict(self.lead, selected="other")))
        self.assertEqual(ht.usage_snapshot("codex")["groups"]["codex"]["windows"]["weekly"]["reset"], 4000)

    def test_codex_explicit_denial_and_unknown_permission(self):
        self.values["codex"] = dict(codex(40), ordinaryUsageAllowed=False)
        self.assertTrue(ht.usage_limit(self.lead))
        self.clock[0] += 60
        self.values["codex"] = dict(codex(20), ordinaryUsageAllowed=None)
        self.assertTrue(ht.usage_limit(self.lead))
        self.clock[0] += 60
        self.values["codex"] = dict(codex(20), ordinaryUsageAllowed=True)
        self.assertIsNone(ht.usage_limit(self.lead))

    def test_manual_cooldown_wins_and_opt_out_makes_no_calls(self):
        team = ht.launch(self.args)
        ht.main(["wait", team.s["id"], "agy", "30"])
        with patch.dict(os.environ, HERDTEAM_USAGE="off"):
            self.assertIsNone(ht.usage_limit(self.frontend))
            self.assertEqual(ht.quota_for(self.frontend)["source"], "operator")
            ht.main(["usage", "--refresh"])
        ht.read_usage.assert_not_called()

    def test_wait_then_resume_codex_only_and_inspect_session(self):
        self.args.provider = "codex"
        team = ht.launch(self.args)
        def reset(_):
            self.assertFalse(self.agents.calls)
            self.assertIn("r0-lead", team.s["waiting"])
            self.clock[0] = 1050
            self.values["codex"] = codex(0)
        ht.time.sleep.side_effect = reset
        team.execute()
        self.assertIn("candidate", team.s)
        self.assertEqual(len(team.s["jobs"]), len(self.agents.briefs))
        ht.main(["usage", team.s["id"], "--refresh"])
        self.assertEqual([c.args[0] for c in ht.read_usage.call_args_list], ["codex"] * 3)

    def test_fallback_checks_target_quota_before_dispatch(self):
        team = ht.launch(self.args)
        data = {"policies": {team.s["id"]: {"frontend": "codex"}}}
        def choose():
            return team.choose_route("r0-frontend", "frontend", {}, data)
        self.assertIsNone(choose()[0])
        self.values["codex"] = codex(15)
        ht.usage_snapshot("codex", refresh=True)
        self.assertEqual(choose()[0]["kind"], "codex")
        self.assertEqual(team.s["routing_history"][0]["action"], "approved fallback")

    def test_healthy_agy_and_exhausted_codex_independent_work(self):
        self.args.provider = "agy"
        self.values["agy"] = agy(1)
        team = ht.launch(self.args)
        team.execute()
        ht.read_usage.assert_called_once_with("agy")
        self.assertIn("candidate", team.s)

    def test_idle_turn_waits_for_capacity_and_accepts_late_report_once(self):
        self.values["codex"] = codex(0)
        self.args.provider = "codex"
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        path = Path(team.s["jobs"]["r0-lead"]["result"])
        report = ht.read(path)
        path.unlink()
        self.values["codex"] = codex()
        def late(_):
            self.assertIn("r0-lead", team.s["waiting"])
            ht.save(path, report)
            self.clock[0] = 1050
            self.values["codex"] = codex(0)
        ht.time.sleep.side_effect = late
        with patch.object(ht, "herdr", return_value={"agent": {"state": "idle"}}):
            self.assertEqual(team.collect("r0-lead"), report)
        self.assertEqual(len(self.agents.briefs), 1)

    def test_approved_transfer_pins_the_checked_agy_model(self):
        team = ht.launch(self.args)
        data = {"policies": {team.s["id"]: {"lead": "agy"}}}
        self.assertIsNone(team.choose_route("r0-lead", "lead", {}, data)[0])
        self.values["agy"] = agy(1)
        ht.usage_snapshot("agy", refresh=True)
        spec, _ = team.choose_route("r0-lead", "lead", {}, data)
        self.assertEqual(spec["selected"], team.roles["review"]["selected"])
        self.assertTrue(spec["selected"].startswith("gemini-"))

    def test_in_turn_limit_refresh_uses_correct_group_and_reset(self):
        self.values["agy"] = agy(1)
        team = ht.launch(self.args)
        self.assertIsNone(ht.usage_limit(self.frontend))
        self.values["agy"] = agy(0)
        job = {"role": "frontend"}
        team.observe_limit(job, {"state": "blocked", "reason": "usage_limit_reached"})
        self.assertTrue(job["cooldown"])
        self.assertEqual(ht.usage_limit(self.frontend)["reset"], 1050)
        self.assertIsNone(ht.usage_limit(dict(self.frontend, selected="claude-test")))
        self.assertNotIn("agy", ht.quotas())

    def test_previous_route_does_not_probe_excluded_provider_on_resume(self):
        self.args.provider = "codex"
        team = ht.launch(self.args)
        old = {"role": "frontend", "route": self.frontend}
        team.observe_limit(old, {"state": "blocked", "reason": "usage_limit_reached"})
        ht.read_usage.assert_not_called()
