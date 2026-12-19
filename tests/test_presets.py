"""Session preset snapshots and proactive quota routing with simulated CLI responses."""
import json
import os
import time
from unittest.mock import patch

from test_team import WorkflowFixture, ht
from test_usage import agy, codex


class PresetTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.config = ht.read(ht.CONFIG)
        ht.model_catalog.return_value = {values[0] for values in self.config["models"].values()}

    def test_presets_validate_and_keep_missions_skills_and_restrictions(self):
        baseline = self.config["roles"]
        for name in ht.PRESETS:
            with self.subTest(name=name):
                roles = ht.build_preset(name, baseline, self.config, {"cross_provider": True})["roles"]
                self.assertEqual(set(roles), set(baseline))
                for role, spec in roles.items():
                    for field in ("mission", "skills"):
                        self.assertEqual(spec[field], baseline[role][field])
                    self.assertEqual(spec["choices"], self.config["models"][spec["model"]])
                self.assertEqual(roles["review"]["fallback"], "wait")
                self.assertEqual(roles["frontend"]["fallback"], "codex")
                self.assertEqual(roles["security"]["fallback"], "ask")
                self.assertEqual(roles["qa"]["kind"], "codex")
                self.assertEqual(roles["backend"]["model"], "astra" if name == "quality" else "sol")
                self.assertEqual(roles["frontend"]["model"], "hydrogen" if name == "economy" else "neon")
        self.assertEqual(baseline, ht.read(ht.CONFIG)["roles"])

    def test_cli_launch_snapshot_and_one_run_override(self):
        team = self.launch_cli("run", "--preset", "quality", "--agy-reserve", "37", "--provider", "codex", "test")
        sid = team.s["id"]
        self.assertEqual(team.s["preset"], "quality")
        self.assertEqual(team.s["reserve"], 37)
        self.assertEqual(ht.selected_providers(team.roles), ("codex",))
        self.assertEqual(team.roles["security"]["effort"], "xhigh")
        self.assertEqual(team.s["baseline"]["backend"]["model"], "sol")
        team.execute()
        with patch.object(ht, "PRESETS", {}):
            ht.main(["continue", sid, "second"])
        child = ht.Session(sid).latest
        self.assertEqual(child.s["reserve"], 37)
        self.assertEqual(child.s["mode"], "mixed")
        self.assertEqual(child.roles["review"]["selected"], "gemini-4-neon-high")
        self.assertEqual(child.roles["backend"]["selected"], "gpt-6.3-astra")

    def test_session_changes_are_isolated_and_queue_uses_new_defaults(self):
        first, other = ht.launch(self.args), ht.launch(self.args)
        sid = first.s["id"]
        original = first.state.read_bytes()
        ht.main(["preset", sid, "economy", "--dry-run"])
        self.assertFalse(ht.control_path(first).exists())
        ht.main(["preset", sid, "economy"])
        ht.main(["preset", sid, "--agy-reserve", "9"])
        self.assertEqual(first.state.read_bytes(), original)
        self.assertEqual(ht.session_plan(other.s, ht.read_controls(other))[2:], ("default", 0))
        self.assertEqual(self.config, ht.read(ht.CONFIG))
        self.assertFalse(self.agents.calls)
        first.execute()
        ht.main(["queue", sid, "add", "more"])
        ht.main(["queue", sid, "run"])
        child = ht.Session(sid).latest
        self.assertEqual(child.s["preset"], "economy")
        self.assertEqual(child.s["reserve"], 9)
        self.assertEqual(child.roles["lead"]["selected"], "gpt-6.2-sol")
        self.assertEqual(child.roles["frontend"]["selected"], "gemini-4-hydrogen-medium")
        ht.main(["preset", sid, "default"])
        self.assertEqual(ht.session_plan(child.s, ht.read_controls(child))[2:], ("default", 0))

    def test_picker_cancel_save_and_restore_prior_customizations(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        with ht.controls(sid) as (_, data):
            data.update(default_provider="agy", session_roles={"backend": dict(team.roles["backend"], effort="low")})
        before = ht.read_controls(team)
        with patch.object(ht, "settings_menu", side_effect=["balanced", "future"]), \
                patch("builtins.input", side_effect=["", "no"]):
            ht.preset_command(team, interactive=True)
        self.assertEqual(ht.read_controls(team), before)
        with patch.object(ht, "settings_menu", return_value="future"), \
                patch("builtins.input", side_effect=["/preset balanced 22", "save", "/back"]):
            ht.session_console(sid, False)
        self.assertEqual(ht.session_plan(team.s, ht.read_controls(team))[1:], ("mixed", "balanced", 22))
        with patch.object(ht.sys.stdin, "isatty", return_value=True), \
                patch.object(ht, "settings_menu", side_effect=[
                    "session", "backend", "effort", "low", ":done", ":save", ":back", ":back"]), \
                patch("builtins.input", return_value="save"):
            ht.team_editor(team)
        self.assertEqual(ht.session_plan(team.s, ht.read_controls(team))[0]["backend"]["effort"], "low")
        ht.main(["preset", sid, "default"])
        self.assertEqual(ht.read_controls(team), before)

    def test_scope_prompt_applies_to_paused_run_then_plain_resume(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        with patch.object(ht, "settings_menu", return_value="current") as menu, \
                patch("builtins.input", side_effect=["/preset balanced 22", "save", "/back"]):
            ht.session_console(sid, False)
        self.assertEqual([key for key, _ in menu.call_args.args[1]], ["future", "current"])
        saved = ht.Session(sid).latest
        self.assertEqual((saved.s["preset"], saved.s["reserve"]), ("balanced", 22))
        self.assertFalse(self.agents.calls)
        ht.main(["resume", sid])
        done = ht.Session(sid).latest
        self.assertTrue(done.s["candidate"])
        self.assertEqual(done.roles["qa"]["kind"], "codex")
        with patch.object(ht, "settings_menu", side_effect=AssertionError), \
                patch("builtins.input", side_effect=["/preset economy 10", "save", "/back"]):
            ht.session_console(sid, False)
        self.assertEqual(ht.Session(sid).latest.s["preset"], "balanced")
        self.assertEqual(ht.session_plan(done.s, ht.read_controls(done))[2:], ("economy", 10))
        with self.assertRaisesRegex(ht.Stop, "completed"):
            ht.main(["preset", sid, "quality", "--apply-current"])

    def test_waiting_supervisor_applies_snapshot_at_checkpoint(self):
        sid = ht.launch(self.args).s["id"]
        with ht.locked_session(sid) as session:
            team = session.latest
            self.assertTrue(ht.running(team.root))
            with patch.object(team, "ui", ht.Dashboard(team)), \
                    patch.object(ht, "settings_menu", return_value="current"), \
                    patch("builtins.input", side_effect=["/preset quality 32", "save"]):
                ht.inspect_waiting(team)
            self.assertEqual(ht.read_controls(team)["pending_preset"]["name"], "quality")
            self.assertNotEqual(ht.Session(sid).latest.s.get("preset"), "quality")
            team.execute()
            self.assertEqual((team.s["preset"], team.s["reserve"]), ("quality", 32))
            self.assertNotIn("pending_preset", ht.read_controls(team))
            self.assertEqual(team.s["jobs"]["r0-backend"]["route"]["selected"], "gpt-6.3-astra")

    def test_cli_scope_dry_run_future_and_current(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        before = team.state.read_bytes()
        ht.main(["preset", sid, "quality", "--apply-current", "--dry-run"])
        self.assertFalse(ht.control_path(team).exists())
        ht.main(["preset", sid, "quality", "--future-only"])
        self.assertEqual(team.state.read_bytes(), before)
        ht.main(["preset", sid, "quality", "--apply-current"])
        self.assertEqual(ht.Session(sid).latest.s["preset"], "quality")
        self.assertFalse(self.agents.calls)

    def test_explicit_mixed_resume_applies_preset_and_shows_future_separately(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        ht.main(["preset", sid, "balanced"])
        with patch("builtins.print") as output:
            ht.main(["providers", sid, "--json"])
        details = json.loads(output.call_args.args[0])
        self.assertEqual(details["preset"], "default")
        self.assertEqual(details["next_request"]["preset"], "balanced")
        ht.main(["resume", sid, "--provider", "mixed"])
        latest = ht.Session(sid).latest
        self.assertEqual(latest.s["preset"], "balanced")
        self.assertEqual(latest.s["reserve"], 20)
        self.assertEqual(latest.roles["qa"]["kind"], "codex")

    def test_concurrent_edit_invalid_threshold_and_missing_family(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        for value in (-1, 101, True, "20", 0.1):
            with self.assertRaises(ht.Stop):
                ht.validate_team(dict(self.config, routing={"agy_review_reserve": value}))
        with self.assertRaises(ht.Stop):
            ht.main(["preset", sid, "quality", "--agy-reserve", "200"])
        with self.assertRaises(ht.Stop):
            ht.preset_command(team, "bogus")
        with self.assertRaisesRegex(ht.Stop, "family"):
            ht.build_preset("balanced", team.roles, dict(self.config, models={}), {})
        def simultaneous(_):
            ht.main(["preset", sid, "economy"])
            return "save"
        with patch.object(ht, "settings_menu", return_value="future"), \
                patch("builtins.input", side_effect=simultaneous), self.assertRaisesRegex(ht.Stop, "Session changed"):
            ht.preset_command(team, "quality", 12, interactive=True)
        self.assertEqual(ht.read_controls(team)["preset"]["name"], "economy")

    def test_model_override_checked_against_active_preset_and_threshold_survives_switch(self):
        with patch.dict(os.environ, HERDTEAM_MODEL_QA="gpt-example"):
            team = self.launch_cli("run", "--preset", "economy", "--agy-reserve", "0", "--lead", "agy")
        self.assertEqual(team.roles["qa"]["selected"], "gpt-example")
        self.assertEqual(team.roles["lead"]["kind"], "agy")
        self.assertEqual(ht.session_plan(team.s, ht.read_controls(team))[0]["lead"]["kind"], "codex")
        ht.main(["preset", team.s["id"], "quality"])
        self.assertEqual(ht.session_plan(team.s, ht.read_controls(team))[2:], ("quality", 0))

    def test_home_shortcut_and_new_session_flags(self):
        team = ht.launch(self.args)
        with patch.object(ht, "home_key", side_effect=["p", "q"]), patch.object(ht, "preset_picker", return_value="quality"), \
                patch.object(ht, "settings_menu", return_value="future"), patch("builtins.input", side_effect=["24", "save"]):
            ht.home()
        self.assertEqual(ht.session_plan(team.s, ht.read_controls(team))[2:], ("quality", 24))
        frame = ht.home_frame(ht.session_rows(), 0, "", None, False, 80, 24)
        self.assertIn("P Preset · quality · AGY reserve 24%", frame)
        with patch.object(ht, "home_key", side_effect=["n", "q"]), patch.object(ht, "main") as run, \
                patch.object(ht, "settings_menu", side_effect=["economy", "mixed", "external"]), \
                patch("builtins.input", side_effect=["task", "18"]):
            ht.home()
        run.assert_called_once_with(["run", "--provider", "mixed", "--preset", "economy", "--agy-reserve", "18",
                                     "--security", "--external-assurance", "--", "task"])

    def test_config_threshold_and_disabled_override(self):
        path = self.base / "custom.json"
        ht.save(path, dict(self.config, routing={"agy_review_reserve": 44}))
        with patch.object(ht, "CONFIG", path):
            self.assertEqual(ht.launch(self.args).s["reserve"], 44)
            self.assertEqual(self.launch_cli("run", "--preset", "economy").s["reserve"], 44)
            self.assertEqual(self.launch_cli("run", "--preset", "economy", "--agy-reserve", "0").s["reserve"], 0)


class ReserveTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, HERDTEAM_USAGE="auto", HERDTEAM_AGY_GROUP="")
        env.start()
        self.addCleanup(env.stop)
        self.args.preset = "balanced"
        self.team = ht.launch(self.args)
        self.values = {"agy": agy(0.1, time.time()+300, 0.9, time.time()+600), "codex": codex(25)}
        ht.read_usage.side_effect = lambda provider: self.values[provider]

    def choose(self, role="frontend", data=None, key=None):
        spec, why = self.team.choose_route(key or "r0-" + role, role, {}, data or {})
        self.assertIsNone(why)
        return spec["kind"]

    def test_reserve_transfers_only_new_writers_and_preserves_review(self):
        self.team.execute()
        s = self.team.s
        self.assertEqual(s["jobs"]["r0-frontend"]["route"]["kind"], "codex")
        self.assertEqual(s["jobs"]["r0-review"]["route"]["kind"], "agy")
        event = next(item for item in s["routing_history"] if item["action"] == "AGY review reserve")
        self.assertEqual((event["pool"], event["window"], event["remaining"], event["threshold"]),
                         ("gemini", "5h", 10, 20))
        self.assertEqual(len(s["fallbacks"]["r0-frontend"]), 1)
        self.assertNotIn("agy", ht.quotas())
        self.assertIn("candidate", s)

    def test_weekly_boundary_and_refresh(self):
        self.team.s["reserve"] = 29
        self.values["agy"] = agy(0.29, None, 0.9, None)
        self.assertEqual(self.choose(), "agy")
        self.team.s["reserve"] = 20
        self.values["agy"] = agy(0.9, None, 0.19, None)
        ht.usage_snapshot("agy", refresh=True)
        self.assertEqual(self.choose(), "codex")
        self.assertEqual(self.team.s["routing_history"][-1]["window"], "weekly")
        self.values["agy"] = agy(0.9, None, 1, None)
        ht.usage_snapshot("agy", refresh=True)
        self.assertEqual(self.choose(key="later"), "agy")

    def test_no_switch_on_unknown_expired_count_or_unrelated_pool(self):
        self.team.roles["frontend"]["selected"] = "claude-test"
        self.assertEqual(self.choose(), "agy")
        self.team.roles["frontend"]["selected"] = ""
        self.assertEqual(self.choose(), "agy")
        self.team.roles["frontend"]["selected"] = "gemini-test"
        for payload in [agy(None), agy(0.1, 1000), {}]:
            if payload:
                payload["command"]["data"]["groups"][0]["buckets"][0]["remaining_amount"] = 1
            self.values["agy"] = payload
            ht.usage_snapshot("agy", refresh=True)
            self.assertEqual(self.choose(), "agy")

    def test_soft_reserve_respects_budget_policy_restrictions_and_codex_capacity(self):
        s = self.team.s
        for policy in ("wait", "ask", "pause"):
            self.assertEqual(self.choose(data={"policies": {s["id"]: {"frontend": policy}}}), "agy")
        s["reserve"] = 0
        self.assertEqual(self.choose(), "agy")
        s["reserve"] = 20
        s["mode"] = "agy"
        self.assertEqual(self.choose(), "agy")
        s["mode"] = "mixed"
        for rules in ({"max_fallbacks": 0}, {"repositories": {"source": ["agy"]}}):
            s["routing"] = rules
            self.assertEqual(self.choose(), "agy")
        s["routing"] = {}
        with patch.object(ht.shutil, "which", side_effect=lambda name: None if name == "codex" else name):
            self.assertEqual(self.choose(), "agy")
        self.values["codex"] = codex(100)
        ht.usage_snapshot("codex", refresh=True)
        self.assertEqual(self.choose(), "agy")
        self.assertNotIn("fallbacks", s)

    def test_review_at_zero_uses_hard_fallback_and_existing_job_is_untouched(self):
        self.team.s["jobs"]["r0-frontend"] = dict(role="frontend", phase="sent", check_pool=True)
        self.assertEqual(self.choose(), "agy")
        self.assertEqual(self.choose("review"), "agy")
        self.values["agy"] = agy(0)
        ht.usage_snapshot("agy", refresh=True)
        self.assertEqual(self.choose("review"), "codex")
        self.assertTrue(self.team.s["same_provider"])
        self.assertEqual(self.team.s["routing_history"][0]["action"], "approved fallback")
