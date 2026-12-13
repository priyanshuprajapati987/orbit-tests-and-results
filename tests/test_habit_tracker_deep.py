"""Deep tests for orbit/orbit/core/habit_tracker.py (Loop 81/3)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.core import habit_tracker as ht


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(ht, "DATA_DIR", self.dir)
        self.patch.start()
        self.addCleanup(mock.patch.stopall)
        self.tracker = ht.HabitTracker()

    @property
    def storage(self):
        return self.dir / "habits.json"


class LoadTests(Base):
    def test_seeds_preloaded_habits(self):
        habits = self.tracker.list_habits()
        self.assertEqual(len(habits), len(ht.PRELOADED_HABITS))
        self.assertTrue(self.storage.exists())
        self.assertEqual({h["name"] for h in habits}, {h["name"] for h in ht.PRELOADED_HABITS})

    def test_loads_existing_list(self):
        self.storage.write_text(json.dumps([{"id": "habit_x", "name": "Mine"}]), encoding="utf-8")
        t = ht.HabitTracker()
        self.assertEqual(t.list_habits()[0]["name"], "Mine")

    def test_corrupt_json_quarantined(self):
        self.storage.write_text("{bad", encoding="utf-8")
        t = ht.HabitTracker()
        self.assertEqual(t.list_habits(), [])
        self.assertTrue((self.dir / "habits.json.corrupt").exists())

    def test_wrong_shape_quarantined(self):
        self.storage.write_text(json.dumps({"habits": []}), encoding="utf-8")
        t = ht.HabitTracker()
        self.assertEqual(t.list_habits(), [])
        self.assertTrue((self.dir / "habits.json.corrupt").exists())

    def test_quarantine_rename_failure_ignored(self):
        self.storage.write_text("{bad", encoding="utf-8")
        with mock.patch.object(Path, "rename", side_effect=OSError("locked")):
            t = ht.HabitTracker()
        self.assertEqual(t.list_habits(), [])

    def test_save_failure_logged(self):
        with mock.patch.object(ht, "atomic_write_text", side_effect=OSError("disk")):
            with mock.patch.object(ht.logger, "error") as err:
                self.assertFalse(self.tracker._save())
        err.assert_called_once()

    def test_init_preloaded_shape(self):
        habits = self.tracker._init_preloaded()
        self.assertTrue(all(h["id"].startswith("habit_") for h in habits))
        self.assertTrue(all(h["created_at"] for h in habits))


class CompletionRateTests(Base):
    def test_empty_history(self):
        habit = {"history": []}
        self.tracker._update_completion_rate(habit)
        self.assertEqual(habit["completion_rate"], 0.0)

    def test_rate_computed(self):
        habit = {"history": [{"completed": True}, {"completed": False}, {"completed": True}, {"completed": True}]}
        self.tracker._update_completion_rate(habit)
        self.assertEqual(habit["completion_rate"], 75.0)

    def test_get_completion_rate(self):
        habit = self.tracker.add_habit("Rate Me")
        self.assertEqual(self.tracker.get_completion_rate(habit["id"]), 0.0)
        self.assertEqual(self.tracker.get_completion_rate("nope"), 0.0)


class SyncTests(Base):
    def test_sync_flags_changed(self):
        habit = self.tracker._habits[0]
        habit["completed_today"] = True
        self.assertTrue(self.tracker._sync_completed_flags())
        self.assertFalse(habit["completed_today"])

    def test_sync_flags_stable(self):
        self.assertFalse(self.tracker._sync_completed_flags())

    def test_completed_on(self):
        habit = {"history": [{"date": "2026-01-01", "completed": True}]}
        self.assertTrue(self.tracker._completed_on(habit, "2026-01-01"))
        self.assertFalse(self.tracker._completed_on(habit, "2026-01-02"))
        self.assertFalse(self.tracker._completed_on({}, "2026-01-01"))

    def test_reimports_completed_state_from_history(self):
        today = datetime.now().strftime("%Y-%m-%d")
        habit = self.tracker._habits[0]
        habit["history"] = [{"date": today, "completed": True}]
        habit["completed_today"] = False
        self.assertTrue(self.tracker.list_habits()[0]["completed_today"])


class CrudTests(Base):
    def test_list_category_filter(self):
        habits = self.tracker.list_habits("learning")
        self.assertTrue(habits)
        self.assertTrue(all(h["category"] == "learning" for h in habits))
        self.assertEqual(self.tracker.list_habits("nonexistent"), [])

    def test_get_habit(self):
        habit = self.tracker.add_habit("Get Me")
        self.assertEqual(self.tracker.get_habit(habit["id"])["name"], "Get Me")
        self.assertIsNone(self.tracker.get_habit("missing"))

    def test_add_habit_defaults(self):
        habit = self.tracker.add_habit("New Habit")
        self.assertEqual(habit["category"], "general")
        self.assertEqual(habit["frequency"], "daily")
        self.assertEqual(habit["streak"], 0)
        self.assertFalse(habit["completed_today"])

    def test_complete_habit_updates_streak(self):
        habit = self.tracker.add_habit("Streak")
        done = self.tracker.complete_habit(habit["id"])
        self.assertEqual(done["streak"], 1)
        self.assertEqual(done["best_streak"], 1)
        self.assertTrue(done["completed_today"])
        self.assertEqual(done["completion_rate"], 100.0)

    def test_complete_twice_is_idempotent(self):
        habit = self.tracker.add_habit("Twice")
        self.tracker.complete_habit(habit["id"])
        again = self.tracker.complete_habit(habit["id"])
        self.assertEqual(again["streak"], 1)
        self.assertEqual(len(again["history"]), 1)

    def test_complete_missing(self):
        self.assertIsNone(self.tracker.complete_habit("missing"))

    def test_history_capped_at_365(self):
        habit = self.tracker.add_habit("Cap")
        stored = next(h for h in self.tracker._habits if h["id"] == habit["id"])
        stored["history"] = [
            {"date": (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d"), "completed": True}
            for i in range(1, 366)
        ]
        done = self.tracker.complete_habit(habit["id"])
        self.assertEqual(len(done["history"]), 365)
        self.assertEqual(done["history"][-1]["date"], datetime.now().strftime("%Y-%m-%d"))

    def test_uncomplete_when_not_completed(self):
        habit = self.tracker.add_habit("Idle")
        result = self.tracker.uncomplete_habit(habit["id"])
        self.assertFalse(result["completed_today"])

    def test_uncomplete_removes_history(self):
        habit = self.tracker.add_habit("Rollback")
        self.tracker.complete_habit(habit["id"])
        result = self.tracker.uncomplete_habit(habit["id"])
        self.assertFalse(result["completed_today"])
        self.assertEqual(result["streak"], 0)
        self.assertEqual(result["history"], [])

    def test_uncomplete_missing(self):
        self.assertIsNone(self.tracker.uncomplete_habit("missing"))

    def test_delete_habit(self):
        habit = self.tracker.add_habit("Delete Me")
        self.assertTrue(self.tracker.delete_habit(habit["id"]))
        self.assertFalse(self.tracker.delete_habit(habit["id"]))

    def test_streaks_and_report(self):
        habit = self.tracker.add_habit("Reported")
        self.tracker.complete_habit(habit["id"])
        streaks = self.tracker.get_streaks()
        self.assertTrue(any(s["name"] == "Reported" and s["streak"] == 1 for s in streaks))
        report = self.tracker.get_report()
        self.assertGreaterEqual(report["total_habits"], 1)
        self.assertGreaterEqual(report["completed_today"], 1)
        self.assertGreater(report["total_streaks"], 0)
        self.assertTrue(report["habits"])
        self.assertIn("generated_at", report)

    def test_report_empty_store(self):
        self.tracker._habits = []
        report = self.tracker.get_report()
        self.assertEqual(report["best_streak"], 0)
        self.assertEqual(report["habits"], [])

    def test_reset_daily_persists(self):
        self.tracker._habits[0]["completed_today"] = True
        self.tracker.reset_daily()
        self.assertFalse(self.tracker._habits[0]["completed_today"])


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        self.addCleanup(mock.patch.stopall)
        with mock.patch.object(ht, "DATA_DIR", Path(tempfile.mkdtemp())):
            with mock.patch.object(ht, "_instance", None):
                first = ht.get_habit_tracker()
                second = ht.get_habit_tracker()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
