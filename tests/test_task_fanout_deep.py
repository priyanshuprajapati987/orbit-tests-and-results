"""Deep tests for orbit/orbit/core/task_fanout.py (Loop 74/1)."""

import time
import unittest
from unittest import mock

from orbit.orbit.core import task_fanout as tf


class SubTaskTests(unittest.TestCase):
    def test_defaults(self):
        st = tf.SubTask()
        self.assertEqual(len(st.id), 8)
        self.assertEqual(st.status, "pending")
        self.assertEqual(st.duration_ms, 0.0)

    def test_fanout_result_defaults(self):
        r = tf.FanOutResult(goal="x")
        self.assertEqual(r.goal, "x")
        self.assertEqual(len(r.task_id), 8)
        self.assertEqual(r.subtasks, [])


class ExecuteTests(unittest.TestCase):
    def test_success_default_consolidate(self):
        f = tf.TaskFanOut(max_workers=2)
        r = f.execute(
            "goal",
            [
                {"description": "a", "fn": lambda x: x * 2, "args": (2,)},
                {"description": "b", "fn": lambda: "ok"},
            ],
        )
        self.assertEqual(r.success_count, 2)
        self.assertEqual(r.failure_count, 0)
        self.assertIn("Fan-out Results for: goal", r.consolidated_result)
        self.assertIn("[+] a", r.consolidated_result)
        self.assertIn("-> 4", r.consolidated_result)
        self.assertEqual(len(r.subtasks), 2)
        self.assertEqual(f.get_active_count(), 0)

    def test_missing_fn_marked_failed(self):
        f = tf.TaskFanOut()
        r = f.execute("g", [{"description": "no-fn"}, {"description": "n", "fn": 42}])
        self.assertEqual(r.failure_count, 2)
        self.assertEqual(r.success_count, 0)
        for st in r.subtasks:
            self.assertEqual(st["status"], "failed")
            self.assertEqual(st["error"], "no callable provided (fn=None)")
            self.assertTrue(st["completed_at"])

    def test_task_raises_marks_failed_and_truncates(self):
        f = tf.TaskFanOut()

        def boom():
            raise RuntimeError("E" * 900)

        r = f.execute("g", [{"description": "boom", "fn": boom}])
        self.assertEqual(r.failure_count, 1)
        st = r.subtasks[0]
        self.assertEqual(st["status"], "failed")
        self.assertLessEqual(len(st["error"]), 500)
        self.assertIn("ERROR:", r.consolidated_result)

    def test_custom_consolidator(self):
        f = tf.TaskFanOut()
        seen = {}

        def consolidator(res):
            seen["goal"] = res.goal
            return "custom"

        r = f.execute("cg", [{"description": "a", "fn": lambda: 1}], consolidator=consolidator)
        self.assertEqual(r.consolidated_result, "custom")
        self.assertEqual(seen["goal"], "cg")

    def test_timeout_marks_failed(self):
        f = tf.TaskFanOut()
        fut = mock.MagicMock()
        fut.result.side_effect = TimeoutError("slow")
        executor = mock.MagicMock()
        executor.__enter__.return_value = executor
        executor.submit.return_value = fut
        with mock.patch.object(tf, "ThreadPoolExecutor", return_value=executor):
            r = f.execute("g", [{"description": "slow", "fn": lambda: 1}])
        self.assertEqual(r.failure_count, 1)
        self.assertEqual(r.subtasks[0]["status"], "failed")
        self.assertIn("slow", r.subtasks[0]["error"])

    def test_unparseable_started_at_is_tolerated(self):
        f = tf.TaskFanOut()

        class _BadDatetime:
            @staticmethod
            def now():
                from datetime import datetime

                return datetime.now()

            @staticmethod
            def fromisoformat(value):
                raise ValueError("bad")

        with mock.patch.object(tf, "datetime", _BadDatetime):
            r = f.execute("g", [{"description": "a", "fn": lambda: 1}])
        self.assertEqual(r.success_count, 1)
        self.assertEqual(r.subtasks[0]["duration_ms"], 0.0)

    def test_empty_tasks(self):
        f = tf.TaskFanOut()
        r = f.execute("nothing", [])
        self.assertEqual(r.subtasks, [])
        self.assertEqual(r.success_count, 0)
        self.assertIn("Total: 0 succeeded, 0 failed", r.consolidated_result)

    def test_kwargs_passed_through(self):
        f = tf.TaskFanOut()
        r = f.execute("kw", [{"description": "kw", "fn": lambda a, b=0: a + b, "args": (1,), "kwargs": {"b": 2}}])
        self.assertEqual(r.subtasks[0]["result"], 3)

    def test_safe_call_direct(self):
        f = tf.TaskFanOut()
        self.assertEqual(f._safe_call(lambda x: x + 1, (1,), {}), 2)


class BackgroundTests(unittest.TestCase):
    def test_execute_background_callback_and_status(self):
        f = tf.TaskFanOut()
        done = {}
        task_id = f.execute_background("bg", [{"description": "a", "fn": lambda: "v"}], callback=lambda r: done.update(r.__dict__))
        self.assertEqual(len(task_id), 8)
        deadline = time.time() + 5
        while "consolidated_result" not in done and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(done["success_count"], 1)
        self.assertIsNone(f.get_status("missing"))
        self.assertEqual(f.get_active_count(), 1)

    def test_execute_background_without_callback(self):
        f = tf.TaskFanOut()
        task_id = f.execute_background("bg2", [{"description": "a", "fn": lambda: 1}])
        deadline = time.time() + 5
        while f.get_status(task_id)["completed_at"] == "" and time.time() < deadline:
            time.sleep(0.01)
        status = f.get_status(task_id)
        self.assertEqual(status["goal"], "bg2")
        self.assertNotEqual(status["completed_at"], "")


class SingletonTests(unittest.TestCase):
    def test_singleton_and_helpers(self):
        with mock.patch.object(tf, "_fanout", None):
            first = tf.get_fanout()
            self.assertIs(first, tf.get_fanout())
        r = tf.fan_out("g", [{"description": "a", "fn": lambda: 1}])
        self.assertEqual(r.success_count, 1)
        tid = tf.fan_out_background("g", [{"description": "a", "fn": lambda: 1}])
        self.assertEqual(len(tid), 8)
