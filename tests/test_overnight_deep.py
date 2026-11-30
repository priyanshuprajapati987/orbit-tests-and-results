"""Deep tests for orbit/orbit/core/overnight.py (Loop 32/4)."""
import threading, unittest
from unittest import mock
from orbit.orbit.core import overnight as ov

class Tests(unittest.TestCase):
    def setUp(self):
        with ov._lock:
            ov._state = {"running": False, "goal": None, "done": 0, "log": []}

    def test_empty_goal(self):
        self.assertEqual(ov.start_overnight(""), {"ok": False, "error": "empty goal"})
        self.assertEqual(ov.start_overnight("   "), {"ok": False, "error": "empty goal"})
    def test_bad_iterations(self):
        self.assertEqual(ov.start_overnight("g", "abc"), {"ok": False, "error": "iterations must be an integer"})
    def test_already_running(self):
        with ov._lock:
            ov._state["running"] = True
        self.assertEqual(ov.start_overnight("g"), {"ok": False, "error": "already running"})
    def test_start_success(self):
        with mock.patch("threading.Thread") as T:
            r = ov.start_overnight("goal", 3)
        self.assertEqual(r, {"ok": True, "goal": "goal", "iterations": 3})
        T.assert_called_once()
    def test_iterations_clamp(self):
        with mock.patch("threading.Thread"):
            r = ov.start_overnight("goal", 0)
        self.assertEqual(r["iterations"], 1)
        with ov._lock:
            ov._state["running"] = False
        with mock.patch("threading.Thread"):
            r = ov.start_overnight("goal", 200)
        self.assertEqual(r["iterations"], 100)
    def test_status(self):
        with ov._lock:
            ov._state["running"] = True
            ov._state["done"] = 2
        s = ov.status()
        self.assertTrue(s["running"])
        self.assertEqual(s["done"], 2)
    def test_cycle_success(self):
        lh = mock.MagicMock()
        lh.start_goal.return_value = {"id": "g1"}
        lh.advance.return_value = {"goal": "note1"}
        with mock.patch("orbit.orbit.core.long_horizon.get_long_horizon", return_value=lh):
            ov._cycle("goal", 2)
        with ov._lock:
            self.assertFalse(ov._state["running"])
            self.assertEqual(ov._state["done"], 2)
            self.assertEqual(ov._state["log"], ["note1", "note1"])
    def test_cycle_exception(self):
        with mock.patch("orbit.orbit.core.long_horizon.get_long_horizon", side_effect=RuntimeError("boom")), \
             mock.patch.object(ov, "logger") as lg:
            ov._cycle("goal", 2)
        with ov._lock:
            self.assertFalse(ov._state["running"])
        lg.debug.assert_called()
    def test_cycle_advance_non_dict(self):
        lh = mock.MagicMock()
        lh.start_goal.return_value = {"id": "g1"}
        lh.advance.return_value = "note-str"
        with mock.patch("orbit.orbit.core.long_horizon.get_long_horizon", return_value=lh):
            ov._cycle("goal", 1)
        with ov._lock:
            self.assertEqual(ov._state["log"], ["note-str"])

if __name__ == "__main__":
    unittest.main()
