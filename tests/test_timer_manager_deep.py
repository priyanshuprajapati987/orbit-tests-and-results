"""Deep tests for orbit/orbit/core/timer_manager.py (Loop 39/4)."""
import time, unittest
from unittest import mock
from orbit.orbit.core import timer_manager as tm

class Tests(unittest.TestCase):
    def setUp(self): self.t = tm.TimerManager()

    def test_countdown_bad_seconds(self):
        self.assertEqual(self.t.countdown("abc"), {"error": "seconds must be an integer"})
        self.assertEqual(self.t.countdown(0), {"error": "seconds must be positive"})
        self.assertEqual(self.t.countdown(-5), {"error": "seconds must be positive"})

    def test_countdown_success(self):
        with mock.patch("threading.Thread") as T:
            r = self.t.countdown(60, "mytimer")
        self.assertEqual(r, {"id": "timer_1", "label": "mytimer", "seconds": 60})
        T.assert_called_once()
        timers = self.t.get_timers()
        self.assertEqual(len(timers), 1)
        self.assertEqual(timers[0]["id"], "timer_1")
        self.assertEqual(timers[0]["remaining"], 60)

    def test_countdown_clamp(self):
        with mock.patch("threading.Thread"):
            r = self.t.countdown(100000)
        self.assertEqual(r["seconds"], 86400)

    def test_countdown_evict_done(self):
        # add a done timer
        with self.t._lock:
            self.t._timers["timer_0"] = {"id": "timer_0", "label": "t", "total": 5, "remaining": 0, "done": True, "stop": mock.MagicMock()}
        with mock.patch("threading.Thread"):
            r = self.t.countdown(10)
        self.assertEqual(r["seconds"], 10)

    def test_countdown_max_timers(self):
        with self.t._lock:
            for i in range(100):
                self.t._timers[f"t{i}"] = {"id": f"t{i}", "label": "t", "total": 5, "remaining": 5, "done": False, "stop": mock.MagicMock()}
        r = self.t.countdown(10)
        self.assertEqual(r, {"error": "too many timers (max 100)"})

    def test_countdown_run_completes(self):
        timer = {"id": "t1", "label": "t", "total": 2, "remaining": 2, "done": False, "stop": mock.MagicMock()}
        timer["stop"].wait.return_value = False  # never stop early
        self.t._countdown_run(timer)
        self.assertTrue(timer["done"])
        self.assertEqual(timer["remaining"], 0)

    def test_countdown_run_cancelled(self):
        timer = {"id": "t1", "label": "t", "total": 2, "remaining": 2, "done": False, "stop": mock.MagicMock()}
        timer["stop"].wait.return_value = True  # stop immediately
        self.t._countdown_run(timer)
        self.assertFalse(timer["done"])

    def test_cancel(self):
        with self.t._lock:
            self.t._timers["t1"] = {"id": "t1", "label": "t", "total": 5, "remaining": 5, "done": False, "stop": mock.MagicMock()}
        r = self.t.cancel("t1")
        self.assertEqual(r, {"status": "cancelled"})
        self.assertEqual(self.t.get_timers(), [])
    def test_cancel_missing(self):
        self.assertEqual(self.t.cancel("nope"), {"error": "timer not found"})

    def test_get_timers_empty(self):
        self.assertEqual(self.t.get_timers(), [])

    def test_stopwatch_start(self):
        r = self.t.stopwatch_start()
        self.assertEqual(r, {"status": "started"})
        self.assertTrue(self.t._stopwatch_running)

    def test_stopwatch_stop(self):
        self.t.stopwatch_start()
        r = self.t.stopwatch_stop()
        self.assertIn("elapsed_sec", r)
        self.assertIn("formatted", r)
        self.assertFalse(self.t._stopwatch_running)

    def test_stopwatch_stop_not_running(self):
        r = self.t.stopwatch_stop()
        self.assertEqual(r["elapsed_sec"], 0)

    def test_stopwatch_lap(self):
        self.t.stopwatch_start()
        r = self.t.stopwatch_lap()
        self.assertIn("lap_sec", r)
        self.assertIn("formatted", r)

    def test_stopwatch_lap_not_running(self):
        self.assertEqual(self.t.stopwatch_lap(), {"error": "stopwatch not running"})

    def test_format(self):
        self.assertEqual(self.t._format(0), "0s")
        self.assertEqual(self.t._format(90), "1m 30s")
        self.assertEqual(self.t._format(3661), "1h 1m 1s")

    def test_singleton(self):
        tm._timer = None
        a = tm.get_timer(); b = tm.get_timer()
        self.assertIs(a, b)
        tm._timer = None

if __name__ == "__main__":
    unittest.main()
