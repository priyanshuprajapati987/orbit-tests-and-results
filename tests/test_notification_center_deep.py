"""Deep tests for orbit/orbit/core/notification_center.py (Loop 43/3)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import notification_center as nc

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.nc = nc.NotificationCenter()
        # redirect _path
        self.p = self.d / "notifications.json"
        self.nc._path = lambda: self.p
        self.nc._notifications = []
        self.nc._lock = __import__("threading").Lock()

    def test_load_missing(self):
        c = nc.NotificationCenter()
        c._notifications = [1, 2, 3]
        with mock.patch.object(c, "_path", return_value=Path(tempfile.mkdtemp()) / "n.json"):
            c._load()
        self.assertEqual(c._notifications, [1, 2, 3])

    def test_load_corrupt(self):
        c = nc.NotificationCenter()
        p = Path(tempfile.mkdtemp()) / "n.json"
        p.write_text("{bad", encoding="utf-8")
        with mock.patch.object(c, "_path", return_value=p):
            c._load()
        self.assertEqual(c._notifications, [])

    def test_load_valid(self):
        c = nc.NotificationCenter()
        p = Path(tempfile.mkdtemp()) / "n.json"
        p.write_text(json.dumps([{"id": "1"}]), encoding="utf-8")
        with mock.patch.object(c, "_path", return_value=p):
            c._load()
        self.assertEqual(c._notifications, [{"id": "1"}])

    def test_save_failure(self):
        c = nc.NotificationCenter()
        with mock.patch("orbit.orbit.core.notification_center.atomic_write_text", side_effect=OSError("boom")):
            r = c._save()
        self.assertFalse(r)

    def test_add_notification(self):
        n = self.nc.add_notification("info", "title", "msg", source="src", idempotency_key="k1")
        self.assertEqual(n["type"], "info")
        self.assertEqual(n["title"], "title")
        self.assertEqual(n["message"], "msg")
        self.assertEqual(n["source"], "src")
        self.assertFalse(n["read"])
        self.assertIn("id", n)
        self.assertIn("timestamp", n)
        self.assertEqual(n["idempotency_key"], "k1")

    def test_idempotency(self):
        n1 = self.nc.add_notification("info", "t", "m", idempotency_key="k")
        n2 = self.nc.add_notification("info", "t2", "m2", idempotency_key="k")
        self.assertIs(n1, n2)
        self.assertEqual(len(self.nc.get_notifications()), 1)

    def test_max_notifications(self):
        self.nc.MAX_NOTIFICATIONS = 3
        for i in range(5):
            self.nc.add_notification("info", f"t{i}", "m")
        self.assertEqual(len(self.nc.get_notifications(limit=100)), 3)

    def test_get_notifications(self):
        self.nc.add_notification("info", "t1", "m1")
        self.nc.add_notification("info", "t2", "m2")
        items = self.nc.get_notifications(limit=1)
        self.assertEqual(len(items), 1)
        # reversed, last one
        self.assertEqual(items[0]["title"], "t2")

    def test_get_unread_only(self):
        n = self.nc.add_notification("info", "t", "m")
        self.nc.mark_read(n["id"])
        self.nc.add_notification("info", "t2", "m2")
        items = self.nc.get_notifications(unread_only=True)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "t2")

    def test_mark_read(self):
        n = self.nc.add_notification("info", "t", "m")
        self.assertTrue(self.nc.mark_read(n["id"]))
        self.assertTrue(self.nc.get_notifications()[0]["read"])
        self.assertFalse(self.nc.mark_read("nope"))

    def test_mark_all_read(self):
        self.nc.add_notification("info", "t1", "m1")
        self.nc.add_notification("info", "t2", "m2")
        count = self.nc.mark_all_read()
        self.assertEqual(count, 2)
        self.assertEqual(self.nc.get_unread_count(), 0)
        # second call returns 0
        self.assertEqual(self.nc.mark_all_read(), 0)

    def test_clear_all(self):
        self.nc.add_notification("info", "t1", "m1")
        self.nc.add_notification("info", "t2", "m2")
        count = self.nc.clear_all()
        self.assertEqual(count, 2)
        self.assertEqual(self.nc.get_notifications(), [])

    def test_dismiss(self):
        n = self.nc.add_notification("info", "t", "m")
        self.assertTrue(self.nc.dismiss(n["id"]))
        self.assertEqual(self.nc.get_notifications(), [])
        self.assertFalse(self.nc.dismiss("nope"))

    def test_get_unread_count(self):
        self.nc.add_notification("info", "t", "m")
        self.assertEqual(self.nc.get_unread_count(), 1)

    def test_singleton(self):
        nc._instance = None
        a = nc.get_notification_center(); b = nc.get_notification_center()
        self.assertIs(a, b)
        nc._instance = None

    def test_notification_type(self):
        self.assertEqual(nc.NotificationType.INFO, "info")
        self.assertEqual(nc.NotificationType.ALL, ["info", "success", "warning", "critical"])

if __name__ == "__main__":
    unittest.main()
