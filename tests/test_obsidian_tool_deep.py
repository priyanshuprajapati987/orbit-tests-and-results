"""Deep tests for orbit/orbit/tools/obsidian_tool.py (Loop 69)."""

import unittest
from unittest import mock

from orbit.orbit.tools import obsidian_tool as ot


class ObsidianToolTests(unittest.TestCase):
    def setUp(self):
        self.tool = ot.ObsidianTool()
        self.vault = mock.Mock()
        self._p = mock.patch.object(ot, "get_obsidian_vault", return_value=self.vault)
        self._p.start()
        self.addCleanup(mock.patch.stopall)

    def test_metadata(self):
        self.assertEqual(self.tool.name, "obsidian")
        self.assertIn("vault", self.tool.description)
        self.assertEqual(self.tool.requires_approval, {"write", "delete"})

    def test_read_delegates(self):
        self.vault.read_note.return_value = {"ok": 1}
        self.assertEqual(self.tool.read("notes/a.md"), {"ok": 1})
        self.vault.read_note.assert_called_once_with("notes/a.md")

    def test_write_delegates_with_tags(self):
        self.vault.write_note.return_value = {"ok": True}
        result = self.tool.write("notes/a.md", "body", tags=["x"])
        self.assertEqual(result, {"ok": True})
        self.vault.write_note.assert_called_once_with("notes/a.md", "body", tags=["x"])

    def test_write_without_tags(self):
        self.tool.write("notes/a.md", "body")
        self.vault.write_note.assert_called_once_with("notes/a.md", "body", tags=None)

    def test_delete_delegates(self):
        self.vault.delete_note.return_value = {"deleted": True}
        self.assertEqual(self.tool.delete("notes/a.md"), {"deleted": True})
        self.vault.delete_note.assert_called_once_with("notes/a.md")

    def test_list_delegates(self):
        self.vault.list_notes.return_value = {"notes": []}
        self.assertEqual(self.tool.list("sub"), {"notes": []})
        self.vault.list_notes.assert_called_once_with(subdir="sub")

    def test_list_default_subdir(self):
        self.tool.list()
        self.vault.list_notes.assert_called_once_with(subdir="")

    def test_search_delegates(self):
        self.vault.search_notes.return_value = {"results": []}
        self.assertEqual(self.tool.search("q", limit=5), {"results": []})
        self.vault.search_notes.assert_called_once_with("q", limit=5)

    def test_status_delegates(self):
        self.vault.get_status.return_value = {"ready": True}
        self.assertEqual(self.tool.status(), {"ready": True})
        self.vault.get_status.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
