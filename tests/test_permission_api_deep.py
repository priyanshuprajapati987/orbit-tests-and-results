"""Deep tests for orbit/orbit/core/permission_api.py (Loop 39/3)."""
import unittest
from unittest import mock
from flask import Flask
from orbit.orbit.core import permission_api as pa

class Tests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(pa.permission_bp, url_prefix="/api/permissions")
        self.client = self.app.test_client()
        self.patcher = mock.patch.multiple(
            "orbit.orbit.core.permission_api",
            get_pending_approvals=mock.DEFAULT,
            get_permission_history=mock.DEFAULT,
            approve_action=mock.DEFAULT,
            deny_action=mock.DEFAULT,
        )
        self.mocks = self.patcher.start()
        self.mocks["get_pending_approvals"].return_value = []
        self.mocks["get_permission_history"].return_value = []
        self.mocks["approve_action"].return_value = {"ok": True}
        self.mocks["deny_action"].return_value = {"ok": True}

    def tearDown(self):
        self.patcher.stop()

    def test_pending(self):
        self.mocks["get_pending_approvals"].return_value = ["a"]
        r = self.client.get("/api/permissions/pending")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"pending": ["a"]})

    def test_pending_error(self):
        self.mocks["get_pending_approvals"].side_effect = RuntimeError("boom")
        r = self.client.get("/api/permissions/pending")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Internal server error", "pending": []})

    def test_history(self):
        self.mocks["get_permission_history"].return_value = ["h"]
        r = self.client.get("/api/permissions/history?limit=5")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"history": ["h"]})
        self.mocks["get_permission_history"].assert_called_with(limit=5)

    def test_history_clamp(self):
        self.client.get("/api/permissions/history?limit=0")
        self.mocks["get_permission_history"].assert_called_with(limit=1)
        self.client.get("/api/permissions/history?limit=500")
        self.mocks["get_permission_history"].assert_called_with(limit=100)

    def test_history_error(self):
        self.mocks["get_permission_history"].side_effect = RuntimeError("boom")
        r = self.client.get("/api/permissions/history")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Internal server error", "history": []})

    def test_approve_invalid_json(self):
        r = self.client.post("/api/permissions/approve", data="not json", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "Invalid JSON body"})

    def test_approve_missing_action(self):
        r = self.client.post("/api/permissions/approve", json={"action": ""})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "action is required"})

    def test_approve_unknown_action(self):
        r = self.client.post("/api/permissions/approve", json={"action": "foo"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "Unknown action: foo"})

    def test_approve_success(self):
        r = self.client.post("/api/permissions/approve", json={"action": "read_file", "reason": "ok", "approved_by": "admin"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"ok": True})
        self.mocks["approve_action"].assert_called_with("read_file", approved_by="admin", reason="ok")

    def test_approve_error(self):
        self.mocks["approve_action"].side_effect = RuntimeError("boom")
        r = self.client.post("/api/permissions/approve", json={"action": "read_file"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Internal server error"})

    def test_deny_invalid_json(self):
        r = self.client.post("/api/permissions/deny", data="not json", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "Invalid JSON body"})

    def test_deny_missing_action(self):
        r = self.client.post("/api/permissions/deny", json={"action": ""})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "action is required"})

    def test_deny_unknown_action(self):
        r = self.client.post("/api/permissions/deny", json={"action": "foo"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "Unknown action: foo"})

    def test_deny_success(self):
        r = self.client.post("/api/permissions/deny", json={"action": "read_file", "reason": "no", "denied_by": "admin"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"ok": True})
        self.mocks["deny_action"].assert_called_with("read_file", denied_by="admin", reason="no")

    def test_deny_error(self):
        self.mocks["deny_action"].side_effect = RuntimeError("boom")
        r = self.client.post("/api/permissions/deny", json={"action": "read_file"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Internal server error"})

if __name__ == "__main__":
    unittest.main()
