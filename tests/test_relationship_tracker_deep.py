"""Deep tests for orbit/orbit/core/relationship_tracker.py (Loop 78/3)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import relationship_tracker as rt


def frozen(now):
    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    return FakeDateTime


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(rt, "DATA_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(mock.patch.stopall)
        self.tracker = rt.RelationshipTracker()

    @property
    def file(self):
        return self.dir / "contacts.json"

    def contacts(self):
        return json.loads(self.file.read_text(encoding="utf-8"))


class PreloadTests(Base):
    def test_preloaded_contacts_written(self):
        self.assertTrue(self.file.exists())
        self.assertEqual(len(self.contacts()), len(rt.PRELOADED_CONTACTS))
        names = [c["name"] for c in self.tracker.list_contacts()]
        self.assertIn("Mummy", names)

    def test_preload_uses_unique_ids(self):
        self.tracker.add_contact("Copy", "family", 5)
        ids = [c["id"] for c in self.tracker.list_contacts()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_corrupt_file_reloads_preloaded(self):
        self.file.write_text("{bad", encoding="utf-8")
        tracker = rt.RelationshipTracker()
        self.assertEqual(len(tracker.list_contacts()), len(rt.PRELOADED_CONTACTS))

    def test_existing_file_loaded(self):
        payload = [
            {
                "id": "rel_1",
                "name": "Solo",
                "relationship": "friend",
                "importance": 7,
                "last_contact": "2026-01-01",
                "birthday": "",
                "notes": "",
                "phone": "",
                "email": "",
            }
        ]
        self.file.write_text(json.dumps(payload), encoding="utf-8")
        tracker = rt.RelationshipTracker()
        self.assertEqual([c["name"] for c in tracker.list_contacts()], ["Solo"])

    def test_save_failure_logged(self):
        with mock.patch.object(rt.logger, "error") as log, \
                mock.patch.object(Path, "write_text", side_effect=OSError("disk")):
            self.tracker.add_contact("Nobody", "friend", 1)
        log.assert_called_once()


class CrudTests(Base):
    def test_add_contact(self):
        contact = self.tracker.add_contact("Riya", "friend", 8, notes="college", phone="123")
        self.assertTrue(contact["id"].startswith("rel_"))
        self.assertEqual(contact["last_contact"], rt._today_str())
        self.assertEqual(len(self.contacts()), len(rt.PRELOADED_CONTACTS) + 1)

    def test_list_by_category(self):
        friends = self.tracker.list_contacts("family")
        self.assertTrue(all(c["relationship"] == "family" for c in friends))

    def test_get_contact(self):
        target = self.tracker.list_contacts()[0]
        self.assertEqual(self.tracker.get_contact(target["id"])["name"], target["name"])
        self.assertIsNone(self.tracker.get_contact("missing"))

    def test_update_allowed_fields_only(self):
        target = self.tracker.list_contacts()[0]
        updated = self.tracker.update_contact(target["id"], name="New", bogus="x", importance=3)
        self.assertEqual(updated["name"], "New")
        self.assertEqual(updated["importance"], 3)
        self.assertNotIn("bogus", updated)

    def test_update_missing(self):
        self.assertIsNone(self.tracker.update_contact("nope", name="x"))

    def test_delete(self):
        target = self.tracker.list_contacts()[0]
        self.assertTrue(self.tracker.delete_contact(target["id"]))
        self.assertIsNone(self.tracker.get_contact(target["id"]))
        self.assertFalse(self.tracker.delete_contact("nope"))

    def test_log_interaction(self):
        target = self.tracker.list_contacts()[0]
        interaction = self.tracker.log_interaction(target["id"], "call", notes="quick chat")
        self.assertEqual(interaction["type"], "call")
        stored = self.tracker.get_contact(target["id"])
        self.assertEqual(stored["interactions"][0]["notes"], "quick chat")
        self.assertEqual(stored["last_contact"], rt._today_str())

    def test_log_interaction_missing(self):
        self.assertIsNone(self.tracker.log_interaction("nope", "call"))

    def test_log_interaction_creates_missing_list(self):
        target = self.tracker.list_contacts()[0]
        self.tracker.get_contact(target["id"]).pop("interactions", None)
        self.tracker.log_interaction(target["id"], "sms")
        self.assertEqual(len(self.tracker.get_contact(target["id"])["interactions"]), 1)


class SearchAndStatsTests(Base):
    def test_search_name_notes_relationship(self):
        self.assertEqual(len(self.tracker.search_contacts("mummy")), 1)
        self.assertGreaterEqual(len(self.tracker.search_contacts("family")), 1)
        self.assertEqual(self.tracker.search_contacts("zzzz"), [])

    def test_stats_default(self):
        stats = self.tracker.get_stats()
        self.assertEqual(stats["total"], len(rt.PRELOADED_CONTACTS))
        self.assertEqual(stats["categories"]["family"], len(rt.PRELOADED_CONTACTS))
        self.assertGreater(stats["avg_importance"], 0)
        self.assertIn("reminders_pending", stats)

    def test_stats_empty(self):
        self.tracker._contacts = []
        self.assertEqual(self.tracker.get_stats(), {"total": 0, "categories": {}, "avg_importance": 0})

    def test_stats_counts_reminders(self):
        self.tracker._contacts = [
            {"id": "a", "name": "A", "relationship": "friend", "importance": 5, "last_contact": ""},
            {"id": "b", "name": "B", "relationship": "friend", "importance": 5, "last_contact": rt._today_str()},
        ]
        stats = self.tracker.get_stats()
        self.assertEqual(stats["reminders_pending"], 1)
        self.assertEqual(stats["avg_importance"], 5.0)


class ReminderTests(Base):
    def test_old_and_empty_contacts_reminded(self):
        self.tracker._contacts = [
            {"id": "a", "name": "Old", "relationship": "friend", "importance": 9, "last_contact": "2020-01-01", "notes": ""},
            {"id": "b", "name": "Never", "relationship": "friend", "importance": 5, "last_contact": "", "notes": "n"},
            {"id": "c", "name": "Fresh", "relationship": "friend", "importance": 1, "last_contact": rt._today_str()},
        ]
        reminders = self.tracker.get_reminders()
        self.assertEqual([r["name"] for r in reminders], ["Old", "Never"])
        self.assertEqual(reminders[0]["days_since_contact"], (datetime.now() - datetime(2020, 1, 1)).days)
        self.assertEqual(reminders[1]["days_since_contact"], 999)

    def test_invalid_last_contact_date(self):
        self.tracker._contacts = [
            {"id": "a", "name": "Broken", "relationship": "friend", "importance": 3, "last_contact": "2020-13-45"}
        ]
        reminders = self.tracker.get_reminders()
        self.assertEqual(reminders[0]["days_since_contact"], 999)

    def test_sorted_by_importance_then_days(self):
        self.tracker._contacts = [
            {"id": "a", "name": "Low", "relationship": "friend", "importance": 1, "last_contact": "2020-01-01"},
            {"id": "b", "name": "High", "relationship": "friend", "importance": 10, "last_contact": "2020-01-01"},
        ]
        self.assertEqual([r["name"] for r in self.tracker.get_reminders()], ["High", "Low"])


class BirthdayTests(Base):
    def _contact(self, birthday):
        return {
            "id": "rel_bday",
            "name": "Bday",
            "relationship": "friend",
            "importance": 8,
            "birthday": birthday,
        }

    def test_no_birthday_skipped(self):
        self.tracker._contacts = [self._contact("")]
        self.assertEqual(self.tracker.get_birthday_reminders(), [])

    def test_upcoming_this_week(self):
        target = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
        self.tracker._contacts = [self._contact(target)]
        reminders = self.tracker.get_birthday_reminders()
        self.assertEqual(reminders[0]["days_until"], 3)

    def test_birthday_today(self):
        today = datetime.now().strftime("%Y-%m-%d")
        self.tracker._contacts = [self._contact(today)]
        self.assertEqual(self.tracker.get_birthday_reminders()[0]["days_until"], 0)

    def test_far_birthday_hidden(self):
        far = (datetime.now() + timedelta(days=200)).strftime("%Y-%m-%d")
        self.tracker._contacts = [self._contact(far)]
        self.assertEqual(self.tracker.get_birthday_reminders(), [])

    def test_month_day_only_format(self):
        target = (datetime.now() + timedelta(days=2)).strftime("%m-%d")
        self.tracker._contacts = [self._contact(target)]
        self.assertEqual(len(self.tracker.get_birthday_reminders()), 1)

    def test_garbage_birthday_skipped(self):
        self.tracker._contacts = [self._contact("31/31/31")]
        self.assertEqual(self.tracker.get_birthday_reminders(), [])

    def test_feb_29_in_non_leap_year_uses_28(self):
        self.tracker._contacts = [self._contact("2000-02-29")]
        fake = frozen(datetime(2027, 2, 28, 15, 30, 0))
        with mock.patch.object(rt, "datetime", fake):
            reminders = self.tracker.get_birthday_reminders()
        self.assertEqual(reminders[0]["days_until"], 0)

    def test_sorted_by_days_until(self):
        soon = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        later = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
        self.tracker._contacts = [
            dict(self._contact(later), id="b", name="Later"),
            dict(self._contact(soon), id="a", name="Soon"),
        ]
        self.assertEqual([r["name"] for r in self.tracker.get_birthday_reminders()], ["Soon", "Later"])


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        for patcher in (
            mock.patch.object(rt, "DATA_DIR", self.dir),
            mock.patch.object(rt, "_instance", None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_singleton(self):
        first = rt.get_relationship_tracker()
        second = rt.get_relationship_tracker()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
