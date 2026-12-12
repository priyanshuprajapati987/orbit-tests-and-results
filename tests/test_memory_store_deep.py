"""Deep tests for orbit/orbit/core/memory_store.py (Loop 79/1)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import memory_store as ms


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "shared_memory.json"
        self.addCleanup(mock.patch.stopall)
        self.pool = ms.SharedMemoryPool(storage_file=str(self.file))

    def seed(self, **kwargs):
        entry = ms.MemoryEntry(**kwargs)
        self.pool._store[f"{entry.user_id}/{entry.namespace}/{entry.key}"] = entry
        return entry


class DataModelTests(unittest.TestCase):
    def test_permission_values(self):
        self.assertEqual(ms.Permission.READ.value, "read")
        self.assertEqual(ms.Permission.NONE.value, "none")

    def test_entry_defaults(self):
        entry = ms.MemoryEntry()
        self.assertEqual(entry.namespace, "global")
        self.assertEqual(entry.user_id, "local")
        self.assertEqual(entry.version, 1)
        self.assertEqual(len(entry.id), 8)

    def test_entry_unique_ids(self):
        self.assertNotEqual(ms.MemoryEntry().id, ms.MemoryEntry().id)


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.scorer = ms.RelevanceScorer()

    def test_update_max_access(self):
        entries = [ms.MemoryEntry(access_count=0), ms.MemoryEntry(access_count=7)]
        self.scorer.update_max_access(entries)
        self.assertEqual(self.scorer._max_access, 7)

    def test_update_max_access_empty_keeps_default(self):
        self.scorer.update_max_access([])
        self.assertEqual(self.scorer._max_access, 1)

    def test_update_max_access_all_zero_falls_back(self):
        self.scorer.update_max_access([ms.MemoryEntry(access_count=0)])
        self.assertEqual(self.scorer._max_access, 1)

    def test_score_without_query(self):
        entry = ms.MemoryEntry(source_agent="user", last_accessed=datetime.now().isoformat())
        score = self.scorer.score(entry)
        self.assertGreater(score, 0.5)
        self.assertLessEqual(score, 1.0)

    def test_score_with_text_match_boost(self):
        entry = ms.MemoryEntry(source_agent="user", key="auth_fix", tags=["security"])
        boost = self.scorer._text_relevance(entry, "auth")
        self.assertGreater(boost, 0)
        self.assertLessEqual(boost, 0.3)

    def test_score_capped_at_one(self):
        entry = ms.MemoryEntry(source_agent="user", key="x", value={"summary": "y"})
        self.scorer._max_access = 1
        self.assertLessEqual(self.scorer.score(entry, "x"), 1.0)

    def test_recency_invalid_timestamp(self):
        entry = ms.MemoryEntry(last_accessed="not-a-date")
        self.assertEqual(self.scorer._recency_score(entry), 0.5)

    def test_recency_none_timestamp(self):
        entry = ms.MemoryEntry(last_accessed=None)
        self.assertEqual(self.scorer._recency_score(entry), 0.5)

    def test_frequency_zero_max(self):
        self.scorer._max_access = 0
        self.assertEqual(self.scorer._frequency_score(ms.MemoryEntry(access_count=3)), 0.0)

    def test_source_default(self):
        self.assertEqual(self.scorer._source_score(ms.MemoryEntry(source_agent="ghost")), 0.3)

    def test_text_relevance_empty_inputs(self):
        self.assertEqual(self.scorer._text_relevance(ms.MemoryEntry(), ""), 0.0)

    def test_text_relevance_none_value(self):
        entry = ms.MemoryEntry(key="zebra", value=None)
        self.assertGreater(self.scorer._text_relevance(entry, "zebra"), 0)


class DecayTests(unittest.TestCase):
    def test_invalid_half_life_types(self):
        self.assertAlmostEqual(ms.DecayEngine(None).decay_rate, ms.DecayEngine().decay_rate)
        self.assertAlmostEqual(ms.DecayEngine("bad").decay_rate, ms.DecayEngine().decay_rate)
        self.assertAlmostEqual(ms.DecayEngine(0).decay_rate, ms.DecayEngine().decay_rate)
        self.assertAlmostEqual(ms.DecayEngine(-9).decay_rate, ms.DecayEngine().decay_rate)

    def test_apply_decay_reduces_strength(self):
        engine = ms.DecayEngine()
        entry = ms.MemoryEntry(
            strength=1.0, last_accessed=(datetime.now() - timedelta(hours=168)).isoformat()
        )
        engine.apply_decay(entry)
        self.assertAlmostEqual(entry.strength, 0.5, places=2)

    def test_apply_decay_invalid_timestamp_keeps_strength(self):
        engine = ms.DecayEngine()
        entry = ms.MemoryEntry(strength=0.8, last_accessed="nope")
        engine.apply_decay(entry)
        self.assertEqual(entry.strength, 0.8)

    def test_apply_decay_floors_at_zero(self):
        engine = ms.DecayEngine()
        entry = ms.MemoryEntry(
            strength=1.0, last_accessed=(datetime.now() - timedelta(days=200000)).isoformat()
        )
        engine.apply_decay(entry)
        self.assertEqual(entry.strength, 0.0)

    def test_reinforce_caps_and_increments(self):
        engine = ms.DecayEngine()
        entry = ms.MemoryEntry(strength=0.9, access_count=2)
        engine.reinforce(entry)
        self.assertEqual(entry.strength, 1.0)
        self.assertEqual(entry.access_count, 3)

    def test_should_prune(self):
        engine = ms.DecayEngine()
        self.assertTrue(engine.should_prune(ms.MemoryEntry(strength=0.05)))
        self.assertFalse(engine.should_prune(ms.MemoryEntry(strength=0.5)))


class AccessControlTests(unittest.TestCase):
    def setUp(self):
        self.ac = ms.AccessControl()

    def test_default_allows_read_write(self):
        self.assertTrue(self.ac.can_read("any", "ns"))
        self.assertTrue(self.ac.can_write("any", "ns"))

    def test_grant_read_only(self):
        self.ac.grant("COD", "code", ms.Permission.READ)
        self.assertTrue(self.ac.can_read("COD", "code"))
        self.assertFalse(self.ac.can_write("COD", "code"))

    def test_grant_write_only(self):
        self.ac.grant("COD", "code", ms.Permission.WRITE)
        self.assertFalse(self.ac.can_read("COD", "code"))
        self.assertTrue(self.ac.can_write("COD", "code"))

    def test_grant_none(self):
        self.ac.grant("COD", "code", ms.Permission.NONE)
        self.assertFalse(self.ac.can_read("COD", "code"))
        self.assertFalse(self.ac.can_write("COD", "code"))

    def test_revoke_restores_default(self):
        self.ac.grant("COD", "code", ms.Permission.NONE)
        self.ac.revoke("COD", "code")
        self.assertTrue(self.ac.can_read("COD", "code"))

    def test_revoke_unknown_agent(self):
        self.ac.revoke("nobody", "ns")
        self.assertTrue(self.ac.can_write("nobody", "ns"))


class PersistenceTests(Base):
    def test_load_missing_file(self):
        self.assertEqual(self.pool._store, {})

    def test_load_valid_entries(self):
        payload = [
            {"namespace": "ns", "key": "k", "value": 1},
            "not-a-dict",
            {"namespace": "ns2"},
            {"unexpected_field": True},
        ]
        self.file.write_text(json.dumps(payload), encoding="utf-8")
        pool = ms.SharedMemoryPool(storage_file=str(self.file))
        self.assertIn("local/ns/k", pool._store)

    def test_load_backfills_legacy_fields(self):
        payload = [
            {
                "namespace": "ns",
                "key": "old",
                "value": "x",
                "user_id": "",
                "timestamp": "",
                "source": "",
                "agent": "",
                "provenance": {},
                "verification_status": "",
                "review_status": "",
                "source_agent": "COD",
                "created_at": "2026-01-01T00:00:00",
            }
        ]
        self.file.write_text(json.dumps(payload), encoding="utf-8")
        pool = ms.SharedMemoryPool(storage_file=str(self.file))
        entry = pool._store["local/ns/old"]
        self.assertEqual(entry.user_id, "local")
        self.assertEqual(entry.timestamp, entry.created_at)
        self.assertEqual(entry.source, "COD")
        self.assertEqual(entry.agent, "COD")
        self.assertEqual(entry.provenance, {"legacy": True, "source_agent": "COD"})
        self.assertEqual(entry.verification_status, "unverified")
        self.assertEqual(entry.review_status, "pending")

    def test_load_corrupt_file(self):
        self.file.write_text("{bad", encoding="utf-8")
        pool = ms.SharedMemoryPool(storage_file=str(self.file))
        self.assertEqual(pool._store, {})

    def test_save_failure_logged(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(ms.logger, "error") as log:
            self.pool.write("COD", "ns", "k", "v")
        log.assert_called_once()

    def test_save_roundtrip(self):
        self.pool.write("COD", "ns", "k", "v")
        reloaded = ms.SharedMemoryPool(storage_file=str(self.file))
        self.assertEqual(reloaded.read("COD", "ns", "k").value, "v")


class CrudTests(Base):
    def test_write_denied(self):
        self.pool.access_control.grant("COD", "ns", ms.Permission.READ)
        with mock.patch.object(ms.logger, "warning") as warn:
            self.assertIsNone(self.pool.write("COD", "ns", "k", "v"))
        warn.assert_called_once()

    def test_write_creates_entry(self):
        entry = self.pool.write("COD", "ns", "k", {"a": 1}, tags=["t"], user_id="")
        self.assertEqual(entry.user_id, "local")
        self.assertEqual(entry.source_agent, "COD")
        self.assertEqual(entry.tags, ["t"])

    def test_write_updates_existing(self):
        entry = self.pool.write("COD", "ns", "k", "v1", tags=["a"])
        updated = self.pool.write("COD", "ns", "k", "v2")
        self.assertIs(updated, entry)
        self.assertEqual(updated.value, "v2")
        self.assertEqual(updated.version, 2)
        self.assertEqual(updated.tags, ["a"])

    def test_write_replaces_tags_when_given(self):
        self.pool.write("COD", "ns", "k", "v1", tags=["a"])
        updated = self.pool.write("COD", "ns", "k", "v2", tags=["b"])
        self.assertEqual(updated.tags, ["b"])

    def test_read_denied(self):
        self.pool.access_control.grant("COD", "ns", ms.Permission.NONE)
        self.pool.write("other", "ns", "k", "v")
        self.assertIsNone(self.pool.read("COD", "ns", "k"))

    def test_read_missing(self):
        self.assertIsNone(self.pool.read("COD", "ns", "missing"))

    def test_read_returns_deepcopy_and_reinforces(self):
        self.pool.write("COD", "ns", "k", {"nested": [1]})
        first = self.pool.read("COD", "ns", "k")
        first.value["nested"].append(2)
        second = self.pool.read("COD", "ns", "k")
        self.assertEqual(second.value, {"nested": [1]})
        self.assertEqual(second.access_count, 2)

    def test_read_all_accessible_filters_user_and_namespace(self):
        self.pool.write("COD", "a", "k1", 1)
        self.pool.write("COD", "b", "k2", 2)
        self.pool.write("COD", "a", "k3", 3, user_id="someone")
        results = self.pool.read_all_accessible("COD", namespaces=["a"])
        self.assertEqual([e.key for e in results], ["k1"])
        self.assertEqual(len(self.pool.read_all_accessible("COD")), 2)

    def test_read_all_accessible_respects_permissions(self):
        self.pool.write("COD", "a", "k1", 1)
        self.pool.access_control.grant("RES", "a", ms.Permission.NONE)
        self.assertEqual(self.pool.read_all_accessible("RES"), [])

    def test_delete_denied(self):
        self.pool.access_control.grant("COD", "ns", ms.Permission.READ)
        self.assertFalse(self.pool.delete("COD", "ns", "k"))

    def test_delete_missing(self):
        self.assertFalse(self.pool.delete("COD", "ns", "k"))

    def test_delete_success(self):
        self.pool.write("COD", "ns", "k", "v")
        self.assertTrue(self.pool.delete("COD", "ns", "k"))
        self.assertIsNone(self.pool.read("COD", "ns", "k"))

    def test_delete_by_id_success(self):
        entry = self.pool.write("COD", "ns", "k", "v")
        self.assertTrue(self.pool.delete_by_id("COD", entry.id))
        self.assertEqual(self.pool.stats()["total_memories"], 0)

    def test_delete_by_id_wrong_user(self):
        entry = self.pool.write("COD", "ns", "k", "v")
        self.assertFalse(self.pool.delete_by_id("COD", entry.id, user_id="other"))

    def test_delete_by_id_denied(self):
        entry = self.pool.write("COD", "ns", "k", "v")
        self.pool.access_control.grant("COD", "ns", ms.Permission.READ)
        self.assertFalse(self.pool.delete_by_id("COD", entry.id))

    def test_delete_by_id_missing(self):
        self.assertFalse(self.pool.delete_by_id("COD", "nope"))


class SearchTests(Base):
    def test_bad_limit_defaults_to_ten(self):
        for i in range(12):
            self.pool.write("COD", "ns", f"k{i}", f"v{i}")
        self.assertEqual(len(self.pool.search("v", limit="bad")), 10)

    def test_limit_clamped(self):
        self.pool.write("COD", "ns", "k", "v")
        self.assertEqual(len(self.pool.search("v", limit=0)), 1)
        self.assertEqual(len(self.pool.search("v", limit=9999)), 1)

    def test_filters_user_namespace_and_permissions(self):
        self.pool.write("COD", "a", "k1", "alpha")
        self.pool.write("COD", "b", "k2", "alpha")
        self.pool.write("COD", "a", "k3", "alpha", user_id="other")
        self.assertEqual(len(self.pool.search("alpha", namespaces=["a"])), 1)
        self.assertEqual(len(self.pool.search("alpha")), 2)
        self.pool.access_control.grant("RES", "a", ms.Permission.NONE)
        self.assertEqual(len(self.pool.search("alpha", agent_id="RES")), 1)

    def test_compact_dict_summary(self):
        self.pool.write("COD", "ns", "k1", {"summary": "short"})
        results = self.pool.search("short", compact=True)
        self.assertEqual(results[0]["summary"], "short")
        self.assertNotIn("value", results[0])

    def test_compact_dict_without_summary(self):
        self.pool.write("COD", "ns", "k2", {"other": "x" * 200})
        results = self.pool.search("x", compact=True)
        self.assertLessEqual(len(results[0]["summary"]), 80)

    def test_compact_scalar_value(self):
        self.pool.write("COD", "ns", "k3", "plain text")
        results = self.pool.search("plain", compact=True)
        self.assertEqual(results[0]["summary"], "plain text")

    def test_full_results_include_strength(self):
        self.pool.write("COD", "ns", "k", "v")
        results = self.pool.search("v")
        self.assertIn("strength", results[0])
        self.assertEqual(results[0]["tags"], [])

    def test_search_filters_by_relevance_order(self):
        self.pool.write("COD", "ns", "alpha", "alpha")
        self.pool.write("COD", "ns", "zeta", "zeta")
        results = self.pool.search("alpha")
        self.assertEqual(results[0]["key"], "alpha")

    def test_periodic_save_after_twenty_searches(self):
        self.pool.write("COD", "ns", "k", "v")
        with mock.patch.object(self.pool, "_save") as save:
            for _ in range(19):
                self.pool.search("v")
            save.assert_not_called()
            self.pool.search("v")
            save.assert_called_once()


class ObservationTests(Base):
    def test_found(self):
        entry = self.pool.write("COD", "ns", "k", {"a": 1}, tags=["t"])
        obs = self.pool.get_observation(entry.id)
        self.assertEqual(obs["key"], "k")
        self.assertEqual(obs["value"], {"a": 1})
        self.assertEqual(obs["tags"], ["t"])

    def test_missing(self):
        self.assertIsNone(self.pool.get_observation("nope"))

    def test_wrong_user(self):
        entry = self.pool.write("COD", "ns", "k", "v")
        self.assertIsNone(self.pool.get_observation(entry.id, user_id="other"))


class TimelineTests(Base):
    def test_descending_default(self):
        self.pool.write("COD", "ns", "a", {"summary": "first"})
        self.pool.write("COD", "ns", "b", "second")
        self.pool._store["local/ns/a"].created_at = "2026-01-01T00:00:00"
        self.pool._store["local/ns/b"].created_at = "2026-02-01T00:00:00"
        timeline = self.pool.timeline()
        self.assertEqual([t["key"] for t in timeline], ["b", "a"])
        self.assertEqual(timeline[0]["summary"], "second")

    def test_ascending(self):
        self.pool.write("COD", "ns", "a", "first")
        self.pool.write("COD", "ns", "b", "second")
        self.pool._store["local/ns/a"].created_at = "2026-01-01T00:00:00"
        self.pool._store["local/ns/b"].created_at = "2026-02-01T00:00:00"
        self.assertEqual([t["key"] for t in self.pool.timeline(descending=False)], ["a", "b"])

    def test_filters_and_limit(self):
        self.pool.write("COD", "a", "k1", "x")
        self.pool.write("COD", "b", "k2", "y")
        self.pool.write("COD", "a", "k3", "z", user_id="other")
        self.pool.access_control.grant("RES", "a", ms.Permission.NONE)
        self.assertEqual(len(self.pool.timeline(namespaces=["a"])), 1)
        self.assertEqual(len(self.pool.timeline()), 2)
        self.assertEqual(len(self.pool.timeline(agent_id="RES")), 1)
        self.assertEqual(len(self.pool.timeline(limit=1)), 1)

    def test_long_scalar_truncated(self):
        self.pool.write("COD", "ns", "k", "x" * 300)
        self.assertEqual(len(self.pool.timeline()[0]["summary"]), 100)


class CleanupTests(Base):
    def _old(self, key, strength=0.05, value=None):
        entry = self.seed(namespace="ns", key=key, value=value, strength=strength, user_id="local")
        entry.last_accessed = (datetime.now() - timedelta(days=3650)).isoformat()
        return entry

    def test_prunes_weak_entries(self):
        self._old("weak")
        self.seed(namespace="ns", key="strong", value="x", strength=0.9, user_id="local")
        result = self.pool.cleanup_stale()
        self.assertEqual(result["pruned"], 1)
        self.assertEqual(result["remaining"], 1)
        self.assertEqual(result["details"][0]["key"], "weak")

    def test_deduplicates_similar_entries(self):
        a = self.seed(namespace="ns", key="a", value="alpha beta gamma", strength=0.9, user_id="local")
        b = self.seed(namespace="ns", key="b", value="alpha beta gamma", strength=0.5, user_id="local")
        self.pool._store = {"ns/a": a, "ns/b": b}
        result = self.pool.cleanup_stale()
        self.assertEqual(len(result["details"]), 1)
        self.assertEqual(result["details"][0]["merged_into"], "a")
        self.assertNotIn("ns/b", self.pool._store)

    def test_dedup_ignores_same_key(self):
        a = self.seed(namespace="ns", key="same", value="x y", strength=0.9, user_id="local")
        b = self.seed(namespace="ns", key="same", value="x y", strength=0.9, user_id="local")
        self.pool._store = {"ns/same": a, "other": b}
        self.assertEqual(self.pool.cleanup_stale()["details"], [])

    def test_dedup_skips_missing_store_key(self):
        a = self.seed(namespace="ns", key="a", value="x y", strength=0.9, user_id="local")
        b = self.seed(namespace="ns", key="b", value="x y", strength=0.5, user_id="local")
        self.pool._store = {"only-a": a, "only-b": b}
        self.assertEqual(self.pool.cleanup_stale()["details"], [])

    def test_similarity_edge_cases(self):
        empty = ms.MemoryEntry(value=None)
        text = ms.MemoryEntry(value="a b")
        self.assertEqual(self.pool._similarity(empty, text), 0.0)
        self.assertEqual(self.pool._similarity(text, text), 1.0)

    def test_similarity_empty_token_sets(self):
        a = ms.MemoryEntry(value="x")
        b = ms.MemoryEntry(value="y")
        with mock.patch.object(ms.json, "dumps", return_value="   "):
            self.assertEqual(self.pool._similarity(a, b), 0.0)


class StatsTests(Base):
    def test_empty(self):
        stats = self.pool.stats()
        self.assertEqual(stats["total_memories"], 0)
        self.assertEqual(stats["avg_strength"], 0)

    def test_counts(self):
        self.pool.write("COD", "a", "k1", 1)
        self.pool.write("RES", "b", "k2", 2)
        stats = self.pool.stats()
        self.assertEqual(stats["total_memories"], 2)
        self.assertEqual(stats["by_namespace"], {"a": 1, "b": 1})
        self.assertEqual(stats["by_agent"], {"COD": 1, "RES": 1})
        self.assertGreater(stats["avg_strength"], 0)


class ModuleApiTests(Base):
    def test_get_shared_memory_singleton(self):
        with mock.patch.object(ms, "_pool", None):
            first = ms.get_shared_memory()
            second = ms.get_shared_memory()
        self.assertIs(first, second)

    def test_wrappers_delegate(self):
        fake = mock.Mock()
        fake.write.return_value = "entry"
        fake.search.return_value = [1]
        fake.cleanup_stale.return_value = {"pruned": 0}
        fake.get_observation.return_value = {"id": "x"}
        fake.timeline.return_value = [2]
        with mock.patch.object(ms, "get_shared_memory", return_value=fake):
            self.assertEqual(ms.share_memory("COD", "ns", "k", "v", ["t"], user_id="u"), "entry")
            self.assertEqual(ms.recall_shared("COD", "q", ["ns"], 5, user_id="u"), [1])
            self.assertEqual(ms.cleanup_stale_memories(), {"pruned": 0})
            self.assertEqual(ms.get_memory_observation("i", user_id="u"), {"id": "x"})
            self.assertEqual(ms.get_memory_timeline("COD", ["ns"], 3, False, user_id="u"), [2])
        fake.write.assert_called_once_with("COD", "ns", "k", "v", ["t"], user_id="u")
        fake.search.assert_called_once_with("q", "COD", ["ns"], 5, user_id="u")
        fake.get_observation.assert_called_once_with("i", user_id="u")
        fake.timeline.assert_called_once_with("COD", ["ns"], 3, False, user_id="u")


if __name__ == "__main__":
    unittest.main()
