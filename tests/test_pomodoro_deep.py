"""Deep tests for orbit/orbit/core/pomodoro.py (Loop 37/3)."""
import threading, time, unittest
from unittest import mock
from orbit.orbit.core import pomodoro as pm

class ClampTests(unittest.TestCase):
    def test_valid(self): self.assertEqual(pm.PomodoroTimer._clamp_minutes(25, 5), 25)
    def test_bad(self): self.assertEqual(pm.PomodoroTimer._clamp_minutes("abc", 5), 5)
    def test_none(self): self.assertEqual(pm.PomodoroTimer._clamp_minutes(None, 5), 5)
    def test_low(self): self.assertEqual(pm.PomodoroTimer._clamp_minutes(0, 5), 1)
    def test_high(self): self.assertEqual(pm.PomodoroTimer._clamp_minutes(200, 5), 180)

class StartTests(unittest.TestCase):
    def test_start(self):
        p = pm.PomodoroTimer()
        with mock.patch("threading.Thread") as T:
            r = p.start(25, 5)
        self.assertEqual(r, {"status": "started", "mode": "focus", "duration_min": 25})
        T.assert_called_once()
    def test_already_running(self):
        p = pm.PomodoroTimer()
        with mock.patch("threading.Thread"):
            p.start(25, 5)
        r = p.start(25, 5)
        self.assertEqual(r, {"error": "timer already running"})
    def test_clamp_on_start(self):
        p = pm.PomodoroTimer()
        with mock.patch("threading.Thread"):
            r = p.start(0, 0)
        self.assertEqual(r["duration_min"], 1)

class StopTests(unittest.TestCase):
    def test_not_running(self):
        p = pm.PomodoroTimer()
        self.assertEqual(p.stop(), {"error": "timer not running"})
    def test_stop(self):
        p = pm.PomodoroTimer()
        with mock.patch("threading.Thread"):
            p.start(25, 5)
        r = p.stop()
        self.assertEqual(r["status"], "stopped")
        self.assertIn("elapsed_sec", r)
        self.assertIn("sessions", r)

class StatusTests(unittest.TestCase):
    def test_inactive(self):
        p = pm.PomodoroTimer()
        self.assertEqual(p.status(), {"active": False, "sessions": 0})
    def test_active(self):
        p = pm.PomodoroTimer()
        with mock.patch("threading.Thread"):
            p.start(25, 5)
        s = p.status()
        self.assertTrue(s["active"])
        self.assertEqual(s["mode"], "focus")
        self.assertIn("elapsed_sec", s)

class RunTests(unittest.TestCase):
    def test_run_focus_complete(self):
        p = pm.PomodoroTimer()
        # mock wait to return True immediately (stop)
        with mock.patch.object(p._stop_event, "wait", return_value=True):
            p._run(25, 5)
        with p._lock:
            self.assertFalse(p._active)
    def test_run_one_session(self):
        p = pm.PomodoroTimer()
        # first wait returns False (focus complete), second returns True (break interrupted)
        with mock.patch.object(p._stop_event, "wait", side_effect=[False, True]):
            p._run(1, 1)
        with p._lock:
            self.assertEqual(p._sessions, 1)
            self.assertFalse(p._active)

class SingletonTests(unittest.TestCase):
    def test(self):
        pm._pomo = None
        a = pm.get_pomodoro(); b = pm.get_pomodoro()
        self.assertIs(a, b)
        pm._pomo = None

if __name__ == "__main__":
    unittest.main()
