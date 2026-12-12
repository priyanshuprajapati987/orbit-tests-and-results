"""Deep tests for orbit/orbit/core/hybrid_memory.py (Loop 79/3)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import hybrid_memory as hm


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "hybrid.json"
        self.mem = hm.HybridMemory(storage_file=str(self.file))
        self.addCleanup(mock.patch.stopall)


class TokenizeTests(unittest.TestCase):
    def test_filters_short_and_stopwords(self):
        self.assertEqual(hm._tokenize("The quick a I fox"), ["quick", "fox"])

    def test_lowercases(self):
        self.assertEqual(hm._tokenize("Hello WORLD"), ["hello", "world"])


class EntityExtractionTests(unittest.TestCase):
    def test_detects_structured_entities(self):
        text = "Mail bob@example.com or visit https://orbit.dev on 12/03/2026, call 555-123-4567 v2.3"
        ents = hm._extract_entities(text)
        self.assertTrue(any(e.startswith("email:bob@example.com") for e in ents))
        self.assertTrue(any(e.startswith("url:https://orbit.dev") for e in ents))
        self.assertTrue(any(e.startswith("date:12/03/2026") for e in ents))
        self.assertTrue(any(e.startswith("phone:555-123-4567") for e in ents))
        self.assertTrue(any(e.startswith("version:") and "2.3" in e for e in ents))

    def test_detects_names(self):
        self.assertIn("name:Alice Smith", hm._extract_entities("Alice Smith joined"))

    def test_short_capitalised_word_skipped(self):
        self.assertNotIn("name:Al", hm._extract_entities("Al went home"))

    def test_terms_are_ranked_and_limited(self):
        words = ["alpha", "bravo", "charlie", "delta", "echoes", "foxtrot",
                 "golfing", "hotel", "indigo", "juliet", "kilo", "lima"]
        terms = [e for e in hm._extract_entities(" ".join(words)) if e.startswith("term:")]
        self.assertEqual(len(terms), 10)
        self.assertIn("term:alpha", terms)

    def test_output_capped_at_twenty(self):
        text = " ".join(f"Term{i}mail{i}@x.com" for i in range(30))
        self.assertLessEqual(len(hm._extract_entities(text)), 20)


class MemoryEntryTests(unittest.TestCase):
    def test_defaults(self):
        entry = hm.MemoryEntry()
        self.assertEqual(entry.memory_type, "conversation")
        self.assertEqual(entry.level, "session")
        self.assertEqual(entry.verification_status, "unverified")
        self.assertEqual(len(entry.id), 12)

    def test_unique_ids(self):
        self.assertNotEqual(hm.MemoryEntry().id, hm.MemoryEntry().id)


class BM25Tests(unittest.TestCase):
    def test_empty_search(self):
        self.assertEqual(hm.BM25().search(["x"]), [])

    def test_ranks_matching_document(self):
        bm = hm.BM25()
        bm.add(["python", "flask"])
        bm.add(["java", "spring"])
        results = bm.search(["python"])
        self.assertEqual(results[0][0], 0)
        self.assertGreater(results[0][1], 0)

    def test_unknown_term_ignored(self):
        bm = hm.BM25()
        bm.add(["python"])
        self.assertEqual(bm.search(["cobol"]), [])

    def test_empty_document_handles_zero_average_length(self):
        bm = hm.BM25()
        bm.add([])
        bm.add(["python"])
        results = bm.search(["python"])
        self.assertEqual(results[0][0], 1)

    def test_top_k_limit(self):
        bm = hm.BM25()
        for _ in range(5):
            bm.add(["python"])
        self.assertEqual(len(bm.search(["python"], top_k=2)), 2)


class TFIDFTests(unittest.TestCase):
    def test_empty_engine(self):
        self.assertEqual(hm.TFIDFEngine().search(["x"]), [])

    def test_empty_query_tokens(self):
        eng = hm.TFIDFEngine()
        eng.add(["python"])
        self.assertEqual(eng.search([]), [])

    def test_zero_norm_query_returns_empty(self):
        eng = hm.TFIDFEngine()
        eng.add(["python"])
        with mock.patch.object(eng, "_vec", return_value={"python": 0.0}):
            self.assertEqual(eng.search(["python"]), [])

    def test_ranks_and_handles_zero_doc_norm(self):
        eng = hm.TFIDFEngine()
        eng.add(["python", "flask"])
        eng.add([])
        results = eng.search(["python"])
        self.assertEqual(results[0][0], 0)
        self.assertGreater(results[0][1], 0)
        self.assertEqual(results[1][1], 0.0)

    def test_unseen_term_gets_default_df(self):
        eng = hm.TFIDFEngine()
        eng.add(["python"])
        self.assertGreater(eng._idf("never-seen"), 1)

    def test_top_k_limit(self):
        eng = hm.TFIDFEngine()
        for _ in range(4):
            eng.add(["python"])
        self.assertEqual(len(eng.search(["python"], top_k=2)), 2)


class PersistenceTests(Base):
    def test_default_storage_path(self):
        with mock.patch.object(hm, "data_dir", return_value=self.dir):
            mem = hm.HybridMemory()
        self.assertEqual(Path(mem.storage_file), self.dir / "hybrid_memory.json")

    def test_roundtrip(self):
        self.mem.add("Python Flask backend", memory_type="fact", level="user")
        loaded = hm.HybridMemory(storage_file=str(self.file))
        self.assertEqual(loaded.count(), 1)
        self.assertEqual(loaded._memories[0].memory_type, "fact")

    def test_corrupt_file_logged(self):
        self.file.write_text("{bad", encoding="utf-8")
        with mock.patch.object(hm.logger, "error") as err:
            mem = hm.HybridMemory(storage_file=str(self.file))
        self.assertEqual(mem.count(), 0)
        err.assert_called_once()

    def test_invalid_entry_skipped(self):
        self.file.write_text(json.dumps({"memories": [{"content": "x"}, {"content": "y"}]}), encoding="utf-8")
        real = hm.HybridMemory._index
        self.addCleanup(setattr, hm.HybridMemory, "_index", real)
        with mock.patch.object(hm.HybridMemory, "_index", side_effect=TypeError("bad")):
            mem = hm.HybridMemory(storage_file=str(self.file))
        self.assertEqual(mem.count(), 0)
        self.assertIs(hm.HybridMemory._index, real)

    def test_save_failure_logged(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(hm.logger, "error") as err:
            self.mem.add("boom")
        err.assert_called_once()

    def test_save_bounds_history(self):
        for i in range(3):
            self.mem.add(f"memory number {i}")
        payload = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["memories"]), 3)


class AddTests(Base):
    def test_add_returns_id_and_indexes(self):
        mid = self.mem.add("Alice uses Python and Flask", memory_type="fact", level="user",
                           source="agent", metadata={"k": "v"})
        self.assertEqual(self.mem.count(), 1)
        entry = self.mem._memories[0]
        self.assertEqual(entry.id, mid)
        self.assertEqual(entry.source, "agent")
        self.assertEqual(entry.metadata, {"k": "v"})
        self.assertIn("python", entry.keywords)
        self.assertGreater(len(entry.entities), 0)

    def test_content_truncated(self):
        self.mem.add("x" * 5000)
        self.assertEqual(len(self.mem._memories[0].content), 2000)

    def test_keywords_limited(self):
        self.mem.add(" ".join(f"token{i}" for i in range(40)))
        self.assertLessEqual(len(self.mem._memories[0].keywords), 15)


class SearchTests(Base):
    def test_finds_relevant_memory(self):
        self.mem.add("Python Flask deployment pipeline")
        self.mem.add("Groceries and laundry")
        results = self.mem.search("python flask")
        self.assertIn("Flask", results[0]["content"])
        self.assertEqual(results[0]["type"], "conversation")
        self.assertGreater(results[0]["score"], 0)
        self.assertIn("score", results[0])

    def test_access_count_increments(self):
        self.mem.add("Python tips")
        self.mem.search("python")
        self.assertEqual(self.mem._memories[0].access_count, 1)

    def test_level_filter(self):
        self.mem.add("Python session note", level="session")
        self.mem.add("Python user note", level="user")
        results = self.mem.search("python", level="user")
        self.assertEqual([r["level"] for r in results], ["user"])

    def test_memory_type_filter(self):
        self.mem.add("Python fact", memory_type="fact")
        self.mem.add("Python chat")
        results = self.mem.search("python", memory_type="fact")
        self.assertEqual([r["type"] for r in results], ["fact"])

    def test_entity_match_boosts_score(self):
        self.mem.add("Contact bob@example.com about deployment")
        results = self.mem.search("email:bob@example.com")
        self.assertEqual(len(results), 1)
        self.assertGreater(results[0]["score"], 0)

    def test_invalid_timestamp_ignored(self):
        self.mem.add("Python tip")
        self.mem._memories[0].timestamp = "not-a-date"
        results = self.mem.search("python")
        self.assertEqual(len(results), 1)

    def test_out_of_range_index_ignored(self):
        self.mem.add("Python tip")
        self.mem._entity_idx["name:Ghost"] = [99]
        results = self.mem.search("Ghost")
        self.assertTrue(all(r["score"] == 0.0 for r in results))

    def test_recent_memories_score_higher(self):
        self.mem.add("Python old")
        self.mem._memories[0].timestamp = (datetime.now() - timedelta(days=30)).isoformat()
        self.mem.add("Python new")
        results = self.mem.search("python")
        self.assertEqual(results[0]["content"], "Python new")


class GraphTests(Base):
    def test_entity_pairs_linked_both_ways(self):
        entry = hm.MemoryEntry(content="x", entities=["name:Alice", "name:Bob", "name:Cara"])
        self.mem._index(entry)
        self.mem._memories.append(entry)
        graph = self.mem.get_entity_graph()
        self.assertEqual(graph["name:Alice"], ["name:Bob", "name:Cara"])
        self.assertEqual(graph["name:Bob"], ["name:Alice", "name:Cara"])
        self.assertEqual(graph["name:Cara"], ["name:Alice", "name:Bob"])

    def test_duplicate_pairs_not_repeated(self):
        first = hm.MemoryEntry(content="a", entities=["name:Alice", "name:Bob"])
        second = hm.MemoryEntry(content="b", entities=["name:Alice", "name:Bob"])
        for e in (first, second):
            self.mem._index(e)
            self.mem._memories.append(e)
        graph = self.mem.get_entity_graph()
        self.assertEqual(graph["name:Alice"], ["name:Bob"])

    def test_empty_graph(self):
        self.assertEqual(self.mem.get_entity_graph(), {})


class TemporalTests(Base):
    def test_recent_returns_newest_first(self):
        self.mem.add("first note")
        self.mem.add("second note")
        recent = self.mem.get_temporal_context()
        self.assertEqual([r["content"] for r in recent], ["second note", "first note"])
        self.assertEqual(recent[0]["type"], "conversation")

    def test_filters_old_entries(self):
        self.mem.add("old note")
        self.mem._memories[0].timestamp = (datetime.now() - timedelta(days=10)).isoformat()
        self.mem.add("new note")
        self.assertEqual([r["content"] for r in self.mem.get_temporal_context(hours=24)], ["new note"])

    def test_invalid_timestamp_skipped(self):
        self.mem.add("bad note")
        self.mem._memories[0].timestamp = "broken"
        self.assertEqual(self.mem.get_temporal_context(), [])

    def test_capped_at_twenty(self):
        for i in range(25):
            self.mem.add(f"note {i}")
        self.assertEqual(len(self.mem.get_temporal_context()), 20)

    def test_content_truncated_to_200(self):
        self.mem.add("x" * 500)
        self.assertEqual(len(self.mem.get_temporal_context()[0]["content"]), 200)


class MaintenanceTests(Base):
    def test_clear_resets_everything(self):
        self.mem.add("Python note")
        self.mem.clear()
        self.assertEqual(self.mem.count(), 0)
        self.assertEqual(self.mem._entity_idx, {})
        self.assertEqual(self.mem._counter, 0)
        self.assertEqual(self.mem.search("python"), [])

    def test_stats_empty(self):
        stats = self.mem.get_stats()
        self.assertEqual(stats["total_memories"], 0)
        self.assertEqual(stats["avg_entities_per_memory"], 0)

    def test_stats_counts(self):
        self.mem.add("Alice uses Python", memory_type="fact", level="user")
        self.mem.add("Bob uses Flask", memory_type="fact", level="session")
        stats = self.mem.get_stats()
        self.assertEqual(stats["total_memories"], 2)
        self.assertEqual(stats["memory_types"], {"fact": 2})
        self.assertEqual(stats["levels"], {"user": 1, "session": 1})
        self.assertIn("name", stats["entity_types"])
        self.assertGreater(stats["avg_entities_per_memory"], 0)
        self.assertEqual(stats["total_entities"], len(self.mem._entity_idx))


class SingletonTests(Base):
    def test_get_hybrid_memory_caches(self):
        with mock.patch.object(hm, "_hybrid", None), \
                mock.patch.object(hm, "HybridMemory", return_value="sentinel") as ctor:
            self.assertEqual(hm.get_hybrid_memory(), "sentinel")
            self.assertEqual(hm.get_hybrid_memory(), "sentinel")
        ctor.assert_called_once()

    def test_wrappers_delegate(self):
        fake = mock.Mock()
        fake.add.return_value = "id"
        fake.search.return_value = [{"id": "x"}]
        fake.get_stats.return_value = {"total_memories": 0}
        with mock.patch.object(hm, "get_hybrid_memory", return_value=fake):
            self.assertEqual(hm.add_memory("hi", level="user"), "id")
            self.assertEqual(hm.search_memory("hi", top_k=2), [{"id": "x"}])
            self.assertEqual(hm.get_memory_stats(), {"total_memories": 0})
        fake.add.assert_called_once_with("hi", level="user")
        fake.search.assert_called_once_with("hi", top_k=2)


if __name__ == "__main__":
    unittest.main()
