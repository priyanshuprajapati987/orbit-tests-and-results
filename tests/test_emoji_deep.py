"""Deep tests for orbit/orbit/emoji.py (Loop 57/2)."""

import unittest

from orbit.orbit import emoji as em


class SearchTests(unittest.TestCase):
    def test_search_returns_match(self):
        results = em.search("happy")
        self.assertTrue(results)
        self.assertTrue(all("emoji" in r and "keyword" in r for r in results))

    def test_search_case_and_whitespace_insensitive(self):
        self.assertEqual(em.search("  HEART "), em.search("heart"))

    def test_search_caps_at_twenty(self):
        # "e" is a substring of many keywords.
        self.assertLessEqual(len(em.search("e")), 20)

    def test_search_no_match_empty(self):
        self.assertEqual(em.search("zzzzzzzz"), [])

    def test_search_format_with_results(self):
        text = em.search_format("fire")
        self.assertIn("Emoji results for 'fire'", text)
        self.assertIn(":fire:", text)

    def test_search_format_no_results_message(self):
        # Line 297: the no-results early return.
        text = em.search_format("zzzzzzzz")
        self.assertEqual(text, "😕 'zzzzzzzz' ke liye koi emoji nahi mila.")


class ParseTextTests(unittest.TestCase):
    def test_parse_text_strips_command_words(self):
        parsed = em.parse_text("search emoji heart")
        self.assertEqual(parsed["type"], "result")
        self.assertIn("heart", parsed["result"])

    def test_parse_text_voice_phrase(self):
        parsed = em.parse_text("find emoji fire")
        self.assertEqual(parsed["type"], "result")
        self.assertIn(":fire:", parsed["result"])

    def test_parse_text_empty_gives_help(self):
        # Line 309: empty query after stripping commands.
        parsed = em.parse_text("search emoji")
        self.assertEqual(parsed["type"], "info")
        self.assertIn("Kaunsa emoji", parsed["result"])

    def test_parse_text_dhund_variant(self):
        parsed = em.parse_text("dhund smile")
        self.assertEqual(parsed["type"], "result")


class RandomTests(unittest.TestCase):
    def test_get_random_is_a_known_emoji(self):
        self.assertIn(em.get_random(), set(em.EMOJI_MAP.values()))


if __name__ == "__main__":
    unittest.main()
