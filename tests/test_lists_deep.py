"""Deep tests for orbit/orbit/lists.py (Loop 41/4)."""
import json, os, tempfile, unittest
from unittest import mock
from pathlib import Path
from orbit.orbit import lists as ls

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = Path(self.d) / "lists.json"
        ls.LISTS_FILE = self.p

    def test_load_empty(self):
        self.assertEqual(ls._load(), {})
    def test_load_corrupt(self):
        self.p.write_text("{bad", encoding="utf-8")
        self.assertEqual(ls._load(), {})
    def test_load_non_dict(self):
        self.p.write_text(json.dumps([1, 2]), encoding="utf-8")
        self.assertEqual(ls._load(), {})

    def test_ensure_list(self):
        lst = ls._ensure_list("grocery")
        self.assertEqual(lst["name"], "grocery")
        self.assertEqual(lst["items"], [])
        self.assertIn("created", lst)
        # persisted
        self.assertIn("grocery", ls._load())

    def test_list_names(self):
        ls.add_item("a", "x")
        ls.add_item("b", "y")
        self.assertEqual(sorted(ls.list_names()), ["a", "b"])

    def test_add_item(self):
        e = ls.add_item("grocery", "milk")
        self.assertEqual(e["text"], "milk")
        self.assertFalse(e["checked"])
        self.assertEqual(e["id"], 1)
        e2 = ls.add_item("grocery", "eggs")
        self.assertEqual(e2["id"], 2)

    def test_check_item(self):
        e = ls.add_item("g", "milk")
        self.assertTrue(ls.check_item("g", e["id"], True))
        self.assertEqual(ls.get_list("g")["items"][0]["checked"], True)
        self.assertFalse(ls.check_item("g", 999))
        self.assertFalse(ls.check_item("nope", 1))

    def test_remove_item(self):
        e = ls.add_item("g", "milk")
        self.assertTrue(ls.remove_item("g", e["id"]))
        self.assertEqual(ls.get_list("g")["items"], [])
        self.assertFalse(ls.remove_item("g", 999))
        self.assertFalse(ls.remove_item("nope", 1))

    def test_get_list(self):
        self.assertIsNone(ls.get_list("nope"))
        ls.add_item("g", "milk")
        self.assertIsNotNone(ls.get_list("g"))

    def test_delete_list(self):
        ls.add_item("g", "milk")
        self.assertTrue(ls.delete_list("g"))
        self.assertIsNone(ls.get_list("g"))
        self.assertFalse(ls.delete_list("g"))

    def test_add_items_from_text(self):
        created = ls.add_items_from_text("g", "milk, eggs; bread\nbutter.")
        self.assertEqual(len(created), 4)
        self.assertEqual(ls.get_list("g")["items"][0]["text"], "milk")

    def test_format_list_empty(self):
        self.assertEqual(ls.format_list("nope"), "📋 List 'nope' nahi mila.")
        ls.add_item("g", "milk")
        # empty list case: create list then remove item? Just test empty items via _ensure
        ls._ensure_list("empty")
        self.assertIn("(empty)", ls.format_list("empty"))

    def test_format_list(self):
        e = ls.add_item("g", "milk")
        ls.check_item("g", e["id"])
        r = ls.format_list("g")
        self.assertIn("g", r.lower() or r)
        self.assertIn("✅", r)
        self.assertIn("milk", r)

    def test_format_all_lists_empty(self):
        self.assertEqual(ls.format_all_lists(), "📋 Koi lists nahi hai. 'create list grocery' bolo.")

    def test_format_all_checked(self):
        e = ls.add_item("g", "milk")
        ls.check_item("g", e["id"])
        r = ls.format_list("g")
        self.assertIn("✅", r)
        self.assertNotIn("⬜", r)

    def test_save_failure(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("boom")):
            r = ls._save({"a": 1})
        self.assertFalse(r)

    def test_format_unchecked(self):
        ls.add_item("g", "milk")
        r = ls.format_list("g")
        self.assertIn("⬜", r)

    def test_format_all_lists(self):
        ls.add_item("g", "milk")
        r = ls.format_all_lists()
        self.assertIn("All Lists:", r)
        self.assertIn("g", r)

if __name__ == "__main__":
    unittest.main()
