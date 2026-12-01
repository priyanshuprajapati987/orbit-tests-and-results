"""Deep tests for orbit/orbit/focus_timer.py (Loop 42/3)."""
import json, os, tempfile, time, unittest
from unittest import mock
from datetime import date, timedelta
from unittest import mock
from orbit.orbit import focus_timer as ft

class LoadSaveTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "focus_stats.json")
        ft.STATS_FILE = __import__("pathlib").Path(self.p)

    def test_load_missing(self):
        self.assertEqual(ft._load_stats(), {})
    def test_load_corrupt(self):
        ft.STATS_FILE.write_text("{bad", encoding="utf-8")
        self.assertEqual(ft._load_stats(), {})
    def test_load_non_dict(self):
        ft.STATS_FILE.write_text(json.dumps([1, 2]), encoding="utf-8")
        self.assertEqual(ft._load_stats(), {})
    def test_save_failure(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("boom")):
            r = ft._save_stats({"a": 1})
        self.assertFalse(r)

class StartStopTests(unittest.TestCase):
    def setUp(self):
        ft._timer = None
        ft._timer_event = None
        ft._timer_data = {"running": False, "mode": "work", "remaining": 0, "total": 0, "elapsed": 0}
        ft._on_tick = None
        ft._on_done = None
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "focus_stats.json")
        ft.STATS_FILE = __import__("pathlib").Path(self.p)

    def test_start(self):
        with mock.patch("threading.Thread") as T:
            r = ft.start(10, "work")
        self.assertEqual(r, {"running": True, "mode": "work", "remaining": 600, "total": 600, "elapsed": 0})
        T.assert_called_once()
    def test_start_default(self):
        with mock.patch("threading.Thread"):
            r = ft.start()
        self.assertEqual(r["total"], 1500)
    def test_start_mode(self):
        with mock.patch("threading.Thread"):
            r = ft.start(5, "break")
        self.assertEqual(r["mode"], "break")
    def test_stop_not_running(self):
        ft.stop()
        self.assertEqual(ft.status(), {"running": False, "mode": "work", "remaining": 0, "total": 0, "elapsed": 0})
    def test_stop_running_saves(self):
        ft._timer_data = {"running": True, "mode": "work", "remaining": 0, "total": 100, "elapsed": 70}
        with mock.patch.object(ft, "_save_session") as ss:
            ft.stop()
        ss.assert_called_once_with("work", 70)
    def test_stop_with_thread(self):
        ft._timer_data = {"running": True, "mode": "work", "remaining": 0, "total": 100, "elapsed": 30}
        t = mock.MagicMock()
        t.is_alive.return_value = True
        ft._timer = t
        ft._timer_event = mock.MagicMock()
        ft.stop()
        t.join.assert_called_once_with(timeout=2)
        ft._timer = None
        ft._timer_event = None

    def test_stop_running_no_save(self):
        ft._timer_data = {"running": True, "mode": "work", "remaining": 0, "total": 100, "elapsed": 30}
        with mock.patch.object(ft, "_save_session") as ss:
            ft.stop()
        ss.assert_not_called()

class RunTests(unittest.TestCase):
    def setUp(self):
        ft._timer_data = {"running": True, "mode": "work", "remaining": 2, "total": 2, "elapsed": 0}
        ft._timer_event = mock_event = __import__("threading").Event()
        ft._on_tick = None
        ft._on_done = None
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "focus_stats.json")
        ft.STATS_FILE = __import__("pathlib").Path(self.p)

    def test_run_normal(self):
        ticks = []
        ft._on_tick = lambda d: ticks.append(d)
        done = []
        ft._on_done = lambda d: done.append(d)
        # mock sleep and event to complete quickly
        def sleep_side(_):
            ft._timer_data["remaining"] -= 1
            ft._timer_data["elapsed"] = ft._timer_data["total"] - ft._timer_data["remaining"]
        with mock.patch("time.sleep", side_effect=sleep_side), mock.patch.object(ft._timer_event, "is_set", return_value=False):
            ft._run()
        self.assertFalse(ft._timer_data["running"])
        self.assertEqual(ft._timer_data["remaining"], 0)
        self.assertTrue(len(ticks) >= 1)
        self.assertEqual(len(done), 1)

    def test_run_cancelled(self):
        ft._timer_event.is_set = lambda: True
        with mock.patch("time.sleep"):
            ft._run()
        # cancelled via event, running stays? Actually _run returns early, doesn't set running False
        # _timer_data["running"] still True
        self.assertTrue(ft._timer_data["running"])

class SaveSessionTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "focus_stats.json")
        ft.STATS_FILE = __import__("pathlib").Path(self.p)

    def test_save_session(self):
        ft._save_session("work", 120)
        stats = ft._load_stats()
        today = __import__("datetime").date.today().isoformat()
        self.assertEqual(stats[today]["sessions"], 1)
        self.assertEqual(stats[today]["focus_minutes"], 2)
        self.assertEqual(stats[today]["breaks"], 0)

    def test_save_session_break(self):
        ft._save_session("break", 300)
        stats = ft._load_stats()
        today = __import__("datetime").date.today().isoformat()
        self.assertEqual(stats[today]["breaks"], 1)

class StatusTests(unittest.TestCase):
    def test_status(self):
        ft._timer_data = {"running": True, "mode": "work", "remaining": 10, "total": 100, "elapsed": 90}
        self.assertEqual(ft.status(), {"running": True, "mode": "work", "remaining": 10, "total": 100, "elapsed": 90})

class TodayWeekTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "focus_stats.json")
        ft.STATS_FILE = __import__("pathlib").Path(self.p)

    def test_today_stats_empty(self):
        self.assertEqual(ft.today_stats(), {"focus_minutes": 0, "sessions": 0, "breaks": 0})
    def test_today_stats(self):
        ft._save_session("work", 120)
        s = ft.today_stats()
        self.assertEqual(s["sessions"], 1)
    def test_week_stats(self):
        ft._save_session("work", 120)
        w = ft.week_stats()
        self.assertTrue(isinstance(w, dict))

class FormatTests(unittest.TestCase):
    def test_format_time(self):
        self.assertEqual(ft.format_time(0), "0m 0s")
        self.assertEqual(ft.format_time(90), "1m 30s")
        self.assertEqual(ft.format_time(3660), "1h 1m")
    def test_format_status_off(self):
        ft._timer_data = {"running": False}
        self.assertIn("off", ft.format_status())
    def test_format_status_on(self):
        ft._timer_data = {"running": True, "mode": "work", "remaining": 90, "total": 100, "elapsed": 10}
        self.assertIn("Focus", ft.format_status())
        self.assertIn("Remaining", ft.format_status())
    def test_format_status_break(self):
        ft._timer_data = {"running": True, "mode": "break", "remaining": 90, "total": 100, "elapsed": 10}
        self.assertIn("Break", ft.format_status())

class CallbacksTests(unittest.TestCase):
    def test_set_callbacks(self):
        ft.set_callbacks(on_tick=lambda x: None, on_done=lambda x: None)
        self.assertIsNotNone(ft._on_tick)
        self.assertIsNotNone(ft._on_done)
        ft.set_callbacks()

if __name__ == "__main__":
    unittest.main()
