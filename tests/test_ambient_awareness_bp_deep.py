"""Deep tests for orbit/orbit/core/ambient_awareness_bp.py (Loop 52/1)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import ambient_awareness_bp as aab


class AmbientAwarenessBpTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(aab.ambient_awareness_bp)
        self.client = self.app.test_client()

    def test_blueprint_metadata(self):
        self.assertEqual(aab.ambient_awareness_bp.name, "ambient_awareness")
        self.assertEqual(aab.ambient_awareness_bp.url_prefix, "/api/awareness")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        self.assertIn("/api/awareness/situation", rules)

    def test_situation_route(self):
        with mock.patch.object(aab, "situation", return_value={"mood": "calm"}) as sit:
            r = self.client.get("/api/awareness/situation")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"mood": "calm"})
        sit.assert_called_once_with()

    def test_situation_route_empty(self):
        with mock.patch.object(aab, "situation", return_value={}):
            self.assertEqual(self.client.get("/api/awareness/situation").get_json(), {})


if __name__ == "__main__":
    unittest.main()
