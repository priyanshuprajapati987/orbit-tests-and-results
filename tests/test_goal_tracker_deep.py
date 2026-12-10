"""Deep tests for orbit/orbit/core/goal_tracker.py (Loop 75/5)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import goal_tracker as gt


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(gt, "DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.tracker = gt.GoalTracker()
        self.tracker._goals = []


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(gt, "DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_seeds_defaults_on_first_run(self):
        tracker = gt.GoalTracker()
        self.assertEqual(len(tracker._goals), len(gt.DEFAULT_GOALS))
        self.assertTrue((self.dir / "goals.json").exists())
        # seeded copy must not alias the module global
        tracker._goals.append({"id": "x"})
        self.assertNotIn("x", gt.DEFAULT_GOALS)

    def test_loads_existing_list(self):
        (self.dir / "goals.json").write_text(json.dumps([{"id": "g"}]), encoding="utf-8")
        tracker = gt.GoalTracker()
        self.assertEqual(tracker._goals, [{"id": "g"}])

    def test_loads_empty_list(self):
        (self.dir / "goals.json").write_text("[]", encoding="utf-8")
        tracker = gt.GoalTracker()
        self.assertEqual(tracker._goals, [])

    def test_corrupt_file_is_quarantined(self):
        (self.dir / "goals.json").write_text("not-json", encoding="utf-8")
        tracker = gt.GoalTracker()
        self.assertEqual(tracker._goals, [])
        self.assertTrue((self.dir / "goals.json.corrupt").exists())

    def test_wrong_shape_is_quarantined(self):
        (self.dir / "goals.json").write_text(json.dumps({"a": 1}), encoding="utf-8")
        tracker = gt.GoalTracker()
        self.assertEqual(tracker._goals, [])
        self.assertTrue((self.dir / "goals.json.corrupt").exists())

    def test_quarantine_rename_failure_is_ignored(self):
        (self.dir / "goals.json").write_text("bad", encoding="utf-8")
        with mock.patch.object(Path, "rename", side_effect=OSError("locked")):
            tracker = gt.GoalTracker()
        self.assertEqual(tracker._goals, [])

    def test_save_failure_logs(self):
        tracker = gt.GoalTracker()
        with mock.patch.object(gt, "atomic_write_text", side_effect=OSError("disk")), \
                mock.patch.object(gt.logger, "error") as err:
            self.assertFalse(tracker._save())
        err.assert_called_once()


class QueryCrudTests(Base):
    def test_get_all(self):
        self.tracker.add_goal("A")
        self.assertEqual(len(self.tracker.get_all()), 1)

    def test_get_goal(self):
        goal = self.tracker.add_goal("A")
        self.assertEqual(self.tracker.get_goal(goal["id"]), goal)
        self.assertIsNone(self.tracker.get_goal("missing"))

    def test_add_goal_fields(self):
        goal = self.tracker.add_goal(
            "A", category="work", description="d", deadline="2027-01-01", priority="high"
        )
        self.assertTrue(goal["id"].startswith("goal_"))
        self.assertEqual(goal["category"], "work")
        self.assertEqual(goal["priority"], "high")
        self.assertEqual(goal["progress"], 0)
        self.assertIn("created_at", goal)

    def test_update_progress_clamps(self):
        goal = self.tracker.add_goal("A")
        self.assertEqual(self.tracker.update_progress(goal["id"], 150)["progress"], 100)
        self.assertEqual(self.tracker.update_progress(goal["id"], -5)["progress"], 0)
        self.assertIn("updated_at", self.tracker.get_goal(goal["id"]))

    def test_update_progress_missing(self):
        self.assertIsNone(self.tracker.update_progress("nope", 10))

    def test_add_milestone(self):
        goal = self.tracker.add_goal("A")
        milestone = self.tracker.add_milestone(goal["id"], "m", target="2027-01-01")
        self.assertFalse(milestone["done"])
        self.assertEqual(milestone["target"], "2027-01-01")
        self.assertEqual(len(self.tracker.get_goal(goal["id"])["milestones"]), 1)

    def test_add_milestone_missing(self):
        self.assertIsNone(self.tracker.add_milestone("nope", "m"))

    def test_add_milestone_default_target(self):
        goal = self.tracker.add_goal("A")
        self.assertEqual(self.tracker.add_milestone(goal["id"], "m")["target"], "")

    def test_complete_milestone_updates_progress(self):
        goal = self.tracker.add_goal("A")
        for title in ("one", "two", "three", "four"):
            self.tracker.add_milestone(goal["id"], title)
        self.assertTrue(self.tracker.complete_milestone(goal["id"], 0))
        self.assertEqual(self.tracker.get_goal(goal["id"])["progress"], 25)

    def test_complete_milestone_invalid_index(self):
        goal = self.tracker.add_goal("A")
        self.tracker.add_milestone(goal["id"], "one")
        self.assertFalse(self.tracker.complete_milestone(goal["id"], 5))
        self.assertFalse(self.tracker.complete_milestone(goal["id"], -1))

    def test_complete_milestone_missing_goal(self):
        self.assertFalse(self.tracker.complete_milestone("nope", 0))

    def test_add_sub_goal(self):
        goal = self.tracker.add_goal("A")
        sub = self.tracker.add_sub_goal(goal["id"], "sub")
        self.assertFalse(sub["done"])
        self.assertEqual(self.tracker.get_goal(goal["id"])["sub_goals"][0]["title"], "sub")

    def test_add_sub_goal_missing(self):
        self.assertIsNone(self.tracker.add_sub_goal("nope", "sub"))

    def test_delete_goal(self):
        goal = self.tracker.add_goal("A")
        self.assertTrue(self.tracker.delete_goal(goal["id"]))
        self.assertFalse(self.tracker.delete_goal(goal["id"]))


class SuggestionTests(Base):
    def _goal(self, **kwargs):
        goal = self.tracker.add_goal(kwargs.pop("title", "A"), **kwargs)
        return goal

    def test_deadline_soon_high_urgency(self):
        soon = (datetime.now() + timedelta(days=3)).date().isoformat()
        self._goal(deadline=soon)
        suggestions = self.tracker.get_suggestions()
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["urgency"], "high")

    def test_deadline_soon_medium_urgency(self):
        soon = (datetime.now() + timedelta(days=20)).date().isoformat()
        self._goal(deadline=soon)
        suggestions = self.tracker.get_suggestions()
        self.assertEqual(suggestions[0]["urgency"], "medium")

    def test_deadline_soon_but_high_progress_skipped(self):
        soon = (datetime.now() + timedelta(days=3)).date().isoformat()
        goal = self._goal(deadline=soon)
        self.tracker.update_progress(goal["id"], 90)
        self.assertEqual(self.tracker.get_suggestions(), [])

    def test_deadline_far_away_skipped(self):
        self._goal(deadline="2099-01-01")
        self.assertEqual(self.tracker.get_suggestions(), [])

    def test_deadline_unparseable_is_ignored(self):
        self._goal(deadline="not-a-date")
        self.assertEqual(self.tracker.get_suggestions(), [])

    def test_no_deadline_skipped(self):
        self._goal()
        self.assertEqual(self.tracker.get_suggestions(), [])

    def test_low_progress_with_incomplete_sub_goal(self):
        goal = self._goal()
        self.tracker.add_sub_goal(goal["id"], "first thing")
        suggestions = self.tracker.get_suggestions()
        self.assertEqual(len(suggestions), 1)
        self.assertIn("first thing", suggestions[0]["suggestion"])

    def test_low_progress_all_sub_goals_done(self):
        goal = self._goal()
        self.tracker.add_sub_goal(goal["id"], "done thing")
        self.tracker.get_goal(goal["id"])["sub_goals"][0]["done"] = True
        self.assertEqual(self.tracker.get_suggestions(), [])

    def test_progress_at_twenty_skips_sub_goal_suggestion(self):
        goal = self._goal()
        self.tracker.update_progress(goal["id"], 20)
        self.tracker.add_sub_goal(goal["id"], "thing")
        self.assertEqual(self.tracker.get_suggestions(), [])

    def test_string_progress_is_coerced(self):
        goal = self._goal(deadline="not-a-date")
        goal["progress"] = "5"
        self.tracker.add_sub_goal(goal["id"], "thing")
        self.assertEqual(len(self.tracker.get_suggestions()), 1)


class StatsTests(Base):
    def test_empty(self):
        self.assertEqual(
            self.tracker.get_stats(), {"total": 0, "avg_progress": 0, "categories": {}}
        )

    def test_stats(self):
        a = self.tracker.add_goal("A", category="work")
        b = self.tracker.add_goal("B", category="work")
        c = self.tracker.add_goal("C", category="life")
        self.tracker.update_progress(a["id"], 100)
        self.tracker.update_progress(b["id"], 40)
        self.tracker.update_progress(c["id"], 10)
        stats = self.tracker.get_stats()
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["categories"], {"work": 2, "life": 1})
        self.assertEqual(stats["avg_progress"], 50.0)
        self.assertEqual(stats["on_track"], 1)
        self.assertEqual(stats["at_risk"], 1)

    def test_missing_category_uses_other(self):
        self.tracker._goals.append({"id": "x", "progress": 0})
        stats = self.tracker.get_stats()
        self.assertEqual(stats["categories"], {"other": 1})


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(gt, "_instance", None), \
                mock.patch.object(gt.GoalTracker, "__init__", return_value=None):
            first = gt.get_goal_tracker()
            self.assertIs(first, gt.get_goal_tracker())
