"""Deep tests for orbit/orbit/core/personality.py (Loop 63/6)."""

import importlib
import sys
import unittest
from unittest import mock

from orbit.orbit.core import personality as p


class LoadSoulTests(unittest.TestCase):
    def test_missing_soul_uses_default(self):
        fake_path = mock.MagicMock()
        fake_path.exists.return_value = False
        with mock.patch.object(p, "SOUL_PATH", fake_path):
            per = p.orbitPersonality()
        self.assertEqual(per.soul_content, "")
        self.assertEqual(per.personality_prompt, per._default_personality())

    def test_existing_soul_builds_prompt(self):
        fake_path = mock.MagicMock()
        fake_path.exists.return_value = True
        fake_path.read_text.return_value = "## Core\nbe sharp\n## Voice\nshort"
        with mock.patch.object(p, "SOUL_PATH", fake_path):
            per = p.orbitPersonality()
        self.assertIn("be sharp", per.soul_content)
        self.assertIn("Very Efficient System", per.personality_prompt)
        self.assertEqual(per.get_soul_section("Core"), "be sharp")
        self.assertEqual(per.get_soul_section("Voice"), "short")
        self.assertEqual(per.get_soul_section("Missing"), "")

    def test_read_failure_uses_default(self):
        fake_path = mock.MagicMock()
        fake_path.exists.return_value = True
        fake_path.read_text.side_effect = OSError("denied")
        with mock.patch.object(p, "SOUL_PATH", fake_path):
            per = p.orbitPersonality()
        self.assertEqual(per.personality_prompt, per._default_personality())

    def test_soul_section_without_content(self):
        per = p.orbitPersonality.__new__(p.orbitPersonality)
        per.soul_content = ""
        self.assertEqual(per.get_soul_section("Core"), "")


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.per = p.orbitPersonality.__new__(p.orbitPersonality)
        self.per.soul_content = ""
        self.per.personality_prompt = "BASE"

    def test_system_prompt_without_base(self):
        out = self.per.get_system_prompt()
        self.assertTrue(out.startswith("BASE"))
        self.assertIn("TONE: Balanced", out)

    def test_system_prompt_with_base_and_known_tone(self):
        out = self.per.get_system_prompt("do x", "coding")
        self.assertIn("ADDITIONAL INSTRUCTIONS:\ndo x", out)
        self.assertIn("code-focused", out)

    def test_tone_unknown_falls_back(self):
        self.assertIn("TONE: Balanced", self.per._get_tone("bogus"))
        self.assertIn("TONE: Balanced", self.per._get_tone("general"))

    def test_all_tones_present(self):
        for name in (
            "coding",
            "reasoning",
            "writing",
            "chat",
            "search",
            "voice",
            "fast",
            "general",
            "emergency",
            "success",
        ):
            self.assertTrue(self.per._get_tone(name).startswith("TONE:"))


class BootMessageTests(unittest.TestCase):
    def setUp(self):
        self.per = p.orbitPersonality.__new__(p.orbitPersonality)

    def _boot(self, hour):
        fake_dt = mock.MagicMock()
        fake_dt.now.return_value.hour = hour
        with mock.patch.object(p, "datetime", fake_dt):
            return self.per.get_boot_message()

    def test_morning(self):
        self.assertIn("Good morning", self._boot(6))

    def test_afternoon(self):
        self.assertIn("Good afternoon", self._boot(13))

    def test_evening(self):
        self.assertIn("Good evening", self._boot(19))

    def test_night(self):
        self.assertIn("Good night", self._boot(23))

    def test_contains_counts(self):
        msg = self._boot(10)
        self.assertIn(f"ORBIT v{p.ORBIT_VERSION}", msg)
        self.assertIn(f"{p.SYSTEMS_COUNT} systems", msg)
        self.assertIn(f"{p.AGENTS_COUNT} agents", msg)


class ResponseTests(unittest.TestCase):
    def setUp(self):
        self.per = p.orbitPersonality.__new__(p.orbitPersonality)
        self.per.soul_content = ""
        self.per.personality_prompt = ""

    def test_emergency_response(self):
        self.assertIn("we have a situation", self.per.emergency_response("boom"))

    def test_success_response(self):
        self.assertIn("Anything else", self.per.success_response("done"))

    def test_filter_response_empty(self):
        self.assertEqual(self.per.filter_response(""), "")

    def test_filter_response_already_titled(self):
        text = f"{p.TITLE}, this is fine and this text is definitely longer than fifty chars"
        self.assertEqual(self.per.filter_response(text), text)

    def test_filter_response_short_untouched(self):
        self.assertEqual(self.per.filter_response("short"), "short")

    def test_filter_response_long_prefixed(self):
        text = "x" * 60
        self.assertEqual(self.per.filter_response(text), f"{p.TITLE}, {text}")

    def test_filter_response_non_chat_untouched(self):
        text = "x" * 60
        self.assertEqual(self.per.filter_response(text, "coding"), text)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = p._personality
        p._personality = None
        self.addCleanup(setattr, p, "_personality", self._saved)

    def test_get_personality_caches(self):
        fake_path = mock.MagicMock()
        fake_path.exists.return_value = False
        with mock.patch.object(p, "SOUL_PATH", fake_path):
            first = p.get_personality()
        self.assertIsInstance(first, p.orbitPersonality)
        self.assertIs(p.get_personality(), first)

    def test_module_wrappers_delegate(self):
        m = mock.MagicMock()
        m.get_boot_message.return_value = "boot"
        m.get_system_prompt.return_value = "sys"
        m.emergency_response.return_value = "em"
        m.success_response.return_value = "ok"
        p._personality = m

        self.assertEqual(p.get_boot_message(), "boot")
        self.assertEqual(p.get_system_prompt("base", "chat"), "sys")
        self.assertEqual(p.emergency_response("err"), "em")
        self.assertEqual(p.success_response("res"), "ok")
        m.get_system_prompt.assert_called_once_with("base", "chat")

    def test_version_fallback_when_import_fails(self):
        saved = p.ORBIT_VERSION
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.version": None}):
            importlib.reload(p)
            self.assertEqual(p.ORBIT_VERSION, "3.7.0")
        importlib.reload(p)
        self.assertEqual(p.ORBIT_VERSION, saved)


if __name__ == "__main__":
    unittest.main()
