"""Deep tests for orbit/orbit/core/capabilities_bp.py (Loop 52/2)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import capabilities_bp as cb


class CapabilitiesBpTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cb.capabilities_bp)
        self.client = self.app.test_client()

    def test_blueprint_metadata(self):
        self.assertEqual(cb.capabilities_bp.name, "capabilities")
        self.assertEqual(cb.capabilities_bp.url_prefix, "/api/capabilities")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        self.assertIn("/api/capabilities", rules)

    def test_list_route(self):
        with mock.patch.object(cb, "list_capabilities", return_value=[{"name": "voice"}]) as lc:
            r = self.client.get("/api/capabilities")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), [{"name": "voice"}])
        lc.assert_called_once_with()

    def test_list_route_empty(self):
        with mock.patch.object(cb, "list_capabilities", return_value=[]):
            self.assertEqual(self.client.get("/api/capabilities").get_json(), [])


if __name__ == "__main__":
    unittest.main()
