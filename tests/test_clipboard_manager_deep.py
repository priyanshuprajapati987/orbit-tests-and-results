"""Deep tests for orbit/orbit/core/clipboard_manager.py (Loop 38/1)."""
import time, unittest
from unittest import mock
from orbit.orbit.core import clipboard_manager as cm

class Tests(unittest.TestCase):
    def setUp(self): self.c = cm.ClipboardManager(max_history=3)
    def test_no_pyperclip_get(self):
        with mock.patch.object(cm, "HAS_PYPERCLIP", False):
            self.assertEqual(self.c.get_current(), {"error": "pyperclip not installed"})
    def test_no_pyperclip_copy(self):
        with mock.patch.object(cm, "HAS_PYPERCLIP", False):
            self.assertEqual(self.c.copy("hi"), {"error": "pyperclip not installed"})
    def test_get_current_success(self):
        pp = mock.MagicMock()
        pp.paste.return_value = "hello world"
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True):
            r = self.c.get_current()
        self.assertEqual(r, {"content": "hello world", "length": 11})
    def test_get_current_exception(self):
        pp = mock.MagicMock()
        pp.paste.side_effect = RuntimeError("boom")
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True):
            r = self.c.get_current()
        self.assertEqual(r, {"error": "boom"})
    def test_copy_success(self):
        pp = mock.MagicMock()
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True):
            r = self.c.copy("hi")
        self.assertEqual(r, {"status": "copied", "length": 2})
        pp.copy.assert_called_once_with("hi")
        self.assertEqual(len(self.c.get_history()), 1)
    def test_copy_exception(self):
        pp = mock.MagicMock()
        pp.copy.side_effect = RuntimeError("boom")
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True):
            r = self.c.copy("hi")
        self.assertEqual(r, {"error": "boom"})
    def test_get_history(self):
        self.c._add_to_history("a")
        self.c._add_to_history("b")
        self.assertEqual(len(self.c.get_history(1)), 1)
        self.assertEqual(self.c.get_history(1)[0]["content"], "b")
    def test_clear_history(self):
        self.c._add_to_history("a")
        self.c.clear_history()
        self.assertEqual(self.c.get_history(), [])
    def test_add_to_history_large(self):
        self.c._add_to_history("a" * 10001)
        self.assertEqual(self.c.get_history(), [])
    def test_add_to_history_empty(self):
        self.c._add_to_history("")
        self.assertEqual(self.c.get_history(), [])
    def test_max_history(self):
        for i in range(5):
            self.c._add_to_history(f"e{i}")
        self.assertEqual(len(self.c.get_history(10)), 3)
    def test_start_monitoring_no_pyperclip(self):
        with mock.patch.object(cm, "HAS_PYPERCLIP", False):
            self.c.start_monitoring()
        self.assertFalse(self.c._running)
    def test_start_monitoring_success(self):
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("threading.Thread") as T:
            self.c.start_monitoring()
        self.assertTrue(self.c._running)
        T.assert_called_once()
        self.c.stop_monitoring()

    def test_start_monitoring_already(self):
        self.c._running = True
        self.c.start_monitoring()  # no-op
        self.assertTrue(self.c._running)
    def test_stop_monitoring(self):
        self.c._running = True
        self.c.stop_monitoring()
        self.assertFalse(self.c._running)
    def test_monitor_loop(self):
        pp = mock.MagicMock()
        pp.paste.side_effect = ["hello", "hello", "world"]
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True):
            self.c._running = True
            # mock sleep to stop loop after first iteration
            def stop_sleep(_):
                self.c._running = False
            with mock.patch("time.sleep", side_effect=stop_sleep):
                self.c._monitor_loop()
        self.assertGreaterEqual(len(self.c.get_history()), 1)
    def test_monitor_loop_exception(self):
        pp = mock.MagicMock()
        pp.paste.side_effect = RuntimeError("boom")
        with mock.patch.object(cm, "HAS_PYPERCLIP", True), mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True):
            self.c._running = True
            def stop_sleep(_):
                self.c._running = False
            with mock.patch("time.sleep", side_effect=stop_sleep):
                self.c._monitor_loop()  # no crash
    def test_get_stats(self):
        self.c._add_to_history("a")
        stats = self.c.get_stats()
        self.assertEqual(stats["history_size"], 1)
        self.assertFalse(stats["monitoring"])
        self.assertTrue(stats["pyperclip_available"] if cm.HAS_PYPERCLIP else not stats["pyperclip_available"])
    def test_singleton(self):
        cm._clipboard = None
        a = cm.get_clipboard_manager(); b = cm.get_clipboard_manager()
        self.assertIs(a, b)
        cm._clipboard = None

if __name__ == "__main__":
    unittest.main()
