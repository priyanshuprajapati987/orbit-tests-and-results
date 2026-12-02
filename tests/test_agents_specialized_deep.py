"""Deep tests for orbit/orbit/agents/specialized.py re-export shim (Loop 58/3)."""

import unittest

from orbit.orbit.agents import specialized


class SpecializedShimTests(unittest.TestCase):
    def test_all_exports_present(self):
        expected = {
            "TaskAgent", "CodeAgent", "ResearchAgent", "WritingAgent", "SEOAgent",
            "FineTuneAgent", "ThumbnailAgent", "ScreenAgent", "SocialAgent",
            "MeetingAgent", "QuarantineAgent", "LogAnalystAgent",
            "CoordinationAgent", "DecisionAgent", "SecurityAgent", "MemoryAgent",
            "HermesAgent",
        }
        self.assertEqual(set(specialized.__all__), expected)
        for name in expected:
            self.assertTrue(hasattr(specialized, name), name)

    def test_exports_are_classes(self):
        for name in specialized.__all__:
            self.assertTrue(isinstance(getattr(specialized, name), type), name)

    def test_reexports_match_source_modules(self):
        from orbit.orbit.agents import media_agents, research_agents, task_agents, utility_agents

        self.assertIs(specialized.TaskAgent, task_agents.TaskAgent)
        self.assertIs(specialized.MeetingAgent, media_agents.MeetingAgent)
        self.assertIs(specialized.SEOAgent, research_agents.SEOAgent)
        self.assertIs(specialized.HermesAgent, utility_agents.HermesAgent)


if __name__ == "__main__":
    unittest.main()
