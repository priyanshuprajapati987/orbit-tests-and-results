"""Deep tests for orbit/orbit/core/task_scheduler.py (Loop 64/3)."""

import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import task_scheduler as ts


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.sched = ts.TaskScheduler(data_dir=self.dir)


class CronFieldTests(unittest.TestCase):
    def test_star(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("*", 0, 3), [0, 1, 2, 3])

    def test_step(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("*/2", 0, 6), [0, 2, 4, 6])

    def test_step_with_start(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("2/2", 0, 6), [2, 4, 6])

    def test_range(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("1-3", 0, 9), [1, 2, 3])

    def test_list_is_sorted(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("5,1,3", 0, 9), [1, 3, 5])

    def test_invalid_parts_ignored(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("x,2,y", 0, 9), [2])

    def test_out_of_range_filtered(self):
        self.assertEqual(ts.TaskScheduler._parse_cron_field("10", 0, 5), [])


class CronNextRunTests(Base):
    AFTER = datetime(2026, 1, 1, 0, 0, 0).timestamp()

    def test_rejects_non_string(self):
        self.assertIsNone(self.sched._cron_next_run(123, self.AFTER))

    def test_rejects_long_expression(self):
        self.assertIsNone(self.sched._cron_next_run("* * * * * " + "x" * 120, self.AFTER))

    def test_rejects_wrong_field_count(self):
        self.assertIsNone(self.sched._cron_next_run("* * * *", self.AFTER))

    def test_rejects_empty_field(self):
        self.assertIsNone(self.sched._cron_next_run("60 * * * *", self.AFTER))

    def test_every_five_minutes(self):
        out = self.sched._cron_next_run("*/5 * * * *", self.AFTER)
        self.assertGreater(out, self.AFTER)
        self.assertEqual(out % 300, 0)

    def test_rejects_31st_of_april(self):
        self.assertIsNone(self.sched._cron_next_run("0 0 31 4 *", self.AFTER))

    def test_rejects_31st_of_february(self):
        self.assertIsNone(self.sched._cron_next_run("0 0 31 2 *", self.AFTER))

    def test_rejects_30th_of_february(self):
        self.assertIsNone(self.sched._cron_next_run("0 0 30 2 *", self.AFTER))

    def test_leap_day_matches(self):
        out = self.sched._cron_next_run("0 0 29 2 *", self.AFTER)
        dt = datetime.fromtimestamp(out)
        self.assertEqual((dt.month, dt.day), (2, 29))

    def test_leap_day_weekday_never_in_range(self):
        self.assertIsNone(self.sched._cron_next_run("0 0 29 2 1", self.AFTER))

    def test_minute_scan_exhausted(self):
        real_td = timedelta
        counter = {"n": 0}

        def fake_td(*args, **kwargs):
            counter["n"] += 1
            if counter["n"] == 1:
                return real_td(minutes=1)
            return real_td(0)

        with mock.patch.object(ts, "timedelta", side_effect=fake_td):
            out = self.sched._cron_next_run("0 0 1 1 *", self.AFTER)
        self.assertIsNone(out)
        self.assertGreater(counter["n"], 500000)


class TaskManagementTests(Base):
    def test_add_interval_task(self):
        task = self.sched.add_task("job", interval_seconds=30)
        self.assertEqual(task.interval_seconds, 30)
        self.assertGreaterEqual(task.next_run, time.time() + 25)
        self.assertEqual(task.user_id, "local")

    def test_add_delay_task(self):
        task = self.sched.add_task("job", delay_seconds=5)
        self.assertGreaterEqual(task.next_run, time.time() + 1)

    def test_add_default_sixty_seconds(self):
        task = self.sched.add_task("job")
        self.assertGreaterEqual(task.next_run, time.time() + 55)

    def test_add_cron_task(self):
        task = self.sched.add_task("job", cron="*/5 * * * *")
        self.assertGreater(task.next_run, time.time())

    def test_add_invalid_cron_raises(self):
        with self.assertRaises(ValueError):
            self.sched.add_task("job", cron="bad cron")

    def test_negative_and_garbage_durations(self):
        task = self.sched.add_task("job", interval_seconds=-5, delay_seconds="x")
        self.assertEqual(task.interval_seconds, 0)
        self.assertEqual(task.delay_seconds, 0)

    def test_interval_type_error_falls_back(self):
        task = self.sched.add_task("job", interval_seconds=[1])
        self.assertEqual(task.interval_seconds, 0)

    def test_user_id_empty_becomes_local(self):
        task = self.sched.add_task("job", user_id="")
        self.assertEqual(task.user_id, "local")

    def test_remove_owned_and_not_owned(self):
        task = self.sched.add_task("job")
        self.assertFalse(self.sched.remove_task(task.task_id, user_id="other"))
        self.assertTrue(self.sched.remove_task(task.task_id))
        self.assertFalse(self.sched.remove_task("missing"))

    def test_enable_disable(self):
        task = self.sched.add_task("job", interval_seconds=10)
        self.assertTrue(self.sched.enable_task(task.task_id, enabled=False))
        self.assertFalse(task.enabled)
        self.assertTrue(self.sched.enable_task(task.task_id, enabled=True))
        self.assertTrue(task.enabled)
        self.assertGreaterEqual(task.next_run, time.time() + 9)
        self.assertFalse(self.sched.enable_task(task.task_id, user_id="other"))

    def test_enable_missing(self):
        self.assertFalse(self.sched.enable_task("missing"))

    def test_get_task(self):
        task = self.sched.add_task("job")
        self.assertIs(self.sched.get_task(task.task_id), task)
        self.assertIsNone(self.sched.get_task(task.task_id, user_id="other"))
        self.assertIsNone(self.sched.get_task("missing"))

    def test_list_tasks_priority_order(self):
        self.sched.add_task("low", priority=1)
        self.sched.add_task("high", priority=9)
        self.sched.add_task("mid", priority=5)
        names = [t.name for t in self.sched.list_tasks()]
        self.assertEqual(names, ["high", "mid", "low"])

    def test_register_handler(self):
        handler = mock.MagicMock()
        self.sched.register_handler("h", handler)
        self.assertIs(self.sched._handlers["h"], handler)


class ExecuteTests(Base):
    def test_handler_success(self):
        handler = mock.MagicMock(return_value="result")
        self.sched.register_handler("h", handler)
        task = self.sched.add_task("job", interval_seconds=10, payload={"handler": "h"})
        execution = self.sched._execute_task(task)
        self.assertTrue(execution.success)
        self.assertEqual(execution.result, "result")
        self.assertEqual(task.run_count, 1)
        self.assertEqual(task.next_run, task.last_run + 10)

    def test_handler_empty_result_is_ok(self):
        self.sched.register_handler("h", lambda payload: None)
        task = self.sched.add_task("job", payload={"handler": "h"})
        self.assertEqual(self.sched._execute_task(task).result, "ok")

    def test_no_handler_fails(self):
        task = self.sched.add_task("job", payload={"handler": "ghost"})
        execution = self.sched._execute_task(task)
        self.assertFalse(execution.success)
        self.assertIn("No handler", execution.result)
        self.assertEqual(task.fail_count, 1)

    def test_handler_exception_fails(self):
        self.sched.register_handler("h", mock.MagicMock(side_effect=RuntimeError("bad")))
        task = self.sched.add_task("job", payload={"handler": "h"})
        execution = self.sched._execute_task(task)
        self.assertFalse(execution.success)
        self.assertEqual(execution.error, "bad")
        self.assertEqual(task.fail_count, 1)

    def test_cron_task_recomputes_next_run(self):
        task = self.sched.add_task("job", cron="*/5 * * * *")
        old = task.next_run
        self.sched._execute_task(task)
        self.assertGreaterEqual(task.next_run, old)

    def test_one_shot_retires(self):
        task = self.sched.add_task("job")
        self.assertEqual(task.interval_seconds, 0)
        self.assertEqual(task.cron, "")
        self.sched._execute_task(task)
        self.assertFalse(task.enabled)
        self.assertEqual(task.next_run, float("inf"))

    def test_executions_trimmed(self):
        self.sched._executions = [
            ts.TaskExecution("t", "n", 0, 0, True)
        ] * 500
        task = self.sched.add_task("job", interval_seconds=5)
        self.sched._execute_task(task)
        self.assertEqual(len(self.sched._executions), 500)


class RunNowTests(Base):
    def test_missing_task(self):
        self.assertIsNone(self.sched.run_task_now("missing"))

    def test_idempotency_returns_original(self):
        self.sched.register_handler("h", lambda p: "ok")
        task = self.sched.add_task("job", payload={"handler": "h"})
        first = self.sched.run_task_now(task.task_id, idempotency_key="k1")
        second = self.sched.run_task_now(task.task_id, idempotency_key="k1")
        self.assertIs(first, second)
        self.assertEqual(first.idempotency_key, "k1")

    def test_old_idempotency_key_runs_again(self):
        self.sched.register_handler("h", lambda p: "ok")
        task = self.sched.add_task("job", payload={"handler": "h"})
        old = ts.TaskExecution("t", "n", time.time() - 7200, 0, True, idempotency_key="old")
        self.sched._executions.append(old)
        new = self.sched.run_task_now(task.task_id, idempotency_key="old")
        self.assertIsNot(new, old)

    def test_without_key(self):
        task = self.sched.add_task("job")
        execution = self.sched.run_task_now(task.task_id)
        self.assertEqual(execution.idempotency_key, "")


class LoopTests(Base):
    def test_start_twice(self):
        thread = mock.MagicMock()
        thread.is_alive.return_value = True
        with mock.patch.object(ts.threading, "Thread", return_value=thread) as ctor:
            self.sched.start(1)
            self.sched.start(1)
        ctor.assert_called_once()
        thread.start.assert_called_once()

    def test_stop(self):
        self.sched._thread = mock.MagicMock()
        self.sched.stop()
        self.sched._thread.join.assert_called_once()

    def test_loop_runs_due_tasks_and_stops(self):
        handler = mock.MagicMock(return_value="ok")
        self.sched.register_handler("h", handler)
        for _ in range(6):
            task = self.sched.add_task("job", payload={"handler": "h"})
            task.next_run = 0
        self.sched._stop_event.wait = mock.MagicMock(
            side_effect=lambda i: self.sched._stop_event.set()
        )
        self.sched._loop(1)
        self.assertEqual(handler.call_count, 5)

    def test_loop_exits_when_stopped(self):
        self.sched._stop_event.set()
        self.sched._loop(1)


class StatusTests(Base):
    def test_get_executions_formatting(self):
        self.sched.register_handler("h", lambda p: "ok")
        task = self.sched.add_task("job", payload={"handler": "h"})
        self.sched.run_task_now(task.task_id)
        rows = self.sched.get_executions()
        self.assertEqual(len(rows), 1)
        self.assertIn("T", rows[0]["start_time"])
        self.assertEqual(rows[0]["result"], "ok")

    def test_get_executions_includes_error(self):
        task = self.sched.add_task("job", payload={"handler": "h"})
        self.sched.register_handler("h", mock.MagicMock(side_effect=RuntimeError("bad")))
        self.sched.run_task_now(task.task_id)
        rows = self.sched.get_executions()
        self.assertEqual(rows[0]["error"], "bad")

    def test_get_stats(self):
        self.sched.add_task("a", interval_seconds=5, priority=1)
        disabled = self.sched.add_task("b", interval_seconds=5)
        self.sched.enable_task(disabled.task_id, enabled=False)
        self.sched.register_handler("h", lambda p: "ok")
        task = self.sched.add_task("c", interval_seconds=5, payload={"handler": "h"})
        self.sched.run_task_now(task.task_id)
        stats = self.sched.get_stats()
        self.assertEqual(stats["total_tasks"], 3)
        self.assertEqual(stats["disabled"], 1)
        self.assertEqual(stats["total_runs"], 1)
        self.assertEqual(stats["total_fails"], 0)
        self.assertEqual(stats["success_rate"], 100.0)
        self.assertEqual(len(stats["recent_executions"]), 1)

    def test_stats_zero_runs(self):
        self.assertEqual(self.sched.get_stats()["success_rate"], 0.0)


class PersistenceTests(Base):
    def test_save_and_load_roundtrip(self):
        task = self.sched.add_task("job", interval_seconds=5, user_id="u1")
        loaded = ts.TaskScheduler(data_dir=self.dir)
        self.assertIn(task.task_id, loaded._tasks)

    def test_load_executions_roundtrip(self):
        self.sched.register_handler("h", lambda p: "ok")
        task = self.sched.add_task("job", interval_seconds=5, payload={"handler": "h"})
        self.sched.run_task_now(task.task_id)
        loaded = ts.TaskScheduler(data_dir=self.dir)
        self.assertEqual(len(loaded._executions), 1)
        self.assertEqual(loaded._executions[0].result, "ok")

    def test_load_corrupt_ignored(self):
        (self.dir / "tasks.json").write_text("{bad", encoding="utf-8")
        loaded = ts.TaskScheduler(data_dir=self.dir)
        self.assertEqual(loaded._tasks, {})

    def test_save_failure_logged(self):
        with mock.patch.object(ts, "atomic_write_text", side_effect=OSError("x")):
            self.sched.add_task("job")


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = ts._scheduler
        ts._scheduler = None
        self.addCleanup(setattr, ts, "_scheduler", self._saved)

    def test_creates_once(self):
        sentinel = object()
        with mock.patch.object(ts, "TaskScheduler", return_value=sentinel):
            self.assertIs(ts.get_scheduler(), sentinel)
            self.assertIs(ts.get_scheduler(), sentinel)


if __name__ == "__main__":
    unittest.main()
