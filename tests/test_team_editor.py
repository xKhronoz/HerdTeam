"""Offline interactive team and preset editing with isolated installation settings."""
import os
import select
import subprocess
import sys
import time
from unittest.mock import patch

from test_team import WorkflowFixture, ht


BACK = KeyboardInterrupt


class TeamEditorTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.path = self.base / "custom.json"
        self.initial = ht.read(ht.CONFIG)
        ht.save(self.path, self.initial)
        for mock in (patch.object(ht, "CONFIG", self.path), patch.object(ht.sys.stdin, "isatty", return_value=True)):
            mock.start()
            self.addCleanup(mock.stop)

    def edit(self, actions, answers=(), team=None):
        screens = []
        choices, values = iter(actions), iter(answers)

        def menu(title, options, details="", *, initial=None):
            screens.append((title, details, initial))
            choice = next(choices)
            if choice is BACK:
                raise KeyboardInterrupt
            self.assertIn(choice, [x[0] for x in options], title)
            return choice

        with patch.object(ht, "settings_menu", side_effect=menu), patch("builtins.input", side_effect=values):
            ht.team_editor(team)
        self.assertEqual(list(choices), [])
        self.assertEqual(list(values), [])
        return screens

    def create(self, name="office", template="balanced"):
        return self.edit(["custom", ":new", template, "frontend", "kind", "codex", "model", "sol",
                          "effort", "high", "fallback", "agy", BACK, ":reserve", ":save", BACK, BACK, BACK],
                         [name, "32", "edit", "save"])

    def test_nested_back_keeps_draft_and_two_saves_stay_in_editor(self):
        screens = self.edit(["installation", "backend", "effort", "low", "model", BACK, BACK,
                             "qa", "kind", "codex", BACK, ":save", ":save", "backend",
                             "effort", "medium", BACK, ":save", BACK, BACK],
                            ["edit", "", "edit", "save", "edit", "save"])
        self.assertEqual(screens[6][0], "Edit role / backend")
        self.assertEqual(screens[7][2], "backend")
        self.assertIn("Draft retained", screens[12][1])
        self.assertEqual(sum(str(hint).startswith("Saved") for _, hint, _ in screens), 2)
        self.assertEqual(ht.read(self.path.with_suffix(".json.bak"))["roles"]["backend"]["effort"], "low")
        config = ht.read(self.path)
        self.assertEqual(config["roles"]["backend"]["effort"], "medium")
        self.assertEqual(config["roles"]["qa"]["kind"], "codex")
        self.assertEqual(config["roles"]["qa"]["mission"], self.initial["roles"]["qa"]["mission"])
        self.assertFalse(self.agents.calls)

    def test_dirty_back_keep_then_discard_does_not_write(self):
        self.edit(["installation", "lead", "effort", "low", BACK, BACK, False, BACK, True, BACK])
        self.assertEqual(ht.read(self.path), self.initial)
        self.assertFalse(self.path.with_suffix(".json.bak").exists())

    def test_create_edit_clone_and_set_default(self):
        self.create()
        config = ht.read(self.path)
        office = config["presets"]["office"]
        self.assertEqual(office["reserve"], 32)
        self.assertEqual(office["roles"]["frontend"], dict(kind="codex", model="sol", effort="high", fallback="agy"))
        self.assertEqual(config["roles"], self.initial["roles"])
        self.edit(["custom", "office", "backend", "effort", "low", BACK, ":save", BACK,
                   ":new", "office", ":reserve", ":save", BACK, BACK, "default", "night", BACK],
                  ["edit", "save", "night", "0", "edit", "save", "edit", "save"])
        config = ht.read(self.path)
        self.assertEqual(config["default_preset"], "night")
        self.assertEqual(config["presets"]["office"]["reserve"], 32)
        self.assertEqual(config["presets"]["night"]["reserve"], 0)
        self.assertEqual(config["presets"]["night"]["roles"]["backend"]["effort"], "low")
        ht.model_catalog.assert_not_called()
        self.assertFalse(self.agents.calls)
        team = self.launch_cli("run", "abc")
        self.assertEqual((team.s["preset"], team.s["reserve"]), ("night", 0))
        self.assertEqual(team.roles["backend"]["effort"], "low")
        self.assertEqual(team.roles["frontend"]["kind"], "codex")
        self.assertEqual(self.launch_cli("run", "--preset", "default").s["preset"], "default")
        self.assertEqual(self.launch_cli("run", "--preset", "quality").s["preset"], "quality")
        self.assertEqual(self.launch_cli("run", "--preset", "office", "--agy-reserve", "2").s["reserve"], 2)
        self.edit(["default", "default", BACK], ["edit", "save"])
        self.assertEqual(ht.launch(self.args).s["preset"], "default")

    def test_existing_sessions_freeze_presets_and_manual_selection_refreshes(self):
        self.create()
        old = ht.launch(self.args)
        self.edit(["default", "office", BACK], ["edit", "save"])
        team = ht.launch(self.args)
        sid = team.s["id"]
        self.edit(["custom", "office", ":reserve", "frontend", "kind", "agy", BACK, ":save", BACK, BACK, BACK],
                  ["11", "edit", "save"])
        self.assertEqual(ht.session_plan(old.s, ht.read_controls(old))[2], "default")
        team.execute()
        ht.main(["continue", sid, "more"])
        child = ht.Session(sid).latest
        self.assertEqual(child.roles["frontend"]["kind"], "codex")
        self.assertEqual(child.s["reserve"], 32)
        ht.main(["preset", sid, "office"])
        roles, _, name, reserve = ht.session_plan(child.s, ht.read_controls(child))
        self.assertEqual((name, reserve, roles["frontend"]["kind"]), ("office", 11, "agy"))
        self.assertEqual(ht.launch(self.args).s["reserve"], 11)

    def test_invalid_name_duplicate_and_cancel_create(self):
        self.create()
        saved = ht.read(self.path)
        self.edit(["custom", ":new", "default", BACK, True, BACK, BACK],
                  ["balanced", "default", "reserve", "office", "x y", "bad/name", "good"])
        self.assertEqual(ht.read(self.path), saved)

    def test_session_picker_manages_custom_presets_and_returns_after_save(self):
        team = ht.launch(self.args)
        with patch.object(ht, "settings_menu", side_effect=[
                ":manage", ":new", "balanced", "quality", ":save", BACK, BACK, "deploy", "future"]), \
                patch("builtins.input", side_effect=[KeyboardInterrupt, "deploy", "edit", "save", "", "save"]):
            ht.preset_command(team, interactive=True)
        self.assertEqual(ht.read_controls(team)["preset"]["name"], "deploy")
        self.assertEqual(ht.read_controls(team)["preset"]["roles"]["backend"]["model"], "astra")
        self.assertEqual(team.roles["backend"]["model"], "sol")

    def test_custom_cannot_modify_contracts_or_bypass_policy(self):
        self.create()
        config = ht.read(self.path)
        preset = config["presets"]["office"]
        review = preset["roles"]["review"]
        plan = ht.build_preset("office", config["roles"], config, {"cross_provider": True})
        self.assertEqual(plan["roles"]["review"]["fallback"], "wait")
        self.assertEqual(review["fallback"], "codex")
        for fields in ({"mission": "change"}, {"skills": []}, {"model": "sol"}, {"kind": "bad"}):
            preset["roles"]["review"] = dict(review, **fields)
            with self.assertRaises(ht.Stop):
                ht.validate_team(config)
        preset["roles"]["review"] = dict(kind="codex", model="sol")
        with self.assertRaisesRegex(ht.Stop, "different provider"):
            ht.build_preset("office", config["roles"], config, {"cross_provider": True})
        with self.assertRaisesRegex(ht.Stop, "default_preset"):
            ht.validate_team(dict(self.initial, default_preset="not-defined"))

    def test_session_and_run_drafts_have_separate_scopes(self):
        team = ht.launch(self.args)
        self.edit(["session", "lead", "effort", "low", BACK, "backend", "effort", "medium",
                   BACK, ":save", BACK, "run", "lead", "effort", "medium", BACK, ":save", BACK, BACK],
                  ["save", "save"], team)
        self.assertEqual(ht.read(self.path), self.initial)
        latest = ht.Session(team.s["id"]).latest
        self.assertEqual(latest.roles["lead"]["effort"], "medium")
        roles = ht.session_plan(latest.s, ht.read_controls(latest))[0]
        self.assertEqual(roles["lead"]["effort"], "low")
        self.assertEqual(roles["backend"]["effort"], "medium")
        self.assertFalse(self.agents.calls)

    def test_builtin_default_preselected_by_home_and_listed(self):
        self.edit(["default", "quality", BACK], ["edit", "save"])
        with patch.object(ht, "home_key", side_effect=["n", "q"]), patch.object(ht, "main") as run, \
                patch.object(ht, "settings_menu", side_effect=["quality", "mixed", "planned"]) as menu, \
                patch("builtins.input", side_effect=["task", ""]):
            ht.home()
        self.assertEqual(menu.call_args_list[0].kwargs["initial"], "quality")
        run.assert_called_once_with(["run", "--provider", "mixed", "--preset", "quality", "--agy-reserve", "20", "--", "task"])
        with patch("builtins.print") as output:
            ht.main(["preset"])
        output.assert_any_call("New sessions ·", "quality")

    def test_terminal_escape_ascends_one_level_and_save_returns_to_draft(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        env = dict(os.environ, TERM="xterm-256color", CI="", COLUMNS="100", LINES="28", PYTHONUTF8="1",
                   HERDTEAM_CONFIG=str(self.path), HOME=str(self.base))
        proc = subprocess.Popen([sys.executable, "-B", ht.__file__, "team"], env=env,
                                stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.kill)

        def screen(keys, expected, until=b"Esc Back"):
            if keys:
                os.write(master, keys)
            output = b""
            deadline = time.monotonic() + 5
            while until not in output:
                if time.monotonic() > deadline:
                    self.fail(f"Expected {until!r} in {output!r}")
                if select.select([master], [], [], .1)[0]:
                    output += os.read(master, 8192)
            self.assertIn(expected, output)

        enter, down, up, esc = b"\r", b"\x1b[B", b"\x1b[A", b"\x1b"
        screen(b"", b"Team settings")
        screen(enter, b"Team settings / installation")
        screen(enter, b"Edit role / lead")
        screen(enter, b"lead / Provider")
        screen(esc, b"Edit role / lead")
        screen(down, b"Model family")
        screen(down, b"Reasoning")
        screen(enter, b"lead / effort")
        screen(up, b"medium")
        screen(enter, b"Reasoning        medium")
        screen(esc, b"Unsaved changes")
        screen(b"s", b"External file", b"select it > ")
        screen(esc, b"Draft retained")
        screen(b"s", b"External file", b"select it > ")
        screen(b"edit\r", b"Type save", b"routing > ")
        screen(b"save\r", b"Saved")
        self.assertEqual(ht.read(self.path)["roles"]["lead"]["effort"], "medium")
        screen(enter, b"Edit role / lead")
        screen(esc, b"Team settings / installation")
        screen(esc, b"New-session default")
        os.write(master, esc)
        self.assertEqual(proc.wait(5), 0)
