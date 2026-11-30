"""Deep tests for orbit/orbit/core/incident_response.py (Loop 32/5)."""
import unittest
from unittest import mock
from orbit.orbit.core import incident_response as ir

class Tests(unittest.TestCase):
    def setUp(self): self.e = ir.SecureIncidentExecutor()
    def test_classify(self):
        self.assertEqual(self.e.classify_threat("t", {"a": 1}), {"type": "t", "severity": "high"})
    def test_playbooks(self):
        pb = self.e.get_allowed_playbooks()
        self.assertIn("data_exfiltration", pb)
        self.assertIn("unauthorized_access", pb)
    def test_unauthorized_playbook(self):
        r = self.e.execute_incident_playbook("unknown", {})
        self.assertEqual(r, {"success": False, "error": "playbook_not_authorized"})
    def test_execute_data_exfiltration(self):
        # mock action registry to avoid side effects
        with mock.patch.dict(ir.INCIDENT_ACTIONS, {
            "isolate_devices": mock.MagicMock(return_value={"status": "ok"}),
            "rotate_all_api_keys": mock.MagicMock(return_value={"status": "rotated"}),
            "start_forensic_capture": mock.MagicMock(return_value={"status": "started"}),
            "notify_compliance_team": mock.MagicMock(return_value={"status": "notified"}),
        }, clear=True):
            r = self.e.execute_incident_playbook("data_exfiltration", {"device_ids": [1]})
        self.assertTrue(r["success"])
        self.assertEqual(len(r["actions_executed"]), 4)
    def test_unregistered_action(self):
        with mock.patch.dict(ir.INCIDENT_ACTIONS, {}, clear=True):
            r = self.e.execute_incident_playbook("unauthorized_access", {})
        self.assertTrue(r["success"])
        self.assertEqual(r["actions_executed"][0]["status"], "error")
        self.assertEqual(r["actions_executed"][0]["error"], "action_not_registered")
    def test_action_exception(self):
        def bad(*a, **k):
            raise RuntimeError("boom")
        with mock.patch.dict(ir.INCIDENT_ACTIONS, {"isolate_devices": bad, "rotate_all_api_keys": lambda: {"status": "ok"}, "notify_compliance_team": lambda: {"status": "ok"}}, clear=True):
            r = self.e.execute_incident_playbook("unauthorized_access", {})
        self.assertTrue(r["success"])
        self.assertEqual(r["actions_executed"][0]["status"], "error")
        self.assertEqual(r["actions_executed"][0]["error"], "boom")
    def test_action_no_arg(self):
        with mock.patch.dict(ir.INCIDENT_ACTIONS, {"isolate_devices": lambda: {"status": "isolated"}, "rotate_all_api_keys": lambda: {"status": "ok"}, "notify_compliance_team": lambda: {"status": "ok"}}, clear=True):
            r = self.e.execute_incident_playbook("unauthorized_access", {})
        self.assertTrue(r["success"])
    def test_signature_exception(self):
        def weird():
            return {"status": "ok"}
        with mock.patch("inspect.signature", side_effect=ValueError("no sig")), \
             mock.patch.dict(ir.INCIDENT_ACTIONS, {"isolate_devices": weird, "rotate_all_api_keys": lambda: {"status": "ok"}, "notify_compliance_team": lambda: {"status": "ok"}}, clear=True):
            r = self.e.execute_incident_playbook("unauthorized_access", {})
        self.assertTrue(r["success"])

    def test_singleton_instance(self):
        self.assertIsInstance(ir.incident_executor, ir.SecureIncidentExecutor)

if __name__ == "__main__":
    unittest.main()
