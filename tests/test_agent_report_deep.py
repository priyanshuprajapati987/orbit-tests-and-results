"""
Deep tests for Task 7: Structured Agent Reports + Consensus (agent_report.py, consensus_engine.py).

Covers:
  * versioned report schema + round-trip serialization
  * report store CRUD + mission-scoped listing
  * deterministic duplicate detection (same mission/step/agent/claims)
  * Critic verification required before "verified" (fail closed without Critic)
  * duplicate shortcut (no Critic call for duplicates)
  * elapsed-time budget guard
  * conflict detection across reports (same claim, divergent verdicts)
  * parallel execution gate (dependency + slot limits)
  * unverified reports not surfaced as verified
"""

from __future__ import annotations

import unittest

from orbit.orbit.core import agent_report as ar
from orbit.orbit.core import consensus_engine as ce


class FakeCritic:
    """Stand-in for CriticAgent. Returns controllable verdicts."""

    def __init__(self, verdict=None, should_raise=False):
        self.verdict = verdict or {"quality": "pass", "feedback": "looks good"}
        self.should_raise = should_raise
        self.calls = []

    def review(self, subtask, result_text):
        self.calls.append((subtask, result_text))
        if self.should_raise:
            raise RuntimeError("critic boom")
        return dict(self.verdict)


class TestReportSchema(unittest.TestCase):
    def test_defaults(self):
        r = ar.AgentReport(agent_id="QUEEN", agent_role="planner")
        self.assertEqual(r.schema_version, ar.REPORT_SCHEMA_VERSION)
        self.assertEqual(r.status, "pending")
        self.assertEqual(r.uncertainty, "low")
        self.assertFalse(r.verified)
        self.assertIsNone(r.critic_verdict)
        self.assertIsNone(r.duplicate_of)
        self.assertTrue(r.report_id)
        self.assertTrue(r.created_at)

    def test_to_dict_from_dict_roundtrip(self):
        r = ar.AgentReport(
            mission_id="m1",
            step_id="s2",
            agent_id="COD",
            agent_role="coder",
            status="completed",
            conclusion="fixed bug",
            elapsed_ms=123.5,
            claims=[ar.AgentClaim(claim="x is y", confidence=0.9, evidence_ids=["e1"])],
            evidence_ids=["e1"],
            source_ids=["src1"],
            tools_used=["read_file"],
            artifacts=[ar.AgentArtifact(type="code", ref="/a.py")],
            uncertainty="medium",
            proposed_next_action="run tests",
        )
        d = r.to_dict()
        r2 = ar.AgentReport.from_dict(d)
        self.assertEqual(r2.report_id, r.report_id)
        self.assertEqual(r2.schema_version, r.schema_version)
        self.assertEqual(r2.mission_id, "m1")
        self.assertEqual(r2.step_id, "s2")
        self.assertEqual(r2.agent_id, "COD")
        self.assertEqual(r2.status, "completed")
        self.assertEqual(r2.conclusion, "fixed bug")
        self.assertEqual(r2.elapsed_ms, 123.5)
        self.assertEqual(len(r2.claims), 1)
        self.assertEqual(r2.claims[0].claim, "x is y")
        self.assertEqual(r2.claims[0].confidence, 0.9)
        self.assertEqual(r2.tools_used, ["read_file"])
        self.assertEqual(r2.artifacts[0].type, "code")
        self.assertEqual(r2.uncertainty, "medium")
        self.assertEqual(r2.proposed_next_action, "run tests")

    def test_create_report_convenience(self):
        r = ar.create_report(
            mission_id="m9",
            step_id="s9",
            agent_id="PLN",
            conclusion="done",
            claims=[{"claim": "c1", "confidence": 0.8}],
        )
        self.assertEqual(r.mission_id, "m9")
        self.assertEqual(r.claims[0].claim, "c1")
        # auto-added to store
        self.assertIsNotNone(ar.get_report_store().get(r.report_id))


class TestReportStore(unittest.TestCase):
    def setUp(self):
        self.store = ar.ReportStore(storage_file=None)
        # fresh in-memory store
        self.store._reports = {}
        self.store._by_mission = {}
        self.store._claim_index = {}

    def test_add_and_get(self):
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="hi")
        res = self.store.add(r)
        self.assertEqual(res["report_id"], r.report_id)
        self.assertFalse(res["duplicate_of"])
        g = self.store.get(r.report_id)
        self.assertIsNotNone(g)
        self.assertEqual(g.conclusion, "hi")

    def test_list_for_mission(self):
        self.store.add(ar.AgentReport(mission_id="m1", agent_id="A1", conclusion="a"))
        self.store.add(ar.AgentReport(mission_id="m1", agent_id="A2", conclusion="b"))
        self.store.add(ar.AgentReport(mission_id="m2", agent_id="A1", conclusion="c"))
        ms1 = self.store.list_for_mission("m1")
        self.assertEqual(len(ms1), 2)
        ms2 = self.store.list_for_mission("m2")
        self.assertEqual(len(ms2), 1)

    def test_unverified_reports(self):
        r1 = ar.AgentReport(mission_id="m1", status="completed", verified=False)
        r2 = ar.AgentReport(mission_id="m2", status="completed", verified=True)
        self.store.add(r1)
        self.store.add(r2)
        uv = self.store.unverified_reports()
        ids = {x.report_id for x in uv}
        self.assertIn(r1.report_id, ids)
        self.assertNotIn(r2.report_id, ids)

    def test_verify_marks_report(self):
        r = ar.AgentReport(mission_id="m1", status="pending")
        self.store.add(r)
        ok = self.store.verify(r.report_id, {"quality": "pass"})
        self.assertTrue(ok)
        g = self.store.get(r.report_id)
        self.assertTrue(g.verified)
        self.assertEqual(g.status, "completed")
        self.assertEqual(g.critic_verdict["quality"], "pass")


class TestDuplicateDetection(unittest.TestCase):
    def setUp(self):
        self.store = ar.ReportStore(storage_file=None)
        self.store._reports = {}
        self.store._by_mission = {}
        self.store._claim_index = {}

    def test_no_duplicate_for_first(self):
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                           claims=[ar.AgentClaim(claim="unique claim here")])
        self.assertIsNone(self.store._find_duplicate(r))

    def test_duplicate_detected_same_claims(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="same claim text")])
        self.store.add(r1)
        r2 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="same claim text")])
        dup = self.store._find_duplicate(r2)
        self.assertEqual(dup, r1.report_id)

    def test_not_duplicate_different_agent(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="claim text")])
        self.store.add(r1)
        r2 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A2",
                            claims=[ar.AgentClaim(claim="claim text")])
        self.assertIsNone(self.store._find_duplicate(r2))

    def test_not_duplicate_different_step(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="claim text")])
        self.store.add(r1)
        r2 = ar.AgentReport(mission_id="m1", step_id="s2", agent_id="A1",
                            claims=[ar.AgentClaim(claim="claim text")])
        self.assertIsNone(self.store._find_duplicate(r2))

    def test_duplicate_claims_different_order(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="alpha"), ar.AgentClaim(claim="beta")])
        self.store.add(r1)
        r2 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="beta"), ar.AgentClaim(claim="alpha")])
        dup = self.store._find_duplicate(r2)
        self.assertEqual(dup, r1.report_id)


class TestConsensusEngine(unittest.TestCase):
    def setUp(self):
        self.store = ar.ReportStore(storage_file=None)
        self.store._reports = {}
        self.store._by_mission = {}
        self.store._claim_index = {}
        self.engine = ce.ConsensusEngine(store=self.store, critic=None)

    def test_verify_without_critic_fails_closed(self):
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="x")
        self.store.add(r)
        result = self.engine.verify_report(r, critic=None, require_critic=True)
        self.assertFalse(result["verified"])
        self.assertEqual(result["verdict"]["quality"], "fail")
        self.assertIn("Critic required", result["reason"])

    def test_verify_with_critic_passes(self):
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="x")
        self.store.add(r)
        critic = FakeCritic(verdict={"quality": "pass", "feedback": "ok"})
        result = self.engine.verify_report(r, critic=critic, require_critic=True)
        self.assertTrue(result["verified"])
        self.assertEqual(result["verdict"]["quality"], "pass")
        g = self.store.get(r.report_id)
        self.assertTrue(g.verified)

    def test_verify_with_critic_fails(self):
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="x")
        self.store.add(r)
        critic = FakeCritic(verdict={"quality": "fail", "feedback": "bad"})
        result = self.engine.verify_report(r, critic=critic, require_critic=True)
        self.assertFalse(result["verified"])
        self.assertEqual(result["reason"], "bad")

    def test_duplicate_shortcut_no_critic_call(self):
        critic = FakeCritic()
        engine = ce.ConsensusEngine(store=self.store, critic=critic)
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="dup claim")])
        self.store.add(r1)
        r2 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="dup claim")])
        result = engine.verify_report(r2, critic=critic, require_critic=True)
        self.assertFalse(result["verified"])
        self.assertEqual(result["verdict"]["quality"], "duplicate")
        self.assertEqual(result["duplicate_of"], r1.report_id)
        self.assertEqual(critic.calls, [])  # Critic never called

    def test_budget_guard(self):
        critic = FakeCritic()
        engine = ce.ConsensusEngine(store=self.store, critic=critic)
        engine.set_budget(max_elapsed_ms=100)
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="x", elapsed_ms=5000)
        self.store.add(r)
        result = engine.verify_report(r, critic=critic, require_critic=True)
        self.assertFalse(result["verified"])
        self.assertIn("budget", result["reason"].lower())
        self.assertEqual(critic.calls, [])

    def test_critic_error_fail_closed(self):
        critic = FakeCritic(should_raise=True)
        engine = ce.ConsensusEngine(store=self.store, critic=critic)
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="x")
        self.store.add(r)
        result = engine.verify_report(r, critic=critic, require_critic=True)
        self.assertFalse(result["verified"])
        self.assertIn("Critic error", result["verdict"]["feedback"])

    def test_verify_without_critic_when_not_required(self):
        r = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1", conclusion="x")
        self.store.add(r)
        result = self.engine.verify_report(r, critic=None, require_critic=False)
        self.assertTrue(result["verified"])
        self.assertEqual(result["verdict"]["quality"], "pass")


class TestConflictDetection(unittest.TestCase):
    def setUp(self):
        self.store = ar.ReportStore(storage_file=None)
        self.store._reports = {}
        self.store._by_mission = {}
        self.store._claim_index = {}

    def test_no_conflict_when_all_agree(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="the sky is blue", verified=True, confidence=0.9)])
        r2 = ar.AgentReport(mission_id="m2", step_id="s2", agent_id="A2",
                            claims=[ar.AgentClaim(claim="the sky is blue", verified=True, confidence=0.85)])
        self.store.add(r1)
        self.store.add(r2)
        report = self.store.conflict_report()
        self.assertEqual(report["total"], 0)

    def test_conflict_when_verified_differs(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="conflicting claim", verified=True, confidence=0.9)])
        r2 = ar.AgentReport(mission_id="m2", step_id="s2", agent_id="A2",
                            claims=[ar.AgentClaim(claim="conflicting claim", verified=False, confidence=0.2)])
        self.store.add(r1)
        self.store.add(r2)
        report = self.store.conflict_report()
        self.assertEqual(report["total"], 1)
        conflict = report["conflicts"][0]
        self.assertEqual(conflict["claim"], "conflicting claim")
        self.assertEqual(len(conflict["entries"]), 2)

    def test_conflict_when_confidence_diverges_widely(self):
        r1 = ar.AgentReport(mission_id="m1", step_id="s1", agent_id="A1",
                            claims=[ar.AgentClaim(claim="wide confidence", verified=True, confidence=0.95)])
        r2 = ar.AgentReport(mission_id="m2", step_id="s2", agent_id="A2",
                            claims=[ar.AgentClaim(claim="wide confidence", verified=True, confidence=0.3)])
        self.store.add(r1)
        self.store.add(r2)
        report = self.store.conflict_report()
        self.assertEqual(report["total"], 1)


class TestParallelGate(unittest.TestCase):
    def setUp(self):
        self.engine = ce.ConsensusEngine()
        self.engine.set_budget(max_parallel_tasks=2)

    def test_all_runnable_when_no_deps_and_slots(self):
        deps = {"t1": [], "t2": [], "t3": []}
        result = self.engine.can_run_parallel(deps)
        self.assertEqual(set(result["runnable"]), {"t1", "t2"})
        self.assertEqual(set(result["blocked"]), {"t3"})

    def test_task_blocked_on_unmet_dep(self):
        deps = {"t1": [], "t2": ["t1"], "t3": ["t1"]}
        result = self.engine.can_run_parallel(deps, running=["t1"])
        # t1 running, t2/t3 blocked on t1
        self.assertIn("t1", result["running"])
        self.assertIn("t2", result["blocked"])
        self.assertIn("t3", result["blocked"])

    def test_respects_max_parallel(self):
        deps = {"t1": [], "t2": [], "t3": [], "t4": []}
        self.engine.set_budget(max_parallel_tasks=2)
        result = self.engine.can_run_parallel(deps)
        self.assertEqual(len(result["runnable"]), 2)
        self.assertEqual(len(result["blocked"]), 2)


if __name__ == "__main__":
    unittest.main()
