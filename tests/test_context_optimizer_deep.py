"""Deep tests for orbit/orbit/core/context_optimizer.py (Loop 62/4)."""

import unittest
from unittest import mock

from orbit.orbit.core import context_optimizer as co


class StatsModelTests(unittest.TestCase):
    def test_defaults(self):
        stats = co.ContextStats()
        self.assertEqual(stats.original_tokens, 0)
        self.assertEqual(stats.optimized_tokens, 0)
        self.assertEqual(stats.duplicates_removed, 0)
        self.assertEqual(stats.turns_compressed, 0)
        self.assertEqual(stats.memories_filtered, 0)
        self.assertEqual(stats.provider, "default")
        self.assertEqual(stats.limit, 8000)


class EstimateTests(unittest.TestCase):
    def test_minimum_one(self):
        opt = co.ContextOptimizer()
        self.assertEqual(opt._estimate_tokens(""), 1)
        self.assertEqual(opt._estimate_tokens("a" * 8), 2)


class DedupeTests(unittest.TestCase):
    def setUp(self):
        self.opt = co.ContextOptimizer()

    def test_empty(self):
        self.assertEqual(self.opt._remove_duplicates([]), [])

    def test_removes_case_insensitive_duplicates(self):
        conv = [
            {"role": "user", "content": "Hello"},
            {"role": "user", "content": "  hello "},
            {"role": "user", "content": "world"},
        ]
        result = self.opt._remove_duplicates(conv)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1]["content"], "world")

    def test_fingerprint_limited_to_100_chars(self):
        conv = [
            {"role": "user", "content": "x" * 150 + "a"},
            {"role": "user", "content": "x" * 150 + "b"},
        ]
        self.assertEqual(len(self.opt._remove_duplicates(conv)), 1)


class CompressTests(unittest.TestCase):
    def setUp(self):
        self.opt = co.ContextOptimizer()

    def test_short_conversation_untouched(self):
        conv = [{"role": "user", "content": "hi"}] * 4
        self.assertEqual(self.opt._compress_old_turns(conv, 8000), conv)

    def test_compresses_long_older_turn(self):
        conv = [{"role": "user", "content": "y" * 1000}]
        conv += [{"role": "user", "content": "small"}] * 4
        result = self.opt._compress_old_turns(conv, 8000)
        self.assertIn("[compressed]", result[0]["content"])
        self.assertEqual(result[0]["role"], "user")
        self.assertEqual(len(result), 5)

    def test_keeps_short_older_turn(self):
        conv = [{"role": "user", "content": "tiny"}] * 5
        result = self.opt._compress_old_turns(conv, 8000)
        self.assertEqual(result[0]["content"], "tiny")

    def test_budget_exhausted_returns_recent(self):
        conv = [{"role": "user", "content": "abc"}] * 6
        result = self.opt._compress_old_turns(conv, 10)
        self.assertEqual(len(result), 4)


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.opt = co.ContextOptimizer()

    def test_empty(self):
        self.assertEqual(self.opt._filter_memories([], 8000, []), [])

    def test_orders_by_overlap(self):
        conv = [{"role": "user", "content": "python code review"}]
        result = self.opt._filter_memories(["unrelated fact", "python review tips"], 8000, conv)
        self.assertEqual(result[0], "python review tips")

    def test_token_budget_skips_large(self):
        conv = [{"role": "user", "content": "x"}]
        result = self.opt._filter_memories(["z" * 100], 10, conv)
        self.assertEqual(result, [])


class OptimizeTests(unittest.TestCase):
    def setUp(self):
        self.opt = co.ContextOptimizer()

    def test_defaults_and_stats(self):
        conv = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"}]
        system, new_conv, memories, stats = self.opt.optimize("sys", conv)
        self.assertEqual(system, "sys")
        self.assertEqual(new_conv, conv)
        self.assertEqual(memories, [])
        self.assertEqual(stats.provider, "default")
        self.assertEqual(stats.limit, 8000)
        self.assertGreater(stats.original_tokens, 0)
        self.assertGreater(stats.optimized_tokens, 0)
        self.assertEqual(stats.duplicates_removed, 0)
        self.assertEqual(stats.turns_compressed, 0)
        self.assertEqual(stats.memories_filtered, 0)

    def test_unknown_provider_falls_back(self):
        _, _, _, stats = self.opt.optimize("s", [], provider="mystery")
        self.assertEqual(stats.limit, co.PROVIDER_TOKEN_LIMITS["default"])

    def test_provider_limit_applied(self):
        _, _, _, stats = self.opt.optimize("s", [], provider="ollama")
        self.assertEqual(stats.limit, 4000)

    def test_counts(self):
        conv = [{"role": "user", "content": "dup"}] * 3
        conv += [{"role": "user", "content": "old"}] * 3
        _, new_conv, memories, stats = self.opt.optimize("s", conv, ["bigmemory"], provider="groq")
        self.assertEqual(stats.duplicates_removed, 4)
        self.assertEqual(new_conv[0]["content"], "dup")
        self.assertEqual(memories, ["bigmemory"])
        self.assertEqual(stats.memories_filtered, 0)

    def test_history_trimmed(self):
        for _ in range(101):
            self.opt.optimize("s", [])
        self.assertEqual(len(self.opt._stats_history), 100)


class GetStatsTests(unittest.TestCase):
    def setUp(self):
        self.opt = co.ContextOptimizer()

    def test_empty(self):
        self.assertEqual(self.opt.get_stats(), {"total_calls": 0, "avg_savings": 0})

    def test_populated(self):
        self.opt.optimize("s" * 400, [{"role": "user", "content": "x"}])
        stats = self.opt.get_stats()
        self.assertEqual(stats["total_calls"], 1)
        self.assertIn("avg_original_tokens", stats)
        self.assertIn("avg_optimized_tokens", stats)
        self.assertIn("avg_savings_tokens", stats)
        self.assertIn("avg_savings_pct", stats)
        self.assertEqual(stats["provider_limits"], co.PROVIDER_TOKEN_LIMITS)

    def test_zero_token_entries_excluded_from_savings(self):
        self.opt._stats_history.append(co.ContextStats(original_tokens=0, optimized_tokens=5))
        self.opt.optimize("s", [])
        stats = self.opt.get_stats()
        self.assertEqual(stats["total_calls"], 2)
        self.assertEqual(stats["avg_savings_tokens"], 0)


class SingletonTests(unittest.TestCase):
    def test_get_optimizer(self):
        with mock.patch.object(co, "_instance", None):
            first = co.get_optimizer()
            second = co.get_optimizer()
        self.assertIs(first, second)
        self.assertIsInstance(first, co.ContextOptimizer)


if __name__ == "__main__":
    unittest.main()
