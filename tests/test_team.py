import argparse
import copy
import fcntl
import io
from importlib.util import module_from_spec, spec_from_loader
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
loader = SourceFileLoader("team", str(root / "herdteam"))
ht = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(ht)

PLAN = dict(goal="Greet by name", contract="greet(name) returns a string",
            acceptance=["Correct output"], checks=["Smoke test"], baseline="OK", security=True,
            waves=[[dict(role="backend", task="Implement greet", owns=["api.py"]),
                    dict(role="frontend", task="Update UI", owns=["view.txt"])],
                   [dict(role="tests", task="Test integrated code", owns=["check.py"])]])


class SimulatedAgents:
    """Implement Herdr's JSON response envelope locally. No sessions or models are started."""
    def __init__(self):
        self.calls = []
        self.panes = []
        self.briefs = []
        self.qa = "pass"
        self.multiple = False
        self.interrupt = False

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        action = args[:2]
        if action == ("tab", "create"):
            assert "--no-focus" in args
            self.panes.append(args[args.index("--cwd") + 1])
            return dict(root_pane=dict(pane_id=f"w7:p{len(self.panes)}"))
        if action == ("agent", "start"):
            assert args[4] in {"codex", "agy"} and "--add-dir" in args
            assert len(args[2]) <= 32
            return {"agent": {}}
        if action == ("agent", "wait"):
            return {"agent": {"state": "idle"}}
        if action != ("agent", "prompt"):
            raise AssertionError(args)
        path = Path(json.loads(re.search(r'at (".*")\. Follow', args[3])[1]))
        brief = ht.read(path)
        self.briefs.append(brief)
        reply = dict(sha=brief["candidate_sha"], summary="Done", status="OK")
        tree = Path(brief["checkout"])
        role = brief["role"]
        if "repositories" in brief:
            self.workspace_reply(brief, tree, reply)
        elif role == "lead":
            plan = copy.deepcopy(PLAN)
            if brief["context"]["failure"] or "previous_run" in brief:
                plan["waves"] = [[plan["waves"][0][0]]]
            reply.update(plan)
        elif role in ht.WRITERS:
            file = brief["context"]["assignment"]["owns"][0]
            if role == "tests":
                assert (tree / "api.py").exists() and (tree / "view.txt").exists()
                content = "from api import greet\nassert greet('world') == 'Hello world'\n"
            elif role == "backend":
                content = "def greet(name): return 'Hello ' + name\n"
                if any("previous_run" in b for b in self.briefs):
                    content += "# Additional feature " + brief["request"]["prompt"].replace("\n", " ") + "\n"
                if brief["context"]["feedback"]:
                    content += "# Corrected\n"
            elif role == "docs":
                expected = "api.py" if brief["context"]["assignment"]["repo"] == "source" else "view.txt"
                assert (tree / expected).exists()
                content = "Hello world\n"
            else:
                assert not (tree / "api.py").exists()
                content = "Hello world\n"
            assert "commit_skill" in brief
            assert ht.git(tree, "rev-parse", "HEAD") == brief["checkout_sha"]
            subject = {"tests": "test(greeting): cover the integrated greeting",
                       "docs": "docs(greeting): explain the salutation",
                       "backend": "feat(greeting): greet a user by name",
                       "frontend": "feat(view): display the greeting"}[role]
            more = False
            if self.multiple and role == "backend":
                if brief.get("completed"):
                    assert (tree / file).read_text() == content
                    assert ht.git(tree, "status", "--porcelain") == ""
                    content = "def greet(name): return 'Hello ' + name.strip()\n"
                    subject = "fix(greeting): trim spaces around names"
                else:
                    more = True
            (tree / file).write_text(content)
            reply.update(sha=brief["checkout_sha"], files=[file], more=more, evidence="local",
                         commit=dict(subject=subject, body="Keep the greeting consistent across views."))
            if self.interrupt and brief.get("completed"):
                reply.update(status="BLOCKED", summary="Pending test environment")

        elif role == "qa":
            ht.command(ht.sys.executable, "-B", "check.py", cwd=tree)
            reply.update(coverage="Greeting verified", results=[
                dict(check="Smoke test", command="python3 -B check.py", exit=0, evidence="passed")])
            if self.qa == "fail-once":
                reply.update(status="FAIL", summary="repair required")
                self.qa = "pass"
            elif self.qa == "bad-sha":
                reply.update(sha="wrong")
            elif self.qa == "missing":
                reply.update(results=[])
            elif self.qa == "blocked":
                reply.update(status="BLOCKED", summary="Needs approval")
            elif self.qa == "edits":
                (tree / "extra.txt").write_text("surprise")
        elif role == "release":
            reply.update(title="Greet by name", body="New greeting")
        else:
            reply.update(findings=[])
        if role == "security":
            reply.update(completed_checks=["Documented controls verified"], outstanding_checks=[])
        ht.save(Path(brief["result_path"]), reply)
        return {"agent": {"state": "working"}}

    def workspace_reply(self, brief, tree, reply):
        role = brief["role"]
        assert role not in ht.WRITERS
        assert set(brief["repositories"]) == {p.name for p in tree.iterdir()}
        for name, sha in brief["checkout_sha"].items():
            assert ht.git(tree / name, "rev-parse", "HEAD") == sha
            assert not (tree / name / "local only").exists()
        if role == "lead":
            assert "repo" in brief["expected_shape"]["waves"][0][0]
            api, ui = copy.deepcopy(PLAN["waves"][0])
            api["repo"], ui["repo"] = "source", "web ui"
            wave = [api] if brief["context"]["failure"] or "previous_run" in brief else [api, ui]
            reply.update(dict(PLAN, waves=[wave]))
        elif role == "qa":
            check = ("from pathlib import Path; from source.api import greet; "
                     "assert greet('world') == Path('web ui/view.txt').read_text().strip()")
            ht.command(ht.sys.executable, "-B", "-c", check, cwd=tree)
            reply.update(coverage="Compared API output with the UI", results=[
                dict(check="Smoke test", command=check, exit=0, evidence="passed")])
            if self.qa == "fail-once":
                reply.update(status="FAIL", summary="repair required")
                self.qa = "pass"
            elif self.qa == "bad-sha":
                reply["sha"] = dict(reply["sha"], source="wrong")
        elif role == "release":
            reply["drafts"] = {name: dict(title=f"Greeting in {name}", body=f"Updated {name}")
                               for name in brief["expected_shape"]["drafts"]}
        else:
            reply["findings"] = []


class WorkflowFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve() / "with spaces"
        self.repo = self.base / "source"
        self.repo.mkdir(parents=True)
        before = Path.cwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.repo)
        self.agents = SimulatedAgents()
        for p in [
            patch.dict(os.environ, {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                                    "HERDTEAM_GITLAB_HOST": "",
                                    "HC_TERMINAL_ID": "", "HERDR_ENV": "1", "HERDR_WORKSPACE_ID": "w7"}),
            patch.object(ht, "STATE", self.base / "runs"),
            patch.dict(os.environ, {"CODEX_HOME": str(self.base / "codex")}),
            patch.object(ht, "codex_file_profiles", return_value=True),
            patch.object(ht, "read_usage", side_effect=ht.Stop("offline fixture")),
            patch.object(ht, "model_catalog", return_value={"gpt-6.3-astra", "gemini-4-neon-high"}),
            patch.object(ht, "herdr", self.agents),
            patch.object(ht, "terminal_ui", return_value=False),
            patch.object(ht.shutil, "which", return_value="mock"),
            patch("builtins.print"),
        ]:
            p.start()
            self.addCleanup(p.stop)
        ht.git(self.repo, "init", "-b", "main")
        ht.git(self.repo, "config", "user.name", "Offline Test")
        ht.git(self.repo, "config", "user.email", "offline@example.invalid")
        (self.repo / "README.md").write_text("Hello\n")
        ht.git(self.repo, "add", "README.md")
        ht.git(self.repo, "commit", "-m", "Baseline")
        (self.repo / "local only").write_text("retain me")
        self.args = argparse.Namespace(cmd="run", lead=None, prompt="example", issue=None, approve=False, minutes=1,
                                       parallel=3, repairs=1, security=False)

    def launch_cli(self, *args):
        with patch.object(ht.sys, "argv", ["herdteam", *args]), patch.object(ht, "check_auto_support") as check, \
                patch.object(ht.Team, "execute", autospec=True) as execute:
            ht.main()
            team = execute.call_args.args[0]
            self.assertEqual(check.call_count, int(team.s["auto"]))
            return team

    def workspace(self):
        os.chdir(self.base)
        ht.git(self.repo, "remote", "add", "origin", "git@github.com:local/source.git")
        ui = self.base / "web ui"
        ui.mkdir()
        ht.git(ui, "init", "-b", "main")
        ht.git(ui, "config", "user.name", "Offline Test")
        ht.git(ui, "config", "user.email", "offline@example.invalid")
        ht.git(ui, "commit", "--allow-empty", "-m", "UI baseline")
        ht.git(ui, "remote", "add", "origin", "git@gitlab.com:local/web.git")
        (ui / "local only").write_text("keep this too")
        return ui


class SessionTests(WorkflowFixture):
    def test_home_accepts_keys_already_waiting_and_restores_tty(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        before = ht.termios.tcgetattr(slave)
        os.set_blocking(slave, False)
        with patch.object(ht.sys.stdin, "fileno", return_value=slave):
            os.write(master, b"q")
            self.assertEqual(ht.home_key(), "q")
        # Darwin may set PENDIN on the switch back to canonical input.
        flags = ht.termios.ECHO | ht.termios.ICANON | ht.termios.ISIG
        self.assertEqual(ht.termios.tcgetattr(slave)[3] & flags, before[3] & flags)

    def test_read_only_legacy_discovery_and_rename(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        (team.root / "session.json").unlink()
        team.s.pop("session_id")
        team.checkpoint()
        before = team.state.read_bytes()
        self.assertEqual(ht.session_rows("SOURCE", here=True)[0]["runs"], 1)
        self.assertFalse((team.root / "session.json").exists())
        ht.main(["rename", sid, "New name"])
        self.assertEqual(team.state.read_bytes(), before)
        with patch("builtins.print") as output:
            ht.main(["ls", "--json", "--search", "new NAME", "--status", "paused"])
        self.assertEqual(json.loads(output.call_args.args[0])[0]["id"], sid)
        with ht.supervisor_lock(team.root):
            self.assertEqual(ht.session_rows(state="running")[0]["name"], "New name")
            with self.assertRaisesRegex(ht.Stop, "supervisor is active"):
                ht.main(["rename", sid, "Another"])
        os.chdir(self.base)
        self.assertEqual(ht.session_rows(here=True), [])
        self.assertFalse(self.agents.calls)

    def test_corrupt_record_isolated_and_invalid_names_rejected(self):
        team = self.launch_cli("run", "--name", "My service", "greet")
        bad = ht.STATE / "bad01234"
        bad.mkdir()
        (bad / "run.json").write_text("{")
        self.assertEqual(len(ht.session_rows()), 2)
        self.assertEqual(ht.session_rows(state="unreadable")[0]["id"], bad.name)
        for name in ["", "    ", "\033[2J"]:
            with self.assertRaises(ht.Stop):
                ht.rename_session(team.s["id"], name)
        self.assertEqual(ht.Session(team.s["id"]).name, "My service")
        with self.assertRaises(ht.Stop):
            ht.Session("../other")

    def test_completed_legacy_continuation_and_recovery(self):
        team = ht.launch(self.args)
        team.execute()
        sid = team.s["id"]
        (team.root / "session.json").unlink()
        team.s.pop("session_id")
        team.s["approved"] = ["r0 plan"]
        team.checkpoint()
        prior = team.state.read_bytes(), team.draft.read_bytes()
        ht.git(self.repo, "commit", "--allow-empty", "-m", "Advance upstream")
        os.environ["HERDR_WORKSPACE_ID"] = "w8"
        with patch.object(ht.Team, "prepare_candidates", side_effect=ht.Stop("setup interrupted")), \
                self.assertRaisesRegex(ht.Stop, "interrupted"):
            ht.main(["resume", sid, "Add a feature"])
        session = ht.Session(sid)
        child = session.latest
        self.assertEqual(len(session.ids), 2)
        self.assertTrue(child.s["preparing"])
        self.assertEqual(child.s["workspace"], "w8")
        self.assertEqual(child.s["approved"], [])
        self.assertEqual(child.s["base"], team.s["candidate"])
        self.assertEqual(child.s["repairs"], 3)
        self.assertFalse(child.s["jobs"])
        with self.assertRaisesRegex(ht.Stop, "completed"):
            ht.main(["continue", sid, "Do not duplicate"])
        ht.main(["resume", sid])
        updated = ht.Session(sid)
        self.assertEqual(updated.ids, session.ids)
        self.assertNotEqual(updated.latest.s["candidate"], child.s["base"])
        self.assertNotEqual(updated.latest.s["branch"], team.s["branch"])
        self.assertEqual((team.state.read_bytes(), team.draft.read_bytes()), prior)
        self.assertEqual(len(ht.session_rows()), 1)
        self.assertEqual(ht.session_rows()[0]["status"], "completed")
        self.assertEqual(ht.Session(child.s["id"]).id, sid)
        with patch("builtins.print") as output:
            ht.main(["history", sid])
            ht.main(["status", sid, "--run", sid, "--plain"])
        self.assertIn("Add a feature", str(output.call_args_list))
        self.assertIn(str(team.draft), str(output.call_args_list))
        self.assertTrue(any(b.get("previous_run", {}).get("id") == sid for b in self.agents.briefs))
        with ht.supervisor_lock(updated.latest.root), self.assertRaisesRegex(ht.Stop, "supervisor is active"):
            ht.main(["continue", sid, "Busy"])

    def test_refuse_dirty_and_unfinished_parent(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        with self.assertRaisesRegex(ht.Stop, "completed"):
            ht.main(["continue", sid, "Another task"])
        team.execute()
        (team.tree / "extra").write_text("preserve")
        with self.assertRaisesRegex(ht.Stop, "Unexpected edits"):
            ht.main(["continue", sid, "Another task"])
        self.assertEqual(ht.Session(sid).ids, [sid])

    def test_console_inspection_does_not_dispatch(self):
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        saved = team.state.read_bytes()
        commands = ["/help", "/history", "/agents r0-lead", "/permissions", "/repos",
                    "/status", "/unknown", "new task", "/back"]
        with patch.object(ht, "herdr", return_value={"agent": dict(state="blocked", reason="permission")}) as api, \
                patch("builtins.print") as out, patch("builtins.input", side_effect=commands), ht.supervisor_lock(team.root):
            ht.main(["open", team.s["id"], "--plain"])
        self.assertTrue(all(call.args[:2] == ("agent", "get") for call in api.call_args_list))
        self.assertIn("blocked on permission", str(out.call_args_list))
        self.assertIn("Unknown command", str(out.call_args_list))
        self.assertEqual(team.state.read_bytes(), saved)

    def test_inspect_during_wait_and_return_to_same_job(self):
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        path = Path(team.s["jobs"]["r0-lead"]["result"])
        result = ht.read(path)
        path.unlink()
        team.ui = ht.Dashboard(team)
        instructions = iter(["", "/permissions", "/agents r0-lead", "/continue forbidden", ""])

        def read_command(*args):
            text = next(instructions)
            if text == "/continue forbidden":
                ht.save(path, result)
            return text

        with patch.object(ht.sys, "stdout", io.StringIO()), patch.object(ht.sys.stdin, "isatty", return_value=True), \
                patch.object(ht.select, "select", return_value=([ht.sys.stdin], [], [])), \
                patch.object(ht, "herdr", return_value={"agent": {"state": "idle"}}) as api, \
                patch("builtins.print") as printed, patch("builtins.input", read_command):
            self.assertEqual(team.collect("r0-lead"), result)
            team.ui.leave()
        self.assertIn("Inspection only", str(printed.call_args_list))
        self.assertTrue(all(call.args[1] in {"get", "wait"} for call in api.call_args_list))
        self.assertEqual(list(team.s["jobs"]), ["r0-lead"])

    def test_console_follow_up_and_return_to_prompt(self):
        team = ht.launch(self.args)
        team.execute()
        sid = team.s["id"]
        with patch("builtins.input", side_effect=["Additional feature", "/history", "/quit"]), \
                patch("builtins.print") as output:
            ht.main(["open", sid, "--plain"])
        self.assertIn("Additional feature", str(output.call_args_list))
        self.assertIn("candidate", ht.Session(sid).latest.s)
        with self.assertRaisesRegex(ht.Stop, "advanced"):
            ht.resume_session(sid, False, prompt="duplicate", expected=sid)
        self.assertEqual(len(ht.Session(sid).ids), 2)

    def test_menu_navigation_and_completed_resume(self):
        team = ht.launch(self.args)
        team.execute()
        sid = team.s["id"]
        with patch.object(ht, "terminal_ui", return_value=True), patch.object(ht.sys.stdin, "isatty", return_value=True), \
                patch.object(ht, "home_key", side_effect=["/", "f", "\n", "q"]), \
                patch.object(ht.sys, "stdout", io.StringIO()) as out, \
                patch("builtins.input", side_effect=["source", "completed", "/rename Demo", "/back", "/back"]):
            ht.main([])
            ht.main(["resume", sid])
        self.assertEqual(ht.Session(sid).name, "Demo")
        self.assertIn("Demo", out.getvalue())
        self.assertEqual(out.getvalue().count("\033[?1049h"), out.getvalue().count("\033[?1049l"))


class WorkspaceTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.ui = self.workspace()

    def test_discovery_and_explicit_selection(self):
        (self.base / "ordinary").mkdir()
        (self.base / "ordinary/link").symlink_to(self.repo)
        (self.base / "alias").symlink_to(self.ui)
        with self.assertRaisesRegex(ht.Stop, "No Git repositories"):
            ht.discover_repos(self.base / "ordinary", None)
        ht.git(self.base, "init", ".hidden")
        self.assertEqual(ht.discover_repos(self.base, None), [self.repo, self.ui])
        team = self.launch_cli("run", "--repo", "web ui", "one project")
        self.assertEqual(team.repo, self.ui)
        self.assertIsInstance(team.s["base"], str)
        self.assertEqual(ht.git(team.tree, "rev-parse", "HEAD"), team.s["base"])
        for name in ("../source", "ordinary", "ordinary/link", "alias", ".", str(self.ui), "missing"):
            with self.subTest(name=name), self.assertRaises(ht.Stop):
                ht.discover_repos(self.base, [name])
        with self.assertRaisesRegex(ht.Stop, "Duplicate"):
            ht.discover_repos(self.base, ["source", "source"])
        ht.git(self.repo, "worktree", "add", "--detach", self.base / "duplicate")
        with self.assertRaisesRegex(ht.Stop, "Duplicate"):
            ht.discover_repos(self.base, None)
        self.assertEqual(ht.discover_repos(self.base, ["source", "web ui"]), [self.repo, self.ui])

    def test_linked_worktree_but_no_redirected_git_marker(self):
        linked = self.base / "linked"
        ht.git(self.repo, "worktree", "add", "--detach", linked)
        self.assertEqual(ht.discover_repos(self.base, ["linked", "web ui"]), [linked, self.ui])
        redirected = self.base / "redirected"
        redirected.mkdir()
        (redirected / ".git").symlink_to(self.repo / ".git")
        with self.assertRaisesRegex(ht.Stop, "Expected a Git repository"):
            ht.discover_repos(self.base, ["redirected"])

    def test_enclosing_repo_wins_and_explicit_children_override(self):
        ht.git(self.base, "init", "-b", "main")
        self.assertEqual(ht.discover_repos(self.base, None), [self.base])
        self.assertEqual(ht.discover_repos(self.base, ["source", "web ui"]), [self.repo, self.ui])
        below = self.repo / "subdirectory"
        below.mkdir()
        self.assertEqual(ht.discover_repos(below, None), [self.repo])

    def test_preflight_does_not_leave_partial_branches(self):
        ht.git(self.base, "init", "empty")
        with self.assertRaises(ht.Stop):
            ht.launch(self.args)
        self.assertFalse(ht.STATE.exists())
        with self.assertRaisesRegex(ht.Stop, "--issue-repo"):
            self.launch_cli("run", "--issue", "42", "--repo", "source", "--repo", "web ui")
        with self.assertRaisesRegex(ht.Stop, "--issue-repo"):
            self.launch_cli("run", "--repo", "source", "--issue", "42", "--issue-repo", "web ui")
        self.assertFalse(ht.STATE.exists())

    def test_assignment_scopes_are_per_repo(self):
        plan = copy.deepcopy(PLAN)
        first, second = plan["waves"][0]
        first.update(repo="source")
        second.update(first, repo="web ui")
        plan["waves"][1][0].update(repo="source")
        repos = ["source", "web ui"]
        ht.validate_plan(plan, repos)
        for name in (None, "..", "elsewhere", "source"):
            second["repo"] = name
            with self.subTest(repo=name), self.assertRaises(ht.Stop):
                ht.validate_plan(plan, repos)
        second.update(repo="source", role="frontend")
        with self.assertRaisesRegex(ht.Stop, "Overlapping"):
            ht.validate_plan(plan, repos)

    def test_mixed_self_managed_origin_and_github(self):
        ht.git(self.ui, "remote", "set-url", "origin", "git@code.example.org:local/web.git")
        team = self.launch_cli("run", "--gitlab-host", "code.example.org")
        self.assertEqual(team.repositories, {"source": "github", "web ui": "gitlab"})
        with self.assertRaisesRegex(ht.Stop, "must match"):
            self.launch_cli("run", "--gitlab-host", "other.example.org")
        with self.assertRaisesRegex(ht.Stop, "must match"):
            self.launch_cli("run", "--gitlab-host", "code.example.org", "--issue-repo", "source",
                            "--issue", "42")

    def test_partial_candidate_setup_resumes_and_partial_lead_can_be_cleaned(self):
        git = ht.git

        def interrupt(repo, *args):
            if repo == self.ui and args[:2] == ("worktree", "add"):
                raise ht.Stop("interrupted")
            return git(repo, *args)

        with patch.object(ht, "git", interrupt), self.assertRaisesRegex(ht.Stop, "interrupted"):
            ht.launch(self.args)
        team = ht.Team(next(ht.STATE.iterdir()))
        self.assertTrue(team.s["preparing"])
        self.assertTrue((team.tree / "source").exists())
        team.prepare_candidates()
        with patch.object(ht, "git", interrupt), self.assertRaisesRegex(ht.Stop, "interrupted"):
            team.execute()
        self.assertTrue((team.root / "lead/source").exists())
        self.assertFalse((team.root / "lead/web ui").exists())
        with patch("builtins.input", return_value="abandon " + team.s["id"]):
            ht.cleanup(ht.Team(team.root))
        self.assertFalse((team.root / "lead").exists())
        self.assertFalse(team.tree.exists())

    def test_same_role_in_two_repos_and_incomplete_drafts(self):
        original = self.agents.workspace_reply

        def reply(brief, tree, data):
            original(brief, tree, data)
            if brief["role"] == "lead":
                data["waves"].append([dict(role="docs", repo=name, task="Explain", owns=["notes.txt"])
                                      for name in ("source", "web ui")])
            if brief["role"] == "release":
                del data["drafts"]["web ui"]

        team = self.launch_cli("run", "--parallel", "1")
        with patch.object(self.agents, "workspace_reply", reply), self.assertRaisesRegex(ht.Stop, "Incomplete"):
            team.execute()
        self.assertFalse((team.root / "drafts").exists())
        for i, name in enumerate(team.sources, 1):
            job = team.s["jobs"][f"r0-docs-{i}"]
            self.assertEqual(job["repo"], name)
            self.assertEqual((team.tree / name / "notes.txt").read_text(), "Hello world\n")
            self.assertNotEqual(job["start"], team.s["base"][name])

    def test_shared_run_with_issue_repair_resume_and_cleanup(self):
        other = self.base / "unchanged"
        ht.git(self.base, "clone", "--local", self.repo, other)
        ht.git(other, "config", "user.name", "Offline Test")
        ht.git(other, "config", "user.email", "offline@example.invalid")
        with patch.object(ht, "issue_text", return_value={"title": "Fix greetings"}) as issue:
            team = self.launch_cli("run", "--auto", "--issue", "42", "--issue-repo", "web ui")
        issue.assert_called_once_with(self.ui, 42, ("gitlab", "gitlab.com", "local/web"))
        self.agents.qa = "fail-once"
        self.agents.multiple = True
        team.execute()
        s = team.s
        self.assertEqual(set(s["candidate"]), {"source", "web ui", "unchanged"})
        self.assertEqual(s["base"]["unchanged"], s["candidate"]["unchanged"])
        self.assertFalse((team.root / "drafts/unchanged").exists())
        api = team.root / "drafts/source/pr.md"
        web = team.root / "drafts/web ui/mr.md"
        self.assertIn("Closes #42", web.read_text())
        self.assertNotIn("Closes", api.read_text())
        self.assertIn(s["candidate"]["source"], api.read_text())
        self.assertIn(s["candidate"]["web ui"], web.read_text())
        self.assertEqual((web.parent / "title.txt").read_text().strip(), "Greeting in web ui")
        jobs = s["jobs"]
        self.assertNotEqual(jobs["r0-qa"]["sha"]["source"], jobs["r1-qa"]["sha"]["source"])
        self.assertEqual(jobs["r0-qa"]["sha"]["web ui"], jobs["r1-qa"]["sha"]["web ui"])
        for tag in ("r1-qa", "r1-review", "r1-review-codex", "r1-security", "release"):
            self.assertEqual(jobs[tag]["sha"], s["candidate"])
        self.assertEqual(len(jobs["r0-backend-1"]["increments"]), 2)
        self.assertFalse((team.tree / "web ui/api.py").exists())
        self.assertFalse((team.tree / "source/view.txt").exists())
        self.assertEqual((self.ui / "local only").read_text(), "keep this too")
        self.assertEqual((self.repo / "local only").read_text(), "retain me")
        count = len(self.agents.calls)
        ht.status(team)
        ht.Team(team.root).execute()
        self.assertEqual(len(self.agents.calls), count)
        dirty = team.root / "r1-qa/web ui/extra"
        dirty.write_text("retain")
        with self.assertRaisesRegex(ht.Stop, "Retained changes"):
            ht.cleanup(team)
        self.assertTrue((team.tree / "source").is_dir())
        dirty.unlink()
        with patch("builtins.input", return_value=s["id"]):
            ht.cleanup(team)
        self.assertFalse(team.tree.exists())
        for name, repo in team.sources.items():
            self.assertEqual(ht.git(repo, "rev-parse", s["branch"]), s["candidate"][name])
            self.assertEqual(ht.git(repo, "rev-parse", "HEAD"), s["base"][name])
            self.assertNotIn(str(team.root), ht.git(repo, "worktree", "list"))
        self.assertTrue(web.exists())

    def test_stale_qa_and_resume_use_original_repository_set(self):
        team = ht.launch(self.args)
        self.agents.qa = "bad-sha"
        with self.assertRaisesRegex(ht.Stop, "Wrong result SHA"):
            team.execute()
        self.assertFalse((team.root / "drafts").exists())
        ht.git(self.base, "init", "added-later")
        job = team.s["jobs"]["r0-qa"]
        report = Path(job["result"])
        ht.save(report, dict(ht.read(report), sha=job["sha"]))
        resumed = ht.Team(team.root)
        resumed.execute()
        self.assertEqual(resumed.s["candidate"], job["sha"])
        self.assertEqual([b["role"] for b in self.agents.briefs].count("qa"), 1)

    def test_empty_lead_plan_explains_recovery_without_replaying_the_prompt(self):
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        job = team.s["jobs"]["r0-lead"]
        result = Path(job["result"])
        plan = ht.read(result)
        self.assertIn("return BLOCKED", ht.read(Path(job["brief"]))["instructions"])
        for waves in ([], None, [[]]):
            ht.save(result, dict(plan, waves=waves))
            with self.assertRaises(ht.Stop) as error:
                ht.Team(team.root).execute()
            for expected in ("writer assignments", "committed HEAD", "BLOCKED", job["name"],
                             str(result), "herdteam resume " + team.s["id"]):
                self.assertIn(expected, str(error.exception))
            self.assertNotIn("reply", ht.read(team.state)["jobs"]["r0-lead"])
            self.assertEqual(len(self.agents.briefs), 1)
            ht.clean(team.tree, team.s["base"])
        ht.save(result, dict(plan, status="BLOCKED", summary="Missing source edits"))
        with self.assertRaisesRegex(ht.Stop, "Missing source edits"):
            ht.Team(team.root).execute()
        ht.save(result, plan)
        resumed = ht.Team(team.root)
        resumed.execute()
        self.assertIn("candidate", resumed.s)
        self.assertEqual([b["role"] for b in self.agents.briefs].count("lead"), 1)

    def test_workspace_rejects_extra_and_swapped_checkouts(self):
        team = self.launch_cli("run", "--auto")
        lead = team.root / "lead"
        lead.mkdir()
        extra = lead / "unexpected"
        extra.write_text("keep")
        with self.assertRaisesRegex(ht.Stop, "Unexpected workspace"):
            team.execute()
        extra.unlink()
        ht.git(self.ui, "worktree", "add", "--detach", lead / "source")
        with self.assertRaisesRegex(ht.Stop, "detached worktree of this repository"):
            team.execute()
        self.assertFalse(self.agents.calls)
        with self.assertRaises(ht.Stop):
            ht.cleanup_plan(team)


class WorkflowTests(WorkflowFixture):
    def check_starts(self, auto):
        starts = [c for c in self.agents.calls if c[:2] == ("agent", "start")]
        self.assertEqual({c[4] for c in starts}, {"codex", "agy"})
        for call in starts:
            index = int(call[call.index("--pane") + 1].split(":p")[1]) - 1
            tree = self.agents.panes[index]
            flags = list(call[call.index("--") + 1:])
            box = tree.parent / "mail" / tree.name
            self.assertEqual(flags[-2:], ["--add-dir", str(box)])
            self.assertEqual(flags.count("--add-dir"), 1)
            self.assertFalse(any(x.startswith("--dangerously") for x in flags))
            if call[4] == "codex":
                self.assertFalse(any("model_reasoning_effort" in v for v in flags))
                if "--model" in flags:
                    self.assertIn("--profile", flags)
                self.assertEqual("--approve-for-me" in flags, auto)
                self.assertEqual("--ask-for-approval" in flags, not auto)
                self.assertEqual("--sandbox" in flags, not auto)
                if not auto:
                    self.assertEqual(flags[flags.index("--ask-for-approval") + 1], "on-request")
                    self.assertEqual(flags[flags.index("--sandbox") + 1], "workspace-write")
                trust = [v for v in flags if v.startswith("projects=")]
                expected = 'projects={' + json.dumps(str(tree), ensure_ascii=False) + '={trust_level="trusted"}}'
                self.assertEqual(trust, [expected] if auto else [])
                self.assertNotIn("--trust", flags)
                self.assertNotIn("--settings", flags)
            else:
                self.assertIn("--sandbox", flags)
                self.assertEqual("--settings" in flags, auto)
                self.assertEqual("--mode" in flags, auto)
                if auto:
                    self.assertEqual(flags[flags.index("--mode") + 1], "auto")
                    settings = json.loads(flags[flags.index("--settings") + 1])
                    self.assertEqual(settings, {"trustedWorkspaces": [str(tree)]})

    def test_demo_uses_auto_for_both_providers_and_repairs(self):
        team = self.launch_cli("demo")
        self.assertEqual(team.s["repairs"], 3)
        self.assertTrue(team.s["auto"] and team.s["demo"])
        self.assertFalse(team.s["manual"])
        self.agents.qa = "fail-once"
        with patch("builtins.input", side_effect=AssertionError("unexpected stage prompt")):
            team.execute()
        self.assertIn("r1-qa", team.s["jobs"])
        self.check_starts(auto=True)

    def test_demo_no_auto_preserves_provider_defaults(self):
        team = self.launch_cli("demo", "--no-auto", "--lead", "agy")
        self.assertFalse(team.s["auto"])
        team.execute()
        self.check_starts(auto=False)

    def test_project_auto_with_stage_approval_survives_resume(self):
        team = self.launch_cli("run", "--auto", "--approve", "--lead", "agy", "example")
        self.assertTrue(team.s["auto"] and team.s["manual"])
        self.assertFalse(team.s["demo"])
        with patch("builtins.input", return_value="n"), self.assertRaisesRegex(ht.Stop, "Paused"):
            team.execute()
        self.assertEqual(list(team.s["jobs"]), ["r0-lead"])
        with patch.object(ht.sys, "argv", ["herdteam", "resume", team.s["id"]]), \
                patch("builtins.input", return_value="y") as approve:
            ht.main()
        self.assertGreater(approve.call_count, 1)
        self.check_starts(auto=True)

    def test_regular_and_legacy_runs_keep_standard_approvals(self):
        team = self.launch_cli("run", "example")
        self.assertFalse(team.s["auto"] or team.s["manual"])
        del team.s["auto"], team.s["demo"]
        team.checkpoint()
        ht.Team(team.root).execute()
        self.check_starts(auto=False)

    def test_auto_rejects_unrelated_checkout_before_agent_start(self):
        team = self.launch_cli("run", "--auto", "example")
        unrelated = team.root / "lead"
        ht.git(self.repo, "clone", "--quiet", "--local", str(self.repo), str(unrelated))
        ht.git(unrelated, "checkout", "--detach")
        with self.assertRaisesRegex(ht.Stop, "detached worktree of this repository"):
            team.execute()
        self.assertFalse(self.agents.calls)

    def test_auto_rejects_copied_git_link_before_trust(self):
        team = self.launch_cli("run", "--auto", "example")
        other = team.checkout("other", team.s["base"])
        ht.shutil.copytree(other, team.root / "lead")
        with self.assertRaisesRegex(ht.Stop, "Unregistered agent worktree"):
            team.execute()
        self.assertFalse(self.agents.calls)

    def test_unsupported_auto_stops_before_creating_demo(self):
        with patch.object(ht.sys, "argv", ["herdteam", "demo"]), \
                patch.object(ht.subprocess, "run", return_value=argparse.Namespace(returncode=0, stdout="--sandbox")), \
                self.assertRaisesRegex(ht.Stop, "Update codex"):
            ht.main()
        self.assertFalse(ht.STATE.exists())
        self.assertFalse(self.agents.calls)

    def test_complete(self):
        team = ht.launch(self.args)
        team.execute()
        self.assertEqual(ht.git(self.repo, "branch", "--show-current"), "main")
        self.assertEqual((self.repo / "local only").read_text(), "retain me")
        self.assertFalse((self.repo / "api.py").exists())
        self.assertNotIn("local only", ht.git(team.tree, "ls-files"))
        self.assertIn(team.s["candidate"], (team.root / "pr.md").read_text())
        self.assertEqual({b["role"] for b in self.agents.briefs},
                         {"lead", "backend", "frontend", "tests", "qa", "review", "review-codex", "security", "release"})
        self.assertEqual(len({b["candidate_sha"] for b in self.agents.briefs[-5:]}), 1)
        for brief in self.agents.briefs:
            expected = team.roles[brief["role"]]["skills"]
            paths = [Path(name) for name in brief["skills"]]
            self.assertEqual([p.parent.name for p in paths], expected)
            for skill in paths:
                self.assertTrue(skill.is_relative_to(Path(brief["result_path"]).parent))
                self.assertEqual(skill.read_bytes(), (root / "skills" / skill.parent.name / "SKILL.md").read_bytes())
        self.assertFalse((self.repo / "skills").exists())
        stages = [(c[1], c[2].split("-")[-1]) for c in self.agents.calls if c[0] == "agent"]
        self.assertLess(stages.index(("prompt", "frontend")), stages.index(("wait", "backend")))
        count = len(self.agents.calls)
        ht.Team(team.root).execute()
        self.assertEqual(len(self.agents.calls), count)
        with patch("builtins.input", return_value=team.s["id"]):
            ht.cleanup(team)
        self.assertEqual(ht.git(self.repo, "rev-parse", team.s["branch"]), team.s["candidate"])
        self.assertFalse(team.tree.exists())

    def test_multiple_commits_in_same_file(self):
        self.agents.multiple = True
        team = ht.launch(self.args)
        team.execute()
        job = team.s["jobs"]["r0-backend"]
        first, second = job["increments"]
        self.assertEqual(ht.git(team.repo, "rev-parse", second["sha"] + "^"), first["sha"])
        self.assertEqual(ht.git(team.repo, "rev-parse", second["integrated"] + "^"), first["integrated"])
        self.assertNotEqual(first["result"], second["result"])
        self.assertEqual(len([c for c in self.agents.calls
                              if c[:2] == ("agent", "start") and c[2] == job["name"]]), 1)
        messages = ht.git(team.tree, "log", "--reverse", "--format=%B", team.s["base"] + "..HEAD")
        self.assertIn("feat(greeting): greet a user by name\n\nKeep the greeting", messages)
        self.assertIn("fix(greeting): trim spaces around names", messages)
        self.assertEqual(ht.git(team.tree, "rev-list", "--count", team.s["base"] + "..HEAD"), "4")
        for brief in self.agents.briefs:
            self.assertEqual("commit_skill" in brief, brief["role"] in ht.WRITERS)
        self.assertEqual(team.s["candidate"], team.s["jobs"]["r0-qa"]["sha"])

    def test_resume_between_increments(self):
        self.agents.multiple = self.agents.interrupt = True
        team = ht.launch(self.args)
        with self.assertRaisesRegex(ht.Stop, "Pending test environment"):
            team.execute()
        job = team.s["jobs"]["r0-backend"]
        self.assertEqual(len(job["increments"]), 1)
        self.assertEqual(ht.git(team.tree, "rev-parse", "HEAD"), team.s["base"])
        result = Path(job["result"])
        next_reply = ht.read(result)
        ht.save(result, dict(next_reply, status="OK", sha=team.s["base"]))
        with self.assertRaisesRegex(ht.Stop, "Wrong result SHA"):
            ht.Team(team.root).execute()
        ht.save(result, dict(next_reply, status="OK"))
        resumed = ht.Team(team.root)
        resumed.execute()
        self.assertEqual(len(resumed.s["jobs"]["r0-backend"]["increments"]), 2)
        self.assertEqual(len([b for b in self.agents.briefs if b["role"] == "backend"]), 2)

    def test_invalid_message_leaves_index_untouched(self):
        team = ht.launch(self.args)
        tree = team.checkout("bad-message", team.s["base"])
        (tree / "README.md").write_text("Updated guide\n")
        report = dict(files=["README.md"], commit=dict(subject="docs: vague", body="Incomplete"))
        with self.assertRaisesRegex(ht.Stop, "type"):
            ht.commit_work(tree, team.s["base"], dict(owns=["README.md"]), report)
        self.assertEqual(ht.git(tree, "diff", "--cached"), "")
        self.assertEqual(ht.git(tree, "rev-parse", "HEAD"), team.s["base"])

    def test_repair_reverifies(self):
        self.agents.qa = "fail-once"
        team = ht.launch(self.args)
        team.execute()
        jobs = team.s["jobs"]
        self.assertNotEqual(jobs["r0-qa"]["sha"], jobs["r1-qa"]["sha"])
        self.assertNotIn("r0-review", jobs)
        self.assertEqual(jobs["r0-lead"]["pane"], jobs["r1-lead"]["pane"])
        self.assertEqual(jobs["r1-review"]["sha"], team.s["candidate"])

    def test_block_resume(self):
        self.agents.qa = "blocked"
        team = ht.launch(self.args)
        with self.assertRaisesRegex(ht.Stop, "Needs approval"):
            team.execute()
        self.assertFalse((team.root / "pr.md").exists())
        path = Path(team.s["jobs"]["r0-qa"]["result"])
        ht.save(path, dict(ht.read(path), status="OK"))
        ht.Team(team.root).execute()
        self.assertEqual([b["role"] for b in self.agents.briefs].count("qa"), 1)

    def test_pause_before_code(self):
        self.args.approve = True
        team = ht.launch(self.args)
        with patch("builtins.input", return_value="n"), self.assertRaises(ht.Stop):
            team.execute()
        self.assertEqual(list(team.s["jobs"]), ["r0-lead"])

    def paused_run(self, agents=""):
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        job = team.s["jobs"]["r0-lead"]
        Path(job["result"]).unlink()
        real = ht.command
        def command(*args, **kwargs):
            if args[:3] == ("herdr", "agent", "list"):
                return agents or '{"result":{"agents":[]}}'
            return real(*args, **kwargs)
        mock = patch.object(ht, "command", command)
        mock.start()
        self.addCleanup(mock.stop)
        return team

    def test_preview_cancel_and_retire_unfinished_run(self):
        team = self.paused_run()
        run_id = team.s["id"]
        initial = team.state.read_bytes()
        argv = ["herdteam", "cleanup", run_id]
        with patch.object(ht.sys, "argv", argv + ["--dry-run"]), patch("builtins.input") as confirm:
            ht.main()
            confirm.assert_not_called()
        with patch("builtins.input", return_value=run_id), self.assertRaisesRegex(ht.Stop, "Cancelled"):
            ht.cleanup(team)
        self.assertEqual(team.state.read_bytes(), initial)
        self.assertTrue(team.tree.exists())
        self.assertTrue((team.root / "lead").exists())
        with patch.object(ht.sys, "argv", argv), patch("builtins.input", return_value="abandon " + run_id):
            ht.main()
        self.assertTrue(ht.existing(run_id).s["cleaned"])
        self.assertFalse(team.tree.exists())
        self.assertFalse((team.root / "lead").exists())
        self.assertTrue(Path(team.s["jobs"]["r0-lead"]["brief"]).is_file())
        self.assertEqual(ht.git(team.repo, "rev-parse", team.s["branch"]), team.s["base"])
        self.assertEqual((team.repo / "local only").read_text(), "retain me")
        with patch.object(ht.sys, "argv", ["herdteam", "resume", run_id]), patch.object(ht.Team, "execute") as run:
            ht.main()
            run.assert_not_called()

    def test_cleanup_refuses_active_supervisor_or_agent(self):
        team = self.paused_run()
        with (team.root / "supervisor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(ht.sys, "argv", ["herdteam", "cleanup", team.s["id"]]), self.assertRaisesRegex(
                    ht.Stop, "supervisor is active"):
                ht.main()
        name = team.s["jobs"]["r0-lead"]["name"]
        with patch.object(ht, "command", return_value=json.dumps({"result": [{"name": name}]})), \
                self.assertRaisesRegex(ht.Stop, name):
            ht.check_agent_tabs(team)
        self.assertTrue(team.tree.exists())

    def test_cleanup_checks_all_worktrees_and_rechecks_after_confirmation(self):
        team = self.paused_run()
        lead = team.root / "lead"
        excludes = Path(ht.git(lead, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        with excludes.open("a") as f:
            f.write("\nignored.txt\n")
        for name in ("README.md", "new.txt", "ignored.txt"):
            with self.subTest(name=name):
                target = lead / name
                target.write_text("keep")
                with self.assertRaisesRegex(ht.Stop, "Retained changes"):
                    ht.cleanup(team)
                self.assertTrue(team.tree.exists())
                self.assertEqual(target.read_text(), "keep")
                if name == "README.md":
                    target.write_text("Hello\n")
                else:
                    target.unlink()
        def change_during_prompt(_):
            (lead / "late-file").write_text("late edit")
            return "abandon " + team.s["id"]
        with patch("builtins.input", side_effect=change_during_prompt), self.assertRaisesRegex(ht.Stop, "Retained"):
            ht.cleanup(team)
        self.assertTrue(team.tree.exists())
        self.assertNotIn("cleanup_started", ht.read(team.state))

    def test_cleanup_retains_detached_commit_until_saved(self):
        team = self.paused_run()
        lead = team.root / "lead"
        ht.git(lead, "commit", "--allow-empty", "-m", "Keep this detached commit")
        head = ht.git(lead, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ht.Stop, "Save it on a local branch"):
            ht.cleanup(team)
        self.assertTrue(team.tree.exists())
        ht.git(lead, "branch", "saved-work", head)
        with patch("builtins.input", return_value="abandon " + team.s["id"]):
            ht.cleanup(team)
        self.assertEqual(ht.git(team.repo, "rev-parse", "saved-work"), head)

    def test_cleanup_refuses_locked_and_misdirected_paths(self):
        team = self.paused_run()
        lead = team.root / "lead"
        ht.git(team.repo, "worktree", "lock", lead)
        with self.assertRaisesRegex(ht.Stop, "Locked"):
            ht.cleanup(team)
        ht.git(team.repo, "worktree", "unlock", lead)
        team.s["jobs"]["r0-lead"]["tree"] = str(self.repo)
        with self.assertRaisesRegex(ht.Stop, "Unexpected checkout path"):
            ht.cleanup(team)
        self.assertTrue(team.tree.exists())

    def test_cleanup_can_retry_after_interruption(self):
        team = self.paused_run()
        real = ht.git
        def interrupted(repo, *args):
            if args[:2] == ("worktree", "remove") and Path(args[2]).name == "lead":
                raise ht.Stop("interrupted")
            return real(repo, *args)
        with patch("builtins.input", return_value="abandon " + team.s["id"]):
            with patch.object(ht, "git", interrupted), self.assertRaisesRegex(ht.Stop, "interrupted"):
                ht.cleanup(team)
            with patch.object(ht.sys, "argv", ["herdteam", "resume", team.s["id"]]), \
                    self.assertRaisesRegex(ht.Stop, "Retry herdteam cleanup"):
                ht.main()
            ht.cleanup(ht.Team(team.root))
        self.assertTrue(ht.read(team.state)["cleaned"])

    def test_no_evidence(self):
        self.agents.qa = "missing"
        with self.assertRaisesRegex(ht.Stop, "QA evidence"):
            ht.launch(self.args).execute()

    def test_stale_sha(self):
        self.agents.qa = "bad-sha"
        with self.assertRaisesRegex(ht.Stop, "Wrong result SHA"):
            ht.launch(self.args).execute()

    def test_changed_qa_checkout(self):
        self.agents.qa = "edits"
        with self.assertRaisesRegex(ht.Stop, "Unexpected edits"):
            ht.launch(self.args).execute()

    def test_repair_limit(self):
        self.agents.qa = "fail-once"
        self.args.repairs = 0
        team = ht.launch(self.args)
        with self.assertRaisesRegex(ht.Stop, "Repair limit"):
            team.execute()
        self.assertNotIn("release", team.s["jobs"])
        partial = (team.root / "partial-r0.md").read_text()
        self.assertIn("repair required", partial)
        self.assertIn(team.s["jobs"]["r0-qa"]["sha"], partial)
        self.assertIn("feat(greeting)", partial)
        self.assertIn(f"resume {team.s['id']} --repairs 3", partial)
        self.assertFalse(team.draft.exists())
        (team.tree / "unexpected").write_text("retain")
        with self.assertRaisesRegex(ht.Stop, "Unexpected edits"):
            ht.Team(team.root).execute(repairs=3)
        self.assertEqual(ht.read(team.state)["repairs"], 0)

    def test_repair_budget_options(self):
        team = self.launch_cli("run", "example")
        self.assertEqual(team.s["repairs"], 3)
        with self.assertRaisesRegex(ht.Stop, "Cannot reduce"):
            team.execute(repairs=2)
        self.assertEqual(self.launch_cli("run", "--repairs", "7", "task").s["repairs"], 7)
        for args in [["run", "example"], ["resume", team.s["id"]]]:
            with patch.object(ht.sys, "argv", ["herdteam", *args, "--repairs", "-1"]), \
                    patch.object(ht.sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                ht.main()
        self.assertEqual(ht.read(team.state)["repairs"], 3)

    def test_tui_permission_diagnostic(self):
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        record = dict(state="blocked", reason="approval for private command")
        with patch.object(ht, "herdr", return_value={"agent": record}):
            alert, = team.diagnostics()
            with self.assertRaisesRegex(ht.Stop, "blocked on approval"):
                team.ready(team.s["jobs"]["r0-lead"])
        self.assertIn(team.s["jobs"]["r0-lead"]["name"], alert)
        self.assertIn("blocked on approval", alert)
        self.assertNotIn("private command", alert)

    def test_ownership_before_commit(self):
        team = ht.launch(self.args)
        tree = team.checkout("scope-test", team.s["base"])
        job = dict(owns=["file.txt"], role="docs")
        (tree / "file.txt").write_text("expected")
        (tree / "other.txt").write_text("extra")
        with self.assertRaisesRegex(ht.Stop, "Outside assignment"):
            ht.commit_work(tree, team.s["base"], job, dict(files=["file.txt"]))
        self.assertEqual(ht.git(tree, "diff", "--cached"), "")

    def test_rename_and_literal_path(self):
        team = ht.launch(self.args)
        tree = team.checkout("rename-test", team.s["base"])
        (tree / "README.md").rename(tree / "read me!.md")
        files = ["README.md", "read me!.md"]
        sha = ht.commit_work(tree, team.s["base"], dict(owns=files, role="docs"),
                             dict(files=files, summary="Rename",
                                commit=dict(subject="docs(readme): rename the guide",
                                            body="Match the filename used in the example.")))
        self.assertEqual(ht.changes(tree, team.s["base"], sha), set(files))

    def test_public_github_issue(self):
        ht.git(self.repo, "remote", "add", "origin", "https://github.com/local/repo.git")
        payload = dict(html_url="https://github.com/local/repo/issues/30", title="Title", body="hello")
        with patch.object(ht.shutil, "which", return_value=None), patch(
            "urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())
        ) as get:
            self.assertEqual(ht.issue_text(self.repo, 30)["title"], "Title")
            self.assertEqual(get.call_args.args[0].full_url, "https://api.github.com/repos/local/repo/issues/30")

    def test_public_gitlab_subgroup(self):
        ht.git(self.repo, "remote", "add", "origin", "https://gitlab.com/org/sub/project.git")
        url = "https://gitlab.com/org/sub/project/-/issues/30"
        payload = dict(web_url=url, iid=30, id=98317, title="Task", description=None)
        with patch.object(ht.shutil, "which", return_value=None), patch(
            "urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())
        ) as get:
            self.assertEqual(ht.issue_text(self.repo, 30), dict(source=url, title="Task", body=""))
            self.assertEqual(get.call_args.args[0].full_url,
                             "https://gitlab.com/api/v4/projects/org%2Fsub%2Fproject/issues/30")

    def test_gitlab_issue_to_merge_request_across_resume(self):
        ht.git(self.repo, "remote", "add", "origin", "git@gitlab.com:group/sub/repo.git")
        self.args.issue = 42
        self.args.lead = "agy"
        cli = self.base / "glab"
        cli.write_text("""#!/bin/sh
test "$*" = 'api --hostname gitlab.com --method GET projects/group%2Fsub%2Frepo/issues/42' || exit 1
echo '{"web_url":"https://gitlab.com/group/sub/repo/-/issues/42","iid":42,"title":"Greet","description":"Say hi"}'
""")
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.base) + os.pathsep + os.environ["PATH"]):
            team = ht.launch(self.args)
        cli.unlink()
        ht.git(self.repo, "remote", "remove", "origin")
        resumed = ht.Team(team.root)
        resumed.execute()
        self.assertEqual(self.agents.briefs[0]["request"]["issue"]["body"], "Say hi")
        self.assertEqual(self.agents.briefs[0]["request"]["prompt"], "example")
        self.assertIn("GitLab merge request", self.agents.briefs[-1]["instructions"])
        self.assertEqual(resumed.roles["lead"]["kind"], "agy")
        body = (team.root / "mr.md").read_text()
        self.assertIn(resumed.s["candidate"], body)
        self.assertEqual(body.count("Closes #42"), 1)
        self.assertIn("## Verification", body)
        self.assertEqual((team.root / "title.txt").read_text().strip(), "Greet by name")
        self.assertFalse((team.root / "pr.md").exists())
        with patch("builtins.print") as output:
            ht.status(ht.Team(team.root))
            output.assert_called_with("Local candidate", resumed.s["candidate"], team.root / "mr.md")

    def test_gitlab_brief_without_issue_and_legacy_draft(self):
        ht.git(self.repo, "remote", "add", "origin", "https://gitlab.com/group/project.git")
        with patch.object(ht, "issue_text") as lookup:
            team = ht.launch(self.args)
            lookup.assert_not_called()
        self.assertEqual(team.draft.name, "mr.md")
        del team.s["request"]["forge"]
        team.checkpoint()
        self.assertEqual(ht.Team(team.root).draft.name, "pr.md")

    def test_github_draft_still_closes_issue(self):
        ht.git(self.repo, "remote", "add", "origin", "https://github.com/org/repo.git")
        self.args.issue = 9
        with patch.object(ht, "issue_text", return_value=dict(title="Task", body="Hello")):
            team = ht.launch(self.args)
        team.execute()
        self.assertEqual(team.draft.name, "pr.md")
        self.assertIn("Closes #9", team.draft.read_text())
        self.assertFalse((team.root / "mr.md").exists())

    def test_self_managed_requires_matching_trusted_host(self):
        ht.git(self.repo, "remote", "add", "origin", "ssh://git@code.example.org:2222/org/sub/repo.git")
        self.args.issue = 14
        with patch("urllib.request.urlopen") as get, patch.object(ht, "command", wraps=ht.command) as cli:
            with self.assertRaisesRegex(ht.Stop, "--gitlab-host"):
                ht.launch(self.args)
            self.args.gitlab_host = "wrong.example.org"
            with self.assertRaisesRegex(ht.Stop, "must match"):
                ht.launch(self.args)
            self.assertFalse(any(c.args[0] in {"glab", "gh"} for c in cli.call_args_list))
            get.assert_not_called()
        self.assertFalse(ht.STATE.exists())
        with patch.dict(os.environ, HERDTEAM_GITLAB_HOST="code.example.org"):
            self.assertEqual(ht.project_origin(self.repo), ("gitlab", "code.example.org", "org/sub/repo"))
            with patch.object(ht.shutil, "which", return_value=None), patch("urllib.request.urlopen") as get:
                with self.assertRaisesRegex(ht.Stop, "Install glab"):
                    ht.issue_text(self.repo, 14)
                get.assert_not_called()

    def test_glab_uses_only_the_approved_host_and_project(self):
        origin = "ssh://git@code.example.org:2222/group/sub/repo.git"
        ht.git(self.repo, "remote", "add", "origin", origin)
        project = ht.project_origin(self.repo, "code.example.org")
        url = "https://code.example.org/group/sub/repo/-/work_items/8"
        response = dict(web_url=url, iid=8, title="Feature", description="Spec")
        with patch.object(ht, "command", return_value=json.dumps(response)) as cli:
            self.assertEqual(ht.issue_text(self.repo, 8, project), dict(source=url, title="Feature", body="Spec"))
            cli.assert_called_once_with("glab", "api", "--hostname", "code.example.org", "--method", "GET",
                                        "projects/group%2Fsub%2Frepo/issues/8", cwd=self.repo)

    def test_reject_wrong_project_issue_or_merge_request(self):
        project = ("gitlab", "gitlab.com", "org/repo")
        url = "https://gitlab.com/org/repo/-/issues/5"
        payload = dict(iid=5, web_url=url, title="Task")
        for bad in [dict(payload, iid=6), dict(payload, web_url=url.replace("org/", "other/")),
                    dict(payload, web_url=url.replace("issues", "merge_requests")),
                    dict(payload, web_url=url.replace("gitlab.com", "other.example.org")),
                    dict(payload, description=42), {}, []]:
            with self.subTest(response=bad), patch.object(ht, "command", return_value=json.dumps(bad)):
                with self.assertRaises(ht.Stop):
                    ht.issue_text(self.repo, 5, project)
        with patch.object(ht, "command", side_effect=ht.Stop("glab failed")), patch("urllib.request.urlopen") as get:
            with self.assertRaisesRegex(ht.Stop, "glab failed"):
                ht.issue_text(self.repo, 5, project)
            get.assert_not_called()

    def test_unknown_and_malformed_remotes_stay_local(self):
        for url in ["", "git@gitlab.com.invalid:org/repo.git", "https://gitlab.com/org/../repo.git",
                    "https://gitlab.com/org/repo?x=1", "https://gitlab.com/org%2Frepo", "file:///tmp/test",
                    "git@github.com:org/sub/repo.git", "https://gitlab.com@other.example.org/org/repo.git"]:
            with self.subTest(origin=url), patch.object(ht, "git", return_value=url):
                self.assertEqual(ht.project_origin(self.repo), ("local", "", ""))
        with self.assertRaisesRegex(ht.Stop, "positive"):
            ht.issue_text(self.repo, 0)

    def test_demo_baseline(self):
        prompt = ht.make_demo()
        self.assertIn("Guest", prompt)
        self.assertEqual(ht.git(Path.cwd(), "remote"), "")
        self.assertEqual(ht.git(Path.cwd(), "status", "--porcelain"), "")
        ht.command(ht.sys.executable, "-B", "-m", "unittest")

    def test_startup_pause(self):
        team = ht.launch(self.args)
        def blocked(*args, **kwargs):
            if args[:2] == ("agent", "start"):
                raise ht.Stop("agent_not_ready")
            if args[:2] == ("agent", "wait"):
                raise ht.Stop("timeout")
            return self.agents(*args, **kwargs)
        with patch.object(ht, "herdr", blocked), self.assertRaisesRegex(ht.Stop, "timeout"):
            team.execute()
        ht.Team(team.root).execute()
        self.assertEqual([b["role"] for b in self.agents.briefs].count("lead"), 1)

    def test_issue(self):
        ht.git(self.repo, "remote", "add", "origin", "git@github.com:local/repo.git")
        real = ht.command
        def fake_gh(*args, **kwargs):
            if args[0] == "gh":
                self.assertIn("github.com/local/repo", args)
                return json.dumps(dict(title="example", body="B", url="https://github.com/local/repo/issues/42"))
            return real(*args, **kwargs)
        with patch.object(ht, "command", fake_gh):
            self.assertEqual(ht.issue_text(self.repo, 42)["body"], "B")


class DashboardTests(WorkflowFixture):
    def test_status_failing_round_and_tty_fallback(self):
        self.agents.qa = "fail-once"
        self.args.repairs = 0
        team = ht.launch(self.args)
        with self.assertRaises(ht.RepairLimit):
            team.execute()
        saved = team.state.read_bytes()
        args = ["herdteam", "status", team.s["id"]]
        for is_tty, options, dashboard in [(True, [], True), (True, ["--plain"], False),
                                           (False, [], False), (False, ["--ui"], True)]:
            with patch.object(ht.sys, "argv", args + options), patch.object(ht, "terminal_ui", return_value=is_tty), \
                    patch.dict(os.environ, {"NO_COLOR": "1"}), patch("builtins.print") as output:
                ht.main()
            text = "\n".join(" ".join(map(str, call.args)) for call in output.call_args_list)
            self.assertNotIn("\033", text)
            self.assertEqual("REPAIR LIMIT" in text, dashboard)
            self.assertEqual("× QA" in text, dashboard)
            self.assertEqual("✓ Integrated" in text, dashboard)
            self.assertEqual("Repairs started" in text, not dashboard)
            self.assertIn("partial-r0.md", text)
            self.assertIn(f"herdteam resume {team.s['id']} --repairs 3", text)
        self.assertEqual(saved, team.state.read_bytes())

    def test_live_approval_and_interrupt_restore_terminal(self):
        self.args.approve = True
        team = ht.launch(self.args)
        output = io.StringIO()
        def interrupt(prompt):
            self.assertIn("Proceed with", prompt)
            self.assertTrue(output.getvalue().endswith("\033[?1049l"))
            raise KeyboardInterrupt
        with patch.object(ht.sys, "argv", ["herdteam", "resume", team.s["id"]]), \
                patch.object(ht, "terminal_ui", return_value=True), patch.object(ht.sys, "stdout", output), \
                patch("builtins.input", interrupt), patch("builtins.print") as printed, self.assertRaises(KeyboardInterrupt):
            ht.main()
        self.assertEqual(output.getvalue().count("\033[?1049h"), 1)
        self.assertEqual(output.getvalue().count("\033[?1049l"), 1)
        self.assertIn("api.py", str(printed.call_args_list))
        self.assertIn("PAUSED", str(printed.call_args_list))
        self.assertFalse(ht.existing(team.s["id"]).s["approved"])

    def test_watch_interrupt_leaves_supervisor_untouched(self):
        team = ht.launch(self.args)
        saved = team.state.read_bytes()
        with (team.root / "supervisor.lock").open("a") as lock, \
                patch.object(ht.sys, "argv", ["herdteam", "status", team.s["id"], "--watch"]), \
                patch.object(ht, "terminal_ui", return_value=True), patch.object(ht.sys, "stdout", io.StringIO()) as out, \
                patch.object(ht.time, "sleep", side_effect=KeyboardInterrupt):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            ht.main()
        self.assertIn("Watching", out.getvalue())
        self.assertTrue(out.getvalue().endswith("\033[?1049l"))
        self.assertEqual(team.state.read_bytes(), saved)
        self.assertFalse(self.agents.calls)

    def test_dashboard_bounds_and_untrusted_text(self):
        team = ht.launch(self.args)
        team.dispatch("r0-lead", "lead", team.s["base"], {"failure": None})
        ui = ht.Dashboard(team)
        job = team.s["jobs"]["r0-lead"]
        ui.alerts = [team.attention(job, "permission")]
        team.repo = Path("测试\x1b]0;unsafe\x07\n" + "x" * 50)
        for width in [32, 46, 60, 80, 100, 140]:
            frame = ui.render(width, 16)
            self.assertNotIn("\033", frame)
            self.assertIn("Blocked", frame)
            self.assertLess(len(frame.splitlines()), 16)
            self.assertTrue(all(len(line) < width for line in frame.splitlines()))
        self.assertEqual(ht.cell("中文abc", 5), "中文…")
        self.assertIn("permission", ui.render(120))

    def test_full_live_workspace_run(self):
        self.workspace()
        team = self.launch_cli("run", "greet")
        with patch.object(ht.sys, "argv", ["herdteam", "resume", team.s["id"]]), \
                patch.object(ht, "terminal_ui", return_value=True), patch.object(ht.sys, "stdout", io.StringIO()) as out, \
                patch("builtins.print") as printed:
            ht.main()
        self.assertIn("RUNNING", out.getvalue())
        self.assertTrue(out.getvalue().endswith("\033[?1049l"))
        self.assertIn("DRAFT READY", str(printed.call_args_list))
        self.assertIn("web ui", str(printed.call_args_list))
        self.assertIn("candidate", ht.existing(team.s["id"]).s)


class DesktopTests(WorkflowFixture):
    """Simulate the desktop CLI boundary. Git operations and report validation stay real."""

    def setUp(self):
        super().setUp()
        os.environ.update(HERDR_ENV="", HERDR_WORKSPACE_ID="", HC_TERMINAL_ID="t1b")
        self.launches = []
        self.sends = []
        self.waits = []
        self.terms = {}
        self.space = "sp7"
        self.next_status = "working"
        self.lose_reply = False
        self.command = ht.command
        self.register("t1b", "start", str(self.repo), ["zsh"], None)
        options = patch.object(ht, "cli_options", return_value={"--no-daemon", "--prompt-interactive"})
        options.start()
        self.addCleanup(options.stop)
        mock = patch.object(ht, "command", self.desktop)
        mock.start()
        self.addCleanup(mock.stop)

    def register(self, address, title, cwd, argv, state):
        tab = "tb" + address[1:]
        self.terms[address] = dict(address=address, state="live", cwd=cwd, argv=argv,
                                   title=title, labels={"herdr.space": self.space, "herdr.tab": tab},
                                   status=dict(state=state) if state else None)
        return tab

    def desktop(self, *args, **kwargs):
        if args == ("herdr-app", "ls"):
            tabs = [dict(id=t["labels"]["herdr.tab"], name=t["title"],
                         terminals=[dict(terminal=addr)]) for addr, t in self.terms.items()]
            # The active space can change while the supervisor is working.
            return json.dumps(dict(spaces=[dict(id="other", active=True, tabs=[]),
                                           dict(id=self.space, active=False, machine=None, tabs=tabs)]))
        if args[:3] == ("herdr-app", "do", "tab.new"):
            self.assertEqual(len(args), 4)
            p = json.loads(args[3])
            self.assertEqual(p["space"], self.space)
            self.assertIs(p["focus"], False)
            self.launches.append(p)
            addr = f"t{len(self.launches) + 10}"
            tab = self.register(addr, p["name"], p["folder"], p["argv"], self.next_status)
            self.agents("agent", "prompt", p["name"], p["task"])
            if self.lose_reply:
                self.lose_reply = False
                raise ht.Stop("lost tab response")
            return json.dumps(dict(space=self.space, tab=tab, terminal=addr))
        if args[0] in {"hc", "herdr-core"} and args[1] == "--json":
            verb = args[2]
            if verb == "get":
                return json.dumps(self.terms[args[3]])
            if verb == "ls":
                return json.dumps(dict(terminals=list(self.terms.values())))
            if verb == "wait":
                addr = args[3]
                self.waits.append(addr)
                self.terms[addr]["status"] = dict(state="idle")
                return json.dumps(dict(terminal=addr, ended=True, reason="status", status="idle"))
            if verb == "send":
                self.assertEqual(args[3:5], ("--if", "idle"))
                addr, prompt = args[5:]
                self.sends.append(addr)
                self.agents("agent", "prompt", self.terms[addr]["title"], prompt)
                return json.dumps(dict(status="idle", started=True, turn=1))
        self.assertNotIn(args[0], ("herdr", "herdr-app", "hc", "herdr-core"))
        return self.command(*args, **kwargs)

    def missing_reviewer(self):
        team = ht.launch(self.args)
        team.dispatch("r2-review", "review", team.s["base"], {})
        job = team.s["jobs"]["r2-review"]
        Path(job["result"]).unlink()
        return ht.Team(team.root), job

    def test_mixed_resume_replaces_only_closed_legacy_review(self):
        team = self.launch_cli("run", "--security", "greet")
        wave = team.wave

        def interrupt(tasks):
            if tasks[0][0] == "release":
                raise ht.Stop("before release")
            return wave(tasks)

        with patch.object(team, "wave", side_effect=interrupt), self.assertRaisesRegex(ht.Stop, "before release"):
            team.execute()
        job = team.s["jobs"]["r0-review"]
        job.pop("reply")
        job.pop("attempt", None)
        job.pop("route", None)
        job["phase"] = "sent"
        self.terms.pop(job["pane"])
        Path(job["result"]).unlink()
        team.checkpoint()
        count = len(self.launches)
        ht.main(["resume", team.s["id"], "--provider", "mixed"])
        saved = ht.Session(team.s["id"]).latest.s
        fresh = saved["jobs"]["r0-review"]
        self.assertEqual(fresh["attempt"], 2)
        self.assertNotEqual(fresh["tree"], job["tree"])
        self.assertNotEqual(fresh["result"], job["result"])
        self.assertEqual(fresh["reply"]["sha"], saved["candidate"])
        self.assertEqual(len(self.launches), count + 2)
        for key in ("r0-qa", "r0-review-codex", "r0-security"):
            self.assertEqual(saved["jobs"][key]["reply"], team.s["jobs"][key]["reply"])

    def test_working_reviewer_and_applied_preset_visible_only_with_live_evidence(self):
        team, job = self.missing_reviewer()
        team.s.update(preset="balanced", mode="mixed")
        screen = ht.Dashboard(team)
        self.assertEqual(screen.verdict(job)[0], "● Waiting")
        self.assertEqual(list(team.diagnostics()), [])
        self.assertEqual(screen.verdict(job)[0], "● Working")
        self.assertIn("balanced · mixed", screen.render(120, 28))
        self.terms.pop(job["pane"])
        self.assertTrue(list(team.diagnostics()))
        self.assertEqual(screen.verdict(job)[0], "● Waiting")

    def test_idle_or_unverified_reviewer_not_duplicated(self):
        team, job = self.missing_reviewer()
        self.terms[job["pane"]]["status"] = dict(state="idle")
        clock = [0]
        with patch.object(ht.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(ht.time, "sleep", side_effect=lambda _: clock.__setitem__(0, clock[0] + 11)), \
                self.assertRaisesRegex(ht.Stop, "/retry r2-review"):
            team.collect("r2-review")
        self.terms.pop(job["pane"])
        with patch.object(team, "released", side_effect=ht.Stop("offline")), \
                patch.object(ht.time, "sleep", side_effect=ht.Stop("waiting")), \
                self.assertRaisesRegex(ht.Stop, "waiting"):
            team.collect("r2-review")
        self.assertEqual(len(self.launches), 1)

    def test_closed_reviewer_existing_report_still_validated(self):
        team = ht.launch(self.args)
        team.dispatch("r2-review", "review", team.s["base"], {})
        job = team.s["jobs"]["r2-review"]
        self.terms.pop(job["pane"])
        path = Path(job["result"])
        report = ht.read(path)
        ht.save(path, dict(report, sha="wrong"))
        with self.assertRaisesRegex(ht.Stop, "Wrong result SHA"):
            ht.Team(team.root).collect("r2-review")
        ht.save(path, report)
        self.assertEqual(ht.Team(team.root).collect("r2-review"), report)
        self.assertEqual(len(self.launches), 1)

    def test_gui_workspace_selection_and_cleanup(self):
        self.workspace()
        ht.git(self.base, "init", "unselected")
        team = self.launch_cli("run", "--repo", "source", "--repo", "web ui", "--auto", "greet")
        team.execute()
        self.assertEqual(set(team.sources), {"source", "web ui"})
        self.assertEqual(self.launches[0]["folder"], str(team.root / "lead"))
        for launch in self.launches:
            if "--settings" in launch["argv"]:
                settings = json.loads(launch["argv"][launch["argv"].index("--settings") + 1])
                self.assertEqual(settings["trustedWorkspaces"], [launch["folder"]])
        with self.assertRaisesRegex(ht.Stop, "Close these Herdr desktop tabs"):
            ht.cleanup(team, dry_run=True)
        self.terms.clear()
        with patch("builtins.input", return_value=team.s["id"]):
            ht.cleanup(team)
        self.assertFalse(team.tree.exists())

    def test_single_provider_desktop_workspace_keeps_every_gate(self):
        self.workspace()
        team = self.launch_cli("run", "--provider", "codex", "--security", "greet")
        team.execute()
        self.assertEqual({p["argv"][0] for p in self.launches}, {"codex"})
        self.assertTrue(team.s["same_provider"])
        for role in ("qa", "review", "security"):
            self.assertEqual(team.s["jobs"]["r0-" + role]["reply"]["sha"], team.s["candidate"])
        ht.cleanup_plan(team)

    def test_gui_demo_launches_both_clis_and_reuses_idle_lead(self):
        self.agents.qa = "fail-once"
        with patch.object(ht, "herdr", side_effect=AssertionError("unexpected TUI call")), \
                patch.object(ht.shutil, "which", side_effect=lambda cli: None if cli in {"herdr", "hc"} else cli):
            team = self.launch_cli("demo", "--lead", "agy")
            team.execute()
        self.assertEqual((team.runtime, team.s["workspace"]), ("gui", "sp7"))
        self.assertIn("candidate", team.s)
        self.assertEqual(self.sends, [team.s["lead_pane"]])
        self.assertEqual(len(self.waits), len(self.launches))
        self.assertEqual({p["argv"][0] for p in self.launches}, {"agy", "codex"})
        self.assertEqual(self.launches[0]["argv"][0], "agy")
        for p in self.launches:
            tree = Path(p["folder"])
            argv = p["argv"]
            self.assertEqual(tree.parent, team.root)
            self.assertIn(str(team.root / "mail" / tree.name), argv)
            self.assertIn(".brief.json", p["task"])
            if argv[0] == "codex":
                self.assertIn("--no-daemon", argv)
                self.assertIn("--approve-for-me", argv)
                self.assertFalse(any("model_reasoning_effort" in v for v in argv))
                if "--model" in argv:
                    self.assertIn("--profile", argv)
                self.assertTrue(any(v.startswith("projects=") for v in argv))
            else:
                self.assertEqual(argv[-1], "--prompt-interactive")
                self.assertEqual(argv[argv.index("--mode") + 1], "auto")
                self.assertEqual(json.loads(argv[argv.index("--settings") + 1]),
                                 {"trustedWorkspaces": [str(tree)]})

    def test_nonreporting_cli_receives_fresh_increment_without_typing_into_shell(self):
        self.next_status = None
        self.agents.multiple = True
        team = self.launch_cli("run", "a task with $(echo untrusted)")
        team.execute()
        self.assertFalse(self.sends or self.waits)
        self.assertEqual(len(team.s["jobs"]["r0-backend"]["increments"]), 2)
        launches = [p for p in self.launches if Path(p["folder"]).name == "r0-backend"]
        self.assertEqual(len(launches), 2)
        self.assertNotEqual(launches[0]["name"], launches[1]["name"])
        self.assertIn(".2.brief.json", launches[1]["task"])
        for p in self.launches:
            self.assertNotIn("echo untrusted", json.dumps(p))
            self.assertNotIn("--approve-for-me", p["argv"])
            self.assertNotIn("--mode", p["argv"])
            self.assertIn("--sandbox", p["argv"])
        with self.assertRaisesRegex(ht.Stop, "Close these Herdr desktop tabs"):
            ht.cleanup(team, dry_run=True)
        self.terms.clear()
        with patch("builtins.input", return_value=team.s["id"]):
            ht.cleanup(team)
        self.assertTrue(team.s["cleaned"])

    def test_lost_tab_response_resumes_without_duplicate_launch(self):
        self.lose_reply = True
        team = ht.launch(self.args)
        with self.assertRaisesRegex(ht.Stop, "lost tab response"):
            team.execute()
        resumed = ht.Team(team.root)
        resumed.execute()
        self.assertIn("candidate", resumed.s)
        self.assertEqual(len([b for b in self.agents.briefs if b["role"] == "lead"]), 1)

    def test_follow_up_rechecks_all_repositories_and_keeps_previous_delivery(self):
        self.workspace()
        team = self.launch_cli("run", "first")
        team.execute()
        self.terms = {"t1b": self.terms["t1b"]}
        sid = team.s["id"]
        original = team.state.read_bytes()
        self.agents.qa = "fail-once"
        with self.assertRaises(ht.RepairLimit):
            ht.main(["continue", sid, "second", "--repairs", "0"])
        follow = ht.Session(sid).latest
        self.assertEqual(follow.s["base"], team.s["candidate"])
        qa = follow.s["jobs"]["r0-qa"]
        self.assertEqual(qa["sha"]["web ui"], team.s["candidate"]["web ui"])
        self.assertNotEqual(qa["sha"]["source"], team.s["candidate"]["source"])
        self.assertEqual(ht.session_rows()[0]["status"], "exhausted")
        self.assertFalse(self.sends)
        self.assertNotIn("candidate", follow.s)
        self.assertNotEqual(follow.s["lead_pane"], team.s["lead_pane"])
        self.assertEqual(team.state.read_bytes(), original)
        ht.clean(team.tree, team.s["candidate"])

    def test_extend_exhausted_workspace_without_old_tabs(self):
        self.workspace()
        team = self.launch_cli("run", "--auto", "--repairs", "0", "greet")
        respond = self.agents.workspace_reply

        def fail_review(brief, tree, reply):
            respond(brief, tree, reply)
            if brief["role"] in {"review", "security"}:
                reply.update(status="FAIL", findings=["source/api.py:1 validate input"])

        with patch.object(self.agents, "workspace_reply", fail_review), self.assertRaisesRegex(ht.Stop, "0/0"):
            team.execute()
        old = copy.deepcopy(team.s["jobs"])
        partial = (team.root / "partial-r0.md").read_text()
        self.assertEqual(partial.count("validate input"), 1)
        self.assertIn("security", partial)
        self.assertNotIn("release", old)
        self.terms = {"t1b": self.terms["t1b"]}
        with patch.object(ht.sys, "argv", ["herdteam", "resume", team.s["id"], "--repairs", "3"]):
            ht.main()
        resumed = ht.Team(team.root)
        jobs = resumed.s["jobs"]
        self.assertEqual(resumed.s["repairs"], 3)
        self.assertEqual({k: jobs[k] for k in old}, old)
        self.assertEqual(len(self.launches), len(jobs))
        lead = jobs["r1-lead"]
        self.assertEqual(lead["tree"], str(team.root / "r1-lead"))
        self.assertEqual(lead["start"], old["r0-qa"]["sha"])
        self.assertIn("--approve-for-me", self.terms[lead["pane"]]["argv"])
        self.assertEqual(jobs["r1-qa"]["sha"], resumed.s["candidate"])
        self.assertEqual(jobs["r1-security"]["reply"]["status"], "OK")
        self.assertIn("release", jobs)
        self.assertFalse(self.sends)
        self.assertEqual((team.root / "partial-r0.md").read_text(), partial)
        ht.cleanup_plan(resumed)

    def test_blocked_or_moved_terminal_pauses_before_integration(self):
        self.next_status = "blocked"
        team = ht.launch(self.args)
        with self.assertRaisesRegex(ht.Stop, "blocked"):
            team.execute()
        self.assertEqual(len(self.launches), 1)
        term = self.terms[team.s["lead_pane"]]
        term["status"]["reason"] = "permission"
        with patch("builtins.print") as output:
            ht.status(team)
        self.assertIn("blocked on permission", str(output.call_args_list))
        self.assertIn(team.s["jobs"]["r0-lead"]["name"], str(output.call_args_list))
        term.update(status=dict(state="idle"), cwd="/different")
        with self.assertRaisesRegex(ht.Stop, "no longer matches"):
            ht.Team(team.root).execute()
        self.assertFalse(self.sends)
        with self.assertRaisesRegex(ht.Stop, "Close these Herdr desktop tabs"):
            ht.cleanup(team, dry_run=True)

    def test_resume_requires_original_runtime_and_space(self):
        team = ht.launch(self.args)
        self.space = "sp9"
        self.terms["t1b"]["labels"]["herdr.space"] = self.space
        with self.assertRaisesRegex(ht.Stop, "original Herdr GUI"):
            team.execute()
        os.environ.update(HERDR_ENV="1", HERDR_WORKSPACE_ID="sp7")
        with self.assertRaisesRegex(ht.Stop, "original Herdr GUI"):
            team.execute()
        del team.s["runtime"]
        team.checkpoint()
        self.assertEqual(ht.Team(team.root).runtime, "tui")
        self.assertFalse(self.launches)

    def test_desktop_requires_interactive_agent_flags_before_creating_worktrees(self):
        with patch.object(ht, "cli_options", return_value={"--no-daemon"}), \
                self.assertRaisesRegex(ht.Stop, "--prompt-interactive"):
            self.launch_cli("demo")
        self.assertFalse(ht.STATE.exists())
        self.assertFalse(self.launches)

    def test_missing_desktop_context_stops_before_creating_demo(self):
        with patch.dict(os.environ, {"HC_TERMINAL_ID": "t99"}), self.assertRaisesRegex(ht.Stop, "local space"):
            self.launch_cli("demo")
        with patch.object(ht.shutil, "which", return_value=None), self.assertRaisesRegex(ht.Stop, "herdr-app"):
            ht.launch(self.args)
        self.assertFalse(ht.STATE.exists())


class Validation(unittest.TestCase):
    def test_grouping_handles_overlapping_ranges_and_repository_names_with_spaces(self):
        notes = ["web ui/test.py:1-3 A", "web ui/test.py:6 B", "web ui/test.py:3-7 C", "ui/test.py:1 D"]
        failed = {"review": {"findings": notes}}
        groups = ht.repair_feedback(failed, [], ["web ui", "ui"])["groups"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(set(groups[0]["notes"]), set(notes[:3]))
        self.assertEqual((groups[0]["start"], groups[0]["end"]), (1, 7))

    def test_permission_diagnostic_uses_structured_details(self):
        self.assertEqual(ht.blocked_reason({"status": {"state": "blocked"}, "records": {
            "provider": {"state": "blocked", "type": "workspace_trust"}}}), "workspace trust")
        self.assertIsNone(ht.blocked_reason({"state": "idle", "argv": ["blocked", "permission"]}))

    def test_grouped_findings_preserve_evidence_and_flag_recurrence(self):
        note = "api/main.py:12-14 missing bounds check"
        related = "High: api/main.py:13 validate the size"
        other = "web/main.py:13 validate the size"
        failed = {"review": {"findings": [note, other]}, "security": {"findings": [note, related]}}
        groups = ht.repair_feedback(failed, [])["groups"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["notes"], {note: ["review", "security"], related: ["security"]})
        self.assertEqual(groups[1]["notes"], {other: ["review"]})
        again = ht.repair_feedback({"review": {"findings": [related]}}, [groups])
        self.assertEqual(again["groups"][0]["previous_rounds"], [0])
        failed = {"qa": {"summary": "Smoke test failed", "results": [{"exit": 1}]}}
        qa = ht.repair_feedback(failed, [groups])
        self.assertEqual(qa["qa"], failed["qa"])
        self.assertEqual(ht.repair_feedback(failed, [groups, qa["groups"]])["groups"][0]["previous_rounds"], [1])

    def test_model_flag_does_not_count_as_mode_support(self):
        help_results = [argparse.Namespace(returncode=0, stdout=flags) for flags in
                        ("--approve-for-me --config", "--model --settings --sandbox")]
        with patch.object(ht.subprocess, "run", side_effect=help_results), self.assertRaisesRegex(ht.Stop, "Update agy"):
            ht.check_auto_support()

    def test_auto_keeps_model_effort_and_escapes_worktree_path(self):
        role = ht.route(ht.read(ht.CONFIG), {"gpt-6.3-astra"})["lead"]
        tree = Path('/tmp/James "quoted".项目/lead')
        with patch.object(ht, "codex_file_profiles", return_value=False):
            args = ht.flags(role, Path("/tmp/mail"), tree=tree, auto=True)
        self.assertEqual(args[:2], ["--model", "gpt-6.3-astra"])
        self.assertIn('model_reasoning_effort="high"', args)
        self.assertIn('projects={' + json.dumps(str(tree), ensure_ascii=False) + '={trust_level="trusted"}}', args)
        with self.assertRaisesRegex(ht.Stop, "requires an agent worktree"):
            ht.flags(role, Path("/tmp/mail"), auto=True)

    def test_conventional_messages(self):
        good = dict(subject="feat(api)!: require explicit pagination",
                    body="Bound memory for large requests.\n\nBREAKING CHANGE: Send a page size.")
        self.assertEqual(ht.commit_message(good), (good["subject"], good["body"]))
        for bad in [None, {}, dict(good, subject="backend: update api"), dict(good, subject="feat: add page"),
                    dict(good, subject="chore(ci): " + "x" * 63), dict(good, subject="fix(api): add\nx"),
                    dict(good, body=""), dict(good, body="No migration instructions."),
                    dict(subject="docs(api): explain paging", body="explain paging")]:
            with self.subTest(bad=bad), self.assertRaises(ht.Stop):
                ht.commit_message(bad)

    def test_scopes(self):
        for path in ("backend/../src", "api.py/sub", "API.py", "src/*", ".", "/tmp", ".git", "aa\\bb"):
            plan = copy.deepcopy(PLAN)
            plan["waves"][0][1]["owns"] = [path]
            with self.subTest(path=path), self.assertRaises(ht.Stop):
                ht.validate_plan(plan)
        for path in ("webui/test", "web/.env", "web/id_rsa"):
            with self.assertRaises(ht.Stop):
                ht.check_scope({path}, ["web"])

    def test_model_fallback(self):
        roles = ht.route(ht.read(ht.CONFIG), {"gemini-4-hydrogen-high"})
        self.assertEqual(roles["frontend"]["selected"], "gemini-4-hydrogen-high")
        self.assertNotIn("--model", ht.flags(roles["lead"], ht.HOME))
        for role in roles.values():
            self.assertNotIn("--dangerously-skip-permissions", ht.flags(role, ht.HOME))

    def test_switch_lead(self):
        roles = ht.route(ht.read(ht.CONFIG), {"gemini-4-carbon-high"}, "agy")
        self.assertEqual(roles["lead"]["kind"], "agy")
        self.assertIn("gemini-4-carbon-high", ht.flags(roles["lead"], ht.HOME))
        self.assertEqual(roles["backend"]["kind"], "codex")

    def test_outside_herdr(self):
        with patch.dict(os.environ, {"HERDR_ENV": "", "HC_TERMINAL_ID": ""}), self.assertRaises(ht.Stop):
            ht.inside()
