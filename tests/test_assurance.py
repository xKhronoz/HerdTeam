"""Defensive handoffs and optional external evidence. No live provider or external service."""
import copy
import json
from pathlib import Path
from unittest.mock import patch

from test_team import WorkflowFixture, ht


class AssuranceTests(WorkflowFixture):
    def snapshot(self, sid):
        with patch("builtins.print") as output:
            ht.main(["assurance", sid, "--json"])
        return json.loads(output.call_args.args[0])

    def test_routine_review_is_complete_without_external_work(self):
        team = self.launch_cli("run", "--security", "review")
        team.execute()
        self.assertTrue(team.s["candidate"])
        job = team.s["jobs"]["r0-security"]
        brief = ht.read(Path(job["brief"]))
        self.assertEqual(brief["security_scope"], "defensive-controls")
        self.assertIn("outside the agent assignment", brief["instructions"])
        self.assertEqual(brief["expected_shape"]["outstanding_checks"], [])
        report = self.snapshot(team.s["id"])
        self.assertEqual(report["external"], "not requested")
        self.assertEqual(report["reviews"][0]["state"], "collected")
        self.assertIn("No external security assessment", team.draft.read_text())

    def test_policy_evidence_and_replacement_require_validation(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        key = "r0-security"
        team.dispatch(key, "security", team.s["base"], {})
        job = team.s["jobs"][key]
        path = Path(job["result"])
        good = ht.read(path)
        denied = dict(good, status="BLOCKED", blocker="provider_policy", summary="Review incomplete.",
                      outstanding_checks=["Deployment control evidence"])
        ht.save(path, denied)
        for _ in range(2):
            with self.assertRaisesRegex(ht.Stop, "provider policy"):
                team.collect(key)
        before = team.state.read_bytes()
        row = self.snapshot(sid)["reviews"][0]
        self.assertEqual(row["completed"], good["completed_checks"])
        self.assertEqual(row["outstanding"], denied["outstanding_checks"])
        self.assertEqual(len(row["policy_history"]), 1)
        self.assertEqual(before, team.state.read_bytes())
        self.assertEqual(ht.next_actions(team)[0][0], "/assurance")
        path.unlink()
        self.assertEqual(self.snapshot(sid)["reviews"][0]["outstanding"], denied["outstanding_checks"])
        ht.save(path, denied)
        with self.assertRaisesRegex(ht.Stop, "No external review"):
            ht.main(["assurance", sid, "record", "token", "FAKE"])
        ht.save(path, dict(good, sha="wrong"))
        self.assertEqual(self.snapshot(sid)["reviews"][0]["state"], "invalid")
        with self.assertRaisesRegex(ht.Stop, "Wrong result SHA"):
            team.collect(key)
        for change in (dict(completed_checks=[]), dict(outstanding_checks=["unfinished"])):
            ht.save(path, dict(good, **change))
            with self.assertRaisesRegex(ht.Stop, "incomplete defensive evidence"):
                team.collect(key)
            self.assertTrue(job["policy_blocked"])
        ht.save(path, good)
        self.assertEqual(self.snapshot(sid)["reviews"][0]["state"], "awaiting validation")
        self.assertEqual(team.collect(key), good)
        self.assertNotIn("policy_blocked", job)
        self.assertEqual(job["policy_history"][0]["outstanding"], denied["outstanding_checks"])
        self.assertEqual(len(self.agents.briefs), 1)

    def test_legacy_policy_hold_with_revised_handoff_preserves_qa(self):
        team = ht.launch(self.args)
        sid = team.s["id"]
        original = ht.Team.submit

        def hold(supervisor, job):
            original(supervisor, job)
            if job["role"] == "security":
                job.pop("security_scope")
                ht.save(Path(job["result"]), dict(sha=job["sha"], status="BLOCKED",
                                                  blocker="provider_policy", summary="Review incomplete."))

        with patch.object(ht.Team, "submit", hold), self.assertRaisesRegex(ht.Stop, "provider policy"):
            team.execute()
        job = team.s["jobs"]["r0-security"]
        qa = copy.deepcopy(team.s["jobs"]["r0-qa"])
        revised = dict(sha=job["sha"], status="OK", summary="Defensive controls passed.",
                       findings=[], results=["Tests passed", "Control verified"])
        ht.save(Path(job["result"]), revised)
        row = self.snapshot(sid)["reviews"][0]
        self.assertEqual(row["completed"], revised["results"])
        self.assertEqual(row["state"], "awaiting validation")
        self.assertEqual(ht.next_actions(team)[1][0], "/resume")
        ht.main(["resume", sid])
        after = ht.existing(sid).s
        self.assertEqual(after["candidate"], job["sha"])
        self.assertEqual(after["jobs"]["r0-qa"], qa)
        self.assertEqual(after["jobs"]["r0-security"]["reply"], revised)
        self.assertEqual(sum(b["role"] == "security" for b in self.agents.briefs), 1)
        self.assertNotIn("r1-lead", after["jobs"])

    def test_operator_record_is_bound_to_candidate_and_reports(self):
        team = self.launch_cli("run", "--security", "--external-assurance", "review")
        sid = team.s["id"]
        with self.assertRaisesRegex(ht.Stop, "External assurance pending"):
            team.execute()
        self.assertEqual(ht.run_status(team), "blocked")
        self.assertIn("EXTERNAL REVIEW", ht.Dashboard(team).render(110))
        with self.assertRaisesRegex(ht.Stop, "External assurance pending"):
            ht.main(["resume", sid])
        self.assertEqual(len([b for b in self.agents.briefs if b["role"] == "qa"]), 1)
        self.assertNotIn("release", team.s["jobs"])
        self.assertFalse(team.draft.exists())
        request = self.snapshot(sid)["request"]
        before = copy.deepcopy(team.s["jobs"])
        with self.assertRaisesRegex(ht.Stop, "Candidate or verification changed"):
            ht.main(["assurance", sid, "record", "wrong", "AUDIT-1"])
        with self.assertRaisesRegex(ht.Stop, "reference"):
            ht.main(["assurance", sid, "record", request["token"], "unsafe\ntext"])
        with patch.dict(team.s["jobs"]["r0-review"]["reply"], summary="Changed"):
            team.checkpoint()
            with self.assertRaisesRegex(ht.Stop, "verification changed"):
                ht.main(["assurance", sid, "record", request["token"], "AUDIT-1"])
        team.checkpoint()
        extra = team.tree / "untracked"
        extra.touch()
        with self.assertRaises(ht.Stop):
            ht.main(["assurance", sid, "record", request["token"], "AUDIT-1"])
        extra.unlink()
        self.assertTrue(ht.control_command(team, "/assurance", "record " + request["token"] + " AUDIT-1"))
        with self.assertRaisesRegex(ht.Stop, "No external review"):
            ht.main(["assurance", sid, "record", request["token"], "AUDIT-2"])
        ht.main(["resume", sid])
        after = ht.existing(sid)
        self.assertEqual(after.s["candidate"], request["sha"])
        self.assertIn("AUDIT-1", after.draft.read_text())
        for key, job in before.items():
            self.assertEqual(after.s["jobs"][key], job)
        with patch.object(ht.Team, "execute"):
            ht.main(["continue", sid, "More work"])
        child = ht.Session(sid).latest
        self.assertTrue(child.s["external_assurance"])
        self.assertNotIn("assurance_receipt", child.s)
        self.assertNotIn("assurance_request", child.s)

    def test_existing_workspace_can_require_external_review_without_waiving_security(self):
        self.workspace()
        team = ht.launch(self.args)
        sid = team.s["id"]
        ht.control_command(team, "/assurance", "require")
        with self.assertRaisesRegex(ht.Stop, "External assurance pending"):
            ht.main(["resume", sid])
        request = self.snapshot(sid)["request"]
        self.assertEqual(set(request["sha"]), {"source", "web ui"})
        ht.main(["assurance", sid, "record", request["token"], "AUDIT-2"])
        ht.main(["resume", sid])
        self.assertEqual(ht.existing(sid).s["candidate"], request["sha"])
        self.assertIn("AUDIT-2", (team.root / "drafts/source/pr.md").read_text())
        self.assertIn("AUDIT-2", (team.root / "drafts/web ui/mr.md").read_text())
        with self.assertRaisesRegex(ht.Stop, "unfinished"):
            ht.main(["assurance", sid, "require"])
