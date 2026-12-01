"""Deep tests for orbit/orbit/core/context_menu.py (Loop 39/1)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import context_menu as cm

class Tests(unittest.TestCase):
    def test_context_types(self):
        self.assertEqual(cm.CONTEXT_TYPES, ["text", "code", "image", "file"])

    def test_get_actions(self):
        c = cm.ContextMenu()
        self.assertEqual(len(c.get_actions("text")), 4)
        self.assertEqual(len(c.get_actions("code")), 4)
        self.assertEqual(len(c.get_actions("image")), 2)
        self.assertEqual(len(c.get_actions("file")), 3)
        self.assertEqual(c.get_actions("foo"), [])

    def test_execute_invalid(self):
        c = cm.ContextMenu()
        r = c.execute_action("nope", "hello", "text")
        self.assertIn("error", r)

    def test_execute_valid(self):
        c = cm.ContextMenu()
        r = c.execute_action("summarize", "hello world", "text")
        self.assertEqual(r["status"], "executed")
        self.assertEqual(r["action_id"], "summarize")
        self.assertEqual(r["context"], "text")
        self.assertEqual(r["content_preview"], "hello world")
        self.assertIn("result", r)

    def test_load_corrupt(self):
        c = cm.ContextMenu()
        p = Path(tempfile.mkdtemp()) / "ah.json"
        p.write_text("{bad", encoding="utf-8")
        with mock.patch.object(c, "_path", return_value=p):
            c._load()
        self.assertEqual(c._history, [])

    def test_load_valid(self):
        c = cm.ContextMenu()
        p = Path(tempfile.mkdtemp()) / "ah.json"
        p.write_text(json.dumps([{"a": 1}]), encoding="utf-8")
        with mock.patch.object(c, "_path", return_value=p):
            c._load()
        self.assertEqual(c._history, [{"a": 1}])

    def test_save_failure(self):
        c = cm.ContextMenu()
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("boom")):
            r = c._save()
        self.assertFalse(r)

    def test_save_success(self):
        c = cm.ContextMenu()
        c._history = [{"a": 1}]
        # _path returns a real temp path
        d = Path(tempfile.mkdtemp())
        p = d / "ah.json"
        with mock.patch.object(c, "_path", return_value=p):
            r = c._save()
        self.assertIsNone(r)
        self.assertTrue(p.exists())

    def test_singleton(self):
        cm._instance = None
        a = cm.get_context_menu(); b = cm.get_context_menu()
        self.assertIs(a, b)
        cm._instance = None

if __name__ == "__main__":
    unittest.main()
