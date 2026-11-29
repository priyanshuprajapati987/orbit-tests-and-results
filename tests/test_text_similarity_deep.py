"""Deep tests for orbit/orbit/core/text_similarity.py (Loop 24/3)."""
import unittest
from orbit.orbit.core import text_similarity as ts

class TruncateTests(unittest.TestCase):
    def test_str(self):
        t = ts.TextSimilarity()
        self.assertEqual(t._truncate("hello"), "hello")
    def test_non_str(self):
        t = ts.TextSimilarity()
        self.assertEqual(t._truncate(None), "")
    def test_truncate(self):
        t = ts.TextSimilarity()
        big = "a" * 6000
        self.assertEqual(len(t._truncate(big)), 5000)

class CompareTests(unittest.TestCase):
    def setUp(self): self.t = ts.TextSimilarity()
    def test_identical(self):
        r = self.t.compare("hello world", "hello world")
        self.assertEqual(r["jaccard"], 1.0)
        self.assertEqual(r["cosine"], 1.0)
        self.assertEqual(r["levenshtein"], 1.0)
        self.assertEqual(r["common_words"]["count"], 2)
    def test_empty(self):
        r = self.t.compare("", "")
        self.assertEqual(r["jaccard"], 0.0)
        self.assertEqual(r["cosine"], 0.0)
        self.assertEqual(r["levenshtein"], 0.0)
        self.assertEqual(r["common_words"]["count"], 0)
    def test_one_empty(self):
        r = self.t.compare("hello", "")
        self.assertEqual(r["levenshtein"], 0.0)
        self.assertEqual(r["common_words"]["count"], 0)
    def test_partial(self):
        r = self.t.compare("hello world", "hello there")
        self.assertGreater(r["jaccard"], 0)
        self.assertLess(r["jaccard"], 1)
    def test_common_words_sorted(self):
        r = self.t.compare("b a c", "c a b")
        self.assertEqual(r["common_words"]["words"], ["a","b","c"])
    def test_jaccard_zero_disjoint(self):
        r = self.t.compare("foo bar", "baz qux")
        self.assertEqual(r["jaccard"], 0.0)
    def test_cosine_zero(self):
        r = self.t.compare("foo", "bar")
        self.assertEqual(r["cosine"], 0.0)

class JaccardTests(unittest.TestCase):
    def test(self):
        t = ts.TextSimilarity()
        self.assertEqual(t._jaccard("a b", "a b c"), 2/3)

class CosineTests(unittest.TestCase):
    def test(self):
        t = ts.TextSimilarity()
        self.assertGreater(t._cosine("a a b", "a b b"), 0)

class LevenshteinTests(unittest.TestCase):
    def test_identical(self):
        t = ts.TextSimilarity()
        self.assertEqual(t._levenshtein_ratio("abc", "abc"), 1.0)
    def test_one_char(self):
        t = ts.TextSimilarity()
        self.assertGreater(t._levenshtein_ratio("abc", "axc"), 0)

class CommonWordsTests(unittest.TestCase):
    def test(self):
        t = ts.TextSimilarity()
        self.assertEqual(t._common_words("a b", "b c"), {"words":["b"],"count":1})

class SingletonTests(unittest.TestCase):
    def test(self):
        ts._sim = None
        a = ts.get_similarity(); b = ts.get_similarity()
        self.assertIs(a,b)
        ts._sim = None

if __name__ == "__main__":
    unittest.main()
