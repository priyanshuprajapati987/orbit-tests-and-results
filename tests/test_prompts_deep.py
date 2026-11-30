"""Deep tests for orbit/orbit/core/prompts.py (Loop 36/2)."""
import unittest
from unittest import mock
from orbit.orbit.core import prompts as pr

class SystemPromptTests(unittest.TestCase):
    def test_known(self):
        self.assertEqual(pr.system_prompt_for("reasoning"), pr.REASONING_PROMPT)
        self.assertEqual(pr.system_prompt_for("code"), pr.CODING_PROMPT)
        self.assertEqual(pr.system_prompt_for("math"), pr.REASONING_PROMPT)
        self.assertEqual(pr.system_prompt_for("facts"), pr.FACTS_PROMPT)
        self.assertEqual(pr.system_prompt_for("chat"), pr.GENERAL_PROMPT)
    def test_unknown(self):
        self.assertEqual(pr.system_prompt_for("foo"), pr.GENERAL_PROMPT)
    def test_none(self):
        self.assertEqual(pr.system_prompt_for(None), pr.GENERAL_PROMPT)
    def test_case(self):
        self.assertEqual(pr.system_prompt_for("REASONING"), pr.REASONING_PROMPT)
    def test_adaptive_skill(self):
        r = pr.system_prompt_for("general", {"skill_level": "expert"})
        self.assertIn("detailed technical depth", r)
        r2 = pr.system_prompt_for("general", {"skill_level": "beginner"})
        self.assertIn("Explain simply", r2)
    def test_adaptive_topics(self):
        r = pr.system_prompt_for("general", {"recent_topics": ["a", "b", "c", "d"]})
        self.assertIn("User's recent interests: a, b, c", r)
    def test_adaptive_style(self):
        r = pr.system_prompt_for("general", {"response_style": "concise"})
        self.assertIn("Preferred style: concise", r)
    def test_adaptive_unknown_keys(self):
        r = pr.system_prompt_for("general", {"foo": "bar"})
        self.assertEqual(r, pr.GENERAL_PROMPT)

    def test_adaptive_empty(self):
        r = pr.system_prompt_for("general", {})
        self.assertEqual(r, pr.GENERAL_PROMPT)
    def test_adaptive_none(self):
        r = pr.system_prompt_for("general", None)
        self.assertEqual(r, pr.GENERAL_PROMPT)

class SkillLevelTests(unittest.TestCase):
    def test_expert(self):
        mem = mock.MagicMock()
        mem.get_stats.return_value = {"avg_query_length": 30}
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=mem):
            self.assertEqual(pr.get_user_skill_level(), "expert")
    def test_beginner(self):
        mem = mock.MagicMock()
        mem.get_stats.return_value = {"avg_query_length": 3}
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=mem):
            self.assertEqual(pr.get_user_skill_level(), "beginner")
    def test_intermediate(self):
        mem = mock.MagicMock()
        mem.get_stats.return_value = {"avg_query_length": 10}
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=mem):
            self.assertEqual(pr.get_user_skill_level(), "intermediate")
    def test_no_get_stats(self):
        mem = mock.MagicMock(spec=[])  # no get_stats
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=mem):
            self.assertEqual(pr.get_user_skill_level(), "intermediate")
    def test_exception(self):
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", side_effect=RuntimeError("boom")):
            self.assertEqual(pr.get_user_skill_level(), "intermediate")

if __name__ == "__main__":
    unittest.main()
