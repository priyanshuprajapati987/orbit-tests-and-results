"""Deep tests for orbit/orbit/core/memory_graph.py (Loop 79/2)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import memory_graph as mg


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "graph.json"
        self.graph = mg.MemoryGraph(storage_file=str(self.file))


class DataModelTests(unittest.TestCase):
    def test_entity_defaults(self):
        e = mg.Entity(entity_id="a", name="A", entity_type="CONCEPT")
        self.assertEqual(e.properties, {})
        self.assertEqual(e.mentions, 1)
        self.assertGreater(e.created_at, 0)

    def test_relation_defaults(self):
        r = mg.Relation(source_id="a", target_id="b", relation_type="USES")
        self.assertEqual(r.weight, 1.0)
        self.assertEqual(r.evidence, [])


class LoadSaveTests(Base):
    def test_missing_file_starts_empty(self):
        self.assertEqual(self.graph._entities, {})
        self.assertEqual(self.graph._relations, [])

    def test_roundtrip(self):
        self.graph.add_entity("Python", "TECH", {"lang": True})
        self.graph.add_relation("Python", "Flask", "USES", evidence="built with flask")
        loaded = mg.MemoryGraph(storage_file=str(self.file))
        self.assertIn("python", loaded._entities)
        self.assertEqual(loaded._entities["python"].properties, {"lang": True})
        self.assertEqual(len(loaded._relations), 1)
        self.assertEqual(loaded._relations[0].relation_type, "USES")
        self.assertIn(0, loaded._entity_index["python"])
        self.assertIn(0, loaded._entity_index["flask"])
        self.assertEqual(loaded._type_index["TECH"], ["python"])

    def test_corrupt_file_logged(self):
        self.file.write_text("{bad", encoding="utf-8")
        with mock.patch.object(mg.logger, "warning") as warn:
            g = mg.MemoryGraph(storage_file=str(self.file))
        self.assertEqual(g._entities, {})
        warn.assert_called_once()

    def test_malformed_entity_logged(self):
        self.file.write_text(json.dumps({"entities": {"x": {"name": "X"}}}), encoding="utf-8")
        with mock.patch.object(mg.logger, "warning") as warn:
            g = mg.MemoryGraph(storage_file=str(self.file))
        self.assertEqual(g._entities, {})
        warn.assert_called_once()

    def test_save_failure_logged(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(mg.logger, "warning") as warn:
            self.graph.add_entity("Boom")
        warn.assert_called_once()

    def test_save_creates_parent_dir(self):
        nested = self.dir / "sub" / "deep" / "g.json"
        g = mg.MemoryGraph(storage_file=str(nested))
        g.add_entity("Node")
        self.assertTrue(nested.exists())


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.graph = mg.MemoryGraph.__new__(mg.MemoryGraph)
        self.graph._entities = {}
        self.graph._relations = []
        self.graph._entity_index = mg.defaultdict(list)
        self.graph._type_index = mg.defaultdict(list)
        self.graph._lock = mg.threading.Lock()
        self.graph._storage_file = Path(tempfile.mkdtemp()) / "x.json"

    def test_extracts_names_and_filters_stopwords(self):
        result = self.graph._extract_entities("Python and Flask are great. Hello World.")
        names = {n for n, _ in result}
        self.assertIn("Python", names)
        self.assertIn("Flask", names)
        self.assertIn("Hello World", names)
        self.assertNotIn("And", names)

    def test_marks_tech_types(self):
        result = dict(self.graph._extract_entities("Python uses Sql and Gpu with Http"))
        self.assertEqual(result["Python"], "TECH")
        self.assertEqual(result["Sql"], "TECH")
        self.assertEqual(result["Gpu"], "TECH")
        self.assertEqual(result["Http"], "TECH")

    def test_marks_person_type(self):
        result = dict(self.graph._extract_entities("Alice met Bob"))
        self.assertEqual(result["Alice"], "PERSON")
        self.assertEqual(result["Bob"], "PERSON")

    def test_extract_relations_matches_known_entities(self):
        rels = self.graph._extract_relations("Python is a Language. Flask uses Python.", ["python", "language", "flask"])
        self.assertIn(("python", "language", "IS_A"), rels)
        self.assertIn(("flask", "python", "USES"), rels)

    def test_extract_relations_all_patterns(self):
        text = (
            "Alpha is a Beta. Alpha has Gamma. Alpha uses Delta. "
            "Alpha depends on Epsilon. Alpha related to Zeta."
        )
        names = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]
        rels = self.graph._extract_relations(text, names)
        kinds = {r[2] for r in rels}
        self.assertEqual(kinds, {"IS_A", "HAS", "USES", "DEPENDS_ON", "RELATED_TO"})

    def test_extract_relations_ignores_unknown_words(self):
        self.assertEqual(self.graph._extract_relations("Foo uses Bar", ["baz"]), [])


class EntityTests(Base):
    def test_add_new_entity(self):
        e = self.graph.add_entity("Python", "TECH", {"v": 3})
        self.assertEqual(e.entity_id, "python")
        self.assertEqual(e.entity_type, "TECH")
        self.assertEqual(e.properties, {"v": 3})
        self.assertEqual(self.graph._type_index["TECH"], ["python"])

    def test_add_new_entity_without_properties(self):
        e = self.graph.add_entity("Thing")
        self.assertEqual(e.entity_type, "CONCEPT")
        self.assertEqual(e.properties, {})

    def test_add_existing_updates_mentions_and_properties(self):
        first = self.graph.add_entity("Python", "TECH")
        old_seen = first.last_seen
        second = self.graph.add_entity("Python", "TECH", {"extra": 1})
        self.assertIs(first, second)
        self.assertEqual(second.mentions, 2)
        self.assertEqual(second.properties, {"extra": 1})
        self.assertGreaterEqual(second.last_seen, old_seen)

    def test_add_existing_without_properties_keeps_them(self):
        self.graph.add_entity("Python", "TECH", {"v": 1})
        e = self.graph.add_entity("Python", "TECH")
        self.assertEqual(e.properties, {"v": 1})

    def test_id_normalisation(self):
        e = self.graph.add_entity("Hello World!")
        self.assertEqual(e.entity_id, "hello_world")


class RelationTests(Base):
    def test_add_new_relation(self):
        r = self.graph.add_relation("Alpha", "Beta", "USES", weight=2.0, evidence="alpha uses beta")
        self.assertEqual(r.source_id, "alpha")
        self.assertEqual(r.target_id, "beta")
        self.assertEqual(r.weight, 2.0)
        self.assertEqual(r.evidence, ["alpha uses beta"])
        self.assertEqual(len(self.graph._relations), 1)
        self.assertIn(0, self.graph._entity_index["alpha"])
        self.assertIn(0, self.graph._entity_index["beta"])

    def test_add_relation_without_evidence(self):
        r = self.graph.add_relation("A", "B", "HAS")
        self.assertEqual(r.evidence, [])

    def test_duplicate_relation_reinforces(self):
        first = self.graph.add_relation("A", "B", "USES")
        second = self.graph.add_relation("A", "B", "USES", evidence="more")
        self.assertIs(first, second)
        self.assertEqual(second.weight, 1.5)
        self.assertEqual(second.evidence, ["more"])
        self.assertEqual(len(self.graph._relations), 1)

    def test_duplicate_relation_weight_capped(self):
        self.graph.add_relation("A", "B", "USES", weight=9.8)
        r = self.graph.add_relation("A", "B", "USES")
        self.assertEqual(r.weight, 10.0)

    def test_evidence_truncated(self):
        r = self.graph.add_relation("A", "B", "USES", evidence="x" * 500)
        self.assertEqual(len(r.evidence[0]), 200)

    def test_different_relation_type_creates_new(self):
        self.graph.add_relation("A", "B", "USES")
        self.graph.add_relation("A", "B", "HAS")
        self.assertEqual(len(self.graph._relations), 2)


class IngestTests(Base):
    def test_ingest_with_source(self):
        result = self.graph.ingest_text("Python is a Language. Flask uses Python.", source="chat")
        self.assertEqual(result["entities_added"], 3)
        self.assertEqual(result["relations_added"], 2)
        self.assertEqual(self.graph._entities["python"].properties, {"source": "chat"})

    def test_ingest_without_source(self):
        result = self.graph.ingest_text("Alice knows nothing here")
        self.assertEqual(result["entities_added"], 1)
        self.assertEqual(result["relations_added"], 0)
        self.assertEqual(self.graph._entities["alice"].properties, {})


class NeighborTests(Base):
    def setUp(self):
        super().setUp()
        self.graph.add_entity("Alpha")
        self.graph.add_entity("Beta")
        self.graph.add_entity("Gamma")
        self.graph.add_relation("Alpha", "Beta", "USES")
        self.graph.add_relation("Gamma", "Alpha", "HAS")

    def test_both_directions(self):
        names = {n["name"] for n in self.graph.neighbors("Alpha")}
        self.assertEqual(names, {"Beta", "Gamma"})

    def test_outgoing_only(self):
        names = [n["name"] for n in self.graph.neighbors("Alpha", direction="out")]
        self.assertEqual(names, ["Beta"])

    def test_incoming_only(self):
        names = [n["name"] for n in self.graph.neighbors("Alpha", direction="in")]
        self.assertEqual(names, ["Gamma"])

    def test_relation_type_filter(self):
        self.assertEqual([n["name"] for n in self.graph.neighbors("Alpha", rel_type="HAS")], ["Gamma"])
        self.assertEqual([n["name"] for n in self.graph.neighbors("Alpha", rel_type="USES")], ["Beta"])
        self.assertEqual(self.graph.neighbors("Alpha", rel_type="DEPENDS_ON"), [])

    def test_unknown_entity(self):
        self.assertEqual(self.graph.neighbors("Nope"), [])

    def test_neighbor_missing_from_entities(self):
        self.graph.add_relation("Alpha", "Ghost", "USES")
        names = {n["name"] for n in self.graph.neighbors("Alpha")}
        self.assertNotIn("Ghost", names)

    def test_payload_fields(self):
        out = [n for n in self.graph.neighbors("Alpha", direction="out")][0]
        self.assertEqual(out, {"name": "Beta", "type": "CONCEPT", "relation": "USES", "weight": 1.0})


class PathTests(Base):
    def setUp(self):
        super().setUp()
        for name in ("A", "B", "C", "D"):
            self.graph.add_entity(name)
        self.graph.add_relation("A", "B", "USES")
        self.graph.add_relation("B", "C", "USES")
        self.graph.add_relation("C", "D", "USES")

    def test_direct_path(self):
        self.assertEqual(self.graph.find_path("A", "B"), ["A", "B"])

    def test_multi_hop_path(self):
        self.assertEqual(self.graph.find_path("A", "D"), ["A", "B", "C", "D"])

    def test_same_node(self):
        self.assertEqual(self.graph.find_path("A", "A"), ["A"])

    def test_no_path(self):
        self.graph.add_entity("Island")
        self.assertEqual(self.graph.find_path("A", "Island"), [])

    def test_max_depth_blocks_path(self):
        self.assertEqual(self.graph.find_path("A", "D", max_depth=1), [])

    def test_unknown_node_uses_placeholder_name(self):
        self.graph._relations.append(mg.Relation(source_id="a", target_id="zzz", relation_type="USES"))
        self.assertEqual(self.graph.find_path("A", "Zzz"), ["A", "zzz"])


class CommunityTests(Base):
    def test_connected_component(self):
        for name in ("A", "B", "C"):
            self.graph.add_entity(name)
        self.graph.add_relation("A", "B", "USES")
        self.graph.add_relation("B", "C", "USES")
        self.assertEqual(self.graph.communities(), [["A", "B", "C"]])

    def test_two_components(self):
        for name in ("A", "B", "C", "D"):
            self.graph.add_entity(name)
        self.graph.add_relation("A", "B", "USES")
        self.graph.add_relation("C", "D", "USES")
        result = self.graph.communities()
        self.assertEqual(sorted(map(sorted, result)), [["A", "B"], ["C", "D"]])

    def test_isolated_nodes(self):
        self.graph.add_entity("Solo")
        self.assertEqual(self.graph.communities(), [["Solo"]])

    def test_triangle_handles_duplicate_queue_entries(self):
        for name in ("A", "B", "C"):
            self.graph.add_entity(name)
        self.graph.add_relation("A", "B", "USES")
        self.graph.add_relation("B", "C", "USES")
        self.graph.add_relation("A", "C", "USES")
        result = self.graph.communities()
        self.assertEqual(len(result), 1)
        self.assertEqual(sorted(result[0]), ["A", "B", "C"])

    def test_empty_graph(self):
        self.assertEqual(self.graph.communities(), [])


class StatsTests(Base):
    def test_empty(self):
        self.assertEqual(
            self.graph.get_stats(),
            {
                "total_entities": 0,
                "total_relations": 0,
                "entity_types": {},
                "relation_types": {},
                "isolated_entities": 0,
            },
        )

    def test_counts(self):
        self.graph.add_entity("Python", "TECH")
        self.graph.add_entity("Alice", "PERSON")
        self.graph.add_entity("Lonely", "CONCEPT")
        self.graph.add_relation("Python", "Alice", "USES")
        stats = self.graph.get_stats()
        self.assertEqual(stats["total_entities"], 3)
        self.assertEqual(stats["total_relations"], 1)
        self.assertEqual(stats["entity_types"], {"TECH": 1, "PERSON": 1, "CONCEPT": 1})
        self.assertEqual(stats["relation_types"], {"USES": 1})
        self.assertEqual(stats["isolated_entities"], 1)


class SingletonTests(unittest.TestCase):
    def test_get_memory_graph_caches(self):
        with mock.patch.object(mg, "_graph", None):
            first = mg.get_memory_graph(storage_file=str(Path(tempfile.mkdtemp()) / "g.json"))
            second = mg.get_memory_graph()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
