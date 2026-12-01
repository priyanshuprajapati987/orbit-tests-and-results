"""Deep tests for orbit/orbit/core/quick_notes.py (Loop 41/2)."""
import json, os, tempfile, time, unittest
from unittest import mock
from pathlib import Path
from orbit.orbit.core import quick_notes as qn

class NoteTests(unittest.TestCase):
    def test_dataclass(self):
        n = qn.Note(id="1", content="hi", tags=["a"])
        self.assertEqual(n.id, "1")
        self.assertEqual(n.content, "hi")
        self.assertEqual(n.tags, ["a"])
        self.assertFalse(n.pinned)

class LoadTests(unittest.TestCase):
    def _tmp(self):
        d = tempfile.mkdtemp()
        qn.DATA_DIR = Path(d) / "notes"
        qn.DATA_DIR.mkdir(parents=True, exist_ok=True)
        return d

    def test_load_missing(self):
        self._tmp()
        q = qn.QuickNotes()
        self.assertEqual(q.list_all(), [])
    def test_load_corrupt(self):
        d = self._tmp()
        qn.QuickNotes()._file  # ensure
        f = Path(d) / "notes" / "notes.json"
        f.write_text("{bad", encoding="utf-8")
        q = qn.QuickNotes()
        self.assertEqual(q.list_all(), [])
    def test_load_valid(self):
        d = self._tmp()
        f = Path(d) / "notes" / "notes.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"notes": [{"id": "n1", "content": "hi", "tags": ["a"], "created_at": 1.0, "updated_at": 1.0, "pinned": False}]}), encoding="utf-8")
        q = qn.QuickNotes()
        self.assertEqual(len(q.list_all()), 1)

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        qn.DATA_DIR = Path(self.d) / "notes"
        qn.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.q = qn.QuickNotes()

    def test_add(self):
        n = self.q.add("hello", ["Tag"])
        self.assertEqual(n.content, "hello")
        self.assertEqual(n.tags, ["tag"])
        self.assertEqual(self.q.get(n.id).content, "hello")
    def test_add_empty_tags(self):
        n = self.q.add("hi")
        self.assertEqual(n.tags, [])

    def test_get(self):
        n = self.q.add("hi")
        self.assertEqual(self.q.get(n.id).content, "hi")
        self.assertIsNone(self.q.get("nope"))

    def test_update(self):
        n = self.q.add("hi")
        r = self.q.update(n.id, content="updated", tags=["x"])
        self.assertEqual(r.content, "updated")
        self.assertEqual(r.tags, ["x"])
    def test_update_missing(self):
        self.assertIsNone(self.q.update("nope", content="x"))
    def test_update_partial(self):
        n = self.q.add("hi", ["a"])
        r = self.q.update(n.id, content="new")
        self.assertEqual(r.content, "new")
        self.assertEqual(r.tags, ["a"])  # unchanged

    def test_delete(self):
        n = self.q.add("hi")
        self.assertTrue(self.q.delete(n.id))
        self.assertIsNone(self.q.get(n.id))
    def test_delete_missing(self):
        self.assertFalse(self.q.delete("nope"))

    def test_search(self):
        self.q.add("hello world", ["greeting"])
        self.q.add("foo bar")
        self.assertEqual(len(self.q.search("hello")), 1)
        self.assertEqual(len(self.q.search("greeting")), 1)
        self.assertEqual(len(self.q.search("")), 2)
        self.assertEqual(len(self.q.search("zzz")), 0)

    def test_list_all(self):
        for i in range(3):
            self.q.add(f"n{i}")
        self.assertEqual(len(self.q.list_all()), 3)
        self.assertEqual(len(self.q.list_all(limit=2)), 2)

    def test_get_stats(self):
        n = self.q.add("hi", ["a", "b"])
        stats = self.q.get_stats()
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["pinned"], 0)
        self.assertIn("a", stats["tags"])

    def test_save_failure(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("boom")):
            self.q._save()
        # no crash

    def test_singleton(self):
        qn._notes = None
        a = qn.get_notes(); b = qn.get_notes()
        self.assertIs(a, b)
        qn._notes = None

if __name__ == "__main__":
    unittest.main()
