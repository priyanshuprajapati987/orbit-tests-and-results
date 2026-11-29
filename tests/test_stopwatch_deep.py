"""Deep tests for orbit/orbit/stopwatch.py (Loop 26/2)."""
import time, threading, unittest
from unittest import mock
from orbit.orbit import stopwatch as sw

class StartTests(unittest.TestCase):
    def setUp(self):
        sw.reset(); sw.stop()
        # ensure not running
        with sw._lock:
            sw._running = False
            sw._elapsed = 0.0
            sw._laps.clear()
    def test_start(self):
        with mock.patch("threading.Thread") as T:
            self.assertTrue(sw.start())
            T.assert_called_once()
        # second start returns False
        with sw._lock:
            sw._running = True
        self.assertFalse(sw.start())
        with sw._lock:
            sw._running = False

class StopTests(unittest.TestCase):
    def setUp(self):
        with sw._lock:
            sw._running = False
            sw._elapsed = 0.0
            sw._laps.clear()
    def test_stop_when_not_running(self):
        self.assertEqual(sw.stop(), 0.0)
    def test_stop_when_running(self):
        with sw._lock:
            sw._running = True
            sw._start_time = time.time() - 1.0
            sw._elapsed = 0.0
        e = sw.stop()
        self.assertGreaterEqual(e, 0.9)
        self.assertFalse(sw._running)

class LapTests(unittest.TestCase):
    def setUp(self):
        with sw._lock:
            sw._running = False
            sw._elapsed = 0.0
            sw._laps.clear()
    def test_lap_not_running(self):
        self.assertEqual(sw.lap(), 0.0)
    def test_lap_running(self):
        with sw._lock:
            sw._running = True
            sw._start_time = time.time() - 0.5
        lt = sw.lap()
        self.assertGreater(lt, 0)
        self.assertEqual(len(sw._laps), 1)

class ResetTests(unittest.TestCase):
    def test_reset(self):
        with sw._lock:
            sw._elapsed = 5.0
            sw._laps.append(1.0)
        sw.reset()
        self.assertEqual(sw._elapsed, 0.0)
        self.assertEqual(sw._laps, [])

class StatusTests(unittest.TestCase):
    def setUp(self):
        with sw._lock:
            sw._running = False
            sw._elapsed = 0.0
            sw._laps.clear()
    def test_stopped(self):
        st = sw.status()
        self.assertFalse(st["running"])
        self.assertEqual(st["elapsed"], 0.0)
        self.assertEqual(st["laps"], 0)
    def test_running(self):
        with sw._lock:
            sw._running = True
            sw._start_time = time.time() - 2.0
            sw._elapsed = 1.0
        st = sw.status()
        self.assertTrue(st["running"])
        self.assertGreaterEqual(st["elapsed"], 2.9)

class FormatTimeTests(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(sw.format_time(45), "0:45")
    def test_minutes(self):
        self.assertEqual(sw.format_time(90), "1:30")
    def test_hours(self):
        self.assertEqual(sw.format_time(3661), "1:01:01")

class FormatStatusTests(unittest.TestCase):
    def test_ready(self):
        with sw._lock:
            sw._running = False
            sw._elapsed = 0.0
            sw._laps.clear()
        self.assertIn("ready", sw.format_status())
    def test_stopped(self):
        with sw._lock:
            sw._running = False
            sw._elapsed = 5.0
            sw._laps.clear()
        self.assertIn("Stopped", sw.format_status())
    def test_running(self):
        with sw._lock:
            sw._running = True
            sw._start_time = time.time()
            sw._elapsed = 0.0
            sw._laps.clear()
        self.assertIn("Stopwatch", sw.format_status())
    def test_passed_st(self):
        st = {"running": False, "elapsed": 5.0, "laps": 2}
        self.assertIn("Stopped", sw.format_status(st))

class SetOnTickTests(unittest.TestCase):
    def test(self):
        cb = lambda s: None
        sw.set_on_tick(cb)
        self.assertIs(sw._on_tick, cb)
        sw.set_on_tick(None)

class RunLoopTests(unittest.TestCase):
    def test_run_with_tick(self):
        ticks = []
        sw.set_on_tick(lambda st: ticks.append(st))
        with sw._lock:
            sw._running = True
            sw._start_time = __import__('time').time()
            sw._elapsed = 0.0
            sw._laps.clear()
        def stop_sleep(_):
            with sw._lock:
                sw._running = False
        with mock.patch('time.sleep', side_effect=stop_sleep):
            sw._run()
        self.assertGreaterEqual(len(ticks), 1)
        sw.set_on_tick(None)

if __name__ == "__main__":
    unittest.main()
