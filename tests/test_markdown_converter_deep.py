"""Deep tests for orbit/orbit/core/markdown_converter.py (Loop 33/1)."""
import unittest
from unittest import mock
from orbit.orbit.core import markdown_converter as mc

class Tests(unittest.TestCase):
    def setUp(self): self.c = mc.MarkdownConverter()
    def test_has_markdown(self):
        self.assertTrue(mc.HAS_MARKDOWN)
    def test_to_html(self):
        r = self.c.to_html("# Hello")
        self.assertIn("html", r)
        self.assertIn("length", r)
        self.assertIn("<h1", r["html"])
    def test_extract_toc(self):
        r = self.c.extract_toc("# H1\n## H2\n### H3")
        self.assertEqual(r["count"], 3)
        self.assertEqual(r["toc"][0], {"level": 1, "text": "H1"})
    def test_extract_toc_empty(self):
        r = self.c.extract_toc("no headings")
        self.assertEqual(r, {"toc": [], "count": 0})
    def test_strip_markdown(self):
        text = "# Title\n**bold** and *italic* [link](url) `code`"
        r = self.c.strip_markdown(text)
        self.assertNotIn("**", r["text"])
        self.assertIn("bold", r["text"])
        self.assertIn("link", r["text"])
    def test_strip_code_block(self):
        text = "before\n```\ncode here\n```\nafter"
        r = self.c.strip_markdown(text)
        self.assertTrue(isinstance(r["text"], str))
    def test_no_markdown_to_html(self):
        with mock.patch.object(mc, "HAS_MARKDOWN", False):
            r = self.c.to_html("# hi")
        self.assertEqual(r, {"error": "markdown not installed. Run: pip install markdown"})
    def test_no_markdown_toc(self):
        with mock.patch.object(mc, "HAS_MARKDOWN", False):
            r = self.c.extract_toc("# hi")
        self.assertEqual(r, {"error": "markdown not installed"})
    def test_singleton(self):
        mc._md = None
        a = mc.get_markdown_converter(); b = mc.get_markdown_converter()
        self.assertIs(a, b)
        mc._md = None

if __name__ == "__main__":
    unittest.main()
