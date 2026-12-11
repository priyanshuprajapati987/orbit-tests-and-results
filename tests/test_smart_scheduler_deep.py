"""Deep tests for orbit/orbit/core/smart_scheduler.py (Loop 78/2)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import smart_scheduler as ss


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "sched.json"
        self.addCleanup(mock.patch.stopall)

    def make(self):
        return ss.SmartScheduler(storage_file=str(self.storage))

    def task(self, **kwargs):
        data = {"task_id": "t1", "name": "n", "schedule_type": "interval", "schedule_expr": "60"}
        data.update(kwargs)
        return ss.ScheduledTask(**data)


class ParseCronTests(unittest.TestCase):
    def test_non_string(self):
        self.assertEqual(ss._parse_cron(None), {})
        self.assertEqual(ss._parse_cron(123), {})

    def test_too_long(self):
        self.assertEqual(ss._parse_cron("* " * 100), {})

    def test_wrong_field_count(self):
        self.assertEqual(ss._parse_cron("* * * *"), {})

    def test_empty_field_rejected(self):
        self.assertEqual(ss._parse_cron("* *  * * *"), {"minute": "*", "hour": "*", "day": "*", "month": "*", "dow": "*"})

    def test_valid(self):
        cron = ss._parse_cron("*/5 2 1 6 0")
        self.assertEqual(cron["minute"], "*/5")
        self.assertEqual(cron["dow"], "0")

    def test_field_too_long(self):
        self.assertEqual(ss._parse_cron("1" * 41 + " * * * *"), {})


class ToIntTests(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(ss._to_int(" 7 "), 7)

    def test_default(self):
        self.assertIsNone(ss._to_int("x"))
        self.assertEqual(ss._to_int(None, "d"), "d")

    def test_type_error(self):
        self.assertEqual(ss._to_int(object(), "d"), "d")


class CronMatchesTests(unittest.TestCase):
    def test_empty_cron(self):
        self.assertFalse(ss._cron_matches({}, datetime(2026, 1, 1, 0, 0)))

    def test_star_matches(self):
        cron = ss._parse_cron("* * * * *")
        self.assertTrue(ss._cron_matches(cron, datetime(2026, 3, 4, 5, 6)))

    def test_step_star(self):
        cron = ss._parse_cron("*/15 * * * *")
        self.assertTrue(ss._cron_matches(cron, datetime(2026, 1, 1, 0, 30)))
        self.assertFalse(ss._cron_matches(cron, datetime(2026, 1, 1, 0, 31)))

    def test_step_invalid_values(self):
        self.assertFalse(ss._cron_matches({"minute": "*/x"}, datetime(2026, 1, 1, 0, 0)))
        self.assertFalse(ss._cron_matches({"minute": "*/0"}, datetime(2026, 1, 1, 0, 0)))
        self.assertFalse(ss._cron_matches({"minute": "*/60"}, datetime(2026, 1, 1, 0, 0)))

    def test_step_with_start(self):
        cron = {"minute": "5/10"}
        self.assertTrue(ss._cron_matches(cron, datetime(2026, 1, 1, 0, 25)))
        self.assertFalse(ss._cron_matches(cron, datetime(2026, 1, 1, 0, 26)))

    def test_step_with_bad_start(self):
        self.assertFalse(ss._cron_matches({"minute": "x/10"}, datetime(2026, 1, 1, 0, 10)))

    def test_range(self):
        cron = {"hour": "9-17"}
        self.assertTrue(ss._cron_matches(cron, datetime(2026, 1, 1, 12, 0)))
        self.assertFalse(ss._cron_matches(cron, datetime(2026, 1, 1, 18, 0)))

    def test_range_invalid(self):
        self.assertFalse(ss._cron_matches({"hour": "x-17"}, datetime(2026, 1, 1, 12, 0)))
        self.assertFalse(ss._cron_matches({"hour": "17-x"}, datetime(2026, 1, 1, 12, 0)))

    def test_list(self):
        cron = {"minute": "0,30"}
        self.assertTrue(ss._cron_matches(cron, datetime(2026, 1, 1, 0, 30)))
        self.assertFalse(ss._cron_matches(cron, datetime(2026, 1, 1, 0, 15)))

    def test_list_invalid_item(self):
        self.assertFalse(ss._cron_matches({"minute": "0,x"}, datetime(2026, 1, 1, 0, 0)))

    def test_exact_value(self):
        self.assertTrue(ss._cron_matches({"month": "12"}, datetime(2026, 12, 1, 0, 0)))
        self.assertFalse(ss._cron_matches({"month": "12"}, datetime(2026, 11, 1, 0, 0)))

    def test_exact_non_numeric(self):
        self.assertFalse(ss._cron_matches({"month": "dec"}, datetime(2026, 12, 1, 0, 0)))

    def test_error_swallowed(self):
        with mock.patch.object(ss, "_to_int", side_effect=ValueError("boom")):
            self.assertFalse(ss._cron_matches({"minute": "5"}, datetime(2026, 1, 1, 0, 5)))


class DowTests(unittest.TestCase):
    def test_star(self):
        self.assertTrue(ss._cron_dow_matches("*", datetime(2026, 6, 1)))

    def test_empty_parts(self):
        self.assertFalse(ss._cron_dow_matches("1,", datetime(2026, 6, 1)))

    def test_monday_is_one(self):
        monday = datetime(2026, 6, 1)
        self.assertEqual(monday.weekday(), 0)
        self.assertTrue(ss._cron_dow_matches("1", monday))
        self.assertFalse(ss._cron_dow_matches("0", monday))

    def test_sunday_zero_and_seven(self):
        sunday = datetime(2026, 6, 7)
        self.assertTrue(ss._cron_dow_matches("0", sunday))
        self.assertTrue(ss._cron_dow_matches("7", sunday))

    def test_comma_or(self):
        monday = datetime(2026, 6, 1)
        self.assertTrue(ss._cron_dow_matches("3,1", monday))
        self.assertFalse(ss._cron_dow_matches("2,3", monday))

    def test_part_step_star(self):
        self.assertTrue(ss._cron_dow_part("*/2", 2))
        self.assertFalse(ss._cron_dow_part("*/2", 3))

    def test_part_step_invalid(self):
        self.assertFalse(ss._cron_dow_part("*/x", 2))
        self.assertFalse(ss._cron_dow_part("*/0", 2))

    def test_part_step_with_start(self):
        self.assertTrue(ss._cron_dow_part("1/2", 3))
        self.assertFalse(ss._cron_dow_part("1/2", 2))

    def test_part_step_bad_start(self):
        self.assertFalse(ss._cron_dow_part("x/2", 3))

    def test_part_range(self):
        self.assertTrue(ss._cron_dow_part("1-5", 3))
        self.assertFalse(ss._cron_dow_part("1-5", 6))

    def test_part_range_wraps_sunday(self):
        self.assertTrue(ss._cron_dow_part("5-7", 0))

    def test_part_range_invalid(self):
        self.assertFalse(ss._cron_dow_part("5-1", 3))
        self.assertFalse(ss._cron_dow_part("x-1", 3))
        self.assertFalse(ss._cron_dow_part("1-x", 3))
        self.assertFalse(ss._cron_dow_part("1-400", 3))

    def test_part_exact_invalid(self):
        self.assertFalse(ss._cron_dow_part("x", 3))


class ImpossibleCronTests(unittest.TestCase):
    def test_empty(self):
        self.assertTrue(ss._cron_impossible({}))

    def test_wildcards(self):
        self.assertFalse(ss._cron_impossible(ss._parse_cron("* * * 2 *")))

    def test_feb_30(self):
        self.assertTrue(ss._cron_impossible(ss._parse_cron("0 0 30 2 *")))

    def test_feb_29_ok(self):
        self.assertFalse(ss._cron_impossible(ss._parse_cron("0 0 29 2 *")))

    def test_day_31_april(self):
        self.assertTrue(ss._cron_impossible(ss._parse_cron("0 0 31 4 *")))

    def test_day_31_january_ok(self):
        self.assertFalse(ss._cron_impossible(ss._parse_cron("0 0 31 1 *")))

    def test_non_numeric_fields(self):
        self.assertFalse(ss._cron_impossible({"day": "mon", "month": "dec"}))

    def test_type_error(self):
        fake = mock.Mock()
        fake.get.side_effect = TypeError("bad")
        self.assertFalse(ss._cron_impossible(fake))


class NextCronTimeTests(unittest.TestCase):
    def test_impossible_returns_none(self):
        self.assertIsNone(ss._next_cron_time(ss._parse_cron("0 0 30 2 *"), datetime(2026, 1, 1)))

    def test_finds_next(self):
        nxt = ss._next_cron_time(ss._parse_cron("30 12 * * *"), datetime(2026, 1, 1, 10, 0))
        self.assertEqual((nxt.hour, nxt.minute), (12, 30))

    def test_exhausted_returns_none(self):
        with mock.patch.object(ss, "_cron_matches", return_value=False):
            self.assertIsNone(ss._next_cron_time(ss._parse_cron("0 0 1 1 *"), datetime(2026, 1, 1)))


class NaturalLanguageTests(unittest.TestCase):
    def setUp(self):
        self.ref = datetime(2026, 5, 10, 8, 0, 0)

    def test_units(self):
        cases = {
            "in 5 seconds": timedelta(seconds=5),
            "in 5 minutes": timedelta(minutes=5),
            "in 5 hours": timedelta(hours=5),
            "in 5 days": timedelta(days=5),
            "in 5 weeks": timedelta(weeks=5),
        }
        for text, delta in cases.items():
            self.assertEqual(ss._parse_nl_time(text, self.ref), self.ref + delta, text)

    def test_phrases(self):
        for text in ("every day", "daily"):
            self.assertEqual(ss._parse_nl_time(text, self.ref), self.ref + timedelta(days=1))
        for text in ("every hour", "hourly"):
            self.assertEqual(ss._parse_nl_time(text, self.ref), self.ref + timedelta(hours=1))
        for text in ("every week", "weekly"):
            self.assertEqual(ss._parse_nl_time(text, self.ref), self.ref + timedelta(weeks=1))

    def test_tomorrow(self):
        self.assertEqual(ss._parse_nl_time("tomorrow", self.ref), self.ref + timedelta(days=1))

    def test_absolute_future_today(self):
        self.assertEqual(ss._parse_nl_time("at 9:30", self.ref), datetime(2026, 5, 10, 9, 30))

    def test_absolute_past_rolls_to_tomorrow(self):
        self.assertEqual(ss._parse_nl_time("at 7am", self.ref), datetime(2026, 5, 11, 7, 0))

    def test_absolute_pm(self):
        self.assertEqual(ss._parse_nl_time("at 7pm", self.ref), datetime(2026, 5, 10, 19, 0))

    def test_absolute_midnight_and_noon(self):
        self.assertEqual(ss._parse_nl_time("12 am", self.ref), datetime(2026, 5, 11, 0, 0))
        self.assertEqual(ss._parse_nl_time("12 pm", self.ref), datetime(2026, 5, 10, 12, 0))

    def test_relative_wins_over_clock(self):
        self.assertEqual(ss._parse_nl_time("in 2 hours at 5pm", self.ref), self.ref + timedelta(hours=2))

    def test_unparseable(self):
        self.assertIsNone(ss._parse_nl_time("someday maybe", self.ref))

    def test_default_reference_is_now(self):
        result = ss._parse_nl_time("in 1 minute")
        self.assertGreater(result, datetime.now())


class StorageTests(Base):
    def test_missing_file(self):
        self.assertEqual(self.make()._tasks, {})

    def test_load_known_fields_only(self):
        self.storage.write_text(
            json.dumps(
                {
                    "tasks": {
                        "t1": {
                            "task_id": "t1",
                            "name": "nightly",
                            "schedule_type": "interval",
                            "schedule_expr": "60",
                            "bogus": True,
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        sched = self.make()
        self.assertEqual(sched._tasks["t1"].name, "nightly")
        self.assertFalse(hasattr(sched._tasks["t1"], "bogus"))

    def test_corrupt_file_ignored(self):
        self.storage.write_text("{nope", encoding="utf-8")
        self.assertEqual(self.make()._tasks, {})

    def test_save_failure_logged(self):
        sched = self.make()
        with mock.patch.object(ss, "atomic_write_text", side_effect=OSError("disk")), \
                mock.patch.object(ss.logger, "error") as log:
            sched.add_interval("x", 10)
        log.assert_called_once()

    def test_save_roundtrip(self):
        sched = self.make()
        task = sched.add_interval("job", 10)
        reloaded = self.make()
        self.assertIn(task.task_id, reloaded._tasks)


class TaskCreationTests(Base):
    def test_add_cron_invalid_raises(self):
        with self.assertRaises(ValueError):
            self.make().add_cron("bad", "nope")

    def test_add_cron_valid(self):
        sched = self.make()
        task = sched.add_cron("nightly", "0 3 * * *", payload={"k": 1})
        self.assertEqual(task.schedule_type, "cron")
        self.assertEqual(task.payload, {"k": 1})
        self.assertGreater(task.next_run, 0)
        self.assertIn(task.task_id, sched._cron_next)

    def test_add_cron_impossible_sets_zero(self):
        sched = self.make()
        task = sched.add_cron("never", "0 0 30 2 *")
        self.assertEqual(task.next_run, 0)

    def test_add_interval(self):
        task = self.make().add_interval("tick", 90)
        self.assertEqual(task.schedule_expr, "90")
        self.assertGreater(task.next_run, 0)

    def test_add_natural_invalid(self):
        with self.assertRaises(ValueError):
            self.make().add_natural("x", "whenever")

    def test_add_natural_valid(self):
        task = self.make().add_natural("x", "in 5 minutes")
        self.assertEqual(task.schedule_type, "natural")

    def test_add_one_shot_marks_type(self):
        sched = self.make()
        task = sched.add_one_shot("once", "in 5 minutes")
        self.assertEqual(task.schedule_type, "one-shot")
        self.assertEqual(sched._tasks[task.task_id].schedule_type, "one-shot")

    def test_add_one_shot_missing_stored_task(self):
        sched = self.make()
        with mock.patch.object(sched, "add_natural") as add:
            add.return_value = self.task(task_id="ghost")
            task = sched.add_one_shot("once", "in 1 minute")
        self.assertEqual(task.schedule_type, "one-shot")
        self.assertNotIn("ghost", sched._tasks)


class CheckDueTests(Base):
    def setUp(self):
        super().setUp()
        self.sched = self.make()

    def seed(self, task):
        self.sched._tasks[task.task_id] = task
        return task

    def test_skips_inactive_and_future(self):
        self.seed(self.task(task_id="a", active=False, next_run=0))
        self.seed(self.task(task_id="b", next_run=9e12))
        self.assertEqual(self.sched.check_due(), [])

    def test_cron_reschedules(self):
        task = self.seed(self.task(task_id="c", schedule_type="cron", schedule_expr="0 3 * * *", next_run=0))
        due = self.sched.check_due()
        self.assertEqual([d["task_id"] for d in due], ["c"])
        self.assertEqual(task.run_count, 1)
        self.assertGreater(task.next_run, 0)

    def test_cron_impossible_due_sets_zero(self):
        task = self.seed(self.task(task_id="c2", schedule_type="cron", schedule_expr="0 0 30 2 *", next_run=0))
        self.sched.check_due()
        self.assertEqual(task.next_run, 0)

    def test_interval_reschedules(self):
        task = self.seed(self.task(task_id="i", schedule_type="interval", schedule_expr="30", next_run=0))
        self.sched.check_due()
        self.assertGreater(task.next_run, 0)
        self.assertTrue(task.active)

    def test_one_shot_deactivates(self):
        task = self.seed(self.task(task_id="o", schedule_type="one-shot", next_run=0))
        self.sched.check_due()
        self.assertFalse(task.active)

    def test_natural_deactivates(self):
        task = self.seed(self.task(task_id="n", schedule_type="natural", next_run=0))
        self.sched.check_due()
        self.assertFalse(task.active)

    def test_unknown_type_stays_active(self):
        task = self.seed(self.task(task_id="u", schedule_type="weird", next_run=0))
        self.sched.check_due()
        self.assertTrue(task.active)


class QueryTests(Base):
    def setUp(self):
        super().setUp()
        self.sched = self.make()

    def test_cancel(self):
        task = self.sched.add_interval("x", 10)
        self.assertTrue(self.sched.cancel(task.task_id))
        self.assertFalse(task.active)

    def test_cancel_missing(self):
        self.assertFalse(self.sched.cancel("nope"))

    def test_list_tasks(self):
        self.sched.add_interval("x", 10)
        listed = self.sched.list_tasks()
        self.assertEqual(listed[0]["name"], "x")
        self.assertEqual(listed[0]["type"], "interval")
        self.assertEqual(listed[0]["expr"], "10")

    def test_get_stats(self):
        a = self.sched.add_interval("x", 10)
        self.sched.add_cron("y", "0 1 * * *")
        a.run_count = 3
        stats = self.sched.get_stats()
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["active"], 2)
        self.assertEqual(stats["by_type"], {"interval": 1, "cron": 1})
        self.assertEqual(stats["total_runs"], 3)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(ss, "_scheduler", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_singleton_created_once(self):
        first = ss.get_smart_scheduler(storage_file=str(Path(tempfile.mkdtemp()) / "s.json"))
        second = ss.get_smart_scheduler()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
