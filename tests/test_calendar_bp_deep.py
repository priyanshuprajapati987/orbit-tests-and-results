"""Deep tests for orbit/orbit/core/calendar_bp.py (Loop 61/1)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import calendar_bp as cb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cb.calendar_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(cb, "_tool")
        self.tool = p.start()
        self.addCleanup(p.stop)


class ListTodayUpcomingTests(Base):
    def test_list_defaults(self):
        self.tool.list_events.return_value = [{"id": "e1"}]
        r = self.client.get("/api/calendar/events")
        self.assertEqual(r.get_json(), {"events": [{"id": "e1"}], "count": 1})
        self.tool.list_events.assert_called_once_with(None, None, False)

    def test_list_with_filters(self):
        self.tool.list_events.return_value = []
        r = self.client.get("/api/calendar/events?from=2026-01-01&to=2026-02-01&completed=true")
        self.assertEqual(r.get_json(), {"events": [], "count": 0})
        self.tool.list_events.assert_called_once_with("2026-01-01", "2026-02-01", True)

    def test_list_error_500(self):
        self.tool.list_events.side_effect = RuntimeError("db")
        r = self.client.get("/api/calendar/events")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "db"})

    def test_today(self):
        self.tool.get_today.return_value = [{"id": "e1"}]
        r = self.client.get("/api/calendar/today")
        self.assertEqual(r.get_json(), {"events": [{"id": "e1"}], "count": 1})

    def test_today_error_500(self):
        self.tool.get_today.side_effect = RuntimeError("db")
        r = self.client.get("/api/calendar/today")
        self.assertEqual(r.status_code, 500)

    def test_upcoming_default_days(self):
        self.tool.get_upcoming.return_value = []
        r = self.client.get("/api/calendar/upcoming")
        self.assertEqual(r.get_json(), {"events": [], "count": 0})
        self.tool.get_upcoming.assert_called_once_with(7)

    def test_upcoming_custom_days(self):
        self.tool.get_upcoming.return_value = []
        r = self.client.get("/api/calendar/upcoming?days=3")
        self.assertEqual(r.status_code, 200)
        self.tool.get_upcoming.assert_called_once_with(3)

    def test_upcoming_error_500(self):
        self.tool.get_upcoming.side_effect = RuntimeError("db")
        r = self.client.get("/api/calendar/upcoming")
        self.assertEqual(r.status_code, 500)


class CreateTests(Base):
    def test_requires_title_and_date(self):
        r = self.client.post("/api/calendar/events", json={"title": "T"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "title and date required"})

    def test_defaults(self):
        self.tool.create_event.return_value = {"id": "e1"}
        r = self.client.post("/api/calendar/events", json={"title": "T", "date": "2026-01-01"})
        self.assertEqual(r.get_json(), {"id": "e1"})
        self.tool.create_event.assert_called_once_with(
            title="T", date="2026-01-01", time="00:00", duration_minutes=60,
            description="", recurrence="", reminder_minutes=15,
        )

    def test_all_fields(self):
        self.tool.create_event.return_value = {"id": "e2"}
        r = self.client.post("/api/calendar/events", json={
            "title": "T", "date": "d", "time": "10:00", "duration_minutes": 30,
            "description": "D", "recurrence": "daily", "reminder_minutes": 5,
        })
        self.assertEqual(r.status_code, 200)
        self.tool.create_event.assert_called_once_with(
            title="T", date="d", time="10:00", duration_minutes=30,
            description="D", recurrence="daily", reminder_minutes=5,
        )

    def test_bad_body(self):
        r = self.client.post("/api/calendar/events", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_error_500(self):
        self.tool.create_event.side_effect = RuntimeError("db")
        r = self.client.post("/api/calendar/events", json={"title": "T", "date": "d"})
        self.assertEqual(r.status_code, 500)


class EventCrudTests(Base):
    def test_get_found(self):
        self.tool.get_event.return_value = {"id": "e1"}
        r = self.client.get("/api/calendar/events/e1")
        self.assertEqual(r.get_json(), {"id": "e1"})
        self.tool.get_event.assert_called_once_with("e1")

    def test_get_missing_404(self):
        self.tool.get_event.return_value = None
        r = self.client.get("/api/calendar/events/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Event not found"})

    def test_get_error_500(self):
        self.tool.get_event.side_effect = RuntimeError("db")
        r = self.client.get("/api/calendar/events/e1")
        self.assertEqual(r.status_code, 500)

    def test_update_ok_strips_event_id(self):
        self.tool.update_event.return_value = True
        r = self.client.put("/api/calendar/events/e1", json={"title": "new", "event_id": "spoof"})
        self.assertEqual(r.get_json(), {"success": True})
        self.tool.update_event.assert_called_once_with("e1", title="new")

    def test_update_missing_404(self):
        self.tool.update_event.return_value = False
        r = self.client.put("/api/calendar/events/x", json={"title": "new"})
        self.assertEqual(r.status_code, 404)

    def test_update_bad_body(self):
        self.tool.update_event.return_value = True
        r = self.client.put("/api/calendar/events/e1", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.tool.update_event.assert_called_once_with("e1")

    def test_update_error_500(self):
        self.tool.update_event.side_effect = RuntimeError("db")
        r = self.client.put("/api/calendar/events/e1", json={})
        self.assertEqual(r.status_code, 500)

    def test_delete_ok(self):
        self.tool.delete_event.return_value = True
        r = self.client.delete("/api/calendar/events/e1")
        self.assertEqual(r.get_json(), {"success": True})

    def test_delete_missing_404(self):
        self.tool.delete_event.return_value = False
        r = self.client.delete("/api/calendar/events/x")
        self.assertEqual(r.status_code, 404)

    def test_delete_error_500(self):
        self.tool.delete_event.side_effect = RuntimeError("db")
        r = self.client.delete("/api/calendar/events/e1")
        self.assertEqual(r.status_code, 500)

    def test_complete_ok(self):
        self.tool.complete_event.return_value = True
        r = self.client.post("/api/calendar/events/e1/complete")
        self.assertEqual(r.get_json(), {"success": True})

    def test_complete_missing_404(self):
        self.tool.complete_event.return_value = False
        r = self.client.post("/api/calendar/events/x/complete")
        self.assertEqual(r.status_code, 404)

    def test_complete_error_500(self):
        self.tool.complete_event.side_effect = RuntimeError("db")
        r = self.client.post("/api/calendar/events/e1/complete")
        self.assertEqual(r.status_code, 500)


class SearchTests(Base):
    def test_q_required(self):
        r = self.client.get("/api/calendar/search")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "q parameter required"})

    def test_found(self):
        self.tool.search_events.return_value = [{"id": "e1"}]
        r = self.client.get("/api/calendar/search?q=meet")
        self.assertEqual(r.get_json(), {"events": [{"id": "e1"}], "count": 1})
        self.tool.search_events.assert_called_once_with("meet")

    def test_error_500(self):
        self.tool.search_events.side_effect = RuntimeError("db")
        r = self.client.get("/api/calendar/search?q=meet")
        self.assertEqual(r.status_code, 500)


if __name__ == "__main__":
    unittest.main()
