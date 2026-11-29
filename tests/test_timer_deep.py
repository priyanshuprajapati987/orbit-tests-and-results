"""Deep tests for orbit/orbit/timer.py (Loop 27/2)."""
import threading, time, unittest
from unittest import mock
from orbit.orbit import timer as tm

class ParseDurationTests(unittest.TestCase):
    def test_hours_minutes(self):
        self.assertEqual(tm._parse_duration("2 hours 30 min"), 2*3600 + 30*60)
    def test_seconds(self):
        self.assertEqual(tm._parse_duration("45 seconds"), 45)
    def test_minutes(self):
        self.assertEqual(tm._parse_duration("5 minutes"), 300)
    def test_plain_small(self):
        # <=60 -> minutes
        self.assertEqual(tm._parse_duration("5"), 300)
    def test_plain_large(self):
        self.assertEqual(tm._parse_duration("120"), 120)
    def test_none(self):
        self.assertIsNone(tm._parse_duration("hello"))
    def test_compact(self):
        self.assertEqual(tm._parse_duration("2h30m"), 2*3600+30*60)

class StartStopTests(unittest.TestCase):
    def setUp(self):
        with tm._lock:
            tm._timers.clear()

    def test_start(self):
        with mock.patch("threading.Thread") as T:
            r = tm.start(60, "t1")
        self.assertEqual(r["name"], "t1")
        self.assertEqual(r["duration"], 60)
        self.assertIn("t1", tm._timers)
        T.assert_called_once()
    def test_stop_existing(self):
        tm._timers["t1"] = {"active": True, "remaining": 10, "duration": 60}
        self.assertTrue(tm.stop("t1"))
        self.assertFalse(tm._timers["t1"]["active"])
        self.assertEqual(tm._timers["t1"]["remaining"], 0)
    def test_stop_missing(self):
        self.assertFalse(tm.stop("nope"))

class StatusTests(unittest.TestCase):
    def setUp(self):
        with tm._lock:
            tm._timers.clear()
    def test_none(self):
        self.assertIsNone(tm.status("nope"))
    def test_status(self):
        tm._timers["t1"] = {"name":"t1","active":True,"remaining":30,"duration":60,"end_time":"x"}
        s = tm.status("t1")
        self.assertEqual(s["remaining"], 30)
        self.assertEqual(s["progress_pct"], 50.0)

class FormatStatusTests(unittest.TestCase):
    def setUp(self):
        with tm._lock:
            tm._timers.clear()
    def test_no_timer(self):
        self.assertIn("Koi active timer", tm.format_status())
    def test_active(self):
        tm._timers["default"] = {"name":"default","active":True,"remaining":90,"duration":120,"end_time":"x"}
        r = tm.format_status()
        self.assertIn("remaining", r)
    def test_done(self):
        tm._timers["default"] = {"name":"default","active":False,"remaining":0,"duration":120,"end_time":"x"}
        r = tm.format_status()
        self.assertIn("Time's Up", r)

class ParseTextTests(unittest.TestCase):
    def setUp(self):
        with tm._lock:
            tm._timers.clear()
    def test_stop(self):
        r = tm.parse_text("cancel timer")
        self.assertEqual(r["type"], "result")
        self.assertIn("Koi active timer", r["result"])
    def test_status(self):
        r = tm.parse_text("timer status")
        self.assertEqual(r["type"], "result")
    def test_set(self):
        with mock.patch("threading.Thread"):
            r = tm.parse_text("timer 5 min")
        self.assertEqual(r["type"], "result")
        self.assertIn("Timer set", r["result"])
    def test_info(self):
        r = tm.parse_text("hello")
        self.assertEqual(r["type"], "info")

if __name__ == "__main__":
    unittest.main()
