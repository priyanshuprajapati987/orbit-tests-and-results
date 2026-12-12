"""Deep tests for orbit/orbit/core/multi_tier_memory.py (Loop 79/4)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import multi_tier_memory as mtm


def broken_module(name):
    return mock.patch.dict(sys.modules, {name: None})


class ExplodingEntities:
    @property
    def _entities(self):
        raise RuntimeError("entities exploded")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self._testMethodName)
        self.mem = mtm.MultiTierMemory(base_dir=str(Path(__file__).parent / ".mt_tmp" / self._testMethodName))
        self.addCleanup(mock.patch.stopall)


class CacheTests(Base):
    def test_put_get_expire_and_evict(self):
        self.mem.tier0.put("k", "v")
        self.assertEqual(self.mem.tier0.get("k"), "v")
        self.assertEqual(self.mem.tier0.get("missing"), None)
        self.mem.tier0.put("k", "v2", tier_origin=2, importance=0.9)
        self.assertEqual(self.mem.tier0.get("k"), "v2")
        self.mem.tier0.put("a", 1)
        self.mem.tier0.put("b", 2)
        self.mem.tier0._data["a"].created_at -= 1000
        self.assertEqual(self.mem.tier0.evict_expired(), 1)
        self.assertEqual(len(self.mem.tier0), 2)
        self.mem.tier0.remove("b")
        self.mem.tier0.remove("k")
        self.mem.tier0.remove("nope")
        self.assertEqual(len(self.mem.tier0), 0)
        stats = self.mem.tier0.stats()
        self.assertEqual(stats["current_entries"], 0)
        self.assertEqual(stats["expired_entries"], 0)
        self.mem.tier0.clear()

    def test_get_expired_entry_removed(self):
        self.mem.tier0.put("k", "v")
        self.mem.tier0._data["k"].created_at -= 1000
        self.assertIsNone(self.mem.tier0.get("k"))
        self.assertEqual(len(self.mem.tier0), 0)

    def test_eviction_when_full(self):
        small = mtm.L1MemoryCache(max_entries=2)
        small.put("a", 1)
        small.put("b", 2)
        small.put("c", 3)
        self.assertNotIn("a", small._data)
        self.assertEqual(len(small), 2)

    def test_stats_counts_expired(self):
        self.mem.tier0.put("a", 1)
        self.mem.tier0.put("b", 2)
        self.mem.tier0._data["a"].created_at -= 1000
        stats = self.mem.tier0.stats()
        self.assertEqual(stats["expired_entries"], 1)
        self.assertEqual(stats["active_entries"], 1)
        self.assertEqual(sorted(stats["keys"]), ["a", "b"])


class TierImportTests(Base):
    def test_tier1_cached(self):
        self.mem._tier_status[1] = True
        self.mem._tier_modules[1] = {"x": 1}
        self.assertEqual(self.mem._import_tier1(), {"x": 1})

    def test_tier1_import_success(self):
        with mock.patch.object(mtm.logger, "info") as info:
            t1 = self.mem._import_tier1()
        self.assertIn("save", t1)
        self.assertIn("search", t1)
        self.assertTrue(self.mem._tier_status[1])
        info.assert_called_once()

    def test_tier1_import_failure(self):
        with broken_module("orbit.orbit.memory"), mock.patch.object(mtm.logger, "warning") as warn:
            self.assertIsNone(self.mem._import_tier1())
        warn.assert_called_once()
        self.assertFalse(self.mem._tier_status[1])

    def test_tier2_cached(self):
        self.mem._tier_status[2] = True
        self.mem._tier_modules[2] = {"x": 1}
        self.assertEqual(self.mem._import_tier2(), {"x": 1})

    def test_tier2_all_subsystems_fail(self):
        with broken_module("orbit.orbit.core.memory_store"), \
                broken_module("orbit.orbit.core.memory_upgrade"), \
                broken_module("orbit.orbit.core.hybrid_memory"), \
                mock.patch.object(mtm.logger, "warning") as warn:
            self.assertIsNone(self.mem._import_tier2())
        self.assertEqual(warn.call_count, 3)
        self.assertFalse(self.mem._tier_status[2])

    def test_tier2_partial_subsystems(self):
        with broken_module("orbit.orbit.core.memory_store"), \
                mock.patch.object(mtm.logger, "info") as info:
            modules = self.mem._import_tier2()
        self.assertNotIn("shared_pool", modules)
        self.assertIn("hybrid", modules)
        info.assert_called_once()

    def test_tier3_cached(self):
        self.mem._tier_status[3] = True
        self.mem._tier_modules[3] = {"x": 1}
        self.assertEqual(self.mem._import_tier3(), {"x": 1})

    def test_tier3_all_subsystems_fail(self):
        with broken_module("orbit.orbit.core.memory_graph"), \
                broken_module("orbit.orbit.core.memory_consolidation"), \
                broken_module("orbit.orbit.core.procedural_memory"), \
                mock.patch.object(mtm.logger, "warning") as warn:
            self.assertIsNone(self.mem._import_tier3())
        self.assertEqual(warn.call_count, 3)
        self.assertFalse(self.mem._tier_status[3])

    def test_tier3_partial_subsystems(self):
        with broken_module("orbit.orbit.core.procedural_memory"), \
                mock.patch.object(mtm.logger, "info") as info:
            modules = self.mem._import_tier3()
        self.assertNotIn("procedural", modules)
        self.assertIn("graph", modules)
        info.assert_called_once()


class StoreTests(Base):
    def test_assigns_tier_from_importance(self):
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value=None)
        self.assertEqual(self.mem.store("k", "v", importance=0.9), 1)
        self.assertEqual(self.mem.store("k2", "v", importance=0.5), 2)
        self.assertEqual(self.mem.store("k3", "v", importance=0.1), 3)

    def test_explicit_tier_and_cache(self):
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value=None)
        self.assertEqual(self.mem.store("k", "v", tier=0), 0)
        self.assertEqual(self.mem.tier0.get("k"), "v")

    def test_tier1_write_error_logged(self):
        save = mock.Mock(side_effect=RuntimeError("boom"))
        self.mem._import_tier1 = mock.Mock(return_value={"save": save})
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value=None)
        with mock.patch.object(mtm.logger, "warning") as warn:
            self.mem.store("k", "v", tier=1, source="agent", metadata={"m": 1})
        warn.assert_called_once()
        save.assert_called_once_with("v", "agent", context=str({"m": 1}))

    def test_tier2_pool_write_and_error(self):
        pool = mock.Mock()
        pool.write.side_effect = RuntimeError("pool")
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value={"shared_pool": pool})
        self.mem._import_tier3 = mock.Mock(return_value=None)
        with mock.patch.object(mtm.logger, "warning") as warn:
            self.mem.store("k", "v", tier=2, metadata={"m": 1})
        warn.assert_called_once()
        pool.write.assert_called_once_with("user", "global", "k", {"value": "v", "importance": 0.5, "m": 1})

    def test_tier2_without_pool_skips(self):
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value={})
        self.mem._import_tier3 = mock.Mock(return_value=None)
        self.assertEqual(self.mem.store("k", "v", tier=2), 2)

    def test_tier3_graph_ingest_and_error(self):
        graph = mock.Mock()
        graph.ingest_text.side_effect = RuntimeError("graph")
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph})
        with mock.patch.object(mtm.logger, "warning") as warn:
            self.mem.store("k", "hello", tier=3, metadata={"type": "chat"})
        warn.assert_called_once()
        graph.ingest_text.assert_called_once_with("hello", source="chat")

    def test_tier3_skips_non_string_value(self):
        graph = mock.Mock()
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph})
        self.mem.store("k", {"data": 1}, tier=3)
        graph.ingest_text.assert_not_called()


class RetrieveTests(Base):
    def test_cache_hit(self):
        self.mem.tier0.put("k", "cached")
        self.assertEqual(self.mem.retrieve("k"), ("cached", 0))

    def test_no_cascade(self):
        self.assertEqual(self.mem.retrieve("missing", cascade=False), (None, -1))

    def test_cascade_finds_tier2_and_promotes_to_cache(self):
        self.mem._retrieve_from_tier = mock.Mock(return_value="found")
        self.assertEqual(self.mem.retrieve("k", tiers=[2]), ("found", 2))
        self.assertEqual(self.mem.tier0.get("k"), "found")

    def test_cascade_miss(self):
        self.mem._retrieve_from_tier = mock.Mock(return_value=None)
        self.assertEqual(self.mem.retrieve("k"), (None, -1))

    def test_tier1_result_shapes(self):
        self.mem._import_tier1 = mock.Mock(return_value={"search": mock.Mock(return_value=["plain"])})
        self.assertEqual(self.mem._retrieve_from_tier(1, "k"), "plain")
        self.mem._import_tier1 = mock.Mock(return_value={"search": mock.Mock(return_value=[{"value": "v"}])})
        self.assertEqual(self.mem._retrieve_from_tier(1, "k"), "v")
        self.mem._import_tier1 = mock.Mock(return_value={"search": mock.Mock(return_value=[{"x": 1}])})
        self.assertEqual(self.mem._retrieve_from_tier(1, "k"), "{'x': 1}")

    def test_tier1_empty_and_error(self):
        self.mem._import_tier1 = mock.Mock(return_value={"search": mock.Mock(return_value=[])})
        self.assertIsNone(self.mem._retrieve_from_tier(1, "k"))
        self.mem._import_tier1 = mock.Mock(return_value={"search": mock.Mock(side_effect=RuntimeError("x"))})
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertIsNone(self.mem._retrieve_from_tier(1, "k"))
        exc.assert_called_once()

    def test_tier2_result_and_errors(self):
        pool = mock.Mock()
        pool.search.return_value = [{"value": "pooled"}]
        self.mem._import_tier2 = mock.Mock(return_value={"shared_pool": pool})
        self.assertEqual(self.mem._retrieve_from_tier(2, "k"), "pooled")

        pool.search.return_value = [{"other": 1}]
        self.assertEqual(self.mem._retrieve_from_tier(2, "k"), "{'other': 1}")

        pool.search.return_value = []
        self.assertIsNone(self.mem._retrieve_from_tier(2, "k"))

        pool.search.side_effect = RuntimeError("bad")
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertIsNone(self.mem._retrieve_from_tier(2, "k"))
        exc.assert_called_once()

    def test_tier2_without_pool(self):
        self.mem._import_tier2 = mock.Mock(return_value={})
        self.assertIsNone(self.mem._retrieve_from_tier(2, "k"))

    def test_tier3_matches_entity_name(self):
        graph = SimpleNamespace(_entities={"python": SimpleNamespace(name="Python")})
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph})
        self.assertEqual(self.mem._retrieve_from_tier(3, "PYTH"), "Python")
        self.assertIsNone(self.mem._retrieve_from_tier(3, "zzz"))

    def test_tier3_error_and_no_graph(self):
        self.mem._import_tier3 = mock.Mock(return_value={"graph": ExplodingEntities()})
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertIsNone(self.mem._retrieve_from_tier(3, "k"))
        exc.assert_called_once()
        self.mem._import_tier3 = mock.Mock(return_value={})
        self.assertIsNone(self.mem._retrieve_from_tier(3, "k"))

    def test_unknown_tier(self):
        self.assertIsNone(self.mem._retrieve_from_tier(9, "k"))


class SearchTests(Base):
    def test_tier1_results_and_error(self):
        search = mock.Mock(return_value=["a", "b", "c"])
        self.mem._import_tier1 = mock.Mock(return_value={"search": search})
        results = self.mem.search("q", tiers=[1], limit=2)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["score"], 0.8)

        self.mem._import_tier1 = mock.Mock(return_value={"search": mock.Mock(side_effect=RuntimeError("x"))})
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertEqual(self.mem.search("q", tiers=[1]), [])
        exc.assert_called_once()

    def test_tier2_hybrid_and_pool(self):
        hy = mock.Mock()
        hy.search.return_value = [{"id": "h"}]
        pool = mock.Mock()
        pool.search.return_value = [{"id": "p"}]
        self.mem._import_tier2 = mock.Mock(return_value={"hybrid": hy, "shared_pool": pool})
        results = self.mem.search("q", tiers=[2])
        self.assertEqual([r["score"] for r in results], [0.6, 0.5])

    def test_tier2_hybrid_non_list(self):
        hy = mock.Mock()
        hy.search.return_value = "oops"
        pool = mock.Mock()
        pool.search.return_value = "nope"
        self.mem._import_tier2 = mock.Mock(return_value={"hybrid": hy, "shared_pool": pool})
        self.assertEqual(self.mem.search("q", tiers=[2]), [])

    def test_tier2_errors(self):
        hy = mock.Mock()
        hy.search.side_effect = RuntimeError("hy")
        pool = mock.Mock()
        pool.search.side_effect = RuntimeError("pool")
        self.mem._import_tier2 = mock.Mock(return_value={"hybrid": hy, "shared_pool": pool})
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertEqual(self.mem.search("q", tiers=[2]), [])
        self.assertEqual(exc.call_count, 2)

    def test_tier3_graph_and_consolidation(self):
        graph = SimpleNamespace(
            _entities={
                "python": SimpleNamespace(name="Python"),
                "java": SimpleNamespace(name="Java"),
            }
        )
        cons = mock.Mock()
        cons.search_facts.return_value = [{"fact": "f"}]
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph, "consolidation": cons})
        results = self.mem.search("py", tiers=[3])
        self.assertEqual(results[0]["score"], 0.3)
        self.assertEqual(results[0]["key"], "python")

    def test_tier3_errors(self):
        cons = mock.Mock()
        cons.search_facts.side_effect = RuntimeError("c")
        self.mem._import_tier3 = mock.Mock(return_value={"graph": ExplodingEntities(), "consolidation": cons})
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertEqual(self.mem.search("q", tiers=[3]), [])
        self.assertEqual(exc.call_count, 2)

    def test_tier3_consolidation_non_list(self):
        cons = mock.Mock()
        cons.search_facts.return_value = {}
        self.mem._import_tier3 = mock.Mock(return_value={"consolidation": cons})
        self.assertEqual(self.mem.search("q", tiers=[3]), [])

    def test_tier0_search(self):
        self.mem.tier0.put("k1", "hello world")
        self.mem.tier0.put("k2", "unrelated")
        results = self.mem.search("hello", tiers=[0])
        self.assertEqual(results, [{"tier": 0, "key": "k1", "value": "hello world", "score": 1.0}])

    def test_default_tier_order_and_limit(self):
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value=None)
        self.assertEqual(self.mem.search("q"), [])

    def test_results_sorted_and_limited(self):
        search = mock.Mock(return_value=["x"])
        self.mem._import_tier1 = mock.Mock(return_value={"search": search})
        self.mem.tier0.put("k", "x")
        results = self.mem.search("x", limit=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["tier"], 0)


class LifecycleTests(Base):
    def test_promote_missing(self):
        self.mem._retrieve_from_tier = mock.Mock(return_value=None)
        self.assertFalse(self.mem.promote("k"))

    def test_promote_from_cache_returns_false(self):
        self.mem.tier0.put("k", "v")
        self.assertFalse(self.mem.promote("k"))

    def test_promote_from_tier2(self):
        self.mem._retrieve_from_tier = mock.Mock(return_value="v")
        self.assertTrue(self.mem.promote("k"))
        self.assertEqual(self.mem.tier0.get("k"), "v")

    def test_demote_missing(self):
        self.assertFalse(self.mem.demote("k"))

    def test_demote_removes_from_cache(self):
        self.mem.tier0.put("k", "v")
        self.assertTrue(self.mem.demote("k"))
        self.assertIsNone(self.mem.tier0.get("k"))

    def test_consolidate_success(self):
        cons = mock.Mock()
        cons.consolidate.return_value = {"merged": 1}
        graph = SimpleNamespace(_entities={"a": 1})
        self.mem._import_tier3 = mock.Mock(return_value={"consolidation": cons, "graph": graph})
        self.mem.tier0.put("k", "v")
        self.mem.tier0._data["k"].created_at -= 1000
        result = self.mem.consolidate()
        self.assertEqual(result["consolidation"], {"merged": 1})
        self.assertEqual(result["graph"], {"entities_before": 1})
        self.assertEqual(result["tier0_evicted"], 1)

    def test_consolidate_errors_captured(self):
        cons = mock.Mock()
        cons.consolidate.side_effect = RuntimeError("cons")
        self.mem._import_tier3 = mock.Mock(return_value={"consolidation": cons, "graph": ExplodingEntities()})
        result = self.mem.consolidate()
        self.assertEqual(result["consolidation"], {"error": "cons"})
        self.assertEqual(result["graph"], {"error": "entities exploded"})

    def test_consolidate_tier3_unavailable(self):
        self.mem._import_tier3 = mock.Mock(return_value=None)
        self.assertEqual(self.mem.consolidate(), {"tier0_evicted": 0})

    def test_consolidate_graph_without_entities(self):
        self.mem._import_tier3 = mock.Mock(return_value={"graph": object()})
        self.assertEqual(self.mem.consolidate()["graph"], {"entities_before": 0})


class StatsTests(Base):
    def test_all_tiers_unavailable(self):
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value=None)
        self.mem._import_tier3 = mock.Mock(return_value=None)
        stats = self.mem.stats()
        self.assertEqual(stats["tier1"]["approximate_entries"], 0)
        self.assertEqual(stats["tier2"]["subsystems"], {})
        self.assertEqual(stats["tier3"]["subsystems"], {})
        self.assertFalse(stats["tier2"]["loaded"])
        self.assertEqual(stats["tier_configs"]["0"]["max_entries"], 200)

    def test_populated_stats(self):
        t1 = {"get_recent": mock.Mock(return_value=[1, 2, 3])}
        hy = mock.Mock()
        hy.get_stats.return_value = {"total_entries": 4}
        pool = mock.Mock()
        pool.stats.return_value = {"total_entries": 5}
        cat = mock.Mock()
        cat.get_all.return_value = [1, 2]
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        self.mem._import_tier2 = mock.Mock(return_value={"hybrid": hy, "shared_pool": pool, "categorized": cat})
        graph = mock.Mock()
        graph.get_stats.return_value = {"total_entities": 6}
        cons = mock.Mock()
        cons.get_stats.return_value = {"total_facts": 7}
        proc = mock.Mock()
        proc.get_statistics.return_value = {"total_procedures": 8}
        proc._procedures = [1, 2, 3]
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph, "consolidation": cons, "procedural": proc})
        stats = self.mem.stats()
        self.assertEqual(stats["tier1"]["approximate_entries"], 3)
        self.assertEqual(stats["tier2"]["subsystems"], {"hybrid": 4, "shared_pool": 5, "categorized": 2})
        self.assertEqual(stats["tier3"]["subsystems"], {"graph": 6, "consolidation": 7, "procedural": 8})

    def test_stats_fallbacks(self):
        t1 = {"get_recent": mock.Mock(return_value=[1])}
        hy = mock.Mock()
        hy.get_stats.return_value = {"count": 2}
        pool = mock.Mock()
        pool.stats.return_value = {}
        cat = SimpleNamespace(get_all=lambda: [1])
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        self.mem._import_tier2 = mock.Mock(return_value={"hybrid": hy, "shared_pool": pool, "categorized": cat})
        graph = mock.Mock()
        graph.get_stats.return_value = {"entities": 3}
        cons = mock.Mock()
        cons.get_stats.return_value = {"total": 4}
        proc = SimpleNamespace(_procedures=[1, 2])
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph, "consolidation": cons, "procedural": proc})
        stats = self.mem.stats()
        self.assertEqual(stats["tier2"]["subsystems"], {"hybrid": 2, "shared_pool": 0, "categorized": 1})
        self.assertEqual(stats["tier3"]["subsystems"], {"graph": 3, "consolidation": 4, "procedural": 2})

    def test_each_subsystem_error_is_logged(self):
        t1 = {"get_recent": mock.Mock(side_effect=RuntimeError("t1"))}
        hy = mock.Mock()
        hy.get_stats.side_effect = RuntimeError("hy")
        pool = mock.Mock()
        pool.stats.side_effect = RuntimeError("pool")
        cat = mock.Mock()
        cat.get_all.side_effect = RuntimeError("cat")
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        self.mem._import_tier2 = mock.Mock(return_value={"hybrid": hy, "shared_pool": pool, "categorized": cat})
        graph = mock.Mock()
        graph.get_stats.side_effect = RuntimeError("g")
        cons = mock.Mock()
        cons.get_stats.side_effect = RuntimeError("c")
        proc = mock.Mock()
        proc.get_statistics.side_effect = RuntimeError("p")
        proc._procedures = []
        self.mem._import_tier3 = mock.Mock(return_value={"graph": graph, "consolidation": cons, "procedural": proc})
        with mock.patch.object(mtm.logger, "exception") as exc:
            stats = self.mem.stats()
        self.assertEqual(exc.call_count, 7)
        self.assertEqual(stats["tier2"]["subsystems"], {})
        self.assertEqual(stats["tier3"]["subsystems"], {})

    def test_subsystems_without_expected_methods(self):
        cat = SimpleNamespace()
        proc = SimpleNamespace()
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.mem._import_tier2 = mock.Mock(return_value={"categorized": cat})
        self.mem._import_tier3 = mock.Mock(return_value={"procedural": proc})
        stats = self.mem.stats()
        self.assertEqual(stats["tier2"]["subsystems"], {"categorized": 0})
        self.assertEqual(stats["tier3"]["subsystems"], {"procedural": 0})


class PromptAndResetTests(Base):
    def test_route_prompt_adds_context(self):
        t1 = {"get_context": mock.Mock(return_value="x" * 60)}
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        prompt, added = self.mem.route_prompt("chat", "hello")
        self.assertTrue(added)
        self.assertIn("[Memory Context]", prompt)

    def test_route_prompt_short_context(self):
        t1 = {"get_context": mock.Mock(return_value="tiny")}
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        self.assertEqual(self.mem.route_prompt("chat", "hello"), ("hello", False))

    def test_route_prompt_empty_context(self):
        t1 = {"get_context": mock.Mock(return_value="")}
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        self.assertEqual(self.mem.route_prompt("chat", "hello"), ("hello", False))

    def test_route_prompt_error_logged(self):
        t1 = {"get_context": mock.Mock(side_effect=RuntimeError("ctx"))}
        self.mem._import_tier1 = mock.Mock(return_value=t1)
        with mock.patch.object(mtm.logger, "exception") as exc:
            self.assertEqual(self.mem.route_prompt("chat", "hello"), ("hello", False))
        exc.assert_called_once()

    def test_route_prompt_tier1_unavailable(self):
        self.mem._import_tier1 = mock.Mock(return_value=None)
        self.assertEqual(self.mem.route_prompt("chat", "hi"), ("hi", False))

    def test_get_tier_names(self):
        self.assertEqual(self.mem.get_tier_names()[0], "L1 Cache")

    def test_reset_all(self):
        self.mem.tier0.put("k", "v")
        self.mem._tier_status[1] = True
        self.mem._tier_modules[1] = {"x": 1}
        self.mem.reset()
        self.assertEqual(len(self.mem.tier0), 0)
        self.assertEqual(self.mem._tier_modules, {0: None})
        self.assertFalse(self.mem._tier_status[1])

    def test_reset_tier0_only(self):
        self.mem.tier0.put("k", "v")
        self.mem._tier_status[1] = True
        self.mem.reset(tier=0)
        self.assertEqual(len(self.mem.tier0), 0)
        self.assertTrue(self.mem._tier_status[1])

    def test_reset_other_tier_keeps_cache(self):
        self.mem.tier0.put("k", "v")
        self.mem.reset(tier=1)
        self.assertEqual(len(self.mem.tier0), 1)


class SingletonTests(unittest.TestCase):
    def test_get_multi_tier_memory_caches(self):
        with mock.patch.object(mtm, "_instance", None), \
                mock.patch.object(mtm, "MultiTierMemory", return_value="sentinel") as ctor:
            self.assertEqual(mtm.get_multi_tier_memory(), "sentinel")
            self.assertEqual(mtm.get_multi_tier_memory(), "sentinel")
        ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
