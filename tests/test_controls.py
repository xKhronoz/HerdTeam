"""Offline queue, steering and session lifecycle scenarios."""
from pathlib import Path
import io
import os
import re
import subprocess
from unittest.mock import patch

from test_team import WorkflowFixture, ht


class ControlTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.team = ht.launch(self.args)
        self.sid = self.team.s["id"]

    def controls(self):
        return ht.read_controls(self.team)

    @staticmethod
    def approve(prompt):
        if "apply " in prompt:
            return re.search(r"apply [0-9a-f]{8}", prompt)[0]
        if "Proceed with r0 plan" in prompt:
            return "y"
        raise AssertionError(prompt)

    def test_live_edit_reorder_cancel_then_sequential_verified_runs(self):
        with ht.supervisor_lock(self.team.root):
            ht.main(["queue", self.sid, "add", "First"])
            ht.main(["queue", self.sid, "add", "Change me"])
            ht.main(["queue", self.sid, "add", "Discard"])
            a, b, c = [t["id"] for t in self.controls()["tasks"]]
            with patch("builtins.input", side_effect=[
                    f"/queue edit {b} Second feature", f"/queue move {b} 1", f"/queue cancel {c}",
                    "/queue", "/back"]):
                ht.main(["open", self.sid])
            with self.assertRaises(ht.Stop):
                ht.main(["queue", self.sid, "move", a, "0"])
            with self.assertRaisesRegex(ht.Stop, "active"):
                ht.main(["queue", self.sid, "run"])
        self.assertEqual(ht.session_rows()[0]["queued"], 2)
        ht.main(["resume", self.sid])
        session = ht.Session(self.sid)
        self.assertEqual(len(session.ids), 3)
        self.assertEqual([t["status"] for t in self.controls()["tasks"]], ["done", "done", "cancelled"])
        for i, prompt in enumerate(("Second feature", "First"), 1):
            child = session.at(i)
            self.assertEqual(child.s["request"]["prompt"], prompt)
            self.assertEqual(child.s["base"], session.at(i - 1).s["candidate"])
        ht.main(["queue", self.sid, "run"])
        self.assertEqual(ht.Session(self.sid).ids, session.ids)
        self.assertEqual((self.repo / "local only").read_text(), "retain me")

    def test_crash_after_register_and_blocked_qa_resume_same_task(self):
        self.team.execute()
        ht.main(["queue", self.sid, "add", "One"])
        ht.main(["queue", self.sid, "add", "Two"])
        save = ht.save

        def crash(path, contents):
            if path.name == "control.json":
                raise OSError("simulated crash")
            save(path, contents)

        with patch.object(ht, "save", crash), self.assertRaisesRegex(OSError, "crash"):
            ht.main(["queue", self.sid, "run"])
        registered = ht.Session(self.sid).ids
        self.assertEqual(len(registered), 2)
        self.agents.qa = "blocked"
        with self.assertRaisesRegex(ht.Stop, "Needs approval"):
            ht.main(["queue", self.sid, "run"])
        self.assertEqual(ht.Session(self.sid).ids, registered)
        tasks = self.controls()["tasks"]
        self.assertEqual([t["status"] for t in tasks], ["running", "pending"])
        with self.assertRaisesRegex(ht.Stop, "pending"):
            ht.main(["queue", self.sid, "cancel", tasks[0]["id"]])
        current = ht.Session(self.sid).latest
        result = Path(current.s["jobs"]["r0-qa"]["result"])
        ht.save(result, dict(ht.read(result), status="OK"))
        self.agents.qa = "pass"
        ht.main(["resume", self.sid])
        self.assertEqual(len(ht.Session(self.sid).ids), 3)
        self.assertEqual([t["status"] for t in self.controls()["tasks"]], ["done", "done"])

    def test_failed_verification_never_advances_queue(self):
        self.agents.qa = "missing"
        with patch("builtins.input", side_effect=["/next Test later", "/back"]):
            ht.main(["open", self.sid])
        with self.assertRaisesRegex(ht.Stop, "Incomplete QA"):
            ht.main(["resume", self.sid])
        with self.assertRaisesRegex(ht.Stop, "unfinished"):
            ht.main(["queue", self.sid, "run"])
        self.assertEqual(ht.Session(self.sid).ids, [self.sid])
        self.assertEqual(self.controls()["tasks"][0]["status"], "pending")

    def test_steer_during_planning_parallel_writers_qa_and_delivery(self):
        for role, stage in (("lead", "planning"), ("frontend", "writing"),
                            ("qa", "verification"), ("release", "delivery")):
            with self.subTest(stage=stage):
                old = ht.launch(self.args)
                sid = old.s["id"]
                events = []

                def intercept(*args, **kwargs):
                    reply = self.agents(*args, **kwargs)
                    if args[:2] == ("agent", "prompt") and self.agents.briefs[-1]["role"] == role and not events:
                        events.append(role)
                        ht.main(["steer", sid, "Use UTC"])
                    return reply

                with patch.object(ht, "herdr", intercept), patch("builtins.input", side_effect=self.approve):
                    ht.main(["resume", sid])
                session = ht.Session(sid)
                self.assertEqual(len(session.ids), 2)
                item, = ht.read_controls(old)["requests"]
                self.assertEqual((item["stage"], item["status"]), (stage, "verified"))
                self.assertIn("Use UTC", session.latest.s["request"]["prompt"])
                self.assertEqual(session.latest.s["base"], old.s["base"])
                self.assertEqual(session.latest.s["revision"], 1)
                self.assertEqual(session.latest.s["approved"], ["r0 plan"])
                self.assertNotIn("candidate", session.first.s)
                self.assertFalse(old.draft.exists())
                self.assertTrue(session.latest.draft.exists())
                original = session.first.s["jobs"]
                if stage == "writing":
                    self.assertIn("r0-backend", item["jobs"])
                    self.assertIn("r0-frontend", item["jobs"])
                for key, job in original.items():
                    self.assertTrue(Path(job["result"]).is_file())
                    self.assertNotEqual(job["result"], session.latest.s["jobs"][key]["result"])
                self.assertEqual(session.latest.s["jobs"]["r0-qa"]["reply"]["status"], "OK")

    def test_pending_preview_blocks_delivery_until_withdrawn(self):
        with patch.object(ht.Team, "finish", side_effect=ht.Stop("before draft")), self.assertRaises(ht.Stop):
            ht.main(["resume", self.sid])
        with patch("builtins.input", side_effect=EOFError), self.assertRaises(EOFError):
            ht.main(["clarify", self.sid, "Only UTC"])
        token = self.controls()["requests"][0]["id"]
        with self.assertRaisesRegex(ht.Stop, "preview"):
            ht.main(["resume", self.sid])
        with self.assertRaisesRegex(ht.Stop, "proposal"):
            ht.main(["steer", self.sid, "Competing change"])
        self.assertFalse(self.team.draft.exists())
        team = ht.existing(self.sid)
        team.s["stage"] = "changed"
        team.checkpoint()
        with self.assertRaisesRegex(ht.Stop, "Stale"):
            ht.main(["apply", self.sid, token])
        ht.main(["withdraw", self.sid, token])
        ht.main(["resume", self.sid])
        self.assertTrue(self.team.draft.exists())
        self.assertEqual(self.controls()["requests"][0]["status"], "withdrawn")
        with self.assertRaisesRegex(ht.Stop, "verified"):
            ht.main(["steer", self.sid, "Too late"])

    def test_approved_revision_crash_and_plan_rejection_before_writes(self):
        with patch("builtins.input", side_effect=self.approve):
            ht.main(["clarify", self.sid, "Use UTC"])
        save = ht.save

        def crash(path, contents):
            if path.name == "control.json":
                raise OSError("simulated crash")
            save(path, contents)

        with patch.object(ht, "save", crash), self.assertRaisesRegex(OSError, "crash"):
            ht.main(["resume", self.sid])
        with patch("builtins.input", return_value="n"), self.assertRaisesRegex(ht.Stop, "Paused"):
            ht.main(["resume", self.sid])
        self.assertEqual([b["role"] for b in self.agents.briefs], ["lead"])
        self.assertEqual(self.controls()["requests"][0]["status"], "applied")
        with patch("builtins.input", return_value="y"):
            ht.main(["resume", self.sid])
        self.assertEqual(len(ht.Session(self.sid).ids), 2)
        self.assertEqual(self.controls()["requests"][0]["status"], "verified")

    def test_pause_before_submission_then_stop_requires_restart(self):
        original = ht.Team.claim_prompt

        def pause(team, job):
            ht.main(["pause", self.sid])
            original(team, job)

        with patch.object(ht.Team, "claim_prompt", pause), self.assertRaisesRegex(ht.Stop, "held"):
            ht.main(["resume", self.sid])
        self.assertFalse(self.agents.briefs)
        ht.main(["stop", self.sid])
        self.assertEqual(ht.session_rows()[0]["status"], "stopped")
        with self.assertRaisesRegex(ht.Stop, "restart"):
            ht.main(["resume", self.sid])
        ht.main(["restart", self.sid])
        self.assertEqual([b["role"] for b in self.agents.briefs].count("lead"), 1)
        self.assertTrue(self.team.draft.exists())

    def test_other_terminal_decides_while_supervisor_waits(self):
        with patch("builtins.input", side_effect=EOFError), self.assertRaises(EOFError):
            ht.main(["steer", self.sid, "Use UTC"])
        token = self.controls()["requests"][0]["id"]
        with patch.object(ht.time, "sleep", side_effect=lambda _: ht.main(["apply", self.sid, token])), \
                self.assertRaises(ht.Redirect):
            ht.check_controls(self.team)
        with self.assertRaisesRegex(ht.Stop, "matching"):
            ht.main(["apply", self.sid, token])
        ht.main(["withdraw", self.sid, token])
        ht.check_controls(self.team)
        self.assertEqual(self.controls()["requests"][0]["status"], "withdrawn")

    def test_home_cleanup_and_delete_only_after_exact_confirmation(self):
        with ht.supervisor_lock(self.team.root), self.assertRaisesRegex(ht.Stop, "active"):
            ht.main(["delete", self.sid])
        with self.assertRaisesRegex(ht.Stop, "Clean every"):
            ht.main(["delete", self.sid])
        with patch("builtins.input", side_effect=["/cleanup --dry-run", "/cleanup", "wrong", "/back"]):
            ht.main(["open", self.sid])
        self.assertTrue(self.team.tree.exists())
        with patch.object(ht, "home_key", side_effect=["x", "d", "q"]), \
                patch.object(ht.sys, "stdout", new=io.StringIO()), \
                patch("builtins.input", side_effect=["", "abandon " + self.sid, "", "wrong", ""]):
            ht.home()
        self.assertFalse(self.team.tree.exists())
        self.assertTrue(self.team.state.exists())
        ht.main(["delete", self.sid, "--dry-run"])
        with patch("builtins.input", side_effect=["/delete", "delete " + self.sid]):
            ht.main(["open", self.sid])
        self.assertFalse(ht.session_rows(include_cleaned=True))
        self.assertEqual(len(list((ht.STATE / "trash").glob("*/*/run.json"))), 1)
        self.assertEqual(ht.git(self.repo, "rev-parse", self.team.s["branch"]), self.team.s["base"])

    def test_pending_blocks_cleanup_and_dirty_files_survive(self):
        ht.main(["queue", self.sid, "add", "Do later"])
        with self.assertRaisesRegex(ht.Stop, "pending tasks"):
            ht.main(["cleanup", self.sid])
        ht.main(["queue", self.sid, "cancel", self.controls()["tasks"][0]["id"]])
        (self.team.tree / "keep").write_text("important")
        with self.assertRaisesRegex(ht.Stop, "Retained changes"):
            ht.main(["cleanup", self.sid])
        self.assertTrue((self.team.tree / "keep").exists())

    def test_concurrent_terminals_append_without_overwrite(self):
        with ht.supervisor_lock(self.team.root):
            workers = [subprocess.Popen([ht.sys.executable, "-B", ht.__file__, "queue", self.sid, "add", str(n)],
                                        env=dict(os.environ, HERDTEAM_HOME=str(ht.STATE)),
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE) for n in range(6)]
            for worker in workers:
                _, err = worker.communicate(timeout=20)
                self.assertEqual(worker.returncode, 0, err)
        self.assertCountEqual([task["prompt"] for task in self.controls()["tasks"]], list("012345"))

    def test_workspace_revision_and_follow_up_keep_verified_map(self):
        self.workspace()
        self.args.repo = ["source", "web ui"]
        team = ht.launch(self.args)
        sid = team.s["id"]
        with patch("builtins.input", side_effect=self.approve), patch("builtins.print") as output:
            ht.main(["steer", sid, "Revise greeting"])
            ht.main(["queue", sid, "add", "Document greeting"])
            ht.main(["resume", sid])
        session = ht.Session(sid)
        self.assertEqual(len(session.ids), 3)
        self.assertEqual(session.latest.s["base"], session.at(1).s["candidate"])
        item, = ht.read_controls(team)["requests"]
        self.assertCountEqual(item["repositories"], ["source", "web ui"])
        self.assertIn("web ui", str(output.call_args_list))
        self.assertEqual(item["status"], "verified")
        self.assertEqual(ht.run_status(session.first), "superseded")

    def test_multi_run_delete_requires_every_run_clean_and_preserves_branches(self):
        self.team.execute()
        ht.main(["continue", self.sid, "More"])
        child = ht.Session(self.sid).ids[-1]
        with patch("builtins.input", return_value=child):
            ht.main(["cleanup", child])
        with self.assertRaisesRegex(ht.Stop, "Clean every"):
            ht.main(["delete", self.sid])
        with patch("builtins.input", side_effect=[self.sid, "delete " + self.sid]):
            ht.main(["cleanup", self.sid])
            ht.main(["delete", self.sid])
        self.assertEqual(len(list((ht.STATE / "trash").glob("*/*/run.json"))), 2)
        for rid in (self.sid, child):
            self.assertFalse((ht.STATE / rid).exists())
            self.assertTrue(ht.git(self.repo, "rev-parse", "feat/herdr-" + rid))
