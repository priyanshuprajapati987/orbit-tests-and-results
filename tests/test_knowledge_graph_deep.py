"""Deep tests for orbit/orbit/core/knowledge_graph.py (Loop 81/1)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import knowledge_graph as kg


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "kg.json"
        self.graph = kg.KnowledgeGraph(storage_file=str(self.storage))
        self.addCleanup(mock.patch.stopall)


class DataModelTests(unittest.TestCase):
    def test_entity_defaults(self):
        e = kg.Entity(name="X")
        self.assertEqual(e.entity_type, "concept")
        self.assertEqual(e.attributes, {})
        self.assertEqual(e.confidence, 0.5)
        self.assertEqual(e.mention_count, 1)

    def test_relation_defaults(self):
        r = kg.Relation(subject="A", predicate="uses", object="B")
        self.assertEqual(r.weight, 0.5)
        self.assertEqual(r.evidence, [])
        self.assertFalse(r.bidirectional)


class SeedTests(Base):
    def test_seeds_entities_and_relations(self):
        stats = self.graph.get_stats()
        self.assertEqual(stats["entities"], 17)
        self.assertEqual(stats["relations"], 24)

    def test_seed_is_idempotent(self):
        self.graph._seed_knowledge()
        self.assertEqual(self.graph.get_stats()["relations"], 24)

    def test_seed_relation_skips_existing(self):
        before = len(self.graph._relations)
        self.graph._seed_knowledge()
        self.assertEqual(len(self.graph._relations), before)


class LoadSaveTests(Base):
    def test_loads_saved_graph(self):
        payload = {
            "entities": [{"name": "Saved", "entity_type": "concept", "attributes": {"k": "v"}}],
            "relations": [{"subject": "Saved", "predicate": "uses", "object": "ORBIT"}],
            "total_queries": 5,
        }
        self.storage.write_text(json.dumps(payload), encoding="utf-8")
        graph = kg.KnowledgeGraph(storage_file=str(self.storage))
        self.assertIn("Saved", graph._entities)
        self.assertEqual(graph._total_queries, 5)
        self.assertTrue(graph._adjacency["Saved"])
        self.assertTrue(graph._adjacency["ORBIT"])

    def test_corrupt_file_logged(self):
        self.storage.write_text("{bad", encoding="utf-8")
        with mock.patch.object(kg.logger, "exception") as exc:
            kg.KnowledgeGraph(storage_file=str(self.storage))
        exc.assert_called_once()

    def test_save_failure_logged(self):
        blocker = self.dir / "blocker"
        blocker.write_text("x", encoding="utf-8")
        graph = kg.KnowledgeGraph(storage_file=str(blocker / "sub" / "kg.json"))
        with mock.patch.object(kg.logger, "exception") as exc:
            graph._save()
        exc.assert_called_once()

    def test_add_entity_persists(self):
        self.graph.add_entity("Persisted")
        self.assertTrue(self.storage.exists())
        reloaded = kg.KnowledgeGraph(storage_file=str(self.storage))
        self.assertIn("Persisted", reloaded._entities)


class EntityTests(Base):
    def test_add_new_entity(self):
        e = self.graph.add_entity("Quantum", "concept", {"field": "physics"}, "quantum stuff")
        self.assertEqual(e.entity_type, "concept")
        self.assertEqual(e.attributes, {"field": "physics"})
        self.assertEqual(e.description, "quantum stuff")

    def test_add_existing_entity_updates(self):
        self.graph.add_entity("Foo", attributes={"a": "1"})
        e = self.graph.add_entity("Foo", attributes={"b": "2"}, description="desc")
        self.assertEqual(e.mention_count, 2)
        self.assertEqual(e.attributes, {"a": "1", "b": "2"})
        self.assertEqual(e.description, "desc")


class RelationTests(Base):
    def test_add_relation_creates_missing_entities(self):
        r = self.graph.add_relation("Alpha", "uses", "Beta")
        self.assertEqual(r.predicate, "uses")
        self.assertIn("Alpha", self.graph._entities)
        self.assertIn("Beta", self.graph._entities)
        self.assertEqual(r.evidence, [])

    def test_add_relation_with_evidence(self):
        r = self.graph.add_relation("Gamma", "uses", "Delta", evidence="x" * 500)
        self.assertEqual(len(r.evidence[0]), 200)

    def test_existing_relation_strengthens(self):
        self.graph.add_relation("Eps", "uses", "Zeta", weight=0.5)
        r = self.graph.add_relation("Eps", "uses", "Zeta", evidence="why")
        self.assertAlmostEqual(r.weight, 0.55)
        self.assertEqual(r.evidence, ["why"])

    def test_existing_relation_weight_capped(self):
        self.graph.add_relation("Eta", "uses", "Theta", weight=0.99)
        r = self.graph.add_relation("Eta", "uses", "Theta")
        self.assertEqual(r.weight, 1.0)


class ExtractTests(Base):
    def test_extracts_new_entities_and_relations(self):
        result = self.graph.extract_from_text("Priyanshu uses Qdrant. ORBIT improves Speed.")
        names = {e["name"] for e in result["entities"]}
        self.assertIn("Qdrant", names)
        self.assertTrue(result["relations"])
        self.assertEqual(result["relations"][0]["predicate"], "uses")

    def test_existing_entity_mention_increments(self):
        before = self.graph._entities["Flask"].mention_count
        self.graph.extract_from_text("Flask is great")
        self.assertGreater(self.graph._entities["Flask"].mention_count, before)

    def test_short_entities_skipped(self):
        result = self.graph.extract_from_text("a uses b")
        self.assertEqual(result["relations"], [])

    def test_persists_after_extract(self):
        self.graph.extract_from_text("Priyanshu uses Qdrant")
        self.assertTrue(self.storage.exists())


class PathTests(Base):
    def test_self_path(self):
        self.assertEqual(self.graph.find_path("ORBIT", "ORBIT")[0]["relation"], "self")

    def test_direct_path(self):
        path = self.graph.find_path("ORBIT", "Flask")
        self.assertEqual(path[0]["from"], "ORBIT")
        self.assertEqual(path[0]["to"], "Flask")

    def test_reverse_traversal(self):
        self.graph.add_relation("Zeta", "uses", "Alpha")
        path = self.graph.find_path("Alpha", "Zeta")
        self.assertEqual(path[0]["to"], "Zeta")

    def test_multi_hop(self):
        path = self.graph.find_path("ORBIT", "TaskAgent")
        self.assertGreaterEqual(len(path), 1)

    def test_no_path(self):
        self.assertIsNone(self.graph.find_path("Flask", "Nonexistent"))

    def test_depth_limit(self):
        g = self.graph
        for a, b in (("n1", "n2"), ("n2", "n3"), ("n3", "n4")):
            g.add_relation(a, "uses", b)
        self.assertIsNone(g.find_path("n1", "n4", max_depth=1))

    def test_stale_adjacency_index_ignored(self):
        self.graph._adjacency["Flask"].append(9999)
        self.assertIsNone(self.graph.find_path("Flask", "Ghost"))


class NeighborTests(Base):
    def test_direct_neighbors_both_directions(self):
        n = self.graph.get_neighbors("ORBIT")
        names = {x["entity"] for x in n["direct"]}
        self.assertIn("Flask", names)
        self.assertIn("QueenAgent", names)

    def test_indirect_neighbors(self):
        n = self.graph.get_neighbors("ORBIT", depth=2)
        self.assertTrue(n["indirect"])

    def test_no_indirect_at_depth_one(self):
        self.assertEqual(self.graph.get_neighbors("ORBIT", depth=1)["indirect"], [])

    def test_stale_index_skipped(self):
        self.graph._adjacency["Flask"].append(9999)
        n = self.graph.get_neighbors("Flask", depth=2)
        self.assertIsInstance(n["direct"], list)

    def test_stale_index_skipped_in_indirect_pass(self):
        self.graph._adjacency["Flask"].append(9999)
        n = self.graph.get_neighbors("ORBIT", depth=2)
        self.assertIsInstance(n["direct"], list)

    def test_unknown_entity(self):
        self.assertEqual(self.graph.get_neighbors("Nobody"), {"direct": [], "indirect": []})


class InferenceTests(Base):
    def test_transitive_uses(self):
        self.graph.add_relation("A1", "uses", "B1")
        self.graph.add_relation("B1", "uses", "C1")
        inferences = self.graph.infer_relations()
        self.assertTrue(any(i["subject"] == "A1" and i["object"] == "C1" for i in inferences))

    def test_existing_transitive_not_duplicated(self):
        self.graph.add_relation("A2", "uses", "B2")
        self.graph.add_relation("B2", "uses", "C2")
        self.graph.add_relation("A2", "uses", "C2")
        inferences = self.graph.infer_relations()
        self.assertFalse(any(i["subject"] == "A2" and i["object"] == "C2" for i in inferences))

    def test_has_to_part_of(self):
        self.graph.add_relation("Parent1", "has", "Child1")
        inferences = self.graph.infer_relations()
        self.assertTrue(
            any(i["subject"] == "Child1" and i["predicate"] == "part_of" for i in inferences)
        )

    def test_has_to_part_of_existing(self):
        self.graph.add_relation("Parent2", "has", "Child2")
        self.graph.add_relation("Child2", "part_of", "Parent2")
        inferences = self.graph.infer_relations()
        self.assertFalse(any(i["subject"] == "Child2" and i["predicate"] == "part_of" for i in inferences))


class ContextTests(Base):
    def test_context_with_relations(self):
        text = self.graph.get_context_for_query("what does ORBIT use")
        self.assertIn("ORBIT", text)
        self.assertIn("uses", text)

    def test_context_with_description_only(self):
        self.graph.add_entity("LoneWolf", description="solitary concept")
        text = self.graph.get_context_for_query("lonewolf")
        self.assertIn("solitary concept", text)

    def test_context_entity_as_relation_object(self):
        self.graph.add_relation("React", "uses", "Flask")
        text = self.graph.get_context_for_query("flask")
        self.assertIn("React", text)

    def test_entity_without_relations_or_description(self):
        self.graph.add_entity("BlankEntity")
        self.assertEqual(self.graph.get_context_for_query("blankentity"), "")

    def test_no_relevant_entities(self):
        self.assertEqual(self.graph.get_context_for_query("zzzz"), "")

    def test_query_counter(self):
        self.graph.get_context_for_query("ORBIT")
        self.assertEqual(self.graph.get_stats()["total_queries"], 1)

    def test_stats_shape(self):
        stats = self.graph.get_stats()
        self.assertIn("entity_types", stats)
        self.assertIn("predicates", stats)
        self.assertEqual(len(stats["most_connected"]), 5)
        self.assertGreater(stats["avg_confidence"], 0.0)


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        self.addCleanup(mock.patch.stopall)
        with mock.patch.object(kg, "_knowledge", None):
            first = kg.get_knowledge()
            second = kg.get_knowledge()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
