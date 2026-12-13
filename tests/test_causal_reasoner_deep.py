"""Deep tests for orbit/orbit/core/causal_reasoner.py (Loop 81/2)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import causal_reasoner as cr


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "causal.json"
        self.reasoner = cr.CausalReasoner(storage_file=str(self.storage))
        self.addCleanup(mock.patch.stopall)


class DataModelTests(unittest.TestCase):
    def test_node_defaults(self):
        n = cr.CausalNode(event="x")
        self.assertEqual(n.node_type, "event")
        self.assertEqual(n.confidence, 0.5)

    def test_edge_defaults(self):
        e = cr.CausalEdge(cause="a", effect="b")
        self.assertEqual(e.strength, 0.5)
        self.assertTrue(e.is_direct)

    def test_chain_defaults(self):
        c = cr.CausalChain(events=["a"])
        self.assertEqual(c.chain_type, "linear")


class LoadSaveTests(Base):
    def test_loads_saved_data(self):
        payload = {
            "nodes": [{"event": "saved node", "node_type": "event"}],
            "edges": [{"cause": "saved node", "effect": "other node"}],
            "chains": [{"events": ["saved node", "other node"]}],
        }
        self.storage.write_text(json.dumps(payload), encoding="utf-8")
        r = cr.CausalReasoner(storage_file=str(self.storage))
        self.assertIn("saved node", r._nodes)
        self.assertEqual(len(r._edges), 1)
        self.assertEqual(len(r._chains), 1)
        self.assertIn(0, r._edge_index["saved node"])
        self.assertIn(0, r._edge_index["other node"])

    def test_corrupt_file_logged(self):
        self.storage.write_text("{bad", encoding="utf-8")
        with mock.patch.object(cr.logger, "exception") as exc:
            cr.CausalReasoner(storage_file=str(self.storage))
        exc.assert_called_once()

    def test_save_failure_logged(self):
        blocker = self.dir / "blocker"
        blocker.write_text("x", encoding="utf-8")
        r = cr.CausalReasoner(storage_file=str(blocker / "sub" / "c.json"))
        with mock.patch.object(cr.logger, "exception") as exc:
            r._save()
        exc.assert_called_once()

    def test_analyze_persists(self):
        self.reasoner.analyze("The disk is full because logs grew huge.")
        self.assertTrue(self.storage.exists())


class AnalyzeTests(Base):
    def test_because_pattern(self):
        result = self.reasoner.analyze("The server crashed because memory leaked.")
        self.assertEqual(result["edges"][0]["cause"], "The server crashed")
        self.assertEqual(result["edges"][0]["effect"], "memory leaked")

    def test_leads_to_pattern(self):
        result = self.reasoner.analyze("High load leads to slow responses.")
        self.assertEqual(result["edges"][0]["cause"], "High load")
        self.assertEqual(result["edges"][0]["effect"], "slow responses")

    def test_if_then_pattern(self):
        result = self.reasoner.analyze("If cache expires then latency rises.")
        self.assertEqual(result["edges"][0]["cause"], "cache expires")

    def test_short_groups_skipped(self):
        result = self.reasoner.analyze("a causes b")
        self.assertEqual(result["edges"], [])

    def test_repeated_analysis_strengthens_edge(self):
        self.reasoner.analyze("Server crashed because memory leaked.")
        result = self.reasoner.analyze("Server crashed because memory leaked.")
        self.assertAlmostEqual(result["edges"][0]["strength"], 0.6)

    def test_chain_built_from_multiple_edges(self):
        result = self.reasoner.analyze(
            "Database crash leads to API failure. API failure leads to site outage."
        )
        self.assertTrue(any(c.get("type") in ("linear", "loop") for c in result["chains"]))
        self.assertTrue(self.reasoner._chains)

    def test_single_edge_no_chain(self):
        result = self.reasoner.analyze("High load leads to slow responses.")
        self.assertEqual([c for c in result["chains"] if "events" in c], [])

    def test_loop_detected(self):
        self.reasoner.analyze("Alpha leads to Beta. Beta leads to Alpha.")
        loops = self.reasoner._detect_loops()
        self.assertTrue(loops)
        self.assertEqual(loops[0]["type"], "loop")

    def test_loop_chain_type(self):
        result = self.reasoner.analyze("Gamma leads to Delta. Delta leads to Gamma.")
        self.assertTrue(result["chains"])


class EnsureEdgeTests(Base):
    def test_ensure_node_existing(self):
        node = self.reasoner._ensure_node("x")
        node2 = self.reasoner._ensure_node("x")
        self.assertIs(node, node2)
        self.assertEqual(node2.mention_count, 2)

    def test_add_edge_evidence(self):
        edge = self.reasoner._add_edge("a", "b", evidence="e" * 500)
        self.assertEqual(len(edge.evidence[0]), 200)

    def test_add_edge_existing(self):
        self.reasoner._add_edge("a", "b")
        edge = self.reasoner._add_edge("a", "b", evidence="again")
        self.assertAlmostEqual(edge.strength, 0.6)
        self.assertEqual(edge.evidence, ["again"])

    def test_add_edge_without_evidence(self):
        edge = self.reasoner._add_edge("c", "d")
        self.assertEqual(edge.evidence, [])


class DetectLoopTests(Base):
    def test_no_edges(self):
        self.assertEqual(self.reasoner._detect_loops(), [])

    def test_diamond_visits_shared_node_once(self):
        for a, b in (("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")):
            self.reasoner._add_edge(a, b)
        self.assertEqual(self.reasoner._detect_loops(), [])

    def test_stale_edge_index_ignored(self):
        self.reasoner._ensure_node("ghost")
        self.reasoner._edge_index["ghost"].add(9999)
        self.assertEqual(self.reasoner._detect_loops(), [])


class BuildChainTests(Base):
    def test_requires_two_edges(self):
        self.assertIsNone(self.reasoner._build_chain([{"cause": "a", "effect": "b"}]))

    def test_no_root_returns_none(self):
        edges = [
            {"cause": "a", "effect": "b"},
            {"cause": "b", "effect": "a"},
        ]
        self.assertIsNone(self.reasoner._build_chain(edges))

    def test_linear_chain(self):
        edges = [
            {"cause": "a", "effect": "b"},
            {"cause": "b", "effect": "c"},
        ]
        chain = self.reasoner._build_chain(edges)
        self.assertEqual(chain.events, ["a", "b", "c"])
        self.assertEqual(chain.chain_type, "linear")
        self.assertEqual(chain.root_cause, "a")
        self.assertEqual(chain.final_effect, "c")

    def test_loop_chain(self):
        edges = [
            {"cause": "root event", "effect": "loop a"},
            {"cause": "loop a", "effect": "loop b"},
            {"cause": "loop b", "effect": "loop a"},
        ]
        chain = self.reasoner._build_chain(edges)
        self.assertEqual(chain.chain_type, "loop")

    def test_branching_stops_when_no_next_edge(self):
        edges = [
            {"cause": "a", "effect": "b"},
            {"cause": "a", "effect": "c"},
        ]
        chain = self.reasoner._build_chain(edges)
        self.assertEqual(chain.events, ["a", "b"])


class RootCauseTests(Base):
    def test_root_cause_chain(self):
        for a, b in (("root", "middle"), ("middle", "symptom")):
            self.reasoner._add_edge(a, b)
        result = self.reasoner.find_root_cause("symptom")
        self.assertEqual(result["root_cause"], "root")
        self.assertEqual(result["chain"], ["root", "middle", "symptom"])

    def test_unknown_symptom(self):
        result = self.reasoner.find_root_cause("nowhere")
        self.assertEqual(result["root_cause"], "nowhere")
        self.assertEqual(result["confidence"], 0.3)

    def test_cycle_does_not_yield_root(self):
        for a, b in (("x", "y"), ("y", "x")):
            self.reasoner._add_edge(a, b)
        result = self.reasoner.find_root_cause("y")
        self.assertEqual(result["root_cause"], "y")

    def test_stale_edge_index_skipped(self):
        self.reasoner._ensure_node("lonely")
        self.reasoner._edge_index["lonely"].add(9999)
        result = self.reasoner.find_root_cause("lonely")
        self.assertEqual(result["root_cause"], "lonely")

    def test_diamond_dedups_visited_cause(self):
        for a, b in (
            ("root1", "mid1"),
            ("root1", "mid2"),
            ("mid1", "symptom1"),
            ("mid2", "symptom1"),
        ):
            self.reasoner._add_edge(a, b)
        result = self.reasoner.find_root_cause("symptom1")
        self.assertEqual(result["root_cause"], "root1")


class PredictTests(Base):
    def test_predicts_chain(self):
        for a, b in (("start", "mid"), ("mid", "end")):
            self.reasoner._add_edge(a, b)
        effects = self.reasoner.predict_effects("start")
        self.assertEqual([e["effect"] for e in effects], ["mid", "end"])
        self.assertEqual(effects[1]["depth"], 2)

    def test_depth_limit(self):
        for a, b in (("s", "m"), ("m", "e")):
            self.reasoner._add_edge(a, b)
        self.assertEqual(len(self.reasoner.predict_effects("s", depth=1)), 1)

    def test_no_effects(self):
        self.assertEqual(self.reasoner.predict_effects("nothing"), [])

    def test_stale_edge_index_skipped(self):
        self.reasoner._ensure_node("solo")
        self.reasoner._edge_index["solo"].add(9999)
        self.assertEqual(self.reasoner.predict_effects("solo"), [])

    def test_diamond_dedups_visited_effect(self):
        for a, b in (
            ("start1", "branch1"),
            ("start1", "branch2"),
            ("branch1", "join1"),
            ("branch2", "join1"),
        ):
            self.reasoner._add_edge(a, b)
        effects = self.reasoner.predict_effects("start1")
        visit_join = [e for e in effects if e["effect"] == "join1"]
        self.assertTrue(visit_join)


class ContextStatsTests(Base):
    def setUp(self):
        super().setUp()
        self.reasoner._ensure_node("disk full")
        self.reasoner._ensure_node("app crashes")
        self.reasoner._add_edge("disk full", "app crashes")
        self.reasoner._chains.append(cr.CausalChain(events=["disk full", "app crashes"]))

    def test_context_with_edges_and_chains(self):
        text = self.reasoner.get_context_for_query("disk")
        self.assertIn("Causal relationships:", text)
        self.assertIn("Chain:", text)

    def test_context_no_match(self):
        self.assertEqual(self.reasoner.get_context_for_query("zzzz"), "")

    def test_context_limits_edges(self):
        for i in range(8):
            self.reasoner._add_edge(f"disk {i}", f"effect {i}")
        text = self.reasoner.get_context_for_query("disk")
        self.assertLessEqual(text.count("→"), 6)

    def test_stats(self):
        self.reasoner._chains.append(cr.CausalChain(events=["a", "b"], chain_type="loop"))
        stats = self.reasoner.get_stats()
        self.assertEqual(stats["nodes"], 2)
        self.assertEqual(stats["edges"], 1)
        self.assertEqual(stats["loops"], 1)
        self.assertGreater(stats["avg_strength"], 0.0)


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        self.addCleanup(mock.patch.stopall)
        with mock.patch.object(cr, "_causal", None):
            first = cr.get_causal()
            second = cr.get_causal()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
