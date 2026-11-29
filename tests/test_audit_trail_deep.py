"""Deep tests for orbit/orbit/core/audit_trail.py (Loop 24/5)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import audit_trail as at

class AuditActionTests(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(at.AuditAction.USER_LOGIN, "user_login")

class InitLoadTests(unittest.TestCase):
    def _tmp(self):
        d = Path(tempfile.mkdtemp())
        return str(d / "audit.json"), d
    def test_init_loads(self):
        p, d = self._tmp()
        Path(p).write_text(json.dumps([{"id":"e1"}]), encoding="utf-8")
        a = at.AuditTrail(storage_file=p)
        self.assertEqual(a.entries, [{"id":"e1"}])
    def test_init_corrupt(self):
        p, d = self._tmp()
        Path(p).write_text("{bad", encoding="utf-8")
        with mock.patch.object(at, "logger") as lg:
            a = at.AuditTrail(storage_file=p)
        lg.error.assert_called()
        self.assertEqual(a.entries, [])
    def test_init_missing(self):
        p, d = self._tmp()
        a = at.AuditTrail(storage_file=p)
        self.assertEqual(a.entries, [])
    def test_save_success(self):
        p, d = self._tmp()
        a = at.AuditTrail(storage_file=p)
        a.entries = [{"id":"e1"}]
        a._save_entries()
        self.assertTrue(Path(p).exists())
    def test_save_failure(self):
        p, d = self._tmp()
        a = at.AuditTrail(storage_file=p)
        with mock.patch("builtins.open", side_effect=OSError("boom")), mock.patch.object(at,"logger") as lg:
            a._save_entries()
        lg.error.assert_called()

class LogActionTests(unittest.TestCase):
    def _make(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        return at.AuditTrail(storage_file=p)
    def test_log_action(self):
        a = self._make()
        eid = a.log_action("act", user="u", resource="r", details={"k":"v"}, success=True, ip_address="1.1.1.1")
        self.assertEqual(len(eid), 12)
        self.assertEqual(len(a.entries), 1)
        e = a.entries[0]
        self.assertEqual(e["action"], "act")
        self.assertEqual(e["user"], "u")
        self.assertEqual(e["resource"], "r")
        self.assertEqual(e["details"], {"k":"v"})
        self.assertTrue(e["success"])
        self.assertEqual(e["ip_address"], "1.1.1.1")
    def test_log_action_failure_logs_warning(self):
        a = self._make()
        with mock.patch.object(at, "logger") as lg:
            a.log_action("act", success=False)
        lg.log.assert_called()  # warning level
    def test_cap_entries(self):
        a = self._make()
        a.max_entries = 2
        a.log_action("a1"); a.log_action("a2"); a.log_action("a3")
        self.assertEqual(len(a.entries), 2)

class ConvenienceTests(unittest.TestCase):
    def _make(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        return at.AuditTrail(storage_file=p)
    def test_user_action(self):
        a = self._make()
        a.log_user_action("click", "u", details={"x":1})
        self.assertEqual(a.entries[0]["action"], at.AuditAction.USER_ACTION)
    def test_login_success(self):
        a = self._make()
        a.log_login("u", True, ip_address="1.1.1.1")
        self.assertEqual(a.entries[0]["action"], at.AuditAction.USER_LOGIN)
    def test_login_fail(self):
        a = self._make()
        a.log_login("u", False)
        self.assertEqual(a.entries[0]["action"], "user_login_failed")
    def test_logout(self):
        a = self._make()
        a.log_logout("u")
        self.assertEqual(a.entries[0]["action"], at.AuditAction.USER_LOGOUT)
    def test_api_call(self):
        a = self._make()
        a.log_api_call("u", "/x", "POST", 201, 50)
        e = a.entries[0]
        self.assertEqual(e["action"], at.AuditAction.API_CALL)
        self.assertEqual(e["details"]["method"], "POST")
        self.assertEqual(e["details"]["status_code"], 201)
    def test_data_change(self):
        a = self._make()
        a.log_data_change("u", "res", "delete", old_value="a", new_value="b")
        e = a.entries[0]
        self.assertEqual(e["action"], at.AuditAction.DATA_DELETE)
    def test_data_change_default(self):
        a = self._make()
        a.log_data_change("u", "res", "unknown")
        self.assertEqual(a.entries[0]["action"], at.AuditAction.DATA_WRITE)
    def test_config_change(self):
        a = self._make()
        a.log_config_change("u", "key", "old", "new")
        self.assertEqual(a.entries[0]["action"], at.AuditAction.CONFIG_CHANGE)
    def test_security_event(self):
        a = self._make()
        a.log_security_event("ev", {"d":1}, user="u")
        e = a.entries[0]
        self.assertEqual(e["action"], at.AuditAction.SECURITY_EVENT)
        self.assertFalse(e["success"])

class GetEntriesTests(unittest.TestCase):
    def _make(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        a.log_action("a1", user="u1", resource="r1")
        a.log_action("a2", user="u2", resource="r2")
        a.log_action("a1", user="u1", resource="r1")
        return a
    def test_no_filter(self):
        a = self._make()
        self.assertEqual(len(a.get_entries()), 3)
    def test_filter_action(self):
        a = self._make()
        self.assertEqual(len(a.get_entries(action="a1")), 2)
    def test_filter_user(self):
        a = self._make()
        self.assertEqual(len(a.get_entries(user="u2")), 1)
    def test_filter_resource(self):
        a = self._make()
        self.assertEqual(len(a.get_entries(resource="r2")), 1)
    def test_limit(self):
        a = self._make()
        self.assertEqual(len(a.get_entries(limit=2)), 2)
    def test_start_end_time(self):
        a = self._make()
        ts0 = a.entries[0]["timestamp"]
        ts2 = a.entries[2]["timestamp"]
        r = a.get_entries(start_time=ts0, end_time=ts2)
        self.assertEqual(len(r), 3)

class SearchTests(unittest.TestCase):
    def _make(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        a.log_action("login", user="alice", resource="auth", details={"msg":"hello"})
        a.log_action("logout", user="bob", resource="auth")
        return a
    def test_search_action(self):
        a = self._make()
        self.assertEqual(len(a.search("login")), 1)
    def test_search_user(self):
        a = self._make()
        self.assertEqual(len(a.search("bob")), 1)
    def test_search_resource(self):
        a = self._make()
        self.assertEqual(len(a.search("auth")), 2)
    def test_search_details(self):
        a = self._make()
        self.assertEqual(len(a.search("hello")), 1)
    def test_search_limit(self):
        a = self._make()
        self.assertEqual(len(a.search("auth", limit=1)), 1)

class UserActivityTests(unittest.TestCase):
    def _make(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        a.log_action("a1", user="u")
        a.log_action("a2", user="u")
        return a
    def test(self):
        a = self._make()
        r = a.get_user_activity("u", days=7)
        self.assertEqual(r["total_actions"], 2)
        self.assertEqual(r["user"], "u")
        self.assertIn("last_activity", r)
    def test_none(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        r = a.get_user_activity("nobody")
        self.assertEqual(r["total_actions"], 0)
        self.assertIsNone(r["last_activity"])

class StatsTests(unittest.TestCase):
    def _make(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        a.log_action("a1", success=True)
        a.log_action("a2", success=False)
        return a
    def test(self):
        a = self._make()
        s = a.get_statistics()
        self.assertEqual(s["total_entries"], 2)
        self.assertEqual(s["success_count"], 1)
        self.assertEqual(s["failure_count"], 1)
        self.assertEqual(s["success_rate"], 0.5)
    def test_empty(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        s = a.get_statistics()
        self.assertEqual(s["total_entries"], 0)
        self.assertEqual(s["success_rate"], 0)

class CleanupTests(unittest.TestCase):
    def test(self):
        p = str(Path(tempfile.mkdtemp()) / "audit.json")
        a = at.AuditTrail(storage_file=p)
        a.log_action("a1")
        with mock.patch.object(at, "logger") as lg:
            a.cleanup_old_entries(90)
        lg.info.assert_called_once()

class SingletonModuleTests(unittest.TestCase):
    def test_singleton(self):
        at._audit_trail = None
        a = at.get_audit_trail(); b = at.get_audit_trail()
        self.assertIs(a, b)
        at._audit_trail = None
    def test_log_action_module(self):
        with mock.patch.object(at, "get_audit_trail") as g:
            m = mock.MagicMock()
            m.log_action.return_value = "id1"
            g.return_value = m
            self.assertEqual(at.log_action("a","u"), "id1")
    def test_log_login_module(self):
        with mock.patch.object(at, "get_audit_trail") as g:
            m = mock.MagicMock()
            m.log_login.return_value = "id2"
            g.return_value = m
            self.assertEqual(at.log_login("u", True), "id2")
    def test_log_api_call_module(self):
        with mock.patch.object(at, "get_audit_trail") as g:
            m = mock.MagicMock()
            m.log_api_call.return_value = "id3"
            g.return_value = m
            self.assertEqual(at.log_api_call("u","/x"), "id3")
    def test_get_entries_module(self):
        with mock.patch.object(at, "get_audit_trail") as g:
            m = mock.MagicMock()
            m.get_entries.return_value = [{"id":1}]
            g.return_value = m
            self.assertEqual(at.get_entries(action="a"), [{"id":1}])
    def test_get_statistics_module(self):
        with mock.patch.object(at, "get_audit_trail") as g:
            m = mock.MagicMock()
            m.get_statistics.return_value = {"t":1}
            g.return_value = m
            self.assertEqual(at.get_statistics(), {"t":1})

if __name__ == "__main__":
    unittest.main()
