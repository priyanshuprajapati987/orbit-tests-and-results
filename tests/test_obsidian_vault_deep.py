"""Deep tests for orbit/orbit/core/obsidian_vault.py (Loop 48/5)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import obsidian_vault as ov


def _decision(allowed=True, reason=""):
    d = mock.MagicMock()
    d.allowed = allowed
    d.reason = reason
    d.to_dict.return_value = {"allowed": allowed, "reason": reason}
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()) / "vault"
        self.policy = mock.MagicMock()
        self.policy.approve_path = mock.MagicMock()
        self.p1 = mock.patch("orbit.orbit.core.policy_engine.get_policy_engine", return_value=self.policy)
        self.p2 = mock.patch("orbit.orbit.core.policy_engine.check_tool", return_value=_decision())
        self.p1.start()
        self.p2.start()
        self.v = ov.ObsidianVault(str(self.root))

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def test_safe_join_ok(self):
        p = ov._safe_join(self.root, "note.md")
        self.assertEqual(p, (self.root.resolve() / "note.md").resolve())

    def test_safe_join_escape(self):
        self.assertIsNone(ov._safe_join(self.root, "../evil.md"))

    def test_split_no_frontmatter(self):
        fm, body = ov._split_frontmatter("hello")
        self.assertEqual(fm, {})
        self.assertEqual(body, "hello")

    def test_split_frontmatter(self):
        text = "---\ntags: [a, b]\ntype: note\n---\nBody here"
        fm, body = ov._split_frontmatter(text)
        self.assertEqual(fm["tags"], "[a, b]")
        self.assertEqual(fm["type"], "note")
        self.assertEqual(body, "Body here")

    def test_split_frontmatter_line_no_colon(self):
        text = "---\nplainline\na: 1\n---\nB"
        fm, _ = ov._split_frontmatter(text)
        self.assertNotIn("plainline", fm)
        self.assertEqual(fm["a"], "1")

    def test_with_frontmatter_tags(self):
        out = ov._with_frontmatter("body", ["#x", "y"])
        self.assertIn("tags: [x, y]", out)
        self.assertIn("type: orbit-note", out)
        self.assertTrue(out.endswith("body\n"))

    def test_with_frontmatter_no_tags(self):
        out = ov._with_frontmatter("body")
        self.assertNotIn("tags:", out)


class ConstructorTests(Base):
    def test_approves_vault_path(self):
        self.policy.approve_path.assert_called_once_with(str(self.root.resolve()))
        self.assertTrue(self.root.exists())

    def test_policy_engine_unavailable(self):
        with mock.patch("orbit.orbit.core.policy_engine.get_policy_engine", side_effect=ImportError):
            v2 = ov.ObsidianVault(str(self.root))
        self.assertTrue(v2.vault_root.exists())


class GateTests(Base):
    def test_denied(self):
        with mock.patch("orbit.orbit.core.policy_engine.check_tool", return_value=_decision(False, "nope")):
            r = self.v.read_note("x.md")
        self.assertIn("Access denied", r["error"])
        self.assertEqual(r["policy"]["allowed"], False)

    def test_denied_delete(self):
        with mock.patch("orbit.orbit.core.policy_engine.check_tool", return_value=_decision(False, "no")):
            r = self.v.delete_note("x.md")
        self.assertIn("Access denied", r["error"])

    def test_denied_list(self):
        with mock.patch("orbit.orbit.core.policy_engine.check_tool", return_value=_decision(False, "no")):
            r = self.v.list_notes()
        self.assertIn("Access denied", r["error"])

    def test_denied_search(self):
        with mock.patch("orbit.orbit.core.policy_engine.check_tool", return_value=_decision(False, "no")):
            r = self.v.search_notes("x")
        self.assertIn("Access denied", r["error"])

    def test_mutate_engine_unavailable_fails_closed(self):
        with mock.patch("orbit.orbit.core.policy_engine.check_tool", side_effect=RuntimeError("down")):
            r = self.v.write_note("x.md", "hi")
        self.assertIn("blocked", r["error"])

    def test_read_engine_unavailable_fails_open(self):
        (self.root / "ok.md").write_text("hello", encoding="utf-8")
        with mock.patch("orbit.orbit.core.policy_engine.check_tool", side_effect=RuntimeError("down")):
            r = self.v.read_note("ok.md")
        self.assertEqual(r["content"], "hello")


class ReadWriteTests(Base):
    def test_read_missing(self):
        self.assertIn("not found", self.v.read_note("nope.md")["error"])

    def test_read_escape(self):
        self.assertIn("escapes vault root", self.v.read_note("../x.md")["error"])

    def test_read_success(self):
        (self.root / "n.md").write_text("---\ntags: [a]\n---\nBody", encoding="utf-8")
        r = self.v.read_note("n.md")
        self.assertEqual(r["frontmatter"]["tags"], "[a]")
        self.assertEqual(r["body"], "Body")
        self.assertGreater(r["size"], 0)

    def test_read_error(self):
        (self.root / "n.md").write_text("x", encoding="utf-8")
        with mock.patch.object(ov, "_split_frontmatter", side_effect=RuntimeError("bad")):
            r = self.v.read_note("n.md")
        self.assertEqual(r["error"], "bad")

    def test_write_success(self):
        r = self.v.write_note("sub/n.md", "content", tags=["#tag1"])
        self.assertTrue(r["ok"])
        text = (self.root / "sub" / "n.md").read_text(encoding="utf-8")
        self.assertIn("tags: [tag1]", text)
        self.assertIn("content", text)

    def test_write_bad_suffix(self):
        r = self.v.write_note("evil.py", "print(1)")
        self.assertIn("Markdown", r["error"])

    def test_write_escape(self):
        self.assertIn("escapes vault root", self.v.write_note("../evil.md", "x")["error"])

    def test_write_error(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("disk")):
            r = self.v.write_note("a.md", "x")
        self.assertEqual(r["error"], "disk")

    def test_markdown_alt_suffix(self):
        r = self.v.write_note("a.markdown", "x")
        self.assertTrue(r["ok"])


class DeleteTests(Base):
    def test_delete_success(self):
        (self.root / "d.md").write_text("x", encoding="utf-8")
        r = self.v.delete_note("d.md")
        self.assertTrue(r["ok"])
        self.assertFalse((self.root / "d.md").exists())

    def test_delete_missing(self):
        self.assertIn("not found", self.v.delete_note("nope.md")["error"])

    def test_delete_escape(self):
        self.assertIn("escapes vault root", self.v.delete_note("../x.md")["error"])

    def test_delete_error(self):
        (self.root / "d.md").write_text("x", encoding="utf-8")
        with mock.patch("pathlib.Path.unlink", side_effect=OSError("locked")):
            r = self.v.delete_note("d.md")
        self.assertEqual(r["error"], "locked")


class ListSearchTests(Base):
    def test_list_all(self):
        (self.root / "a.md").write_text("x", encoding="utf-8")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.markdown").write_text("y", encoding="utf-8")
        (self.root / "skip.txt").write_text("z", encoding="utf-8")
        r = self.v.list_notes()
        self.assertEqual(r["count"], 2)
        self.assertEqual(r["notes"], ["a.md", "sub/b.markdown"])

    def test_list_subdir(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.md").write_text("y", encoding="utf-8")
        r = self.v.list_notes("sub")
        self.assertEqual(r["notes"], ["sub/b.md"])

    def test_list_missing_subdir(self):
        r = self.v.list_notes("ghost")
        self.assertEqual(r["count"], 0)

    def test_list_error(self):
        with mock.patch("pathlib.Path.rglob", side_effect=OSError("boom")):
            r = self.v.list_notes()
        self.assertEqual(r["error"], "boom")

    def test_search_empty_query(self):
        self.assertIn("query required", self.v.search_notes("")["error"])

    def test_search_hits(self):
        (self.root / "a.md").write_text("---\nx: 1\n---\nhello ORBIT world", encoding="utf-8")
        (self.root / "b.md").write_text("nothing here", encoding="utf-8")
        r = self.v.search_notes("orbit")
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["hits"][0]["rel"], "a.md")
        self.assertIn("hello ORBIT", r["hits"][0]["snippet"])
        self.assertNotIn("\n", r["hits"][0]["snippet"])

    def test_search_limit(self):
        for i in range(3):
            (self.root / f"n{i}.md").write_text("match", encoding="utf-8")
        r = self.v.search_notes("match", limit=2)
        self.assertEqual(r["count"], 2)

    def test_search_skips_unreadable(self):
        (self.root / "a.md").write_text("match", encoding="utf-8")
        with mock.patch("pathlib.Path.read_text", side_effect=OSError("locked")):
            r = self.v.search_notes("match")
        self.assertEqual(r["count"], 0)

    def test_search_skips_non_markdown(self):
        (self.root / "a.txt").write_text("match", encoding="utf-8")
        (self.root / "b.md").write_text("match", encoding="utf-8")
        r = self.v.search_notes("match")
        self.assertEqual(r["count"], 1)
        self.assertEqual(r["hits"][0]["rel"], "b.md")

    def test_search_error(self):
        with mock.patch("pathlib.Path.rglob", side_effect=OSError("loop")):
            r = self.v.search_notes("x")
        self.assertEqual(r["error"], "loop")

    def test_get_status(self):
        (self.root / "a.md").write_text("x", encoding="utf-8")
        st = self.v.get_status()
        self.assertEqual(st["note_count"], 1)
        self.assertEqual(st["tool"], "obsidian")


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        root = Path(tempfile.mkdtemp()) / "v"
        with mock.patch("orbit.orbit.core.policy_engine.get_policy_engine") as gp, \
                mock.patch.object(ov, "_vault", None):
            gp.return_value.approve_path = mock.MagicMock()
            a = ov.get_obsidian_vault()
            b = ov.get_obsidian_vault()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
