"""Deep tests for orbit/orbit/notes.py (Loop 39/5)."""
import json, os, tempfile, unittest
from pathlib import Path
from orbit.orbit import notes as nt

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = Path(self.d) / "orbit_notes.json"
        nt.NOTES_FILE = self.p

    def test_load_empty(self):
        self.assertEqual(nt._load(), [])
    def test_load_corrupt(self):
        self.p.write_text("{bad", encoding="utf-8")
        self.assertEqual(nt._load(), [])
    def test_add(self):
        n = nt.add("title", "body", ["tag"])
        self.assertEqual(n["title"], "title")
        self.assertEqual(n["body"], "body")
        self.assertEqual(n["tags"], ["tag"])
        self.assertFalse(n["pinned"])
        self.assertEqual(n["id"], 1)
    def test_add_id_increment(self):
        nt.add("a")
        n2 = nt.add("b")
        self.assertEqual(n2["id"], 2)
    def test_get_all(self):
        nt.add("a")
        nt.add("b")
        self.assertEqual(len(nt.get_all()), 2)
    def test_search(self):
        nt.add("Hello", "world")
        nt.add("foo", "bar")
        self.assertEqual(len(nt.search("hello")), 1)
        self.assertEqual(len(nt.search("WORLD")), 1)
        self.assertEqual(nt.search("zzz"), [])
    def test_update(self):
        n = nt.add("t", "b")
        r = nt.update(n["id"], title="new", body="nb")
        self.assertEqual(r["title"], "new")
        self.assertEqual(r["body"], "nb")
        self.assertIn("updated", r)
    def test_update_missing(self):
        self.assertIsNone(nt.update(999, title="x"))
    def test_update_none_value(self):
        n = nt.add("t", "b")
        r = nt.update(n["id"], title=None)
        self.assertEqual(r["title"], "t")  # None skipped
    def test_delete(self):
        n = nt.add("a")
        self.assertTrue(nt.delete(n["id"]))
        self.assertEqual(nt.get_all(), [])
    def test_delete_missing(self):
        self.assertFalse(nt.delete(999))
    def test_toggle_pin(self):
        n = nt.add("a")
        r = nt.toggle_pin(n["id"])
        self.assertTrue(r["pinned"])
        r2 = nt.toggle_pin(n["id"])
        self.assertFalse(r2["pinned"])
    def test_toggle_pin_missing(self):
        self.assertIsNone(nt.toggle_pin(999))
    def test_get_pinned(self):
        n = nt.add("a")
        nt.toggle_pin(n["id"])
        self.assertEqual(len(nt.get_pinned()), 1)
    def test_get_recent(self):
        for i in range(10):
            nt.add(f"n{i}")
        r = nt.get_recent(3)
        self.assertEqual(len(r), 3)
    def test_format_list_empty(self):
        self.assertEqual(nt.format_list([]), "Koi notes nahi hai.")
    def test_format_list(self):
        nt.add("title", "body text here")
        notes = nt.get_all()
        r = nt.format_list(notes)
        self.assertIn("#1", r)
        self.assertIn("title", r)
    def test_format_list_preview(self):
        nt.add("t", "a" * 80)
        notes = nt.get_all()
        r = nt.format_list(notes)
        self.assertIn("...", r)
    def test_format_list_more_than_5(self):
        for i in range(7):
            nt.add(f"n{i}")
        notes = nt.get_all()
        r = nt.format_list(notes)
        self.assertIn("aur 2 aur notes", r)
    def test_format_list_pinned(self):
        n = nt.add("t")
        nt.toggle_pin(n["id"])
        notes = nt.get_all()
        r = nt.format_list(notes)
        self.assertIn("📌", r)

if __name__ == "__main__":
    unittest.main()
