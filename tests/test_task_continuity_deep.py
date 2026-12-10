"""Deep tests for orbit/orbit/core/task_continuity.py (Loop 75/6)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import task_continuity as tc


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(tc, "_DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.cont = tc.TaskContinuity()


class DataclassTests(unittest.TestCase):
    def test_task_step_defaults(self):
        step = tc.TaskStep("do it", "agent")
        self.assertEqual(step.status, "pending")
        self.assertIsNone(step.result)
        self.assertEqual(step.timestamp, 0)

    def test_active_task_defaults(self):
        task = tc.ActiveTask("id", "goal")
        self.assertEqual(task.steps, [])
        self.assertEqual(task.current_step, 0)
        self.assertEqual(task.status, "active")
        self.assertEqual(task.context, {})


class StartTaskTests(Base):
    def test_start_with_steps(self):
        task_id = self.cont.start_task("build it", ["a", "b"])
        task = self.cont._active_tasks[task_id]
        self.assertEqual([s.description for s in task.steps], ["a", "b"])
        self.assertEqual(task.created_at > 0, True)
        self.assertTrue((self.dir / "tasks.json").exists())

    def test_start_without_steps(self):
        task_id = self.cont.start_task("build it")
        self.assertEqual(self.cont._active_tasks[task_id].steps, [])

    def test_counter_increments(self):
        first = self.cont.start_task("a")
        second = self.cont.start_task("b")
        self.assertNotEqual(first, second)
        self.assertEqual(self.cont._task_counter, 2)


class AutoDetectTests(Base):
    def test_step_indicators_create_task(self):
        task_id = self.cont.auto_detect_and_start(
            "first create alpha, then build beta, finally test gamma"
        )
        self.assertIsNotNone(task_id)
        self.assertGreaterEqual(len(self.cont._active_tasks[task_id].steps), 2)

    def test_marker_pattern_creates_task(self):
        task_id = self.cont.auto_detect_and_start("create the database, then write the api")
        self.assertIsNotNone(task_id)

    def test_comma_list_pattern_creates_task(self):
        task_id = self.cont.auto_detect_and_start("create alpha, build beta, test gamma")
        self.assertIsNotNone(task_id)

    def test_explicit_step_numbering_creates_task(self):
        task_id = self.cont.auto_detect_and_start(
            "step 1 setup repo, and then step 2 deploy app"
        )
        self.assertIsNotNone(task_id)

    def test_plain_query_returns_none(self):
        self.assertIsNone(self.cont.auto_detect_and_start("hello there"))

    def test_multi_detected_but_too_few_steps(self):
        # commas with a verb flag multi-step, but fragments are too short to keep
        self.assertIsNone(self.cont.auto_detect_and_start("create a,b,c"))

    def test_extract_steps_cleans_connectors(self):
        steps = self.cont._extract_steps("first write parser, then build lexer, finally run tests")
        self.assertEqual(len(steps), 3)
        self.assertTrue(steps[0].startswith("write parser"))
        self.assertIn("build lexer", steps[1])

    def test_extract_steps_and_split_fallback(self):
        steps = self.cont._extract_steps("write alpha) and build beta")
        self.assertGreaterEqual(len(steps), 2)

    def test_extract_steps_caps_at_ten(self):
        query = "do alpha, " + ", ".join(f"build item{i}xx" for i in range(15))
        self.assertLessEqual(len(self.cont._extract_steps(query)), 10)

    def test_extract_goal_truncates(self):
        goal = self.cont._extract_goal("x" * 150)
        self.assertEqual(len(goal), 103)
        self.assertTrue(goal.endswith("..."))

    def test_extract_goal_first_sentence(self):
        self.assertEqual(self.cont._extract_goal("do this. then that"), "do this")


class AdvanceTests(Base):
    def test_not_continuation(self):
        self.cont.start_task("goal", ["a", "b"])
        self.assertIsNone(self.cont.advance_on_continuation("hello"))

    def test_no_active_task(self):
        self.assertIsNone(self.cont.advance_on_continuation("then do it"))

    def test_defensive_no_active_even_if_continuation(self):
        with mock.patch.object(self.cont, "is_continuation", return_value=True):
            self.assertIsNone(self.cont.advance_on_continuation("then do it"))

    def test_marks_next_pending_step(self):
        task_id = self.cont.start_task("goal", ["a", "b"])
        result = self.cont.advance_on_continuation("then do it")
        self.assertEqual(result, "a")
        step = self.cont._active_tasks[task_id].steps[0]
        self.assertEqual(step.status, "in_progress")
        self.assertIn("continuation noted", step.result)

    def test_no_pending_returns_last_step(self):
        task_id = self.cont.start_task("goal", ["a", "b"])
        task = self.cont._active_tasks[task_id]
        task.steps[0].status = "completed"
        task.steps[1].status = "completed"
        self.assertEqual(self.cont.advance_on_continuation("next please"), "b")

    def test_task_without_steps_returns_none(self):
        self.cont.start_task("goal")
        self.assertIsNone(self.cont.advance_on_continuation("next please"))


class UpdateStepTests(Base):
    def test_unknown_task_is_noop(self):
        self.assertIsNone(self.cont.update_step("nope", 0, "agent", "completed"))

    def test_out_of_range_index_is_noop(self):
        task_id = self.cont.start_task("goal", ["a"])
        self.cont.update_step(task_id, 5, "agent", "completed")
        self.assertEqual(self.cont._active_tasks[task_id].steps[0].status, "pending")

    def test_completed_advances_current_step(self):
        task_id = self.cont.start_task("goal", ["a", "b", "c"])
        self.cont.update_step(task_id, 0, "agent", "completed", result="ok")
        task = self.cont._active_tasks[task_id]
        self.assertEqual(task.current_step, 1)
        self.assertEqual(task.steps[0].result, "ok")
        self.assertEqual(task.steps[0].agent, "agent")

    def test_completion_caps_current_step(self):
        task_id = self.cont.start_task("goal", ["a"])
        self.cont.update_step(task_id, 0, "agent", "completed")
        self.assertEqual(self.cont._active_tasks[task_id].current_step, 0)

    def test_completing_all_marks_task_completed(self):
        task_id = self.cont.start_task("goal", ["a", "b"])
        self.cont.update_step(task_id, 0, "agent", "completed")
        self.cont.update_step(task_id, 1, "agent", "completed")
        task = self.cont._active_tasks[task_id]
        self.assertEqual(task.status, "completed")
        self.assertEqual(self.cont._completed_tasks[-1]["id"], task_id)
        self.assertIsNone(self.cont.get_current_task())

    def test_completed_history_capped_at_twenty(self):
        for _ in range(21):
            task_id = self.cont.start_task("goal", ["only"])
            self.cont.update_step(task_id, 0, "agent", "completed")
        self.assertEqual(len(self.cont._completed_tasks), 20)


class QueryTests(Base):
    def test_current_task_none(self):
        self.assertIsNone(self.cont.get_current_task())

    def test_current_task_payload(self):
        task_id = self.cont.start_task("goal", ["a", "b"])
        self.cont.update_step(task_id, 0, "agent", "completed")
        current = self.cont.get_current_task()
        self.assertEqual(current["id"], task_id)
        self.assertEqual(current["total_steps"], 2)
        self.assertEqual(current["progress"], 0.5)
        self.assertEqual(current["steps"][0]["status"], "completed")

    def test_next_step_none_when_no_task(self):
        self.assertIsNone(self.cont.get_next_step())

    def test_next_step_pending(self):
        self.cont.start_task("goal", ["a", "b"])
        self.assertEqual(self.cont.get_next_step(), "a")

    def test_next_step_none_when_all_done(self):
        task_id = self.cont.start_task("goal", ["a"])
        self.cont.update_step(task_id, 0, "agent", "completed")
        self.assertIsNone(self.cont.get_next_step())

    def test_context_roundtrip(self):
        task_id = self.cont.start_task("goal")
        self.cont.add_context(task_id, "file", "a.py")
        self.assertEqual(self.cont.get_context(task_id), {"file": "a.py"})

    def test_context_missing_task(self):
        self.cont.add_context("nope", "file", "a.py")
        self.assertEqual(self.cont.get_context("nope"), {})

    def test_is_continuation_no_task(self):
        self.assertFalse(self.cont.is_continuation("then continue"))

    def test_is_continuation_patterns(self):
        self.cont.start_task("goal", ["a"])
        for query in ("then do it", "next one", "continue", "phir karo", "uske baad"):
            self.assertTrue(self.cont.is_continuation(query))

    def test_is_continuation_plain_query(self):
        self.cont.start_task("goal", ["a"])
        self.assertFalse(self.cont.is_continuation("hello there"))

    def test_abandon_task(self):
        task_id = self.cont.start_task("goal", ["a"])
        self.cont.abandon_task(task_id)
        self.assertEqual(self.cont._active_tasks[task_id].status, "abandoned")

    def test_abandon_missing_task(self):
        self.cont.abandon_task("nope")

    def test_stats(self):
        active = self.cont.start_task("goal", ["a"])
        done = self.cont.start_task("goal2", ["b"])
        self.cont.update_step(done, 0, "agent", "completed")
        stats = self.cont.get_stats()
        self.assertEqual(stats["active_tasks"], 1)
        self.assertEqual(stats["completed_tasks"], 1)
        self.assertEqual(stats["total_tracked"], 2)
        self.assertEqual(self.cont._active_tasks[active].status, "active")


class SummaryTests(Base):
    def test_summary_empty(self):
        self.assertEqual(self.cont.get_task_summary(), "")

    def test_summary_with_task(self):
        task_id = self.cont.start_task("goal", ["a", "b"])
        self.cont.update_step(task_id, 0, "agent", "completed")
        summary = self.cont.get_task_summary()
        self.assertIn("goal", summary)
        self.assertIn("Progress: 1/2", summary)
        self.assertIn("Next: b", summary)

    def test_summary_all_done(self):
        task_id = self.cont.start_task("goal", ["a"])
        self.cont.update_step(task_id, 0, "agent", "completed")
        self.cont._active_tasks[task_id].status = "active"
        summary = self.cont.get_task_summary()
        self.assertIn("all done", summary)

    def test_llm_context_empty(self):
        self.assertEqual(self.cont.get_task_context_for_llm(), "")

    def test_llm_context_marks_statuses(self):
        task_id = self.cont.start_task("goal", ["a", "b", "c"])
        task = self.cont._active_tasks[task_id]
        task.steps[0].status = "completed"
        task.steps[1].status = "running"
        text = self.cont.get_task_context_for_llm()
        self.assertIn("Step 1: a [done]", text)
        self.assertIn("Step 2: b [active]", text)
        self.assertIn("Step 3: c [pending]", text)
        self.assertIn("--> Step 1", text)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(tc, "_DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_save_failure_logs(self):
        cont = tc.TaskContinuity()
        with mock.patch.object(tc, "atomic_write_text", side_effect=OSError("disk")), \
                mock.patch.object(tc.logger, "error") as err:
            cont.start_task("goal")
        err.assert_called_once()

    def test_load_roundtrip(self):
        cont = tc.TaskContinuity()
        task_id = cont.start_task("goal", ["a", "b"])
        cont.add_context(task_id, "k", "v")
        cont.update_step(task_id, 0, "agent", "completed")
        cont._task_counter = 7
        cont._save()

        restored = tc.TaskContinuity()
        task = restored._active_tasks[task_id]
        self.assertEqual(task.goal, "goal")
        self.assertEqual([s.description for s in task.steps], ["a", "b"])
        self.assertEqual(task.steps[0].status, "completed")
        self.assertEqual(task.context, {"k": "v"})
        self.assertEqual(restored._task_counter, 7)

    def test_load_with_completed_tasks(self):
        (self.dir / "tasks.json").write_text(
            json.dumps(
                {
                    "counter": 3,
                    "completed_tasks": [{"id": "t"}],
                    "active_tasks": {},
                }
            ),
            encoding="utf-8",
        )
        cont = tc.TaskContinuity()
        self.assertEqual(cont._task_counter, 3)
        self.assertEqual(cont._completed_tasks, [{"id": "t"}])

    def test_load_corrupt_file_ignored(self):
        (self.dir / "tasks.json").write_text("not-json", encoding="utf-8")
        cont = tc.TaskContinuity()
        self.assertEqual(cont._active_tasks, {})

    def test_load_no_file(self):
        cont = tc.TaskContinuity()
        self.assertEqual(cont._active_tasks, {})
        self.assertEqual(cont._task_counter, 0)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(tc, "_continuity", None), \
                mock.patch.object(tc.TaskContinuity, "__init__", return_value=None):
            first = tc.get_task_continuity()
            self.assertIs(first, tc.get_task_continuity())
