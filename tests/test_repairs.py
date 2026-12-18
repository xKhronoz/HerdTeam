"""Repair scheduling, candidate-specific decisions and legacy checkpoint replay."""
import copy
import json
import os
from pathlib import Path
from unittest.mock import patch

from test_team import WorkflowFixture, ht


class RepairTests(WorkflowFixture):
    def setUp(self):
        super().setUp()
        ht.model_catalog.return_value = {"gpt-6.3-astra", "gpt-6.2-sol", "gemini-4-neon-high"}
        self.failures = {}
        self.team = ht.launch(self.args)
        self.sid = self.team.s["id"]
        submit = ht.Team.submit

        def scripted(team, job):
            submit(team, job)
            brief = ht.read(Path(job["brief"]))
            path = Path(job["result"])
            tag = path.name.split(".")[0]
            report = ht.read(path)
            if job["role"] == "lead" and brief["context"]["failure"]:
                report["repair_checks"] = ["Regression"]
            if job["role"] == "backend" and brief["context"]["feedback"]:
                with (Path(job["tree"]) / "api.py").open("a") as code:
                    code.write("# " + tag + "\n")
            if job["role"] == "qa" and brief["context"].get("focus"):
                report["results"][0]["check"] = "Regression"
            if tag in self.failures:
                report.update(status="FAIL", summary=self.failures[tag], findings=[self.failures[tag]])
            ht.save(path, report)

        fake = patch.object(ht.Team, "submit", scripted)
        fake.start()
        self.addCleanup(fake.stop)

    def test_incremental_delta_then_complete_gates_and_guidance(self):
        self.failures["r0-review"] = "P1 api.py:2 Missing validation"
        ht.main(["guide", self.sid, "Add boundary coverage"])
        self.team.execute()
        jobs = self.team.s["jobs"]
        lead = ht.read(Path(jobs["r1-lead"]["brief"]))
        self.assertEqual(lead["context"]["repair_guidance"], ["Add boundary coverage"])
        for role in ("qa", "review"):
            brief = ht.read(Path(jobs["r1-f-" + role]["brief"]))
            self.assertEqual(brief["base_sha"], jobs["r0-qa"]["sha"])
            self.assertEqual(brief["candidate_sha"], self.team.s["candidate"])
            self.assertEqual(brief["context"]["focus"]["findings"][0]["severity"], "P1")
        self.assertEqual(jobs["r1-f-qa"]["reply"]["results"][0]["check"], "Regression")
        self.assertEqual(jobs["r1-qa"]["reply"]["results"][0]["check"], "Smoke test")
        for key in ("r1-qa", "r1-review", "r1-review-codex", "r1-security", "release"):
            self.assertEqual(jobs[key]["reply"]["sha"], self.team.s["candidate"])
        self.assertEqual(ht.finding_register(self.team.s)[0]["state"], "resolved")
        self.assertFalse(any(self.team.root.glob("partial-*")))

    def test_focused_failure_exhausts_then_resume_preserves_results_and_escalates(self):
        self.failures.update({"r0-review": "P1 api.py:2 Missing validation",
                              "r1-f-review": "P1 api.py:2 Incomplete fix"})
        with self.assertRaises(ht.RepairLimit):
            self.team.execute()
        jobs = copy.deepcopy(self.team.s["jobs"])
        self.assertNotIn("r1-qa", jobs)
        self.assertNotIn("release", jobs)
        self.assertIn("r1-f-review", (self.team.root / "partial-r1.md").read_text())
        self.assertEqual(ht.finding_register(self.team.s)[-1]["previous_rounds"], [0])
        ht.main(["resume", self.sid, "--repairs", "2"])
        s = ht.existing(self.sid).s
        self.assertEqual({k: s["jobs"][k] for k in jobs}, jobs)
        self.assertEqual(s["jobs"]["r2-backend"]["route"]["selected"], "gpt-6.3-astra")
        self.assertEqual(s["roles"]["backend"]["selected"], "gpt-6.2-sol")
        self.assertEqual(s["jobs"]["r2-f-qa"]["sha"], s["candidate"])
        self.assertIn("repair escalation", [event["action"] for event in s["routing_history"]])

    def test_stall_pauses_before_budget_and_allows_explicit_resume(self):
        for tag in ("r0-review", "r1-f-review", "r2-f-review"):
            self.failures[tag] = "P1 api.py:1 Check output"
        self.assertTrue(ht.control_command(self.team, "/repairs", "fixed"))
        with self.assertRaisesRegex(ht.Stop, "three consecutive"):
            self.team.execute(3)
        self.assertNotIn("r3-lead", self.team.s["jobs"])
        self.assertEqual(ht.run_status(self.team), "paused")
        self.assertEqual(self.team.s["jobs"]["r2-backend"]["route"]["model"], "sol")
        ht.main(["guide", self.sid, "Check input and output"])
        ht.main(["resume", self.sid])
        s = ht.existing(self.sid).s
        self.assertIn("candidate", s)
        self.assertNotIn("repair_pause", s)
        self.assertEqual(s["repair_cycles"]["r3"]["guidance"], ["Check input and output"])

    def test_p3_decisions_reopen_and_release_without_rewriting_evidence(self):
        self.failures["r0-review"] = "P3 api.py:1 Optional naming improvement"
        with self.assertRaisesRegex(ht.Stop, "optional"):
            self.team.execute()
        before = copy.deepcopy(self.team.s["jobs"])
        group = ht.finding_register(self.team.s)[0]
        key = group["id"]
        self.assertTrue(group["eligible"])
        with ht.locked_session(self.sid), self.assertRaises(ht.Stop):
            ht.main(["triage", self.sid, key, "accept", "Already tracked"])
        for action in ("accept", "reopen", "defer"):
            ht.main(["triage", self.sid, key, action, "Track in follow-up"])
        ht.main(["resume", self.sid])
        final = ht.existing(self.sid)
        self.assertIn("candidate", final.s)
        self.assertNotIn("r1-lead", final.s["jobs"])
        self.assertEqual({k: final.s["jobs"][k] for k in before}, before)
        self.assertEqual(final.s["jobs"]["r0-review"]["reply"]["status"], "FAIL")
        self.assertEqual(ht.finding_register(final.s)[0]["state"], "deferred")
        self.assertIn("Track in follow-up", final.draft.read_text())
        self.assertEqual(len(final.s["triage"]), 3)
        with self.assertRaises(ht.Stop):
            ht.main(["triage", self.sid, key, "reopen", "Late"])

    def test_focused_exception_does_not_override_full_review_on_same_commit(self):
        note = "P3 api.py:1 Optional naming improvement"
        self.failures.update({"r0-qa": "Failed smoke", "r1-f-review": note, "r1-review": note})
        with self.assertRaises(ht.RepairLimit):
            self.team.execute()
        key = ht.finding_register(self.team.s)[-1]["id"]
        ht.main(["triage", self.sid, key, "defer", "Separate task"])
        with self.assertRaises(ht.RepairLimit):
            ht.main(["resume", self.sid])
        s = ht.existing(self.sid).s
        self.assertNotIn("candidate", s)
        self.assertNotIn("release", s["jobs"])
        self.assertNotEqual(ht.finding_register(s)[-1]["id"], key)
        self.assertIn("r1-security", s["jobs"])

    def test_severity_and_nonwaivable_sources_and_stale_evidence(self):
        reports = {role: dict(status="FAIL", sha="abc", summary="P3 Pending", findings=notes)
                   for role, notes in {"review": ["P3 api.py:1-3 a", "P3 api.py:10 b", "P3 api.py:14 c",
                                                 "legacy.py:1 no rating", "P2 api.py:17 logic", "P0 api.py:20 crash"],
                                       "review-codex": ["P1 api.py:2 overlaps"],
                                       "security": ["P3 api.py:10 security"], "qa": []}.items()}
        groups = ht.gate_findings(self.team.s, "r0", reports)
        optional = [g for g in groups if g["eligible"]]
        self.assertEqual(len(optional), 1)
        self.assertEqual(optional[0]["start"], 14)
        overlap = next(g for g in groups if g["key"] == "api.py" and g["start"] == 1)
        self.assertEqual(overlap["severity"], "P1")
        self.assertEqual(overlap["duplicates"], 1)
        reordered = ht.gate_findings(self.team.s, "r0", dict(reversed(list(reports.items()))))
        self.assertEqual(groups, reordered)
        self.team.s["triage"] = [dict(id=g["id"], action="accept") for g in groups]
        left = ht.unresolved(self.team.s, "r0", reports)
        self.assertEqual(set(left), set(reports))
        self.assertNotIn("P3 api.py:14 c", left["review"]["findings"])
        reports["review"]["sha"] = "xyz"
        self.assertIn("P3 api.py:14 c", ht.unresolved(self.team.s, "r0", reports)["review"]["findings"])

    def test_full_qa_can_block_after_focused_success(self):
        self.failures.update({"r0-review": "P1 api.py:1 boundary", "r1-qa": "Integration failed"})
        with self.assertRaises(ht.RepairLimit):
            self.team.execute()
        jobs = self.team.s["jobs"]
        self.assertEqual(jobs["r1-f-qa"]["reply"]["status"], "OK")
        self.assertEqual(jobs["r1-qa"]["reply"]["status"], "FAIL")
        self.assertNotIn("r1-review", jobs)
        self.assertNotIn("release", jobs)
        self.assertEqual(ht.run_status(self.team), "exhausted")
        self.assertIn("FULL VERIFICATION", ht.Dashboard(self.team).render(120))
        self.assertFalse(any(job.get("focused") for job in ht.repair_state(self.team.s)[1]))

    def test_incomplete_review_and_exhausted_triage(self):
        self.failures["r0-review"] = "P3 api.py:1 Cosmetic"
        self.team.s["repairs"] = 0
        with self.assertRaises(ht.RepairLimit):
            self.team.execute()
        s = self.team.s
        key = ht.finding_register(s)[0]["id"]
        security = s["jobs"].pop("r0-security")
        self.team.checkpoint()
        self.assertFalse(ht.repair_state(s)[2])
        with self.assertRaisesRegex(ht.Stop, "Wait for verification"):
            ht.main(["triage", self.sid, key, "accept", "Cosmetic only"])
        s["jobs"]["r0-security"] = security
        self.team.checkpoint()
        self.assertTrue(ht.repair_state(s)[2])
        ht.main(["triage", self.sid, key, "accept", "Cosmetic only"])
        self.assertFalse(ht.repair_state(ht.existing(self.sid).s)[2])
        ht.main(["resume", self.sid])
        final = ht.existing(self.sid)
        self.assertIn("candidate", final.s)
        self.assertIn("Triaged", ht.Dashboard(final).render(120))
        self.assertNotIn("repair_pause", final.s)

    def test_focused_qa_failure_stops_before_full_verification(self):
        self.failures.update({"r0-qa": "Smoke failure", "r1-f-qa": "Regression failed"})
        with self.assertRaises(ht.RepairLimit):
            self.team.execute()
        self.assertIn("FOCUSED QA + REVIEW", ht.Dashboard(self.team).render(120))
        self.assertNotIn("r1-qa", self.team.s["jobs"])
        self.assertNotIn("release", self.team.s["jobs"])
        self.assertFalse(ht.finding_register(self.team.s)[-1]["eligible"])

    def test_fixed_override_and_quota_never_escalate_or_redirect_provider(self):
        role = self.team.roles["backend"]
        with patch.dict(os.environ, HERDTEAM_MODEL_BACKEND="gpt-6.2-sol"):
            self.assertIsNone(self.team.escalated_writer("backend", role))
        with patch.object(ht, "usage_limit", return_value={"kind": "quota"}):
            self.assertIsNone(self.team.escalated_writer("backend", role))
        self.assertIsNone(self.team.escalated_writer("backend", dict(role, selected="custom")))

    def test_legacy_register_and_eta_are_read_only_and_count_parallel_time_once(self):
        s = self.team.s
        for index in (1, 2):
            for role, start, end in (("lead", 1, 3), ("backend", 3, 9), ("frontend", 3, 6),
                                     ("qa", 9, 14), ("review", 14, 18), ("security", 14, 16)):
                key = f"r{index}-{role}"
                path = self.team.root / "mail" / key
                path.mkdir(parents=True)
                for name, minutes in (("brief", start), ("result", end)):
                    file = path / name
                    file.touch()
                    os.utime(file, (minutes * 60, minutes * 60))
                reply = dict(sha="abc", status="FAIL" if role == "review" else "OK",
                             findings=["file.py:1 defect"], summary="test")
                s["jobs"][key] = dict(role=role, reply=reply, brief=str(path / "brief"), result=str(path / "result"))
        self.team.checkpoint()
        before = self.team.state.read_bytes()
        with patch("builtins.print") as output:
            ht.main(["repairs", self.sid, "--json"])
        info = json.loads(output.call_args.args[0])
        self.assertEqual(info["timing"]["remaining_minutes"], 17)
        self.assertEqual(info["timing"]["samples"], 2)
        self.assertEqual(info["timing"]["typical_round_minutes"], 17)
        self.assertTrue(info["timing"]["extra_focus"])
        self.assertEqual(ht.finding_severity("foo.py:4 (high, invalid)"), "P1")
        self.assertEqual(ht.finding_severity("Low coverage on new module"), "unrated")
        self.assertEqual(info["timing"]["median_minutes"]["build"], 6)
        self.assertEqual(info["findings"][1]["previous_rounds"], [1])
        self.assertEqual(info["findings"][1]["severity"], "unrated")
        self.assertEqual(before, self.team.state.read_bytes())
