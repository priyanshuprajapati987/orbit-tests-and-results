"""Deep tests for orbit/orbit/core/habit_bp.py (Loop 59/6)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import habit_bp as hbp


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(hbp.habit_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(hbp, "get_habit_tracker")
        self.tracker = p.start().return_value
        self.addCleanup(p.stop)


class ListTests(Base):
    def test_list_all(self):
        self.tracker.list_habits.return_value = [{"id": "h1"}]
        r = self.client.get("/api/habits")
        self.assertEqual(r.get_json(), {"habits": [{"id": "h1"}]})
        self.tracker.list_habits.assert_called_once_with(category=None)

    def test_list_by_category(self):
        self.tracker.list_habits.return_value = []
        r = self.client.get("/api/habits?category=health")
        self.assertEqual(r.status_code, 200)
        self.tracker.list_habits.assert_called_once_with(category="health")

    def test_list_error_500(self):
        self.tracker.list_habits.side_effect = RuntimeError("db")
        r = self.client.get("/api/habits")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})


class DetailTests(Base):
    def test_found(self):
        self.tracker.get_habit.return_value = {"id": "h1"}
        r = self.client.get("/api/habits/h1")
        self.assertEqual(r.get_json(), {"id": "h1"})

    def test_missing_404(self):
        self.tracker.get_habit.return_value = None
        r = self.client.get("/api/habits/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "habit not found"})

    def test_error_500(self):
        self.tracker.get_habit.side_effect = RuntimeError("db")
        r = self.client.get("/api/habits/h1")
        self.assertEqual(r.status_code, 500)


class AddTests(Base):
    def test_name_required(self):
        r = self.client.post("/api/habits/add", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "name required"})

    def test_defaults(self):
        self.tracker.add_habit.return_value = {"id": "h1"}
        r = self.client.post("/api/habits/add", json={"name": "Run"})
        self.assertEqual(r.get_json(), {"id": "h1"})
        self.tracker.add_habit.assert_called_once_with(
            name="Run", category="general", frequency="daily",
        )

    def test_custom_fields(self):
        self.tracker.add_habit.return_value = {"id": "h2"}
        r = self.client.post("/api/habits/add", json={
            "name": "Read", "category": "mind", "frequency": "weekly",
        })
        self.assertEqual(r.status_code, 200)
        self.tracker.add_habit.assert_called_once_with(
            name="Read", category="mind", frequency="weekly",
        )

    def test_bad_body(self):
        r = self.client.post("/api/habits/add", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_error_500(self):
        self.tracker.add_habit.side_effect = RuntimeError("db")
        r = self.client.post("/api/habits/add", json={"name": "Run"})
        self.assertEqual(r.status_code, 500)


class CompleteUncompleteTests(Base):
    def test_complete_ok(self):
        self.tracker.complete_habit.return_value = {"id": "h1"}
        r = self.client.post("/api/habits/complete/h1")
        self.assertEqual(r.get_json(), {"id": "h1"})
        self.tracker.complete_habit.assert_called_once_with("h1")

    def test_complete_missing_404(self):
        self.tracker.complete_habit.return_value = None
        r = self.client.post("/api/habits/complete/x")
        self.assertEqual(r.status_code, 404)

    def test_complete_error_500(self):
        self.tracker.complete_habit.side_effect = RuntimeError("db")
        r = self.client.post("/api/habits/complete/h1")
        self.assertEqual(r.status_code, 500)

    def test_uncomplete_ok(self):
        self.tracker.uncomplete_habit.return_value = {"id": "h1"}
        r = self.client.post("/api/habits/uncomplete/h1")
        self.assertEqual(r.get_json(), {"id": "h1"})

    def test_uncomplete_missing_404(self):
        self.tracker.uncomplete_habit.return_value = None
        r = self.client.post("/api/habits/uncomplete/x")
        self.assertEqual(r.status_code, 404)

    def test_uncomplete_error_500(self):
        self.tracker.uncomplete_habit.side_effect = RuntimeError("db")
        r = self.client.post("/api/habits/uncomplete/h1")
        self.assertEqual(r.status_code, 500)


class DeleteTests(Base):
    def test_delete_ok(self):
        self.tracker.delete_habit.return_value = True
        r = self.client.post("/api/habits/delete/h1")
        self.assertEqual(r.get_json(), {"status": "deleted"})

    def test_delete_missing_404(self):
        self.tracker.delete_habit.return_value = False
        r = self.client.post("/api/habits/delete/x")
        self.assertEqual(r.status_code, 404)

    def test_delete_error_500(self):
        self.tracker.delete_habit.side_effect = RuntimeError("db")
        r = self.client.post("/api/habits/delete/h1")
        self.assertEqual(r.status_code, 500)


class ReportsTests(Base):
    def test_streaks(self):
        self.tracker.get_streaks.return_value = {"h1": 3}
        r = self.client.get("/api/habits/streaks")
        self.assertEqual(r.get_json(), {"streaks": {"h1": 3}})

    def test_streaks_error_500(self):
        self.tracker.get_streaks.side_effect = RuntimeError("db")
        r = self.client.get("/api/habits/streaks")
        self.assertEqual(r.status_code, 500)

    def test_report(self):
        self.tracker.get_report.return_value = {"total": 2}
        r = self.client.get("/api/habits/report")
        self.assertEqual(r.get_json(), {"total": 2})

    def test_report_error_500(self):
        self.tracker.get_report.side_effect = RuntimeError("db")
        r = self.client.get("/api/habits/report")
        self.assertEqual(r.status_code, 500)

    def test_reset_daily(self):
        r = self.client.post("/api/habits/reset-daily")
        self.assertEqual(r.get_json(), {"status": "reset"})
        self.tracker.reset_daily.assert_called_once()

    def test_reset_daily_error_500(self):
        self.tracker.reset_daily.side_effect = RuntimeError("db")
        r = self.client.post("/api/habits/reset-daily")
        self.assertEqual(r.status_code, 500)


if __name__ == "__main__":
    unittest.main()
