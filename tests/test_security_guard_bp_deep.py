"""Deep tests for orbit/orbit/core/security_guard_bp.py (Loop 60/4)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import security_guard_bp as gb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(gb.security_guard_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(gb, "get_security_guard")
        self.guard = p.start().return_value
        self.addCleanup(p.stop)


class ScanTests(Base):
    def test_default_deep_true(self):
        self.guard.scan_codebase.return_value = {"findings": []}
        r = self.client.get("/api/security-guard/scan")
        self.assertEqual(r.get_json(), {"findings": []})
        self.guard.scan_codebase.assert_called_once_with(deep=True)

    def test_query_deep_false(self):
        self.guard.scan_codebase.return_value = {"findings": []}
        r = self.client.get("/api/security-guard/scan?deep=false")
        self.assertEqual(r.status_code, 200)
        self.guard.scan_codebase.assert_called_once_with(deep=False)

    def test_body_deep_false_overrides_default(self):
        self.guard.scan_codebase.return_value = {"ok": 1}
        r = self.client.post("/api/security-guard/scan", json={"deep": 0})
        self.assertEqual(r.status_code, 200)
        self.guard.scan_codebase.assert_called_once_with(deep=False)

    def test_bad_body(self):
        self.guard.scan_codebase.return_value = {"ok": 1}
        r = self.client.post("/api/security-guard/scan", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.guard.scan_codebase.assert_called_once_with(deep=True)

    def test_exception_500(self):
        self.guard.scan_codebase.side_effect = RuntimeError("scan broke")
        r = self.client.get("/api/security-guard/scan")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "scan broke"})


class DefensesTests(Base):
    def test_defenses(self):
        self.guard.check_defenses.return_value = {"active": 2}
        r = self.client.get("/api/security-guard/defenses")
        self.assertEqual(r.get_json(), {"active": 2})

    def test_defenses_error_500(self):
        self.guard.check_defenses.side_effect = RuntimeError("x")
        r = self.client.get("/api/security-guard/defenses")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "x"})


class ReportTests(Base):
    def test_report_default_deep(self):
        self.guard.run_full_check.return_value = {"report": 1}
        r = self.client.get("/api/security-guard/report")
        self.assertEqual(r.get_json(), {"report": 1})
        self.guard.run_full_check.assert_called_once_with(deep=True)

    def test_report_deep_false_query(self):
        self.guard.run_full_check.return_value = {}
        r = self.client.get("/api/security-guard/report?deep=false")
        self.assertEqual(r.status_code, 200)
        self.guard.run_full_check.assert_called_once_with(deep=False)

    def test_report_body_deep_false(self):
        self.guard.run_full_check.return_value = {}
        r = self.client.post("/api/security-guard/report", json={"deep": False})
        self.assertEqual(r.status_code, 200)
        self.guard.run_full_check.assert_called_once_with(deep=False)

    def test_report_error_500(self):
        self.guard.run_full_check.side_effect = RuntimeError("x")
        r = self.client.get("/api/security-guard/report")
        self.assertEqual(r.status_code, 500)


class IncidentsTests(Base):
    def test_default_limit(self):
        self.guard.incidents.return_value = [{"id": 1}]
        r = self.client.get("/api/security-guard/incidents")
        self.assertEqual(r.get_json(), {"incidents": [{"id": 1}]})
        self.guard.incidents.assert_called_once_with(limit=50)

    def test_custom_limit(self):
        self.guard.incidents.return_value = []
        r = self.client.get("/api/security-guard/incidents?limit=5")
        self.assertEqual(r.status_code, 200)
        self.guard.incidents.assert_called_once_with(limit=5)

    def test_invalid_limit_falls_back_50(self):
        self.guard.incidents.return_value = []
        r = self.client.get("/api/security-guard/incidents?limit=abc")
        self.assertEqual(r.status_code, 200)
        self.guard.incidents.assert_called_once_with(limit=50)

    def test_incidents_error_500(self):
        self.guard.incidents.side_effect = RuntimeError("x")
        r = self.client.get("/api/security-guard/incidents")
        self.assertEqual(r.status_code, 500)


class StatusFixTests(Base):
    def test_status(self):
        self.guard.get_status.return_value = {"monitoring": True}
        r = self.client.get("/api/security-guard/status")
        self.assertEqual(r.get_json(), {"monitoring": True})

    def test_status_error_500(self):
        self.guard.get_status.side_effect = RuntimeError("x")
        r = self.client.get("/api/security-guard/status")
        self.assertEqual(r.status_code, 500)

    def test_fix(self):
        self.guard.auto_fix.return_value = {"fixed": 2}
        r = self.client.post("/api/security-guard/fix")
        self.assertEqual(r.get_json(), {"fixed": 2})

    def test_fix_error_500(self):
        self.guard.auto_fix.side_effect = RuntimeError("x")
        r = self.client.post("/api/security-guard/fix")
        self.assertEqual(r.status_code, 500)


class MonitorTests(Base):
    def test_start_default_interval(self):
        self.guard.start_monitor.return_value = True
        r = self.client.post("/api/security-guard/monitor/start", json={})
        self.assertEqual(r.get_json(), {"started": True, "monitoring": True})
        self.guard.start_monitor.assert_called_once_with(interval=300)

    def test_start_clamps_low(self):
        self.guard.start_monitor.return_value = True
        r = self.client.post("/api/security-guard/monitor/start", json={"interval": 1})
        self.assertEqual(r.status_code, 200)
        self.guard.start_monitor.assert_called_once_with(interval=60)

    def test_start_clamps_high(self):
        self.guard.start_monitor.return_value = True
        r = self.client.post("/api/security-guard/monitor/start", json={"interval": 99999})
        self.assertEqual(r.status_code, 200)
        self.guard.start_monitor.assert_called_once_with(interval=3600)

    def test_start_invalid_interval_defaults(self):
        self.guard.start_monitor.return_value = True
        r = self.client.post("/api/security-guard/monitor/start", json={"interval": "abc"})
        self.assertEqual(r.status_code, 200)
        self.guard.start_monitor.assert_called_once_with(interval=300)

    def test_start_bad_body(self):
        self.guard.start_monitor.return_value = True
        r = self.client.post("/api/security-guard/monitor/start", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.guard.start_monitor.assert_called_once_with(interval=300)

    def test_start_error_500(self):
        self.guard.start_monitor.side_effect = RuntimeError("x")
        r = self.client.post("/api/security-guard/monitor/start", json={})
        self.assertEqual(r.status_code, 500)

    def test_stop(self):
        r = self.client.post("/api/security-guard/monitor/stop")
        self.assertEqual(r.get_json(), {"monitoring": False})
        self.guard.stop_monitor.assert_called_once()

    def test_stop_error_500(self):
        self.guard.stop_monitor.side_effect = RuntimeError("x")
        r = self.client.post("/api/security-guard/monitor/stop")
        self.assertEqual(r.status_code, 500)


class HealTests(Base):
    def test_heal(self):
        self.guard.run_full_check.return_value = {"ok": 1}
        self.guard.auto_fix.return_value = {"fixed": 1}
        r = self.client.post("/api/security-guard/heal")
        self.assertEqual(r.get_json(), {
            "report": {"ok": 1}, "fix": {"fixed": 1}, "healed": True,
        })
        self.guard.run_full_check.assert_called_once_with(deep=True)

    def test_heal_error_500(self):
        self.guard.run_full_check.side_effect = RuntimeError("x")
        r = self.client.post("/api/security-guard/heal")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "x"})


if __name__ == "__main__":
    unittest.main()
