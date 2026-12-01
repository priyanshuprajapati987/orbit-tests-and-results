"""Deep tests for orbit/orbit/websearch.py (Loop 44/3)."""
import unittest
from unittest import mock
from orbit.orbit import websearch as ws

class IsUrlTests(unittest.TestCase):
    def test_url(self):
        self.assertTrue(ws.is_url("https://example.com"))
        self.assertTrue(ws.is_url("example.com/path"))
        self.assertFalse(ws.is_url("hello world"))

class SearchTests(unittest.TestCase):
    def test_known_engine(self):
        with mock.patch("webbrowser.open") as wb:
            url = ws.search("python tutorial", "google")
        self.assertEqual(url, "https://www.google.com/search?q=python+tutorial")
        wb.assert_called_once_with(url)
    def test_unknown_engine(self):
        with mock.patch("webbrowser.open") as wb:
            url = ws.search("q", "nope")
        self.assertIsNone(url)
        wb.assert_not_called()

class OpenUrlTests(unittest.TestCase):
    def test_with_scheme(self):
        with mock.patch("webbrowser.open") as wb:
            url = ws.open_url("https://example.com")
        self.assertEqual(url, "https://example.com")
        wb.assert_called_once_with("https://example.com")
    def test_without_scheme(self):
        with mock.patch("webbrowser.open") as wb:
            url = ws.open_url("example.com")
        self.assertEqual(url, "https://example.com")
        wb.assert_called_once_with("https://example.com")

class ParseTextTests(unittest.TestCase):
    def test_open_url(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("open https://example.com")
        self.assertEqual(r["type"], "action")
        self.assertIn("url", r)
    def test_open_shortcut(self):
        with mock.patch("webbrowser.open") as wb:
            r = ws.parse_text("open github")
        self.assertEqual(r["type"], "action")
        self.assertEqual(r["url"], "https://github.com")
        wb.assert_called_once_with("https://github.com")
    def test_open_unknown_site_search(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("open foo bar")
        self.assertEqual(r["type"], "action")
        self.assertIn("url", r)
    def test_search_engine_query(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("search python on youtube")
        self.assertEqual(r["type"], "action")
        self.assertIn("youtube", r["result"].lower())
    def test_engine_search_query(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("youtube search react")
        self.assertEqual(r["type"], "action")
    def test_search_default(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("search python tutorial")
        self.assertEqual(r["type"], "action")
    def test_open_shortcut_bare(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("github")
        self.assertEqual(r["type"], "action")
        self.assertEqual(r["url"], "https://github.com")
    def test_unknown(self):
        with mock.patch("webbrowser.open"):
            r = ws.parse_text("blah blah xyz")
        self.assertEqual(r["type"], "info")

class SearchAndRespondTests(unittest.TestCase):
    def test_known(self):
        with mock.patch("webbrowser.open"):
            r = ws.search_and_respond("q", "google")
        self.assertEqual(r["type"], "action")
    def test_unknown_engine(self):
        with mock.patch("webbrowser.open"):
            r = ws.search_and_respond("q", "nope")
        self.assertEqual(r["type"], "info")
        self.assertIn("nahi mila", r["result"])

if __name__ == "__main__":
    unittest.main()
