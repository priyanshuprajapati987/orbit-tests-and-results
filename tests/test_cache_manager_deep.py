"""Deep tests for orbit/orbit/core/cache_manager.py (Loop 70)."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import cache_manager as cm


def _manager(tmp_path, **kwargs):
    return cm.CacheManager(storage_file=str(tmp_path / "cache.json"), **kwargs)


class LoadSaveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_empty_init(self):
        manager = _manager(self.tmp)
        self.assertEqual(len(manager.cache), 0)
        self.assertEqual(manager.stats["hits"], 0)
        self.assertTrue(Path(manager.storage_file).parent.exists())

    def test_creates_missing_storage_dir(self):
        target = self.tmp / "nested" / "dir" / "cache.json"
        manager = cm.CacheManager(storage_file=str(target))
        self.assertTrue(target.parent.exists())
        self.assertEqual(manager.cache, {})

    def test_load_existing_state(self):
        path = self.tmp / "cache.json"
        path.write_text(
            json.dumps(
                {
                    "cache": {"ns:key": "value"},
                    "ttls": {"ns:key": time.time() + 100},
                    "stats": {"hits": 5, "misses": 2, "evictions": 1, "size": 1},
                }
            ),
            encoding="utf-8",
        )
        manager = _manager(self.tmp)
        self.assertEqual(manager.get("ns", "key"), "value")
        self.assertEqual(manager.stats["hits"], 6)

    def test_load_corrupt_logs_error(self):
        (self.tmp / "cache.json").write_text("broken", encoding="utf-8")
        with mock.patch.object(cm.logger, "error") as err:
            manager = _manager(self.tmp)
        err.assert_called_once()
        self.assertEqual(len(manager.cache), 0)

    def test_save_error_logs(self):
        manager = _manager(self.tmp)
        manager.set("ns", "k", "v")
        with mock.patch("builtins.open", side_effect=OSError("disk")):
            with mock.patch.object(cm.logger, "error") as err:
                manager._save_cache()
        err.assert_called_once()

    def test_persisted_across_instances(self):
        manager = _manager(self.tmp)
        manager.set("ns", "k", "v")
        reloaded = _manager(self.tmp)
        self.assertEqual(reloaded.get("ns", "k"), "v")


class BasicOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.manager = _manager(self.tmp)

    def test_get_without_ttl_entry_is_hit(self):
        self.manager.cache["ns:no-ttl"] = "v"
        self.assertEqual(self.manager.get("ns", "no-ttl"), "v")
        self.assertEqual(self.manager.stats["hits"], 1)

    def test_set_and_get(self):
        self.manager.set("ns", "k", {"a": 1})
        self.assertEqual(self.manager.get("ns", "k"), {"a": 1})
        self.assertEqual(self.manager.stats["hits"], 1)

    def test_get_missing_is_miss(self):
        self.assertIsNone(self.manager.get("ns", "missing"))
        self.assertEqual(self.manager.stats["misses"], 1)

    def test_get_expired_returns_none_and_deletes(self):
        self.manager.set("ns", "k", "v", ttl=1)
        self.manager.ttls["ns:k"] = time.time() - 5
        self.assertIsNone(self.manager.get("ns", "k"))
        self.assertNotIn("ns:k", self.manager.cache)
        self.assertNotIn("ns:k", self.manager.ttls)

    def test_get_moves_entry_to_end(self):
        self.manager.set("ns", "a", 1)
        self.manager.set("ns", "b", 2)
        self.manager.get("ns", "a")
        self.assertEqual(list(self.manager.cache.keys())[-1], "ns:a")

    def test_set_default_ttl(self):
        manager = _manager(self.tmp, default_ttl=42)
        manager.set("ns", "k", "v")
        self.assertAlmostEqual(manager.ttls["ns:k"] - time.time(), 42, delta=2)

    def test_set_custom_ttl(self):
        self.manager.set("ns", "k", "v", ttl=7)
        self.assertAlmostEqual(self.manager.ttls["ns:k"] - time.time(), 7, delta=2)

    def test_set_evicts_at_max_size(self):
        manager = _manager(self.tmp, max_size=2)
        manager.set("ns", "a", 1)
        manager.set("ns", "b", 2)
        manager.set("ns", "c", 3)
        self.assertEqual(len(manager.cache), 2)
        self.assertNotIn("ns:a", manager.cache)
        self.assertGreaterEqual(manager.stats["evictions"], 1)

    def test_delete_existing(self):
        self.manager.set("ns", "k", "v")
        self.assertTrue(self.manager.delete("ns", "k"))
        self.assertNotIn("ns:k", self.manager.cache)
        self.assertNotIn("ns:k", self.manager.ttls)

    def test_delete_missing(self):
        self.assertFalse(self.manager.delete("ns", "ghost"))

    def test_evict_noop_on_empty(self):
        self.manager._evict()
        self.assertEqual(self.manager.stats["evictions"], 0)

    def test_exists(self):
        self.assertFalse(self.manager.exists("ns", "k"))
        self.manager.set("ns", "k", "v")
        self.assertTrue(self.manager.exists("ns", "k"))

    def test_exists_expired(self):
        self.manager.set("ns", "k", "v")
        self.manager.ttls["ns:k"] = time.time() - 1
        self.assertFalse(self.manager.exists("ns", "k"))
        self.assertNotIn("ns:k", self.manager.cache)


class BulkOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.manager = _manager(self.tmp)

    def test_get_or_set_caches_factory_result(self):
        factory = mock.Mock(return_value="computed")
        self.assertEqual(self.manager.get_or_set("ns", "k", factory), "computed")
        self.assertEqual(self.manager.get_or_set("ns", "k", factory), "computed")
        factory.assert_called_once()

    def test_get_many(self):
        self.manager.set("ns", "a", 1)
        self.manager.set("ns", "b", 2)
        self.assertEqual(self.manager.get_many("ns", ["a", "b", "ghost"]), {"a": 1, "b": 2})

    def test_set_many(self):
        self.manager.set_many("ns", {"a": 1, "b": 2}, ttl=30)
        self.assertEqual(self.manager.get("ns", "a"), 1)
        self.assertEqual(self.manager.get("ns", "b"), 2)

    def test_clear_namespace_only(self):
        self.manager.set("one", "k", 1)
        self.manager.set("two", "k", 2)
        self.manager.clear("one")
        self.assertNotIn("one:k", self.manager.cache)
        self.assertIn("two:k", self.manager.cache)
        self.assertEqual(self.manager.stats["size"], 1)

    def test_clear_everything(self):
        self.manager.set("one", "k", 1)
        self.manager.set("two", "k", 2)
        self.manager.clear()
        self.assertEqual(self.manager.cache, {})
        self.assertEqual(self.manager.ttls, {})

    def test_cleanup_expired(self):
        self.manager.set("ns", "fresh", 1)
        self.manager.set("ns", "stale", 2)
        self.manager.ttls["ns:stale"] = time.time() - 1
        self.manager.cleanup_expired()
        self.assertNotIn("ns:stale", self.manager.cache)
        self.assertNotIn("ns:stale", self.manager.ttls)
        self.assertIn("ns:fresh", self.manager.cache)

    def test_cleanup_expired_ttl_without_cache_entry(self):
        self.manager.ttls["ns:orphan"] = time.time() - 1
        self.manager.cleanup_expired()
        self.assertNotIn("ns:orphan", self.manager.ttls)

    def test_get_stats_empty(self):
        stats = self.manager.get_stats()
        self.assertEqual(stats["size"], 0)
        self.assertEqual(stats["hit_rate"], 0)
        self.assertEqual(stats["total_requests"], 0)
        self.assertIn("max_size", stats)

    def test_get_stats_populated(self):
        self.manager.set("ns", "a", 1)
        self.manager.get("ns", "a")
        self.manager.get("ns", "ghost")
        stats = self.manager.get_stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)
        self.assertEqual(stats["hit_rate"], 50.0)
        self.assertEqual(stats["total_requests"], 2)

    def test_get_namespaces(self):
        self.manager.set("alpha", "k", 1)
        self.manager.set("alpha", "k2", 2)
        self.manager.set("beta", "k", 3)
        self.manager.cache["loose-key"] = 4
        namespaces = self.manager.get_namespaces()
        self.assertEqual(namespaces["alpha"], 2)
        self.assertEqual(namespaces["beta"], 1)
        self.assertEqual(namespaces["default"], 1)


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self._saved = cm._cache_manager
        self.manager = cm.CacheManager(storage_file=str(Path(tempfile.mkdtemp()) / "cache.json"))
        cm._cache_manager = self.manager
        self.addCleanup(setattr, cm, "_cache_manager", self._saved)

    def test_wrappers(self):
        cm.set("ns", "k", "v")
        self.assertEqual(cm.get("ns", "k"), "v")
        self.assertTrue(cm.delete("ns", "k"))
        self.assertEqual(cm.get_or_set("ns", "computed", lambda: 7), 7)
        self.assertIn("hit_rate", cm.get_stats())

    def test_singleton_created_once(self):
        cm._cache_manager = None
        sentinel = object()
        with mock.patch.object(cm, "CacheManager", return_value=sentinel) as ctor:
            self.assertIs(cm.get_cache_manager(), sentinel)
            self.assertIs(cm.get_cache_manager(), sentinel)
        ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
