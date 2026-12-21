from pathlib import Path
from unittest.mock import patch

from test_team import WorkflowFixture, ht


class CleanupTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        excludes = Path(ht.git(self.repo, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        with excludes.open("a") as stream:
            stream.write("\nout dir/\n*.scratch\n.env\n")

    def ignored(self, tree, name="out dir/nested/artifact"):
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"12345")
        return path

    def test_existing_run_requires_explicit_ignored_and_abandon_confirmation(self):
        team = ht.launch(self.args)
        rid = team.s["id"]
        file = self.ignored(team.tree, "out dir/two\nlines")
        source = self.ignored(self.repo)
        original = team.state.read_bytes()
        with patch("builtins.input") as confirm, patch("builtins.print") as output:
            ht.main(["cleanup", rid, "--dry-run", "--details"])
            confirm.assert_not_called()
            self.assertIn("1 ignored file (5 B)", str(output.call_args_list))
            self.assertIn("two\\nlines", " ".join(str(c.args[0]) for c in output.call_args_list))
            with self.assertRaisesRegex(ht.Stop, "Retained changes"):
                ht.main(["cleanup", rid])
            confirm.assert_not_called()
        with patch("builtins.input", return_value="abandon " + rid), self.assertRaisesRegex(ht.Stop, "Cancelled"):
            ht.main(["cleanup", rid, "--include-ignored"])
        self.assertTrue(file.is_file())
        self.assertEqual(team.state.read_bytes(), original)
        with patch("builtins.input", return_value=f"abandon {rid} ignored"):
            ht.cleanup_prompt(ht.Session(rid), "--include-ignored")
        self.assertFalse(team.tree.exists())
        self.assertTrue(source.exists())
        self.assertTrue(ht.existing(rid).s["cleaned"])

    def test_preview_aggregates_all_rounds_and_blocks_any_local_work(self):
        self.workspace()
        self.agents.qa = "fail-once"
        team = self.launch_cli("run", "--repo", "source", "--repo", "web ui")
        team.execute()
        rid = team.s["id"]
        ignored = self.ignored(team.root / "r0-backend-1")
        edit = team.root / "r1-qa/source/README.md"
        edit.write_text("keep me")
        new = team.tree / "web ui/local notes"
        new.write_text("keep me too")
        with patch("builtins.input") as confirm, patch("builtins.print") as output:
            ht.main(["cleanup", rid, "--dry-run"])
            for value in ["r0-backend-1", "out dir/", "r1-qa/source", "README.md", "local notes"]:
                self.assertIn(value, str(output.call_args_list))
            with self.assertRaisesRegex(ht.Stop, "Retained changes"):
                ht.main(["cleanup", rid, "--include-ignored"])
            confirm.assert_not_called()
        self.assertTrue(ignored.exists())
        self.assertEqual(edit.read_text(), "keep me")
        self.assertTrue(new.exists())
        edit.write_text("Hello\n")
        new.unlink()
        with patch("builtins.input", return_value=rid + " ignored"):
            ht.main(["cleanup", rid, "--include-ignored"])
        self.assertFalse(team.tree.exists())
        self.assertFalse(ignored.exists())

    def test_same_size_ignored_replacement_cancels_before_first_removal(self):
        team = ht.launch(self.args)
        file = self.ignored(team.tree, ".env")
        def replace(_):
            file.write_bytes(b"other")
            return "abandon " + team.s["id"] + " ignored"
        with patch("builtins.input", side_effect=replace), self.assertRaisesRegex(ht.Stop, "changed"):
            ht.cleanup(team, include_ignored=True)
        self.assertEqual(file.read_bytes(), b"other")
        self.assertNotIn("cleanup_started", ht.read(team.state))

    def test_hidden_tracked_edits_block_even_with_ignore_approval(self):
        team = ht.launch(self.args)
        ht.git(team.tree, "update-index", "--assume-unchanged", "README.md")
        readme = team.tree / "README.md"
        readme.write_text("keep me")
        self.ignored(team.tree)
        with self.assertRaisesRegex(ht.Stop, "hide edits"):
            ht.cleanup(team, include_ignored=True)
        self.assertEqual(readme.read_text(), "keep me")

    def test_backup_refuses_symlink_and_discards_partial_copy(self):
        team = ht.launch(self.args)
        link = team.tree / ".env"
        link.symlink_to(self.repo / "local only")
        with patch("builtins.input", return_value="backup " + team.s["id"]), self.assertRaisesRegex(
                ValueError, "non-regular"):
            ht.cleanup(team, backup=True)
        self.assertFalse(list(ht.STATE.glob("backup-*")))
        self.assertTrue(link.is_symlink())

    def test_preview_does_not_write_pending_control_updates(self):
        team = ht.launch(self.args)
        rid = team.s["id"]
        ht.main(["queue", rid, "add", "later"])
        path = ht.control_path(team)
        original = path.read_bytes()
        with patch("builtins.print") as output:
            ht.main(["cleanup", rid, "--dry-run"])
            self.assertIn("pending tasks", str(output.call_args_list))
        self.assertEqual(path.read_bytes(), original)

    def test_nested_repository_is_never_disposable(self):
        team = ht.launch(self.args)
        file = self.ignored(team.tree)
        ht.git(file.parent, "init", "-b", "main")
        with self.assertRaisesRegex(ht.Stop, "Nested repository"):
            ht.cleanup(team, include_ignored=True)
        self.assertTrue(file.exists())

    def test_backup_preserves_index_binary_working_copy_and_untracked_files(self):
        team = ht.launch(self.args)
        tracked = team.tree / "README.md"
        tracked.write_text("staged\n")
        ht.git(team.tree, "add", "README.md")
        tracked.write_bytes(b"\0binary")
        self.ignored(team.tree, ".env")
        (team.tree / "local").write_text("local contents")
        rid = team.s["id"]
        ht.main(["cleanup", rid, "--backup", "--dry-run"])
        self.assertFalse(list(ht.STATE.glob("backup-*")))
        with patch("builtins.input", return_value="backup " + rid):
            ht.main(["cleanup", rid, "--backup"])
        backup, = ht.STATE.glob("backup-*")
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        dest = backup / "candidate"
        self.assertIn("+staged", (dest / "staged.patch").read_text())
        self.assertIn("GIT binary patch", (dest / "unstaged.patch").read_text())
        self.assertEqual((dest / "files/local").read_text(), "local contents")
        self.assertEqual((dest / "files/.env").read_bytes(), b"12345")
        self.assertEqual(tracked.read_bytes(), b"\0binary")
        self.assertNotIn("cleaned", ht.read(team.state))

    def test_verified_cleanup_only_unlinks_selected_ignored_agent_outputs(self):
        team = self.launch_cli("run", "--clean-output", "out dir")
        source = self.ignored(self.repo)
        candidate = self.ignored(team.tree)
        finish = team.finish
        def before_finish(*args):
            lead = team.root / "lead"
            self.ignored(lead)
            self.ignored(lead, ".env")
            (lead / "out dir/link").symlink_to(source)
            finish(*args)
        with patch.object(team, "finish", before_finish), patch.object(ht, "check_agent_tabs") as check:
            team.execute()
            check.assert_called_once_with(team, strict=True)
        lead = team.root / "lead"
        self.assertFalse((lead / "out dir/nested/artifact").exists())
        self.assertTrue((lead / "out dir/link").is_symlink())
        for file in [source, candidate, lead / ".env", lead / "README.md"]:
            self.assertTrue(file.exists())
        file = self.ignored(lead)
        with patch.object(ht, "check_agent_tabs", side_effect=ht.Stop("active")):
            ht.clean_verified_outputs(team)
        self.assertTrue(file.exists())

    def test_auto_cleanup_rejects_broad_paths_and_requires_verification(self):
        for name in ["", ".", "..", "/tmp", ".git", "../x", "a/../b", "*"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                ht.worktrees.output_dir(name)
        team = self.launch_cli("run", "--clean-output", "out dir")
        file = self.ignored(team.tree)
        with patch.object(ht, "cleanup_plan") as plan:
            ht.clean_verified_outputs(team)
            plan.assert_not_called()
        self.assertTrue(file.exists())
