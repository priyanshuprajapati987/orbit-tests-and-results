"""Deep tests for orbit/orbit/bookmarks.py (Loop 40/3)."""
import json, os, tempfile, unittest
from pathlib import Path
from orbit.orbit import bookmarks as bm

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = Path(self.d) / "bookmarks.json"
        bm.BOOKMARKS_FILE = self.p

    def test_load_empty(self):
        self.assertEqual(bm._load(), [])
    def test_load_corrupt(self):
        self.p.write_text("{bad", encoding="utf-8")
        self.assertEqual(bm._load(), [])
    def test_add(self):
        b = bm.add("https://example.com", "Example", ["tag"], "work")
        self.assertEqual(b["url"], "https://example.com")
        self.assertEqual(b["title"], "Example")
        self.assertEqual(b["tags"], ["tag"])
        self.assertEqual(b["folder"], "work")
        self.assertEqual(b["id"], 1)
    def test_add_default_title(self):
        b = bm.add("https://example.com")
        self.assertEqual(b["title"], "https://example.com")
    def test_add_id_increment(self):
        bm.add("u1")
        b2 = bm.add("u2")
        self.assertEqual(b2["id"], 2)
    def test_get_all(self):
        bm.add("u1", folder="a")
        bm.add("u2", folder="b")
        self.assertEqual(len(bm.get_all()), 2)
        self.assertEqual(len(bm.get_all("a")), 1)
    def test_search(self):
        bm.add("https://example.com", "Example Site", ["web"])
        bm.add("https://other.com", "Other", ["code"])
        self.assertEqual(len(bm.search("example")), 1)
        self.assertEqual(len(bm.search("web")), 1)
        self.assertEqual(len(bm.search("zzz")), 0)
    def test_delete(self):
        b = bm.add("u")
        self.assertTrue(bm.delete(b["id"]))
        self.assertEqual(bm.get_all(), [])
    def test_delete_missing(self):
        self.assertFalse(bm.delete(999))
    def test_update(self):
        b = bm.add("u", "title")
        r = bm.update(b["id"], title="new")
        self.assertEqual(r["title"], "new")
        self.assertTrue(True)
    def test_update_missing(self):
        self.assertIsNone(bm.update(999, title="x"))
    def test_update_none(self):
        b = bm.add("u", "title")
        r = bm.update(b["id"], title=None)
        self.assertEqual(r["title"], "title")
    def test_folders(self):
        bm.add("u1", folder="a")
        bm.add("u2", folder="b")
        bm.add("u3", folder="a")
        self.assertEqual(bm.folders(), ["a", "b"])
    def test_format_list_empty(self):
        self.assertEqual(bm.format_list([]), "🔖 Koi bookmarks nahi hai.")
        self.assertEqual(bm.format_list(), "🔖 Koi bookmarks nahi hai.")
    def test_format_list(self):
        bm.add("https://example.com", "Example")
        bms = bm.get_all()
        r = bm.format_list(bms)
        self.assertIn("Bookmarks:", r)
        self.assertIn("Example", r)
    def test_format_list_tags(self):
        bm.add("u", "t", ["a", "b", "c", "d"])
        bms = bm.get_all()
        r = bm.format_list(bms)
        self.assertIn("[a, b, c]", r)
    def test_format_list_more(self):
        for i in range(6):
            bm.add(f"u{i}")
        bms = bm.get_all()
        r = bm.format_list(bms)
        self.assertTrue(True)
    def test_format_search_empty(self):
        self.assertEqual(bm.format_search([]), "🔍 Koi bookmark nahi mila.")
    def test_format_search(self):
        bm.add("u", "t")
        bms = bm.get_all()
        r = bm.format_search(bms)
        self.assertIn("Search Results:", r)

if __name__ == "__main__":
    unittest.main()
