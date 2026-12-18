"""Provider routing and recovery using isolated worktrees, fake clocks and simulated tabs."""
import json
import io
import os
import time
from pathlib import Path
from unittest.mock import Mock, patch

from test_team import WorkflowFixture, ht


class ProviderTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.team = ht.launch(self.args)
        self.sid = self.team.s["id"]

    def cooldown(self, seconds=3600):
        ht.main(["wait", self.sid, "agy", str(seconds)])

    def test_explicit_only_and_automatic_preflight(self):
        for kind, options in (("codex", {"--approve-for-me", "--config"}), ("agy", {"--mode", "--settings", "--sandbox"})):
            other = next(p for p in ht.PROVIDERS if p != kind)
            with patch.object(ht.shutil, "which", side_effect=lambda p: None if p == other else p), \
                    patch.object(ht, "cli_options", return_value=options) as check:
                self.args.provider, self.args.auto = kind, True
                team = ht.launch(self.args)
                check.assert_called_once_with(kind)
                ht.model_catalog.assert_called_with((kind,))
                team.execute()
            self.assertEqual({j["route"]["kind"] for j in team.s["jobs"].values()}, {kind})
            self.assertIn("Same-provider review", team.draft.read_text())
            self.assertIn("r0-security", team.s["jobs"])
            self.assertEqual(len(set(j["tree"] for j in team.s["jobs"].values())), len(team.s["jobs"]))
            self.assertTrue(all(ht.model_ok(kind, j["route"]["selected"]) for j in team.s["jobs"].values()))

    def test_legacy_resume_frozen_writer_and_one_run_scope(self):
        team = self.team
        for k in ("baseline", "mode", "routing"):
            team.s.pop(k)
        team.s["manual"] = True
        with patch("builtins.input", return_value="n"), self.assertRaises(ht.Stop):
            team.execute()
        team.s["jobs"]["r0-lead"].pop("route")
        team.s["manual"] = False
        team.checkpoint()
        ht.main(["resume", self.sid, "--provider", "agy"])
        s = ht.existing(self.sid).s
        self.assertEqual(s["jobs"]["r0-lead"]["route"]["kind"], "codex")
        self.assertEqual(s["jobs"]["r0-frontend"]["route"]["kind"], "agy")
        ht.main(["queue", self.sid, "add", "follow up"])
        ht.main(["queue", self.sid, "run", "--provider", "codex"])
        self.assertEqual(ht.Session(self.sid).latest.s["mode"], "codex")
        ht.main(["continue", self.sid, "mixed again"])
        self.assertEqual(ht.Session(self.sid).latest.roles["qa"]["kind"], "agy")

    def test_independent_backend_runs_while_first_job_waits_then_reset(self):
        self.team.s["parallel"] = 1
        clock = [1000.]
        original = self.agents.__call__
        def agent(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[:2] == ("agent", "prompt") and self.agents.briefs[-1]["role"] == "lead":
                path = Path(self.agents.briefs[-1]["result_path"])
                plan = ht.read(path)
                plan["waves"][0].reverse()
                ht.save(path, plan)
            return result
        def wake(_):
            self.assertIn("reply", self.team.s["jobs"]["r0-backend"])
            self.assertNotIn("r0-frontend", self.team.s["jobs"])
            self.assertNotIn("integrated", self.team.s["jobs"]["r0-backend"])
            self.assertEqual(ht.run_status(self.team), "cooldown")
            clock[0] += 18000
        with patch.object(ht, "time", Mock(time=lambda: clock[0], sleep=wake, monotonic=time.monotonic)), \
                patch.object(ht, "herdr", agent):
            self.cooldown(18000)
            self.team.execute()
        self.assertIn("candidate", self.team.s)
        self.assertNotIn("r1-lead", self.team.s["jobs"])

    def test_fallback_limited_to_approved_roles_and_recovery(self):
        self.cooldown()
        for role in ("frontend", "tests", "qa"):
            ht.main(["fallback", self.sid, role, "codex"])
        ht.main(["fallback", self.sid, "review", "ask"])
        with self.assertRaisesRegex(ht.Stop, "needs operator"):
            ht.main(["resume", self.sid])
        s = ht.existing(self.sid).s
        self.assertIn("reply", s["jobs"]["r0-qa"])
        self.assertNotIn("release", s["jobs"])
        ht.main(["fallback", self.sid, "review", "codex"])
        ht.main(["resume", self.sid])
        s = ht.existing(self.sid).s
        self.assertTrue(s["same_provider"])
        self.assertEqual([b["role"] for b in self.agents.briefs].count("qa"), 1)
        self.assertEqual(len(s["fallbacks"]), 4)

    def test_signals_and_shared_pool_backoff(self):
        spec = self.team.roles["qa"]
        for code in ("permission", "auth", "question", "outage", "unknown"):
            self.assertIsNone(ht.quota_signal({"reason": code, "argv": ["quota_exhausted"]}, spec, 100))
        signal = ht.quota_signal({"error": {"code": 429}}, spec, 100)
        self.assertEqual(signal["kind"], "throttle")
        self.assertIsNone(signal["reset"])
        signal = ht.quota_signal({"status": {"reason": "quota_exhausted", "scope": "model",
                                               "secret": "private"}}, spec, 100)
        ht.record_limit("agy", signal)
        self.assertNotIn("private", json.dumps(ht.quotas()))
        self.assertIsNotNone(ht.quota_for(dict(spec, selected="another-model")))
        for i in range(3):
            entry = ht.quota_for(spec)
            with patch.object(ht.time, "time", return_value=entry["next_check"]):
                ht.recheck_limit(entry)
                ht.recheck_limit(entry)
                self.assertEqual(ht.quota_for(spec)["checks"], i+1)
        self.assertIsNone(ht.quota_for(spec)["next_check"])
        ht.main(["retry", self.sid, "agy"])
        self.assertIsNone(ht.quota_for(spec))

    def test_partial_writer_handoff_needs_closed_tab_and_isolated_attempt(self):
        submit = ht.Team.submit
        def stop(team, job):
            submit(team, job)
            if job["role"] == "frontend":
                Path(job["result"]).unlink()
                raise ht.Stop("quota interruption")
        with patch.object(ht.Team, "submit", stop), self.assertRaisesRegex(ht.Stop, "interruption"):
            self.team.execute()
        old = self.team.s["jobs"]["r0-frontend"]
        tree = Path(old["tree"])
        (tree / "view.txt").write_text("unfinished")
        closed = []
        def runtime(*args, **kwargs):
            if args[:2] == ("agent", "get"):
                return {"agent": {"state": "idle"}}
            if args[:2] == ("agent", "list"):
                return [] if closed else [{"name": old["name"]}]
            return self.agents(*args, **kwargs)
        with patch.object(ht, "herdr", runtime):
            with self.assertRaisesRegex(ht.Stop, "close"):
                ht.main(["resume", self.sid, "--provider", "codex"])
            closed.append(True)
            ht.main(["resume", self.sid])
        s = ht.existing(self.sid).s
        new = s["jobs"]["r0-frontend"]
        self.assertEqual(new["attempt"], 2)
        self.assertNotEqual(new["tree"], old["tree"])
        self.assertEqual((tree / "view.txt").read_text(), "unfinished")
        ht.save(Path(old["result"]), {"status": "FAIL"})
        self.assertEqual(ht.existing(self.sid).s["jobs"]["r0-frontend"]["reply"]["status"], "OK")
        with self.assertRaisesRegex(ht.Stop, "Retained changes"):
            ht.cleanup_plan(ht.existing(self.sid))

    def test_tui_closed_review_retries_once_then_needs_operator(self):
        self.team.dispatch("r2-review", "review", self.team.s["base"], {})

        def closed(*args, **kwargs):
            if args[:2] == ("agent", "get"):
                raise ht.Stop("gone")
            if args[:2] == ("agent", "list"):
                return {"agents": []}
            return self.agents(*args, **kwargs)

        with patch.object(ht, "herdr", closed):
            job = self.team.s["jobs"]["r2-review"]
            Path(job["result"]).unlink()
            resumed = ht.existing(self.sid)
            resumed.collect("r2-review")
            replacement = resumed.s["jobs"]["r2-review"]
            self.assertEqual(replacement["attempt"], 2)
            replacement.pop("reply")
            replacement["phase"] = "sent"
            Path(replacement["result"]).unlink()
            resumed.checkpoint()
            with self.assertRaisesRegex(ht.Stop, "/retry r2-review"):
                ht.existing(self.sid).collect("r2-review")
        self.assertEqual(len(self.agents.briefs), 2)

    def test_mixed_resume_preserves_requested_reassignment(self):
        self.team.dispatch("r2-review", "review", self.team.s["base"], {})
        job = self.team.s["jobs"]["r2-review"]
        Path(job["result"]).unlink()
        ht.main(["reassign", self.sid, "r2-review", "codex"])

        def collect(team, ui, repairs):
            with patch.object(team, "released", return_value=True), patch.object(team, "agent_record", return_value={}):
                team.collect("r2-review")

        with patch.object(ht, "execute_run", side_effect=collect):
            ht.main(["resume", self.sid, "--provider", "mixed"])
        saved = ht.existing(self.sid).s["jobs"]["r2-review"]
        self.assertEqual(saved["route"]["kind"], "codex")
        self.assertEqual(saved["attempt"], 2)

    def test_strict_review_and_denied_repository(self):
        self.team.s["routing"] = dict(cross_provider=True)
        with self.assertRaisesRegex(ht.Stop, "different provider"):
            self.team.authorize("review", {"kind": "codex"}, {})
        self.team.s["routing"] = dict(repositories={"source": ["agy"]})
        with self.assertRaisesRegex(ht.Stop, "denied"):
            self.team.execute()
        self.assertFalse(self.agents.calls)

    def test_json_and_help_and_inspection_dont_start_agents(self):
        self.cooldown()
        with patch("builtins.print") as output:
            ht.main(["usage", self.sid, "--json"])
        data = json.loads(output.call_args.args[0])
        self.assertEqual(data["limits"]["agy"]["source"], "operator")
        self.assertIsNone(data["limits"]["agy"]["remaining"])
        self.assertFalse(self.agents.calls)

    def test_editor_persistence_backup_and_concurrent_edit(self):
        path = self.base / "custom.json"
        config = ht.read(ht.CONFIG)
        config["future"] = {"keep": True}
        ht.save(path, config)
        choices = ["installation", "frontend", "kind", "codex", "model", "sol", "effort", "high",
                   "fallback", "agy", ":done", ":save", ":back", ":back"]
        with patch.object(ht, "CONFIG", path), patch.object(ht.sys.stdin, "isatty", return_value=True), \
                patch.object(ht, "settings_menu", side_effect=choices), patch("builtins.input", side_effect=["edit", "save"]):
            ht.team_editor()
        result = ht.read(path)
        self.assertEqual(result["roles"]["frontend"]["kind"], "codex")
        self.assertEqual(result["roles"]["frontend"]["skills"], config["roles"]["frontend"]["skills"])
        self.assertEqual(result["future"], config["future"])
        self.assertEqual(ht.read(path.with_name("custom.json.bak")), config)
        with self.assertRaisesRegex(ht.Stop, "another terminal"):
            ht.save_settings(path, config, result)
        self.assertEqual(ht.read(path), result)
        self.assertFalse(self.agents.calls)

    def test_operator_hold_wins_at_reset_and_late_result_is_used_once(self):
        self.team.dispatch("r0-lead", "lead", self.team.s["base"], {"failure": None})
        path = Path(self.team.s["jobs"]["r0-lead"]["result"])
        result = ht.read(path)
        path.unlink()
        def wake(_):
            ht.save(path, result)
            ht.main(["stop", self.sid])
        with patch.object(ht, "herdr", return_value={"agent": {"state": "blocked",
                          "reason": "usage_limit_reached", "retry_after": 60}}), \
                patch.object(ht, "time", Mock(time=lambda: 1000, sleep=wake, monotonic=time.monotonic)), \
                self.assertRaisesRegex(ht.Stop, "held"):
            self.team.execute()
        self.assertEqual(ht.quotas()["codex"]["reset"], 1060)
        with self.assertRaisesRegex(ht.Stop, "restart"):
            ht.main(["resume", self.sid])
        ht.main(["restart", self.sid])
        self.assertEqual(sum(b["role"] == "lead" for b in self.agents.briefs), 1)

    def test_model_fallback_requires_independent_pool_and_budget(self):
        spec = self.team.roles["frontend"]
        policy = "model:gemini-alternative"
        data = {"policies": {self.sid: {"frontend": policy}}}
        signal = dict(kind="quota", source="Herdr", model="", observed=time.time(), reset=time.time()+600)
        ht.record_limit("agy", signal)
        choose = lambda: self.team.choose_route("r0-frontend", "frontend", {}, data)
        self.assertIsNone(choose()[0])
        ht.main(["retry", self.sid, "agy"])
        ht.record_limit("agy", dict(signal, model=spec["selected"]))
        self.team.s["routing"]["max_fallbacks"] = 0
        self.assertIsNone(choose()[0])
        self.team.s["routing"]["max_fallbacks"] = 1
        self.assertEqual(choose()[0]["selected"], "gemini-alternative")
        self.assertIsNone(choose()[0])

    def test_session_team_setting_is_inherited_only_by_future_requests(self):
        with patch.object(ht.sys.stdin, "isatty", return_value=True), \
                patch.object(ht, "settings_menu", side_effect=[
                    "session", "qa", "kind", "codex", "model", "sol", "effort", "high",
                    "fallback", "wait", ":done", ":save", ":back", ":back"]), \
                patch("builtins.input", return_value="save"):
            ht.team_editor(self.team)
        self.assertEqual(self.team.roles["qa"]["kind"], "agy")
        self.team.execute()
        ht.main(["continue", self.sid, "more"])
        self.assertEqual(ht.Session(self.sid).latest.roles["qa"]["kind"], "codex")

    def test_both_exhausted_and_stop_steering_remain_safe(self):
        self.cooldown()
        ht.main(["wait", self.sid, "codex", "60"])
        ht.main(["fallback", self.sid, "lead", "agy"])
        with patch.object(ht, "time", Mock(time=time.time, monotonic=time.monotonic,
                                            sleep=lambda _: ht.main(["stop", self.sid]))), \
                self.assertRaisesRegex(ht.Stop, "held"):
            self.team.execute()
        self.assertEqual(ht.run_status(self.team), "stopped")
        self.assertFalse(self.agents.calls)
        self.assertFalse(self.team.s["jobs"])

    def test_settings_menu_narrow_and_cancel(self):
        with patch.object(ht, "home_key", side_effect=["j", "\n", "\x1b"]), \
                patch.object(ht.sys, "stdout", io.StringIO()), \
                patch.object(ht.shutil, "get_terminal_size", return_value=os.terminal_size((30, 9))):
            options = [(k, k) for k in self.team.roles]
            self.assertEqual(ht.settings_menu("Provider", options), "backend")
            with self.assertRaises(KeyboardInterrupt):
                ht.settings_menu("Provider", options)

    def test_startup_quota_is_observed_before_prompt_and_not_replayed(self):
        def runtime(*args, **kwargs):
            if args[:2] == ("agent", "start"):
                return {"agent": {"code": "usage_limit_reached", "remaining": 0,
                                  "units": "tokens", "retry_after": 120}}
            return self.agents(*args, **kwargs)
        ht.main(["fallback", self.sid, "lead", "pause"])
        with patch.object(ht, "herdr", runtime), self.assertRaisesRegex(ht.Stop, "needs operator"):
            self.team.execute()
        self.assertFalse(self.agents.briefs)
        self.assertEqual(ht.quotas()["codex"]["remaining"], 0)
        ht.main(["retry", self.sid, "codex"])
        ht.main(["resume", self.sid])
        self.assertEqual(sum(b["role"] == "lead" for b in self.agents.briefs), 1)

    def test_ambiguous_submission_never_dispatches_a_second_prompt(self):
        def uncertain(*args, **kwargs):
            if args[:2] == ("agent", "prompt"):
                raise ht.Stop("lost prompt response")
            return self.agents(*args, **kwargs)
        with patch.object(ht, "herdr", uncertain), self.assertRaisesRegex(ht.Stop, "lost prompt"):
            self.team.execute()
        with self.assertRaisesRegex(ht.Stop, "unconfirmed delivery"):
            ht.main(["resume", self.sid, "--provider", "agy"])
        self.assertFalse(self.agents.briefs)
        self.assertFalse(ht.existing(self.sid).s.get("retired"))

    def test_preview_does_not_apply_policy_and_permission_has_priority(self):
        ht.main(["fallback", self.sid, "frontend", "codex", "--dry-run"])
        self.assertNotIn("policies", ht.read_controls(self.team))
        record = {"status": {"state": "blocked", "reason": "permission"},
                  "error": {"code": "quota_exhausted"}}
        self.assertIsNone(ht.quota_signal(record, self.team.roles["frontend"], 100))

    def test_missing_cli_excludes_discovery_and_only_holds_the_affected_job(self):
        with patch.object(ht.shutil, "which", side_effect=lambda name: None if name == "agy" else name):
            team = ht.launch(self.args)
            ht.model_catalog.assert_called_with(("codex",))
            with self.assertRaisesRegex(ht.Stop, "Missing agy"):
                team.execute()
        self.assertIn("reply", team.s["jobs"]["r0-backend"])
        self.assertNotIn("r0-frontend", team.s["jobs"])
        self.assertNotIn("integrated", team.s["jobs"]["r0-backend"])
