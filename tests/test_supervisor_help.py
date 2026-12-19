"""Supervisor output and navigation, with no live providers."""
from contextlib import redirect_stdout
import fcntl
import importlib.util
import io
import os
import re
import select
import struct
import subprocess
import sys
import termios
import time
import unittest
from unittest.mock import patch

from test_team import ht, WorkflowFixture


class SupervisorHelpTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.team = ht.launch(self.args)
        self.sid = self.team.s["id"]

    def render(self, query="", columns=80, lines=24, **options):
        with patch.object(ht.shutil, "get_terminal_size", return_value=os.terminal_size((columns, lines))), \
                patch("builtins.print", new=self.real_print), redirect_stdout(io.StringIO()) as out:
            ht.show_help(self.team, query, **options)
        return out.getvalue()

    real_print = staticmethod(print)

    def test_entry_is_short_and_help_is_ordered_without_dispatch(self):
        before = self.team.state.read_bytes()
        initial = self.render(intro=True)
        self.assertIn("/resume", initial)
        self.assertIn("/help", initial)
        self.assertNotIn("/delete", initial)
        self.assertNotIn("/queue edit", initial)
        self.assertLess(len(initial.splitlines()), 10)
        index = self.render()
        self.assertEqual(re.findall(r"^ +/help (\w+)", index, re.M),
                         ["inspect", "run", "queue", "repair", "environment", "steer", "capacity", "session", "cleanup"])
        self.assertNotIn("/queue edit", index)
        self.assertEqual(self.team.state.read_bytes(), before)
        self.assertFalse(self.agents.calls)

    def test_command_reference_and_search(self):
        full = self.render("all", 110)
        self.assertEqual(len([line for line in full.splitlines() if line.strip().startswith("/")]), 46)
        for _, commands in ht.HELP_TOPICS.values():
            for syntax, description, detail in commands:
                self.assertIn(syntax, full)
                self.assertIn(description, full)
                text = self.render(ht.help_key(syntax), 110)
                self.assertIn(" ".join(detail.split()), " ".join(text.split()))
        self.assertIn("/queue cancel", self.render("queue"))
        self.assertNotIn("/queue cancel", self.render("/queue"))
        self.assertIn("Positions start at 1", self.render("queue move"))
        self.assertIn("/permissions", self.render("approval"))
        self.assertIn("five repairs in total", self.render("resume"))
        self.assertIn("abandon RUN_ID", self.render("/cleanup"))
        self.assertIn("delete SESSION_ID", self.render("delete"))
        self.assertIn("No matching", self.render("not-a-command"))

    def test_suggested_actions_match_workflow(self):
        for state, expected in (("paused", "/resume"), ("stopped", "/restart"), ("completed", "/continue"),
                                ("steering", "/steering"), ("exhausted", "/resume 3"),
                                ("blocked", "/permissions"), ("cleaned", "/history"),
                                ("cleanup", "/cleanup --dry-run"), ("running", "/watch")):
            with self.subTest(state=state), patch.object(ht, "run_status", return_value=state):
                self.assertTrue(ht.next_actions(self.team)[0][0].startswith(expected))
        ht.queue_command(self.sid, "add", "More tests")
        with patch.object(ht, "run_status", return_value="completed"):
            self.assertIn("/queue run", self.render(intro=True))

    def test_wait_prompt_filters_commands_and_does_not_touch_agents(self):
        text = self.render("all", waiting=True)
        self.assertIn("/queue edit", text)
        self.assertIn("/pause", text)
        for unavailable in ("/delete", "/cleanup", "/queue run", "/continue", "/watch", "/history"):
            self.assertNotIn(unavailable, text)
        self.team.ui = ht.Dashboard(self.team)
        before = self.team.state.read_bytes()
        with patch("builtins.print") as out, patch("builtins.input", side_effect=["/help queue", "?", "/back"]):
            ht.inspect_waiting(self.team)
        self.assertIn("/queue cancel", str(out.call_args_list))
        self.assertEqual(self.team.state.read_bytes(), before)
        self.assertFalse(self.agents.calls)

    def test_width_color_and_plain_output(self):
        for width in (24, 32, 40, 60, 80, 120):
            for query in ("", "all", "queue move", "/cleanup"):
                text = self.render(query, width)
                self.assertTrue(all(len(line) < width for line in text.splitlines()), (width, query, text))
                self.assertNotIn("\033", text)
        self.assertIn("/queue move ID N\n", self.render("queue", 40))
        self.assertRegex(self.render("queue", 100), r"/queue move ID N +Move")
        with patch.object(ht, "terminal_ui", return_value=True), patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertNotIn("\033", self.render(ui=True))
        self.assertLess(len(self.render(columns=32, lines=10, intro=True).splitlines()), 10)

    def test_home_layout_keeps_selection_and_keys(self):
        rows = [dict(id=f"{n:08x}", name="项目\033[2J" + "x" * 80, project="/sample",
                     status="completed", runs=3, repositories=1, queued=2) for n in range(45)]
        for width, height in ((32, 8), (40, 12), (60, 12), (80, 24), (110, 32)):
            frame = ht.home_frame(rows, 41, "", None, False, width, height)
            self.assertIn("›  00000029", frame)
            self.assertIn("? Keys", frame)
            self.assertIn("X Clean run", frame)
            self.assertIn("D Delete session", frame)
            self.assertIn("completed", frame)
            self.assertNotIn("\033", frame)
            self.assertLess(len(frame.splitlines()), height)
            self.assertTrue(all(len(line) < width for line in frame.splitlines()))
        smallest = ht.home_frame(rows, 41, "", None, False, 25, 7)
        self.assertIn("X Clean  D Delete", smallest)
        self.assertIn("00000029", smallest)
        self.assertLess(len(smallest.splitlines()), 7)
        with patch.object(ht, "home_key", side_effect=["?", "q"]), patch("builtins.input", return_value=""), \
                patch("builtins.print") as out, redirect_stdout(io.StringIO()):
            ht.home()
        self.assertIn("Rename", str(out.call_args_list))
        self.assertIn("trash", str(out.call_args_list))
        self.assertFalse(self.agents.calls)

    def test_small_live_dashboard_preserves_blocker_and_control_hint(self):
        team = self.team
        team.waiting = True
        ui = ht.Dashboard(team)
        for n in range(15):
            team.s["jobs"][f"r0-backend-{n}"] = dict(name=f"agent-{n}", role="backend", phase="sent",
                                                     result=str(team.root / str(n)))
        ui.alerts = ["agent-0 blocked on approval"]
        with patch.object(ht.sys.stdin, "isatty", return_value=True):
            frame = ui.render(48, 14)
            self.assertIn("Blocked", frame)
            self.assertIn("Enter", frame)
            self.assertIn("Pause", frame)
            self.assertNotIn("Pause", ui.render(48, 14, watching=True))

    def test_prompt_lookup_and_unknown_command_are_read_only(self):
        with patch("builtins.input", side_effect=["/help resume", "?", "/resume-later", "/back"]), \
                patch("builtins.print") as out:
            ht.main(["open", self.sid, "--plain"])
        self.assertIn("five repairs in total", str(out.call_args_list))
        self.assertIn("Unknown command", str(out.call_args_list))
        self.assertFalse(self.agents.calls)

    @unittest.skipUnless(importlib.util.find_spec("readline"), "Python built without terminal editing")
    def test_terminal_arrows_recall_edit_restore_draft_and_skip_confirmations(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 96, 0, 0))
        env = dict(os.environ, TERM="xterm-256color", HERDTEAM_HOME=str(ht.STATE),
                   HOME=str(self.base), INPUTRC=os.devnull, COLUMNS="96")
        proc = subprocess.Popen([sys.executable, "-B", ht.__file__, "open", self.sid, "--plain"],
                                env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.kill)

        def exchange(keys=b"", until=b"paused > "):
            if keys:
                os.write(master, keys)
            output = b""
            deadline = time.monotonic() + 5
            while until not in output:
                if time.monotonic() > deadline:
                    self.fail(f"Expected {until!r} in {output!r}")
                if select.select([master], [], [], .1)[0]:
                    output += os.read(master, 8192)
            return output

        up, down = b"\x1b[A", b"\x1b[B"
        exchange()
        self.assertIn(b"Browse by topic", exchange(b"/help\r"))
        self.assertIn(b"Schedule and reorder", exchange(up + b" queue\r"))
        self.assertIn(b"Browse by topic", exchange(up + up + b"\r"))
        self.assertIn(b"five repairs in total", exchange(b"/help resume" + up + down + b"\r"))
        exchange(b"/cleanup\r", b"to continue: ")
        self.assertIn(b"Cancelled", exchange(b"wrong-answer\r"))
        self.assertIn(b"Preview only", exchange(up + b" --dry-run\r"))
        self.assertTrue(self.team.tree.exists())
        exchange(b"/back\r", b"\r\n")
        self.assertEqual(proc.wait(5), 0)

    def test_command_history_is_bounded_isolated_and_shared_with_wait_prompt(self):
        other = ht.launch(self.args)
        with patch.dict(ht._command_history, {}, clear=True), \
                patch.object(ht.sys.stdin, "isatty", return_value=True), \
                patch.object(ht.sys.stdout, "isatty", return_value=True), \
                patch.dict(sys.modules, readline=unittest.mock.Mock()) as modules:
            editor = modules["readline"]
            self.team.ui = ht.Dashboard(self.team)
            with patch("builtins.input", side_effect=["/agents", "/agents", "/back"]):
                ht.inspect_waiting(self.team)
            self.assertEqual(list(ht._command_history[self.sid]), ["/agents"])
            editor.reset_mock()
            with patch("builtins.input", return_value="/help"):
                ht.command_input(other)
            editor.add_history.assert_not_called()
            editor.reset_mock()
            with patch("builtins.input", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                ht.command_input(self.team)
            editor.add_history.assert_called_once_with("/agents")
            self.assertEqual(editor.clear_history.call_count, 2)
            with patch("builtins.input", side_effect=[f"/help {i}" for i in range(101)]):
                for _ in range(101):
                    ht.command_input(self.team)
            self.assertEqual(len(ht._command_history[self.sid]), 100)
            self.assertEqual(ht._command_history[self.sid][0], "/help 1")

    def test_piped_input_keeps_plain_behavior(self):
        with patch.object(ht.sys.stdin, "isatty", return_value=False), \
                patch("builtins.input", return_value=" /history "), patch.dict(ht._command_history, {}, clear=True):
            self.assertEqual(ht.command_input(self.team), "/history")
            self.assertFalse(ht._command_history)
