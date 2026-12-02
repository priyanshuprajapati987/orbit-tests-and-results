"""Deep tests for orbit/orbit/core/memory_consolidation_bp.py (Loop 54/2)."""
import unittest
from dataclasses import make_dataclass
from unittest import mock

from flask import Flask

from orbit.orbit.core import memory_consolidation_bp as mb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(mb.memory_consolidation_bp)
        self.client = self.app.test_client()


class ConsolidateTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(mb.memory_consolidation_bp.name, "memory_consolidation")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/memory-consolidation/consolidate", "/api/memory-consolidation/search",
                  "/api/memory-consolidation/extract", "/api/memory-consolidation/merge",
                  "/api/memory-consolidation/prune", "/api/memory-consolidation/stats"):
            self.assertIn(p, rules)

    def test_dict_report(self):
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.consolidate.return_value = {"consolidated": 3}
            r = self.client.post("/api/memory-consolidation/consolidate", json={"memories": ["a", "b"]})
        self.assertEqual(r.get_json(), {"consolidated": 3})
        gm.return_value.consolidate.assert_called_once_with(["a", "b"])

    def test_dataclass_report(self):
        report = make_dataclass("Report", [("consolidated", int)])(consolidated=4)
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.consolidate.return_value = report
            r = self.client.post("/api/memory-consolidation/consolidate", json={"memories": ["a"]})
        self.assertEqual(r.get_json(), {"consolidated": 4})

    def test_no_body_defaults(self):
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.consolidate.return_value = {}
            self.client.post("/api/memory-consolidation/consolidate")
        gm.return_value.consolidate.assert_called_once_with([])


class SearchExtractTests(Base):
    def test_search_requires_q(self):
        r = self.client.get("/api/memory-consolidation/search")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "q parameter required"})

    def test_search_ok_and_default_top_k(self):
        with mock.patch.object(mb, "search_facts", return_value=["f1", "f2"]) as sf:
            body = self.client.get("/api/memory-consolidation/search?q=hello&top_k=5").get_json()
            self.assertEqual(body, {"facts": ["f1", "f2"], "count": 2})
            sf.assert_called_once_with("hello", top_k=5)
            self.client.get("/api/memory-consolidation/search?q=hello")
            sf.assert_called_with("hello", top_k=10)

    def test_extract_requires_memories(self):
        for payload in ({}, None):
            r = self.client.post("/api/memory-consolidation/extract", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "memories list required"})
        self.assertEqual(self.client.post("/api/memory-consolidation/extract").status_code, 400)

    def test_extract_dataclass_facts(self):
        Fact = make_dataclass("Fact", [("text", str)])
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.extract_facts.return_value = [Fact("a"), Fact("b")]
            body = self.client.post("/api/memory-consolidation/extract",
                                    json={"memories": ["m"], "min_importance": 0.5}).get_json()
        self.assertEqual(body, {"facts": [{"text": "a"}, {"text": "b"}], "count": 2})
        gm.return_value.extract_facts.assert_called_once_with(["m"], 0.5)

    def test_extract_default_min_importance(self):
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.extract_facts.return_value = []
            r = self.client.post("/api/memory-consolidation/extract", json={"memories": ["a"]})
        self.assertEqual(r.get_json(), {"facts": [], "count": 0})
        gm.return_value.extract_facts.assert_called_once_with(["a"], 0.3)


class MergePruneTests(Base):
    def test_merge_threshold_and_default(self):
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.merge_duplicates.return_value = 3
            self.assertEqual(self.client.post("/api/memory-consolidation/merge?threshold=0.8").get_json(),
                             {"status": "ok", "merged": 3})
            gm.return_value.merge_duplicates.assert_called_once_with(0.8)
            self.client.post("/api/memory-consolidation/merge")
            gm.return_value.merge_duplicates.assert_called_with(0.7)

    def test_prune_payload_defaults_and_no_body(self):
        with mock.patch.object(mb, "get_memory_consolidation") as gm:
            gm.return_value.prune_low_priority.return_value = 2
            self.assertEqual(self.client.post("/api/memory-consolidation/prune",
                                              json={"min_importance": 0.2, "max_age_days": 15}).get_json(),
                             {"status": "ok", "pruned": 2})
            gm.return_value.prune_low_priority.assert_called_once_with(min_importance=0.2, max_age_days=15)
            self.client.post("/api/memory-consolidation/prune")
            gm.return_value.prune_low_priority.assert_called_with(min_importance=0.15, max_age_days=30)

    def test_stats(self):
        with mock.patch.object(mb, "get_consolidation_stats", return_value={"total": 5}):
            self.assertEqual(self.client.get("/api/memory-consolidation/stats").get_json(), {"total": 5})


if __name__ == "__main__":
    unittest.main()
