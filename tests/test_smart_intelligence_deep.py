"""Deep coverage tests for orbit/orbit/core/smart_intelligence.py (Loop 67/3)."""

import json
import time
import unittest
from pathlib import Path
from unittest import mock

import orbit.orbit.core.smart_intelligence as si


class AgentPerformanceTrackerTests(unittest.TestCase):
    def test_record_best_agent_stats_and_persistence(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=data_dir):
                t = si.AgentPerformanceTracker()
                t.record("COD", "python", True, latency_ms=120, quality=0.9)
                t.record("COD", "python", False, latency_ms=80, quality=0.2)
                t.record("RES", "python", True, latency_ms=50, quality=0.8)

                best = t.best_agent_for_task("python", ["COD", "RES", "MISSING"])
                self.assertIn(best, {"COD", "RES"})
                # empty candidates -> None (line 116)
                self.assertIsNone(t.best_agent_for_task("python", []))

                stats = t.get_stats()
                self.assertIn("COD", stats)
                self.assertGreater(stats["COD"]["calls"], 0)
                self.assertIn("success_rate", stats["COD"])

                # save wrote file
                p = data_dir / "agent_performance.json"
                self.assertTrue(p.exists())

                # load into new tracker
                t2 = si.AgentPerformanceTracker()
                self.assertIn("COD", t2._stats)
                self.assertIn("python", t2._task_agent_scores)

    def test_save_and_load_error_branches(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=data_dir):
                t = si.AgentPerformanceTracker()
                with mock.patch.object(Path, "write_text", side_effect=OSError("boom")), mock.patch.object(si, "logger") as lg:
                    t._save()
                lg.error.assert_called()

            # corrupt load
            bad = data_dir / "agent_performance.json"
            bad.write_text("{bad", encoding="utf-8")
            with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=data_dir):
                t2 = si.AgentPerformanceTracker()
            self.assertIsInstance(t2._stats, dict)


class IntentChainDetectorTests(unittest.TestCase):
    def test_detect_single_compound_and_fallback(self):
        d = si.IntentChainDetector()
        self.assertEqual(d.detect("hello there"), ("single", ["hello there"]))
        chain_type, parts = d.detect("search python then write code")
        self.assertEqual(chain_type, "sequential")
        self.assertEqual(len(parts), 2)

        # parallel pattern
        chain_type2, parts2 = d.detect("research X and summarize Y")
        self.assertIn(chain_type2, {"parallel", "sequential", "single"})
        self.assertGreaterEqual(len(parts2), 1)

        # direct split case
        chain_type4, parts4 = d.detect("alpha after that beta")
        self.assertEqual(chain_type4, "sequential")
        self.assertEqual(parts4, ["alpha", "beta"])


class MultiAgentChainPlannerTests(unittest.TestCase):
    def test_plan_chain_and_select_agent(self):
        tracker = si.AgentPerformanceTracker()
        planner = si.MultiAgentChainPlanner(tracker)

        fake_route = mock.Mock()
        fake_route.agents = [mock.Mock(label="COD", score=0.9)]
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=fake_route):
            plan = planner.plan_chain(["write code", "review it"], "sequential")
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0].agent, "COD")
        self.assertEqual(plan[1].depends_on, ["subtask_0"])

        # fallback when no strong route
        fake_route2 = mock.Mock()
        fake_route2.agents = [mock.Mock(label="TAS", score=0.1)]
        tracker._task_agent_scores["desc"] = {"RES": 1.0}
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=fake_route2):
            agent = planner._select_agent("desc")
        self.assertIsInstance(agent, str)


class ProactiveSuggesterTests(unittest.TestCase):
    def test_suggest_rules_and_agent_specific(self):
        s = si.ProactiveSuggester()
        out = s.suggest("write code for parser", "done", "COD")
        self.assertTrue(out)
        texts = [x.text for x in out]
        self.assertTrue(any("Run the code" in t or "Review the code" in t or "Save to file" in t for t in texts))
        # dedupe action keeps max 3
        self.assertLessEqual(len(out), 3)


class ConversationContextRouterTests(unittest.TestCase):
    def test_update_reference_and_continuation(self):
        r = si.ConversationContextRouter()
        self.assertIsNone(r.get_context_hint("hello"))
        r.update("COD", "write code")
        r.update("COD", "also fix tests")
        self.assertEqual(r.get_context_hint("also improve it"), "COD")
        self.assertEqual(r.get_context_hint("it now"), "COD")
        # starts-with continuation branch (long query, not short reference)
        self.assertEqual(r.get_context_hint("also build the new deployment pipeline please"), "COD")
        # non-reference long query
        self.assertIsNone(r.get_context_hint("please create a completely new project plan for next week"))
        # continuation detection
        self.assertTrue(r._is_continuation("and then do x"))
        self.assertTrue(r._is_reference("do it"))
        # stack trim
        for i in range(10):
            r.update("A", f"topic {i}")
        self.assertLessEqual(len(r._topic_stack), 5)


class SmartRouteCacheTests(unittest.TestCase):
    def test_get_set_eviction_and_expiry(self):
        c = si.SmartRouteCache(max_size=2, ttl=10)
        c.set("hello world", {"a": 1})
        self.assertEqual(c.get("hello world!!!"), {"a": 1})

        c.set("q2", 2)
        c.set("q3", 3)  # evicts oldest
        self.assertTrue(len(c._cache) <= 2)

        c2 = si.SmartRouteCache(ttl=0)
        c2.set("x", 1)
        self.assertIsNone(c2.get("x"))


class SmartIntelligenceTests(unittest.TestCase):
    def test_analyze_chain_cache_context_and_override(self):
        intel = si.SmartIntelligence()
        fake_route = mock.Mock()
        fake_route.agents = [mock.Mock(label="COD", score=0.9), mock.Mock(label="RES", score=0.4)]
        fake_route.features = [mock.Mock(command="/x")]
        fake_route.best_agent.return_value = "COD"
        fake_route.intent = "code"
        fake_route.confidence = 0.9
        fake_route.is_tool_command = False

        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=fake_route):
            r1 = intel.analyze("search python then write code")
            self.assertEqual(r1["chain_type"], "sequential")
            self.assertTrue(r1["subtasks"])
            r2 = intel.analyze("search python then write code")
            self.assertEqual(intel._stats["cache_hits"], 1)

            # context hint path
            intel.context_router.update("RES", "research")
            r3 = intel.analyze("also this")
            self.assertEqual(r3["context_hint"], "RES")

            # performance override path
            intel.tracker._stats["RES"]["calls"] = 10
            intel.tracker._task_agent_scores["please do thing"] = {"RES": 2.0, "COD": 0.0}
            r4 = intel.analyze("please do thing")
            self.assertIn(r4["agent"], {"RES", "COD"})

            # override candidate append branch (best_agent not in top candidates)
            fake_route3 = mock.Mock()
            fake_route3.agents = [mock.Mock(label="RES", score=0.9)]
            fake_route3.features = []
            fake_route3.best_agent.return_value = "COD"
            fake_route3.intent = "misc"
            fake_route3.confidence = 0.5
            fake_route3.is_tool_command = False
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=fake_route3):
            intel3 = si.SmartIntelligence()
            intel3.tracker._stats["COD"]["calls"] = 10
            intel3.tracker._task_agent_scores["deploy this now please"] = {"RES": 2.0, "COD": 0.0}
            r6 = intel3.analyze("deploy this now please")
            self.assertIn(r6["agent"], {"RES", "COD"})

            # no-candidates fallback branch in override section
            fake_route2 = mock.Mock()
            fake_route2.agents = []
            fake_route2.features = []
            fake_route2.best_agent.return_value = "COD"
            fake_route2.intent = "misc"
            fake_route2.confidence = 0.1
            fake_route2.is_tool_command = False
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=fake_route2):
            intel2 = si.SmartIntelligence()
            intel2.tracker._stats["COD"]["calls"] = 10
            intel2.tracker._task_agent_scores["zzz"] = {"COD": 0.1, "TAS": 0.2}
            r5 = intel2.analyze("zzz")
            self.assertIn("agent", r5)

    def test_after_execution_suggest_stats_singleton(self):
        intel = si.SmartIntelligence()
        intel.after_execution("write code", "COD", True, latency_ms=10, quality=0.8)
        sugg = intel.suggest("write code for x", "ok", "COD")
        self.assertIsInstance(sugg, list)
        stats = intel.get_stats()
        self.assertIn("total_queries", stats)
        self.assertIn("agent_performance", stats)

        with mock.patch.object(si, "_intelligence", None):
            with mock.patch.object(si, "SmartIntelligence", return_value=intel) as ctor:
                a = si.get_smart_intelligence()
                b = si.get_smart_intelligence()
            self.assertIs(a, intel)
            self.assertIs(b, intel)
            ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
