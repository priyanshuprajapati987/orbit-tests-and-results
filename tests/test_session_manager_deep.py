"""Deep tests for orbit/orbit/core/session_manager.py (Loop 63/4)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import session_manager as sm


class SessionTests(unittest.TestCase):
    def test_no_expiry_is_not_expired(self):
        s = sm.Session("id", "user")
        self.assertFalse(s.is_expired())

    def test_future_expiry_not_expired(self):
        s = sm.Session("id", "user")
        s.expires_at = datetime.now() + timedelta(minutes=5)
        self.assertFalse(s.is_expired())

    def test_past_expiry_is_expired(self):
        s = sm.Session("id", "user")
        s.expires_at = datetime.now() - timedelta(minutes=5)
        self.assertTrue(s.is_expired())

    def test_touch_updates_last_accessed(self):
        s = sm.Session("id", "user")
        s.last_accessed = datetime(2000, 1, 1)
        s.touch()
        self.assertGreater(s.last_accessed.year, 2000)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "sessions.json"
        self.mgr = sm.SessionManager(storage_file=str(self.storage))

    def _expire(self, sid):
        self.mgr.sessions[sid].expires_at = datetime.now() - timedelta(minutes=1)


class LoadSaveTests(Base):
    def test_load_active_and_skip_expired(self):
        now = datetime.now()
        data = {
            "sessions": [
                {
                    "session_id": "active",
                    "user_id": "u1",
                    "created_at": now.isoformat(),
                    "last_accessed": now.isoformat(),
                    "expires_at": (now + timedelta(hours=1)).isoformat(),
                },
                {
                    "session_id": "old",
                    "user_id": "u2",
                    "created_at": now.isoformat(),
                    "last_accessed": now.isoformat(),
                    "expires_at": (now - timedelta(hours=1)).isoformat(),
                },
            ]
        }
        self.storage.write_text(json.dumps(data), encoding="utf-8")
        mgr = sm.SessionManager(storage_file=str(self.storage))
        self.assertIn("active", mgr.sessions)
        self.assertNotIn("old", mgr.sessions)
        self.assertEqual(mgr.user_sessions["u1"], ["active"])

    def test_load_without_expiry(self):
        now = datetime.now()
        data = {
            "sessions": [
                {
                    "session_id": "s1",
                    "user_id": "u1",
                    "ip_address": "1.1.1.1",
                    "data": {"k": "v"},
                    "created_at": now.isoformat(),
                    "last_accessed": now.isoformat(),
                    "is_active": True,
                }
            ]
        }
        self.storage.write_text(json.dumps(data), encoding="utf-8")
        mgr = sm.SessionManager(storage_file=str(self.storage))
        self.assertEqual(mgr.sessions["s1"].data, {"k": "v"})
        self.assertEqual(mgr.sessions["s1"].ip_address, "1.1.1.1")
        self.assertIsNone(mgr.sessions["s1"].expires_at)

    def test_load_corrupt_file(self):
        self.storage.write_text("not-json", encoding="utf-8")
        mgr = sm.SessionManager(storage_file=str(self.storage))
        self.assertEqual(mgr.sessions, {})

    def test_save_failure_logged(self):
        sid = self.mgr.create_session("u1")
        with mock.patch.object(sm.os, "replace", side_effect=OSError("disk")):
            self.mgr.set_data(sid, "k", "v")
        self.assertEqual(self.mgr.get_data(sid, "k"), "v")


class CreateSessionTests(Base):
    def test_create_basic(self):
        sid = self.mgr.create_session("u1", ip_address="1.2.3.4", data={"a": 1})
        s = self.mgr.sessions[sid]
        self.assertEqual(s.user_id, "u1")
        self.assertEqual(s.ip_address, "1.2.3.4")
        self.assertEqual(s.data, {"a": 1})
        self.assertIsNotNone(s.expires_at)
        self.assertIn(sid, self.mgr.user_sessions["u1"])

    def test_create_custom_timeout(self):
        before = datetime.now()
        sid = self.mgr.create_session("u1", timeout_minutes=5)
        delta = self.mgr.sessions[sid].expires_at - before
        self.assertGreaterEqual(delta, timedelta(minutes=4, seconds=59))

    def test_create_invalid_timeout_falls_back(self):
        self.mgr.timeout_minutes = 45
        sid = self.mgr.create_session("u1", timeout_minutes="garbage")
        delta = self.mgr.sessions[sid].expires_at - datetime.now()
        self.assertGreaterEqual(delta, timedelta(minutes=44, seconds=59))

    def test_create_clamps_low(self):
        sid = self.mgr.create_session("u1", timeout_minutes=0)
        delta = self.mgr.sessions[sid].expires_at - datetime.now()
        self.assertGreaterEqual(delta, timedelta(seconds=55))
        self.assertLessEqual(delta, timedelta(minutes=1, seconds=5))

    def test_create_clamps_high(self):
        sid = self.mgr.create_session("u1", timeout_minutes=99999)
        delta = self.mgr.sessions[sid].expires_at - datetime.now()
        self.assertLessEqual(delta, timedelta(hours=24, seconds=5))

    def test_max_sessions_per_user_evicts_oldest(self):
        mgr = sm.SessionManager(
            storage_file=str(self.storage), max_sessions_per_user=2
        )
        first = mgr.create_session("u1")
        second = mgr.create_session("u1")
        third = mgr.create_session("u1")
        self.assertNotIn(first, mgr.sessions)
        self.assertIn(second, mgr.sessions)
        self.assertIn(third, mgr.sessions)
        self.assertEqual(mgr.user_sessions["u1"], [second, third])


class GetDestroyTests(Base):
    def test_get_valid_touches(self):
        sid = self.mgr.create_session("u1")
        self.mgr.sessions[sid].last_accessed = datetime(2000, 1, 1)
        s = self.mgr.get_session(sid)
        self.assertIsNotNone(s)
        self.assertGreater(s.last_accessed.year, 2000)

    def test_get_expired_destroys(self):
        sid = self.mgr.create_session("u1")
        self._expire(sid)
        self.assertIsNone(self.mgr.get_session(sid))
        self.assertNotIn(sid, self.mgr.sessions)

    def test_get_missing(self):
        self.assertIsNone(self.mgr.get_session("nope"))

    def test_destroy_existing(self):
        sid = self.mgr.create_session("u1")
        self.assertTrue(self.mgr.destroy_session(sid))
        self.assertNotIn(sid, self.mgr.sessions)

    def test_destroy_missing(self):
        self.assertFalse(self.mgr.destroy_session("nope"))

    def test_destroy_when_user_sessions_missing(self):
        sid = self.mgr.create_session("u1")
        del self.mgr.user_sessions["u1"]
        self.assertTrue(self.mgr.destroy_session(sid))

    def test_destroy_when_id_not_in_user_list(self):
        sid = self.mgr.create_session("u1")
        self.mgr.user_sessions["u1"] = []
        self.assertTrue(self.mgr.destroy_session(sid))


class DataTests(Base):
    def test_set_and_get(self):
        sid = self.mgr.create_session("u1")
        self.assertTrue(self.mgr.set_data(sid, "k", "v"))
        self.assertEqual(self.mgr.get_data(sid, "k"), "v")

    def test_set_expired(self):
        sid = self.mgr.create_session("u1")
        self._expire(sid)
        self.assertFalse(self.mgr.set_data(sid, "k", "v"))

    def test_set_missing(self):
        self.assertFalse(self.mgr.set_data("nope", "k", "v"))

    def test_get_expired_default(self):
        sid = self.mgr.create_session("u1")
        self._expire(sid)
        self.assertEqual(self.mgr.get_data(sid, "k", "default"), "default")

    def test_get_missing_default(self):
        self.assertEqual(self.mgr.get_data("nope", "k"), None)
        self.assertEqual(self.mgr.get_data("nope", "k", 7), 7)


class UserSessionTests(Base):
    def test_get_user_sessions_valid(self):
        s1 = self.mgr.create_session("u1")
        s2 = self.mgr.create_session("u1")
        rows = self.mgr.get_user_sessions("u1")
        self.assertEqual([s.session_id for s in rows], [s1, s2])

    def test_get_user_sessions_removes_stale(self):
        sid = self.mgr.create_session("u1")
        self._expire(sid)
        rows = self.mgr.get_user_sessions("u1")
        self.assertEqual(rows, [])
        self.assertEqual(self.mgr.user_sessions["u1"], [])

    def test_get_user_sessions_unknown_user(self):
        self.assertEqual(self.mgr.get_user_sessions("ghost"), [])


class CleanupValidateTests(Base):
    def test_cleanup_expired(self):
        good = self.mgr.create_session("u1")
        bad = self.mgr.create_session("u2")
        self._expire(bad)
        self.mgr.cleanup_expired()
        self.assertIn(good, self.mgr.sessions)
        self.assertNotIn(bad, self.mgr.sessions)

    def test_cleanup_none_expired(self):
        self.mgr.create_session("u1")
        self.mgr.cleanup_expired()
        self.assertEqual(len(self.mgr.sessions), 1)

    def test_validate_missing(self):
        self.assertFalse(self.mgr.validate_session("nope"))

    def test_validate_ip_match(self):
        sid = self.mgr.create_session("u1", ip_address="1.1.1.1")
        self.assertTrue(self.mgr.validate_session(sid, "1.1.1.1"))

    def test_validate_ip_mismatch(self):
        sid = self.mgr.create_session("u1", ip_address="1.1.1.1")
        self.assertFalse(self.mgr.validate_session(sid, "2.2.2.2"))

    def test_validate_no_ip_arg(self):
        sid = self.mgr.create_session("u1", ip_address="1.1.1.1")
        self.assertTrue(self.mgr.validate_session(sid))

    def test_validate_session_without_stored_ip(self):
        sid = self.mgr.create_session("u1")
        self.assertTrue(self.mgr.validate_session(sid, "9.9.9.9"))

    def test_statistics(self):
        self.mgr.create_session("u1")
        bad = self.mgr.create_session("u2")
        self._expire(bad)
        stats = self.mgr.get_statistics()
        self.assertEqual(stats["total_sessions"], 2)
        self.assertEqual(stats["active_sessions"], 1)
        self.assertEqual(stats["unique_users"], 2)
        self.assertEqual(stats["timeout_minutes"], 30)
        self.assertEqual(stats["max_per_user"], 5)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = sm._session_manager
        sm._session_manager = None
        self.addCleanup(setattr, sm, "_session_manager", self._saved)

    def test_get_creates_once(self):
        sentinel = mock.MagicMock()
        with mock.patch.object(sm, "SessionManager", return_value=sentinel):
            self.assertIs(sm.get_session_manager(), sentinel)
            self.assertIs(sm.get_session_manager(), sentinel)

    def test_module_wrappers(self):
        m = mock.MagicMock()
        with mock.patch.object(sm, "get_session_manager", return_value=m):
            sm.create_session("u", "ip", {"a": 1})
            sm.get_session("sid")
            sm.destroy_session("sid")
            sm.set_data("sid", "k", "v")
            sm.get_data("sid", "k", "d")
            sm.get_statistics()
        m.create_session.assert_called_once_with("u", "ip", {"a": 1})
        m.get_session.assert_called_once_with("sid")
        m.destroy_session.assert_called_once_with("sid")
        m.set_data.assert_called_once_with("sid", "k", "v")
        m.get_data.assert_called_once_with("sid", "k", "d")
        m.get_statistics.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
