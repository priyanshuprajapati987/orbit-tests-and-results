"""Deep tests for orbit/orbit/core/settings_api.py (Loop 34/5)."""
import unittest
from unittest import mock
from flask import Flask
from orbit.orbit.core import settings_api as sa

class Tests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(sa.settings_bp, url_prefix="/api")
        self.client = self.app.test_client()
        self.mgr = mock.MagicMock()
        self.patcher = mock.patch("orbit.orbit.core.settings_api.get_config_manager", return_value=self.mgr)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_get_settings(self):
        self.mgr.get_all.return_value = {"a": 1}
        r = self.client.get("/api/settings")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"settings": {"a": 1}})

    def test_get_settings_error(self):
        self.mgr.get_all.side_effect = RuntimeError("boom")
        r = self.client.get("/api/settings")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Internal server error", "settings": {}})

    def test_update_settings_missing(self):
        r = self.client.post("/api/settings", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "settings is required"})

    def test_update_settings_success(self):
        self.mgr.set.return_value = True
        r = self.client.post("/api/settings", json={"settings": {"a": {"x": 1, "y": 2}}})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"success": True, "updated": 2})

    def test_update_settings_error(self):
        self.mgr.set.side_effect = RuntimeError("boom")
        r = self.client.post("/api/settings", json={"settings": {"a": {"x": 1}}})
        self.assertEqual(r.status_code, 500)

    def test_get_setting_found(self):
        self.mgr.get.return_value = 42
        r = self.client.get("/api/settings/foo.bar")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"key": "foo.bar", "value": 42})

    def test_get_setting_not_found(self):
        self.mgr.get.return_value = None
        r = self.client.get("/api/settings/foo.bar")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Key not found: foo.bar"})

    def test_get_setting_error(self):
        self.mgr.get.side_effect = RuntimeError("boom")
        r = self.client.get("/api/settings/foo.bar")
        self.assertEqual(r.status_code, 500)

    def test_set_setting_missing_value(self):
        r = self.client.put("/api/settings/foo.bar", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "value is required"})

    def test_set_setting_success(self):
        self.mgr.set.return_value = True
        r = self.client.put("/api/settings/foo.bar", json={"value": 5})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"success": True, "key": "foo.bar", "value": 5})

    def test_set_setting_validation_fail(self):
        self.mgr.set.return_value = False
        r = self.client.put("/api/settings/foo.bar", json={"value": 5})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "Validation failed"})

    def test_set_setting_error(self):
        self.mgr.set.side_effect = RuntimeError("boom")
        r = self.client.put("/api/settings/foo.bar", json={"value": 5})
        self.assertEqual(r.status_code, 500)

if __name__ == "__main__":
    unittest.main()
