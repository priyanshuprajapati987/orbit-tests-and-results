"""Deep tests for orbit/orbit/core/notification_center_bp.py (Loop 57/4)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import notification_center_bp as nb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(nb.notification_center_bp)
        self.client = self.app.test_client()
        patcher = mock.patch.object(nb, "get_notification_center")
        self.center = patcher.start().return_value
        self.addCleanup(patcher.stop)


class RoutesTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(nb.notification_center_bp.name, "notification_center")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for path in (
            "/api/notifications",
            "/api/notifications/add",
            "/api/notifications/read/<notification_id>",
            "/api/notifications/<notification_id>/read",
            "/api/notifications/read-all",
            "/api/notifications/clear",
            "/api/notifications/<notification_id>",
            "/api/notifications/unread-count",
        ):
            self.assertIn(path, rules)


class ListTests(Base):
    def test_defaults(self):
        self.center.get_notifications.return_value = [{"id": "n1"}]
        body = self.client.get("/api/notifications").get_json()
        self.assertEqual(body, {"notifications": [{"id": "n1"}]})
        self.center.get_notifications.assert_called_once_with(limit=50, unread_only=False)

    def test_limit_and_unread_filter(self):
        self.center.get_notifications.return_value = []
        self.client.get("/api/notifications?limit=5&unread_only=TRUE")
        self.center.get_notifications.assert_called_once_with(limit=5, unread_only=True)
        # Clamp low/high.
        self.client.get("/api/notifications?limit=0")
        self.center.get_notifications.assert_called_with(limit=1, unread_only=False)
        self.client.get("/api/notifications?limit=9999")
        self.center.get_notifications.assert_called_with(limit=500, unread_only=False)

    def test_invalid_limit_400(self):
        # Werkzeug returns the default for unparsable ints, so force None.
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with mock.patch.object(nb, "request", fake):
            with self.app.test_request_context("/api/notifications"):
                resp, status = nb.list_notifications()
        self.assertEqual(status, 400)
        self.assertEqual(resp.get_json(), {"error": "limit must be an integer"})

    def test_internal_error_500(self):
        self.center.get_notifications.side_effect = RuntimeError("boom")
        r = self.client.get("/api/notifications")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})


class AddTests(Base):
    def test_add_forwards(self):
        self.center.add_notification.return_value = {"id": "n1"}
        body = self.client.post("/api/notifications/add", json={
            "type": "warning", "title": "T", "message": "M", "source": "src",
        }).get_json()
        self.assertEqual(body, {"id": "n1"})
        self.center.add_notification.assert_called_once_with(
            notif_type="warning", title="T", message="M", source="src")

    def test_add_defaults(self):
        self.center.add_notification.return_value = {}
        self.client.post("/api/notifications/add")
        self.center.add_notification.assert_called_once_with(
            notif_type="info", title="", message="", source="system")

    def test_add_error_500(self):
        self.center.add_notification.side_effect = RuntimeError("x")
        r = self.client.post("/api/notifications/add", json={})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})


class MarkReadTests(Base):
    def test_mark_read_ok_both_paths(self):
        self.center.mark_read.return_value = True
        for path in ("/api/notifications/read/n1", "/api/notifications/n1/read"):
            body = self.client.post(path).get_json()
            self.assertEqual(body, {"status": "ok"})
        self.center.mark_read.assert_any_call("n1")

    def test_mark_read_missing_404(self):
        self.center.mark_read.return_value = False
        r = self.client.post("/api/notifications/read/n1")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Notification not found"})

    def test_mark_read_error_500(self):
        self.center.mark_read.side_effect = RuntimeError("x")
        r = self.client.post("/api/notifications/read/n1")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})


class BulkTests(Base):
    def test_mark_all_read(self):
        self.center.mark_all_read.return_value = 3
        self.assertEqual(self.client.post("/api/notifications/read-all").get_json(),
                         {"marked": 3})

    def test_mark_all_read_error_500(self):
        self.center.mark_all_read.side_effect = RuntimeError("x")
        r = self.client.post("/api/notifications/read-all")
        self.assertEqual(r.status_code, 500)

    def test_clear_all_post_and_delete(self):
        self.center.clear_all.return_value = 4
        self.assertEqual(self.client.post("/api/notifications/clear").get_json(),
                         {"cleared": 4})
        self.assertEqual(self.client.delete("/api/notifications").get_json(),
                         {"cleared": 4})

    def test_clear_all_error_500(self):
        self.center.clear_all.side_effect = RuntimeError("x")
        r = self.client.post("/api/notifications/clear")
        self.assertEqual(r.status_code, 500)


class DismissTests(Base):
    def test_dismiss_ok(self):
        self.center.dismiss.return_value = True
        self.assertEqual(self.client.delete("/api/notifications/n1").get_json(),
                         {"status": "ok"})
        self.center.dismiss.assert_called_once_with("n1")

    def test_dismiss_missing_404(self):
        self.center.dismiss.return_value = False
        r = self.client.delete("/api/notifications/n1")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})

    def test_dismiss_error_500(self):
        self.center.dismiss.side_effect = RuntimeError("x")
        r = self.client.delete("/api/notifications/n1")
        self.assertEqual(r.status_code, 500)


class UnreadCountTests(Base):
    def test_count(self):
        self.center.get_unread_count.return_value = 7
        self.assertEqual(self.client.get("/api/notifications/unread-count").get_json(),
                         {"count": 7})

    def test_count_error_500(self):
        self.center.get_unread_count.side_effect = RuntimeError("x")
        r = self.client.get("/api/notifications/unread-count")
        self.assertEqual(r.status_code, 500)


if __name__ == "__main__":
    unittest.main()
