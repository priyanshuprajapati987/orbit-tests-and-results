"""Deep tests for orbit/orbit/journal.py (Loop 38/4)."""
import json, os, tempfile, unittest
from pathlib import Path
from orbit.orbit import journal as jr

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = Path(self.d) / "journal.json"
        jr.JOURNAL_FILE = self.p

    def test_load_empty(self):
        self.assertEqual(jr._load(), [])
    def test_load_corrupt(self):
        self.p.write_text("{bad", encoding="utf-8")
        self.assertEqual(jr._load(), [])
    def test_add_entry(self):
        e = jr.add_entry("hello world")
        self.assertEqual(e["text"], "hello world")
        self.assertEqual(e["id"], 1)
        self.assertTrue(self.p.exists())
    def test_add_entry_id_increment(self):
        jr.add_entry("a")
        e2 = jr.add_entry("b")
        self.assertEqual(e2["id"], 2)
    def test_get_today(self):
        jr.add_entry("today entry")
        r = jr.get_today()
        self.assertEqual(len(r), 1)
    def test_get_all(self):
        jr.add_entry("a")
        jr.add_entry("b")
        self.assertEqual(len(jr.get_all()), 2)
    def test_get_by_date(self):
        jr.add_entry("a")
        today = __import__("datetime").date.today().isoformat()
        self.assertEqual(len(jr.get_by_date(today)), 1)
        self.assertEqual(jr.get_by_date("2020-01-01"), [])
    def test_search(self):
        jr.add_entry("hello world")
        jr.add_entry("foo bar")
        self.assertEqual(len(jr.search("hello")), 1)
        self.assertEqual(len(jr.search("HELLO")), 1)
    def test_delete(self):
        e = jr.add_entry("a")
        self.assertTrue(jr.delete(e["id"]))
        self.assertEqual(jr.get_all(), [])
    def test_save_failure(self):
        import pathlib
        jr.JOURNAL_FILE = pathlib.Path("/nonexistent/dir/journal.json")
        r = jr._save([{"a": 1}])
        self.assertFalse(r)
        self.setUp()

    def test_delete_missing(self):
        self.assertFalse(jr.delete(999))
    def test_stats_empty(self):
        self.assertEqual(jr.stats(), {"total": 0, "days": 0, "streak": 0, "avg_words": 0})
    def test_stats(self):
        jr.add_entry("one two three")
        s = jr.stats()
        self.assertEqual(s["total"], 1)
        self.assertEqual(s["days"], 1)
        self.assertEqual(s["streak"], 1)
        self.assertEqual(s["avg_words"], 3)
    def test_format_entries_empty(self):
        self.assertIn("Koi entries nahi", jr.format_entries([]))
    def test_format_entries(self):
        jr.add_entry("hi")
        entries = jr.get_all()
        r = jr.format_entries(entries, "MyJournal")
        self.assertIn("MyJournal", r)
        self.assertIn("hi", r)

if __name__ == "__main__":
    unittest.main()
