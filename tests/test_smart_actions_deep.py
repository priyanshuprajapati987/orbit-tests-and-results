"""Deep tests for orbit/orbit/smart_actions.py (Loop 41/3)."""
import json, os, tempfile, time, unittest
from unittest import mock
from pathlib import Path
from unittest import mock
from orbit.orbit import smart_actions as sa

class AnalyzeTests(unittest.TestCase):
    def test_url(self):
        r = sa.analyze("visit https://example.com/path")
        self.assertTrue(r["has_actions"])
        self.assertEqual(r["actions"][0]["type"], "url")
        self.assertEqual(r["actions"][0]["data"], ["https://example.com/path"])
    def test_file(self):
        r = sa.analyze(r"C:\Users\foo\bar.txt extra")
        self.assertTrue(any(a["type"] == "file" for a in r["actions"]))
    def test_email(self):
        r = sa.analyze("contact me at a@b.com")
        self.assertTrue(any(a["type"] == "email" for a in r["actions"]))
    def test_code(self):
        r = sa.analyze("def foo(): pass")
        self.assertTrue(any(a["type"] == "code" for a in r["actions"]))
    def test_note(self):
        r = sa.analyze("this is a long enough text")
        self.assertTrue(any(a["type"] == "note" for a in r["actions"]))
    def test_short_no_note(self):
        r = sa.analyze("hi")
        # no note action since len <= 10
        self.assertFalse(any(a["type"] == "note" for a in r["actions"]))
    def test_preview(self):
        r = sa.analyze("a" * 200)
        self.assertEqual(len(r["preview"]), 100)
    def test_no_actions(self):
        # short text with no patterns
        r = sa.analyze("hi")
        self.assertFalse(r["has_actions"])  # only note if >10 chars; "hi" no
    def test_multiple_urls(self):
        r = sa.analyze("a https://x.com b https://y.com")
        self.assertEqual(r["actions"][0]["label"], "🌐 Open URL (2)")

class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        sa.HISTORY_FILE = Path(self.d) / "clipboard_history.json"
        sa._clipboard_history = []

    def test_load_missing(self):
        sa._load()
        self.assertEqual(sa._clipboard_history, [])
    def test_load_corrupt(self):
        sa.HISTORY_FILE.write_text("{bad", encoding="utf-8")
        sa._load()
        self.assertEqual(sa._clipboard_history, [])
    def test_add_to_history(self):
        sa.add_to_history("hello")
        h = sa.get_history()
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["text"], "hello")
    def test_add_duplicate_skips(self):
        sa.add_to_history("hello")
        sa.add_to_history("hello")
        self.assertEqual(len(sa.get_history()), 1)
    def test_get_history_limit(self):
        for i in range(5):
            sa.add_to_history(f"text{i}")
        self.assertEqual(len(sa.get_history(2)), 2)
    def test_clear_history(self):
        sa.add_to_history("hello")
        sa.clear_history()
        self.assertEqual(sa.get_history(), [])
    def test_format_history_empty(self):
        self.assertEqual(sa.format_history([]), "📋 Clipboard history khali hai.")
        self.assertEqual(sa.format_history(), "📋 Clipboard history khali hai.")
    def test_format_history(self):
        sa.add_to_history("hello world")
        items = sa.get_history()
        r = sa.format_history(items)
        self.assertIn("Clipboard History:", r)
        self.assertIn("hello world", r)
    def test_set_on_action(self):
        cb = lambda x: None
        sa.set_on_action(cb)
        self.assertIs(sa._on_action, cb)
        sa.set_on_action(None)

class WatcherTests(unittest.TestCase):
    def test_start_stop(self):
        # mock thread
        with mock.patch("threading.Thread") as T:
            sa.start_watcher()
        self.assertIsNotNone(sa._watcher_thread)
        sa.stop_watcher()
        self.assertTrue(sa._watcher_running.is_set())

    def test_start_already_running(self):
        t = mock.MagicMock()
        t.is_alive.return_value = True
        sa._watcher_thread = t
        sa.start_watcher()  # no-op
        t2 = sa._watcher_thread
        self.assertIs(t2, t)
        sa._watcher_thread = None
        sa._watcher_running.set()

    def test_poll_clipboard_no_pyperclip(self):
        # pyperclip import fails
        with mock.patch.dict("sys.modules", {"pyperclip": None}):
            sa._poll_clipboard()  # no crash

    def test_poll_clipboard(self):
        pp = mock.MagicMock()
        pp.paste.side_effect = ["hello", "hello", "world"]
        cb = mock.MagicMock()
        sa.set_on_action(cb)
        sa._watcher_running.clear()
        def wait_side(timeout):
            if not hasattr(wait_side, "n"):
                wait_side.n = 0
            wait_side.n += 1
            if wait_side.n >= 2:
                sa._watcher_running.set()
            return sa._watcher_running.is_set()
        with mock.patch.dict("sys.modules", {"pyperclip": pp}), mock.patch.object(sa._watcher_running, "wait", side_effect=wait_side):
            sa._poll_clipboard()
        self.assertGreaterEqual(len(sa.get_history()), 1)
        sa.set_on_action(None)
        sa._watcher_running.set()

if __name__ == "__main__":
    unittest.main()
