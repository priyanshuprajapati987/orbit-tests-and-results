"""Deep tests for orbit/orbit/core/notification_system.py (Loop 63/3)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import notification_system as ns


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "notifications.json"
        self.sys = ns.NotificationSystem(storage_file=str(self.storage))

    def _channel(self, name, config):
        self.sys.configure_channel(name, config)

    def _notif(self, **over):
        base = {
            "id": "1",
            "title": "t",
            "message": "m",
            "channels": ["in_app"],
            "priority": "normal",
            "category": "general",
            "metadata": {},
            "timestamp": "now",
            "read": False,
            "delivered": False,
        }
        base.update(over)
        return base


class InitTests(Base):
    def test_defaults_created(self):
        self.assertIn("desktop", self.sys.channels)
        self.assertIn("in_app", self.sys.channels)
        self.assertIn("task_complete", self.sys.templates)
        self.assertTrue(self.storage.exists())

    def test_load_existing_file(self):
        data = {
            "notifications": [self._notif()],
            "channels": {"desktop": {"enabled": True, "type": "desktop"}},
            "templates": {"x": "y"},
            "preferences": {"u": {"desktop": True}},
        }
        self.storage.write_text(json.dumps(data), encoding="utf-8")
        s = ns.NotificationSystem(storage_file=str(self.storage))
        self.assertEqual(len(s.notifications), 1)
        self.assertIn("u", s.preferences)
        self.assertIn("task_complete", s.templates)

    def test_load_corrupt_file_ignored(self):
        self.storage.write_text("{not json", encoding="utf-8")
        s = ns.NotificationSystem(storage_file=str(self.storage))
        self.assertEqual(s.notifications, [])

    def test_save_failure_logged(self):
        with mock.patch.object(ns.os, "replace", side_effect=OSError("nope")):
            self.sys.send_notification("t", "m")


class SendTests(Base):
    def test_send_default_channel_in_app(self):
        nid = self.sys.send_notification("Hello", "World")
        self.assertTrue(nid)
        self.assertEqual(len(self.sys.notifications), 1)
        n = self.sys.notifications[0]
        self.assertEqual(n["channels"], ["in_app"])
        self.assertTrue(n["delivered"])

    def test_send_unknown_channel_skipped(self):
        self.sys.send_notification("t", "m", channels=["ghost"])
        self.assertFalse(self.sys.notifications[0]["delivered"])

    def test_send_disabled_channel_skipped(self):
        self._channel("desktop", {"enabled": False, "type": "desktop"})
        self.sys.send_notification("t", "m", channels=["desktop"])
        self.assertFalse(self.sys.notifications[0]["delivered"])

    def test_send_desktop(self):
        self._channel("desktop", {"enabled": True, "type": "desktop"})
        self.sys.send_notification("t", "m", channels=["desktop"])
        self.assertTrue(self.sys.notifications[0]["delivered"])

    def test_send_delivery_exception_swallowed(self):
        self._channel("desktop", {"enabled": True, "type": "desktop"})
        with mock.patch.object(self.sys, "_send_desktop", side_effect=RuntimeError("x")):
            self.sys.send_notification("t", "m", channels=["desktop"])
        self.assertFalse(self.sys.notifications[0]["delivered"])

    def test_send_trims_to_500(self):
        self.sys.notifications = [self._notif(id=str(i)) for i in range(500)]
        self.sys.send_notification("t", "m")
        self.assertEqual(len(self.sys.notifications), 500)


class EmailTests(Base):
    def test_email_without_smtp_server_returns(self):
        self._channel("email", {"enabled": True, "type": "email"})
        self.sys.send_notification("t", "m", channels=["email"])
        self.assertTrue(self.sys.notifications[0]["delivered"])

    def test_email_sent_with_login(self):
        self._channel(
            "email",
            {
                "enabled": True,
                "type": "email",
                "smtp_server": "smtp.test",
                "from_email": "a@test",
                "to_email": "b@test",
                "smtp_password": "secret",
                "smtp_user": "u",
            },
        )
        server = mock.MagicMock()
        with mock.patch.object(ns.smtplib, "SMTP", return_value=server) as smtp:
            self.sys.send_notification("t", "m", channels=["email"])
        smtp.assert_called_once_with("smtp.test", 587, timeout=10)
        server.starttls.assert_called_once()
        server.login.assert_called_once_with("u", "secret")
        server.send_message.assert_called_once()
        server.quit.assert_called_once()

    def test_email_without_password_skips_login(self):
        self._channel(
            "email",
            {"enabled": True, "type": "email", "smtp_server": "s", "to_email": "x"},
        )
        server = mock.MagicMock()
        with mock.patch.object(ns.smtplib, "SMTP", return_value=server):
            self.sys.send_notification("t", "m", channels=["email"])
        server.login.assert_not_called()

    def test_email_send_failure_and_quit_failure(self):
        self._channel(
            "email",
            {"enabled": True, "type": "email", "smtp_server": "s", "to_email": "x"},
        )
        server = mock.MagicMock()
        server.send_message.side_effect = RuntimeError("send failed")
        server.quit.side_effect = RuntimeError("quit failed")
        with mock.patch.object(ns.smtplib, "SMTP", return_value=server):
            self.sys.send_notification("t", "m", channels=["email"])
        self.assertTrue(self.sys.notifications[0]["delivered"])

    def test_email_connect_failure_no_server(self):
        self._channel(
            "email",
            {"enabled": True, "type": "email", "smtp_server": "s", "to_email": "x"},
        )
        with mock.patch.object(ns.smtplib, "SMTP", side_effect=OSError("down")):
            self.sys.send_notification("t", "m", channels=["email"])
        self.assertTrue(self.sys.notifications[0]["delivered"])


class WebhookTests(Base):
    def test_webhook_without_url(self):
        self._channel("hook", {"enabled": True, "type": "webhook"})
        self.sys.send_notification("t", "m", channels=["hook"])
        self.assertTrue(self.sys.notifications[0]["delivered"])

    def test_webhook_success(self):
        self._channel("hook", {"enabled": True, "type": "webhook", "webhook_url": "http://x"})
        with mock.patch(
            "orbit.orbit.core.safe_http.safe_requests_post"
        ) as post:
            self.sys.send_notification("t", "m", channels=["hook"])
        post.assert_called_once()
        self.assertTrue(self.sys.notifications[0]["delivered"])

    def test_webhook_failure_swallowed(self):
        self._channel("hook", {"enabled": True, "type": "webhook", "webhook_url": "http://x"})
        with mock.patch(
            "orbit.orbit.core.safe_http.safe_requests_post",
            side_effect=RuntimeError("no"),
        ):
            self.sys.send_notification("t", "m", channels=["hook"])
        self.assertTrue(self.sys.notifications[0]["delivered"])


class QueryTests(Base):
    def setUp(self):
        super().setUp()
        self.sys.send_notification("a", "1", category="cat1")
        self.sys.send_notification("b", "2", category="cat2", priority="high")
        self.sys.send_notification("c", "3", category="cat1")

    def test_get_all(self):
        self.assertEqual(len(self.sys.get_notifications()), 3)

    def test_get_by_category(self):
        rows = self.sys.get_notifications(category="cat1")
        self.assertEqual([r["title"] for r in rows], ["a", "c"])

    def test_get_unread_only(self):
        self.sys.mark_read(self.sys.notifications[0]["id"])
        rows = self.sys.get_notifications(unread_only=True)
        self.assertEqual(len(rows), 2)

    def test_get_limit(self):
        self.assertEqual(len(self.sys.get_notifications(limit=1)), 1)

    def test_get_returns_copies(self):
        rows = self.sys.get_notifications()
        rows[0]["title"] = "mutated"
        self.assertEqual(self.sys.notifications[0]["title"], "a")

    def test_mark_read_missing_id_noop(self):
        self.sys.mark_read("nope")
        self.assertFalse(any(n["read"] for n in self.sys.notifications))

    def test_mark_all_read(self):
        self.sys.mark_all_read()
        self.assertTrue(all(n["read"] for n in self.sys.notifications))

    def test_delete_existing(self):
        nid = self.sys.notifications[0]["id"]
        self.assertTrue(self.sys.delete_notification(nid))
        self.assertEqual(len(self.sys.notifications), 2)

    def test_delete_missing(self):
        self.assertFalse(self.sys.delete_notification("nope"))


class StatsTests(Base):
    def test_empty_stats(self):
        stats = self.sys.get_statistics()
        self.assertEqual(stats["total_notifications"], 0)
        self.assertEqual(stats["channels_configured"], 2)

    def test_stats_counts(self):
        self.sys.send_notification("a", "1", category="cat1", priority="high")
        self.sys.send_notification("b", "2", category="cat2")
        self.sys.mark_read(self.sys.notifications[0]["id"])
        stats = self.sys.get_statistics()
        self.assertEqual(stats["total_notifications"], 2)
        self.assertEqual(stats["unread"], 1)
        self.assertEqual(stats["delivered"], 2)
        self.assertEqual(stats["by_priority"]["high"], 1)
        self.assertEqual(stats["by_category"]["cat2"], 1)

    def test_configure_channel(self):
        self.sys.configure_channel("email", {"enabled": True, "type": "email"})
        self.assertIn("email", self.sys.channels)
        self.assertEqual(self.sys.get_statistics()["channels_configured"], 3)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = ns._notification_system
        ns._notification_system = None
        self.addCleanup(setattr, ns, "_notification_system", self._saved)

    def test_get_creates_once(self):
        sentinel = object()
        with mock.patch.object(ns, "NotificationSystem", return_value=sentinel):
            self.assertIs(ns.get_notification_system(), sentinel)
            self.assertIs(ns.get_notification_system(), sentinel)

    def test_module_wrappers(self):
        m = mock.MagicMock()
        with mock.patch.object(ns, "get_notification_system", return_value=m):
            ns.send_notification("t", "m", channels=["in_app"], priority="high")
            ns.get_notifications(category="c", unread_only=True, limit=2)
            ns.mark_read("id1")
        m.send_notification.assert_called_once_with(
            "t", "m", ["in_app"], "high", "general", None
        )
        m.get_notifications.assert_called_once_with("c", True, 2)
        m.mark_read.assert_called_once_with("id1")


if __name__ == "__main__":
    unittest.main()
