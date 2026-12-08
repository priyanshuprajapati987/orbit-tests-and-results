"""Deep tests for orbit/orbit/core/semantic_cache.py (Loop 70)."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import semantic_cache as sc


def _cache(tmp_path, **kwargs):
    return sc.SemanticCache(storage_file=str(tmp_path / "semantic.json"), **kwargs)


class HelperTests(unittest.TestCase):
    def test_tokenize(self):
        self.assertEqual(sc._tokenize("Hello, World!"), ["hello", "world"])

    def test_shingles_short_input(self):
        self.assertEqual(sc._shingles(["only"]), {"only"})

    def test_shingles_empty_input(self):
        self.assertEqual(sc._shingles([]), set())

    def test_shingles_full(self):
        self.assertEqual(sc._shingles(["a", "b", "c"]), {"a b c"})

    def test_shingles_multiple_windows(self):
        self.assertEqual(sc._shingles(["a", "b", "c", "d"]), {"a b c", "b c d"})

    def test_jaccard_both_empty(self):
        self.assertEqual(sc._jaccard(set(), set()), 1.0)

    def test_jaccard_one_empty(self):
        self.assertEqual(sc._jaccard(set(), {"a"}), 0.0)
        self.assertEqual(sc._jaccard({"a"}, set()), 0.0)

    def test_jaccard_overlap(self):
        self.assertAlmostEqual(sc._jaccard({"a", "b"}, {"b", "c"}), 1 / 3)

    def test_fingerprint_is_stable_and_short(self):
        first = sc._fingerprint("Hello World")
        second = sc._fingerprint("world hello")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 16)

    def test_cache_entry_defaults(self):
        entry = sc.CacheEntry(query="q", response="r", query_tokens=["q"], query_shingles=["q"])
        self.assertEqual(entry.hit_count, 0)
        self.assertEqual(entry.last_hit_at, 0.0)
        self.assertGreater(entry.created_at, 0)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_missing_file_is_noop(self):
        cache = _cache(self.tmp)
        self.assertEqual(cache._entries, [])
        self.assertEqual(cache._stats["hits"], 0)

    def test_load_existing_entries_and_index(self):
        cache = _cache(self.tmp)
        cache.store("what is orbit", "an agent platform")
        reloaded = _cache(self.tmp)
        self.assertEqual(len(reloaded._entries), 1)
        self.assertEqual(reloaded._entries[0].query, "what is orbit")
        self.assertIn("orbit", reloaded._index)

    def test_load_corrupt_file_warns(self):
        path = self.tmp / "semantic.json"
        path.write_text("not-json", encoding="utf-8")
        with mock.patch.object(sc.logger, "warning") as warn:
            cache = _cache(self.tmp)
        warn.assert_called_once()
        self.assertEqual(cache._entries, [])

    def test_save_error_warns(self):
        cache = _cache(self.tmp)
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")):
            with mock.patch.object(sc.logger, "warning") as warn:
                cache._save()
        warn.assert_called_once()

    def test_load_ignores_unknown_fields(self):
        path = self.tmp / "semantic.json"
        payload = {
            "entries": [
                {
                    "query": "q",
                    "response": "r",
                    "query_tokens": ["q"],
                    "query_shingles": ["q"],
                    "unexpected": "ignored",
                }
            ],
            "stats": {"hits": 3, "misses": 1, "evictions": 0, "stores": 1},
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        cache = _cache(self.tmp)
        self.assertEqual(cache._stats["hits"], 3)
        self.assertEqual(len(cache._entries), 1)


class LookupStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cache = _cache(self.tmp, similarity_threshold=0.75)

    def test_lookup_no_candidates_is_miss(self):
        self.assertIsNone(self.cache.lookup("nothing cached here"))
        self.assertEqual(self.cache._stats["misses"], 1)

    def test_lookup_exact_hit(self):
        entry = self.cache.store("what is orbit", "agent platform", provider="groq")
        hit = self.cache.lookup("what is orbit")
        self.assertIs(hit, entry)
        self.assertEqual(entry.hit_count, 1)
        self.assertGreater(entry.last_hit_at, 0)
        self.assertEqual(self.cache._stats["hits"], 1)

    def test_lookup_below_threshold_is_miss(self):
        self.cache.store("alpha beta gamma delta", "r")
        self.assertIsNone(self.cache.lookup("alpha beta gamma zeta"))
        self.assertEqual(self.cache._stats["misses"], 1)

    def test_lookup_skips_out_of_range_index(self):
        self.cache._index["ghost"].append(99)
        self.assertIsNone(self.cache.lookup("ghost"))
        self.assertEqual(self.cache._stats["misses"], 1)

    def test_lookup_evicts_expired_entries(self):
        entry = self.cache.store("stale query", "old")
        entry.created_at = time.time() - 10_000
        self.assertIsNone(self.cache.lookup("stale query"))
        self.assertEqual(self.cache._entries, [])
        self.assertGreaterEqual(self.cache._stats["evictions"], 1)

    def test_store_metadata(self):
        entry = self.cache.store(
            "hello there world", "resp", provider="gemini", model="flash", latency_ms=12.5, tokens=42
        )
        self.assertEqual(entry.provider, "gemini")
        self.assertEqual(entry.model, "flash")
        self.assertEqual(entry.avg_latency_ms, 12.5)
        self.assertEqual(entry.total_tokens, 42)
        self.assertIn("hello there world", entry.query)

    def test_store_evicts_oldest_at_capacity(self):
        cache = _cache(self.tmp, max_entries=2)
        cache.store("first query here", "1")
        cache.store("second query here", "2")
        cache.store("third query here", "3")
        self.assertEqual(len(cache._entries), 2)
        self.assertEqual(cache._entries[0].response, "2")
        self.assertEqual(cache._stats["evictions"], 1)

    def test_store_evicts_expired_before_pop(self):
        cache = _cache(self.tmp, max_entries=1)
        stale = cache.store("stale one here", "old")
        stale.created_at = time.time() - 10_000
        cache.store("fresh one here", "new")
        self.assertEqual(len(cache._entries), 1)
        self.assertEqual(cache._entries[0].response, "new")
        self.assertGreaterEqual(cache._stats["evictions"], 1)

    def test_invalidate_hit(self):
        self.cache.store("delete me now", "r")
        self.assertTrue(self.cache.invalidate("delete me now"))
        self.assertEqual(self.cache._entries, [])

    def test_invalidate_miss(self):
        self.assertFalse(self.cache.invalidate("never stored"))

    def test_clear_returns_count(self):
        self.cache.store("one two three", "1")
        self.cache.store("four five six", "2")
        self.assertEqual(self.cache.clear(), 2)
        self.assertEqual(self.cache._entries, [])
        self.assertEqual(self.cache._index, {})

    def test_get_stats_without_requests(self):
        stats = self.cache.get_stats()
        self.assertEqual(stats["hit_rate"], 0)
        self.assertEqual(stats["threshold"], 0.75)
        self.assertEqual(stats["ttl_seconds"], 3600)

    def test_get_stats_with_requests(self):
        self.cache.store("stats query here", "r")
        self.cache.lookup("stats query here")
        self.cache.lookup("never ever stored")
        stats = self.cache.get_stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)
        self.assertEqual(stats["hit_rate"], 0.5)
        self.assertEqual(stats["total_entries"], 1)

    def test_get_top_queries_filters_zero_hits(self):
        hot = self.cache.store("hot query here", "r")
        self.cache.store("cold query here", "r")
        hot.hit_count = 4
        top = self.cache.get_top_queries()
        self.assertEqual(len(top), 1)
        self.assertEqual(top[0]["query"], "hot query here")
        self.assertEqual(top[0]["hits"], 4)

    def test_get_top_queries_limit(self):
        for i in range(3):
            entry = self.cache.store(f"query number {i}", "r")
            entry.hit_count = i + 1
        self.assertEqual(len(self.cache.get_top_queries(limit=2)), 2)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = sc._cache
        sc._cache = None
        self.addCleanup(setattr, sc, "_cache", self._saved)

    def test_get_semantic_cache_singleton(self):
        with mock.patch.object(sc, "SemanticCache") as ctor:
            first = sc.get_semantic_cache(similarity_threshold=0.5)
            second = sc.get_semantic_cache()
        ctor.assert_called_once_with(similarity_threshold=0.5)
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
