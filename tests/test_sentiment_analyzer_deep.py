"""Deep tests for orbit/orbit/core/sentiment_analyzer.py (Loop 29/3)."""
import unittest
from orbit.orbit.core import sentiment_analyzer as sa

class Tests(unittest.TestCase):
    def setUp(self): self.a = sa.SentimentAnalyzer()
    def test_neutral_empty(self):
        self.assertEqual(self.a.analyze(""), {"sentiment": "neutral", "score": 0.0, "positive": 0, "negative": 0})
    def test_positive(self):
        r = self.a.analyze("This is great and amazing")
        self.assertEqual(r["sentiment"], "positive")
        self.assertGreater(r["score"], 0.2)
    def test_negative(self):
        r = self.a.analyze("This is terrible and awful")
        self.assertEqual(r["sentiment"], "negative")
        self.assertLess(r["score"], -0.2)
    def test_neutral_mixed(self):
        r = self.a.analyze("good bad")
        self.assertEqual(r["sentiment"], "neutral")
        self.assertEqual(r["score"], 0.0)
    def test_counts(self):
        r = self.a.analyze("good great bad")
        self.assertEqual(r["positive"], 2)
        self.assertEqual(r["negative"], 1)
    def test_singleton(self):
        sa._analyzer = None
        a = sa.get_sentiment_analyzer(); b = sa.get_sentiment_analyzer()
        self.assertIs(a, b)
        sa._analyzer = None

if __name__ == "__main__":
    unittest.main()
