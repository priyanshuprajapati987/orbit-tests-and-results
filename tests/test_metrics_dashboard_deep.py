"""Deep tests for orbit/orbit/core/metrics_dashboard.py (Loop 35/5)."""
import math, unittest
from orbit.orbit.core import metrics_dashboard as md

class MetricPointTests(unittest.TestCase):
    def test(self):
        mp = md.MetricPoint(1.0, 2.0, "lbl")
        self.assertEqual(mp.timestamp, 1.0)
        self.assertEqual(mp.value, 2.0)
        self.assertEqual(mp.label, "lbl")
    def test_default_label(self):
        mp = md.MetricPoint(1.0, 2.0)
        self.assertEqual(mp.label, "")

class CollectorTests(unittest.TestCase):
    def setUp(self): self.c = md.MetricsCollector(max_points=3)
    def test_record(self):
        self.c.record("m", 5.0)
        s = self.c.get_series("m")
        self.assertEqual(len(s), 1)
        self.assertEqual(s[0]["v"], 5.0)
    def test_record_bad_value(self):
        self.c.record("m", "abc")
        self.assertEqual(self.c.get_series("m"), [])
    def test_record_non_finite(self):
        self.c.record("m", float("inf"))
        self.c.record("m", float("nan"))
        self.assertEqual(self.c.get_series("m"), [])
    def test_record_type_error(self):
        self.c.record("m", None)
        self.assertEqual(self.c.get_series("m"), [])
    def test_max_points(self):
        for i in range(5):
            self.c.record("m", float(i))
        s = self.c.get_series("m")
        self.assertEqual(len(s), 3)
        self.assertEqual(s[0]["v"], 2.0)
    def test_increment(self):
        self.c.increment("c")
        self.c.increment("c", 5)
        self.assertEqual(self.c.get_counter("c"), 6)
    def test_get_counter_missing(self):
        self.assertEqual(self.c.get_counter("nope"), 0)
    def test_get_all_counters(self):
        self.c.increment("a")
        self.c.increment("b", 2)
        self.assertEqual(self.c.get_all_counters(), {"a": 1, "b": 2})
    def test_get_series_missing(self):
        self.assertEqual(self.c.get_series("nope"), [])
    def test_get_series_last_n(self):
        for i in range(5):
            self.c.record("m", float(i))
        s = self.c.get_series("m", last_n=2)
        self.assertEqual(len(s), 2)
        self.assertEqual(s[-1]["v"], 4.0)
    def test_get_summary_empty(self):
        self.assertEqual(self.c.get_summary(), {})
    def test_get_summary(self):
        self.c.record("m", 1.0)
        self.c.record("m", 3.0)
        s = self.c.get_summary()
        self.assertEqual(s["m"]["current"], 3.0)
        self.assertEqual(s["m"]["avg"], 2.0)
        self.assertEqual(s["m"]["min"], 1.0)
        self.assertEqual(s["m"]["max"], 3.0)
        self.assertEqual(s["m"]["count"], 2)

class SingletonTests(unittest.TestCase):
    def test_get_metrics(self):
        md._collector = None
        a = md.get_metrics(); b = md.get_metrics()
        self.assertIs(a, b)
        md._collector = None

if __name__ == "__main__":
    unittest.main()
