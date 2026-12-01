"""Deep tests for orbit/orbit/core/battle_prep.py (Loop 45/5)."""
import random, time, unittest
from unittest import mock
from orbit.orbit.core import battle_prep as bp

class Tests(unittest.TestCase):
    def test_pick_random_task(self):
        t = bp.pick_random_task()
        self.assertIn(t, bp.BATTLE_TASKS)
    def test_pick_random_skill(self):
        s = bp.pick_random_skill()
        self.assertIn(s, bp.SKILLS)

    def test_run_battle_test(self):
        assistant = mock.MagicMock()
        assistant.process.return_value = "OK response here"
        with mock.patch("random.sample", return_value=["What is 2+2?", "Check my system info"]):
            r = bp.run_battle_test(assistant, tasks=2)
        self.assertEqual(r["total_tasks"], 2)
        self.assertEqual(r["passed"], 2)
        self.assertEqual(r["failed"], 0)
        self.assertEqual(r["pass_rate"], 100.0)
        self.assertTrue(r["avg_response_time"] >= 0)

    def test_run_battle_test_error(self):
        assistant = mock.MagicMock()
        assistant.process.side_effect = RuntimeError("boom")
        with mock.patch("random.sample", return_value=["What is 2+2?"]):
            r = bp.run_battle_test(assistant, tasks=1)
        self.assertEqual(r["passed"], 0)
        self.assertEqual(r["failed"], 1)
        self.assertEqual(r["results"][0]["error"], "boom")
        self.assertEqual(r["results"][0]["success"], False)

    def test_run_battle_test_empty_reply(self):
        assistant = mock.MagicMock()
        assistant.process.return_value = ""
        with mock.patch("random.sample", return_value=["What is 2+2?"]):
            r = bp.run_battle_test(assistant, tasks=1)
        self.assertEqual(r["passed"], 0)
    def test_run_battle_test_error_reply(self):
        assistant = mock.MagicMock()
        assistant.process.return_value = "[Error something]"
        with mock.patch("random.sample", return_value=["What is 2+2?"]):
            r = bp.run_battle_test(assistant, tasks=1)
        self.assertEqual(r["passed"], 0)

    def test_judge_score_s(self):
        result = {
            "pass_rate": 90, "avg_response_time": 1.5,
            "total_tasks": 2, "passed": 2,
            "results": [{"response_len": 100}, {"response_len": 200}],
        }
        r = bp.judge_score(result)
        self.assertEqual(r["grade"], "S")
        self.assertEqual(r["score"], 100)
        self.assertEqual(r["percentage"], 100.0)
        self.assertIn("Perfection: All tasks passed", r["feedback"])

    def test_judge_score_a(self):
        result = {
            "pass_rate": 80, "avg_response_time": 3.0,
            "total_tasks": 2, "passed": 1,
            "results": [{"response_len": 100}, {"response_len": 200}],
        }
        r = bp.judge_score(result)
        self.assertEqual(r["grade"], "A")
        self.assertEqual(r["score"], 80)

    def test_judge_score_b(self):
        result = {
            "pass_rate": 60, "avg_response_time": 7.0,
            "total_tasks": 2, "passed": 1,
            "results": [{"response_len": 10}, {"response_len": 20}],
        }
        r = bp.judge_score(result)
        self.assertEqual(r["grade"], "D")
        self.assertIn("Too brief", r["feedback"][2])

    def test_judge_score_c(self):
        result = {
            "pass_rate": 50, "avg_response_time": 12.0,
            "total_tasks": 2, "passed": 1,
            "results": [{"response_len": 1000}, {"response_len": 2000}],
        }
        r = bp.judge_score(result)
        self.assertEqual(r["grade"], "D")
        self.assertIn("Verbose", r["feedback"][2])

    def test_judge_score_d(self):
        result = {
            "pass_rate": 50, "avg_response_time": 12.0,
            "total_tasks": 2, "passed": 1,
            "results": [],
        }
        # avg_len 0 -> <50 -> Too brief
        r = bp.judge_score(result)
        self.assertEqual(r["grade"], "D")

    def test_battle_mode_prompt(self):
        r = bp.battle_mode_prompt()
        self.assertIn(r, bp.BATTLE_TASKS if False else [
            "Time to show them what ORBIT can do.",
            "Let's remind them why they should be nervous.",
            "Another day, another chance to dominate.",
            f"Ready when you are, {bp.TITLE}.",
            "Watch this.",
        ])

if __name__ == "__main__":
    unittest.main()
