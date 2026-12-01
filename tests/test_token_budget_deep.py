"""Deep tests for orbit/orbit/core/token_budget.py (Loop 40/4)."""
import unittest
from orbit.orbit.core import token_budget as tb

class EstimateTokensTests(unittest.TestCase):
    def test_non_str(self):
        self.assertEqual(tb.estimate_tokens(123), 0)
        self.assertEqual(tb.estimate_tokens(None), 0)
    def test_empty(self):
        self.assertEqual(tb.estimate_tokens(""), 0)
    def test_short(self):
        self.assertEqual(tb.estimate_tokens("hi"), max(1, 2 // 4))  # 0 -> max(1,0)=1
        self.assertEqual(tb.estimate_tokens("abcd"), 1)
    def test_short_20(self):
        # n<20
        self.assertEqual(tb.estimate_tokens("a" * 10), max(1, 10 // 4))
    def test_words(self):
        r = tb.estimate_tokens("hello world this is a test")
        self.assertGreater(r, 0)
    def test_no_words_long(self):
        self.assertEqual(tb.estimate_tokens(" " * 20), max(1, 20 // 4))

    def test_mid_word(self):
        r = tb.estimate_tokens("abcdefghij " * 3)
        self.assertGreater(r, 0)

    def test_no_words(self):
        # text with spaces only? text.split() empty
        self.assertEqual(tb.estimate_tokens("   "), max(1, 3 // 4))  # n=3<20 -> max(1,0)=1
    def test_long_word(self):
        r = tb.estimate_tokens("a" * 20 + " " + "b" * 5)
        self.assertGreater(r, 0)

class BudgetAllocationTests(unittest.TestCase):
    def test_zero_total(self):
        self.assertEqual(tb.budget_allocation(0, {"a": 0.5, "b": 0.5}), {"a": 0, "b": 0})
    def test_negative_total(self):
        self.assertEqual(tb.budget_allocation(-5, {"a": 0.5}), {"a": 0})
    def test_zero_ratio(self):
        self.assertEqual(tb.budget_allocation(100, {"a": 0, "b": 0}), {"a": 0, "b": 0})
    def test_basic(self):
        r = tb.budget_allocation(100, {"a": 0.5, "b": 0.5})
        self.assertEqual(r["a"] + r["b"], 100)
    def test_last_gets_remainder(self):
        r = tb.budget_allocation(10, {"a": 0.3, "b": 0.3, "c": 0.4})
        self.assertEqual(r["a"] + r["b"] + r["c"], 10)

class TokenTrackerTests(unittest.TestCase):
    def setUp(self): self.t = tb.TokenTracker()
    def test_record(self):
        self.t.record_turn(10, 5, 2)
        stats = self.t.get_stats()
        self.assertEqual(stats["turns"], 1)
        self.assertEqual(stats["tokens_in"], 10)
        self.assertEqual(stats["tokens_out"], 5)
        self.assertEqual(stats["tokens_compressed"], 2)
        self.assertEqual(stats["total_tokens"], 15)
        self.assertEqual(stats["compression_ratio"], round(2 / 10, 2))
        self.assertEqual(stats["savings_pct"], round(2 / 12 * 100, 1))
    def test_zero_in(self):
        self.t.record_turn(0, 5)
        stats = self.t.get_stats()
        self.assertEqual(stats["compression_ratio"], 0.0)
        self.assertEqual(stats["savings_pct"], 0.0)
    def test_reset(self):
        self.t.record_turn(10, 5)
        self.t.reset()
        stats = self.t.get_stats()
        self.assertEqual(stats["turns"], 0)
        self.assertEqual(stats["tokens_in"], 0)
        self.assertEqual(stats["tokens_out"], 0)
        self.assertEqual(stats["tokens_compressed"], 0)

class SingletonTests(unittest.TestCase):
    def test(self):
        tb._tracker = None
        a = tb.get_token_tracker(); b = tb.get_token_tracker()
        self.assertIs(a, b)
        tb._tracker = None

if __name__ == "__main__":
    unittest.main()
