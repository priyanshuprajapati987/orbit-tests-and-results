"""Deep coverage tests for orbit/orbit/core/self_improvement.py (Loop 67/2)."""

import json
import threading
import unittest
from pathlib import Path
from unittest import mock

import orbit.orbit.core.self_improvement as si


class SelfImprovementDeepTests(unittest.TestCase):
    def _make(self, tmp_path: Path):
        return si.SelfImprovement(storage_file=str(tmp_path / "si.json"))

    def test_load_save_error_branches_and_reload(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "si.json"
            p.write_text("{bad", encoding="utf-8")
            with mock.patch.object(si, "logger") as lg:
                obj = si.SelfImprovement(storage_file=str(p))
            self.assertEqual(obj._feedback, [])
            lg.error.assert_called()

            # save error branch
            obj2 = si.SelfImprovement(storage_file=str(Path(td) / "ok.json"))
            with mock.patch.object(Path, "write_text", side_effect=OSError("boom")), mock.patch.object(si, "logger") as lg2:
                res = obj2._save()
            self.assertFalse(res)
            lg2.error.assert_called()

            # reload with plans and lessons persisted (covers load plan/lesson branches)
            p2 = Path(td) / "reload.json"
            obj3 = si.SelfImprovement(storage_file=str(p2))
            plan = obj3.create_plan("ag1", "goal")
            obj3.add_feedback("ag1", "coding", "i", "o", 0.1, "bad")
            obj3._save()
            obj4 = si.SelfImprovement(storage_file=str(p2))
            self.assertIn(plan.id, obj4._plans)
            self.assertTrue(obj4._lessons)

    def test_feedback_lessons_context_and_patterns(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            obj = self._make(Path(td))

            # positive + neutral + negative
            f1 = obj.add_feedback("ag1", "coding", "write code", "bad output", 0.2, "missed edge case")
            self.assertEqual(f1.rating, "negative")
            f2 = obj.add_feedback("ag1", "coding", "write code", "ok", 0.8, "good")
            self.assertEqual(f2.rating, "positive")
            f3 = obj.add_feedback("ag1", "chat", "hello", "hi", 0.5, "")
            self.assertEqual(f3.rating, "neutral")

            # duplicate negative updates existing lesson and fills guidance when empty
            obj._lessons["ag1:coding"].guidance = ""
            obj.add_feedback("ag1", "coding", "x", "y", 0.1, "new guidance")
            lesson = obj._lessons["ag1:coding"]
            self.assertGreaterEqual(lesson.failure_count, 2)
            self.assertEqual(lesson.guidance, "new guidance")

            # lessons lookup and context
            lessons = obj.get_lessons("ag1", task_type="coding")
            self.assertTrue(lessons)
            ctx = obj.get_improvement_context("ag1", "coding")
            self.assertIn("prompt_hint", ctx)
            self.assertIn("avoid these pitfalls", ctx["prompt_hint"])
            ctx_empty = obj.get_improvement_context("ag1", "missing")
            self.assertEqual(ctx_empty["prompt_hint"], "")

            # auto lessons by query
            obj._lessons["ag1:coding"].failure_count = 3
            auto = obj.get_auto_lessons("please help with coding task")
            self.assertTrue(auto)

            # record lesson applied success/failure/missing
            lid = obj._lessons["ag1:coding"].id
            self.assertTrue(obj.record_lesson_applied(lid, True))
            self.assertTrue(obj.record_lesson_applied(lid, False))
            self.assertFalse(obj.record_lesson_applied("missing", True))

            # error patterns
            patterns = obj.analyze_error_patterns()
            self.assertIn("coding", patterns)
            self.assertIn("ag1", patterns["coding"]["agents"])
            self.assertTrue(patterns["coding"]["examples"])

            # feedback cap trim
            obj._feedback = obj._feedback * 500
            obj.add_feedback("ag1", "coding", "in", "out", 0.1, "c")
            self.assertLessEqual(len(obj._feedback), 2001)

    def test_plan_lifecycle_and_stats(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            obj = self._make(Path(td))

            # no data stats
            self.assertEqual(obj.get_stats()["total_feedback"], 0)

            plan = obj.create_plan("ag1", "improve")
            self.assertEqual(plan.status, "active")
            self.assertTrue(plan.strategies)

            # add feedback triggers auto_improve
            obj.add_feedback("ag1", "coding", "a", "b", 0.4, "bad")
            obj.add_feedback("ag1", "coding", "a2", "b2", 0.9, "better")
            p = obj.get_plan(plan.id)
            self.assertIsNotNone(p)
            self.assertGreaterEqual(p["iterations"], 1)
            self.assertGreaterEqual(p["best_score"], 0.9)

            # history cap
            active = obj._plans[plan.id]
            active.history = [{"iteration": i, "score": 0.1, "comment": "", "timestamp": "t"} for i in range(120)]
            obj.add_feedback("ag1", "coding", "a3", "b3", 0.2, "x")
            self.assertLessEqual(len(obj._plans[plan.id].history), 100)

            # plan queries
            self.assertTrue(obj.get_active_plans())
            self.assertTrue(obj.get_active_plans("ag1"))
            self.assertFalse(obj.get_active_plans("other"))

            # close plan
            self.assertTrue(obj.close_plan(plan.id))
            self.assertFalse(obj.close_plan("missing"))

            # feedback/trend/stats
            fb = obj.get_agent_feedback("ag1", limit=5)
            self.assertTrue(fb)
            trend = obj.get_agent_score_trend("ag1")
            self.assertIn(trend["trend"], {"improving", "declining", "stable"})
            self.assertEqual(obj.get_agent_score_trend("missing")["data_points"], 0)

            # make declining/stable cases
            obj.add_feedback("ag2", "t", "i", "o", 0.9)
            obj.add_feedback("ag2", "t", "i", "o", 0.1)
            trend2 = obj.get_agent_score_trend("ag2")
            self.assertIn(trend2["trend"], {"improving", "declining", "stable"})

            stats = obj.get_stats()
            self.assertEqual(stats["total_feedback"], len(obj._feedback))
            self.assertIn("by_agent", stats)

    def test_singleton_and_helpers(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            fake = si.SelfImprovement(storage_file=str(Path(td) / "s.json"))
            with mock.patch.object(si, "_si", None):
                with mock.patch.object(si, "SelfImprovement", return_value=fake) as ctor:
                    a = si.get_self_improvement()
                    b = si.get_self_improvement()
                self.assertIs(a, fake)
                self.assertIs(b, fake)
                ctor.assert_called_once()

            with mock.patch.object(si, "get_self_improvement", return_value=fake):
                fb = si.submit_feedback("ag", 0.2, comment="bad")
                self.assertEqual(fb.agent_id, "ag")
                stats = si.get_improvement_stats()
            self.assertIn("total_feedback", stats)


if __name__ == "__main__":
    unittest.main()
