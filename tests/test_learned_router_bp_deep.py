"""Deep tests for orbit/orbit/core/learned_router_bp.py (Loop 60/5)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import learned_router_bp as rb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(rb.learned_router_bp)
        self.client = self.app.test_client()
        self.router = mock.MagicMock()
        self.router.router_type = "routellm"
        self.router.threshold = 0.5
        self.router.strong_model = "big"
        self.router.weak_model = "small"
        p = mock.patch("orbit.orbit.core.learned_router.get_learned_router", return_value=self.router)
        self.get_router = p.start()
        self.addCleanup(p.stop)


def _decision(use_strong):
    d = mock.MagicMock()
    d.to_dict.return_value = {"use_strong": use_strong, "score": 0.3}
    return d


class StatusTests(Base):
    def test_status(self):
        self.router.get_status.return_value = {"router_type": "routellm"}
        r = self.client.get("/api/learned-router/status")
        self.assertEqual(r.get_json(), {"router_type": "routellm"})


class RouteTests(Base):
    def test_query_required(self):
        r = self.client.post("/api/learned-router/route", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "query is required"})

    def test_route(self):
        self.router.route.return_value = _decision(True)
        r = self.client.post("/api/learned-router/route", json={"query": "hi"})
        self.assertEqual(r.get_json(), {"use_strong": True, "score": 0.3})
        self.router.route.assert_called_once_with("hi", threshold=None)

    def test_route_with_threshold(self):
        self.router.route.return_value = _decision(False)
        r = self.client.post("/api/learned-router/route", json={"query": "q", "threshold": 0.8})
        self.assertEqual(r.status_code, 200)
        self.router.route.assert_called_once_with("q", threshold=0.8)

    def test_route_bad_body(self):
        r = self.client.post("/api/learned-router/route", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)


class CalibrateTests(Base):
    def test_default_pct(self):
        self.router.calibrate.return_value = 0.42
        r = self.client.post("/api/learned-router/calibrate", json={})
        self.assertEqual(r.get_json(), {
            "threshold": 0.42, "strong_model_pct": 0.5, "router_type": "routellm",
        })
        self.router.calibrate.assert_called_once_with(0.5)

    def test_non_numeric_400(self):
        r = self.client.post("/api/learned-router/calibrate", json={"strong_model_pct": "abc"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "strong_model_pct must be a number"})

    def test_out_of_range_400(self):
        r = self.client.post("/api/learned-router/calibrate", json={"strong_model_pct": 1.5})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "strong_model_pct must be 0.0-1.0"})

    def test_negative_400(self):
        r = self.client.post("/api/learned-router/calibrate", json={"strong_model_pct": -0.1})
        self.assertEqual(r.status_code, 400)

    def test_custom_pct(self):
        self.router.calibrate.return_value = 0.1
        r = self.client.post("/api/learned-router/calibrate", json={"strong_model_pct": "0.9"})
        self.assertEqual(r.status_code, 200)
        self.router.calibrate.assert_called_once_with(0.9)

    def test_bad_body_uses_default(self):
        self.router.calibrate.return_value = 0.5
        r = self.client.post("/api/learned-router/calibrate", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.router.calibrate.assert_called_once_with(0.5)


class ConfigureTests(Base):
    def test_all_fields(self):
        self.router.get_status.return_value = {"router_type": "x"}
        r = self.client.post("/api/learned-router/config", json={
            "router_type": "x", "threshold": "0.7",
            "strong_model": "S", "weak_model": "W",
        })
        self.assertEqual(r.get_json(), {"status": "updated", "router_type": "x"})
        self.assertEqual(self.router.router_type, "x")
        self.assertEqual(self.router.threshold, 0.7)
        self.assertEqual(self.router.strong_model, "S")
        self.assertEqual(self.router.weak_model, "W")
        self.assertIsNone(self.router._controller)

    def test_bad_threshold_400(self):
        r = self.client.post("/api/learned-router/config", json={"threshold": "abc"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "threshold must be a number"})

    def test_empty_body_keeps_config(self):
        self.router.get_status.return_value = {}
        r = self.client.post("/api/learned-router/config", json={})
        self.assertEqual(r.get_json(), {"status": "updated"})
        self.assertEqual(self.router.router_type, "routellm")
        self.assertIsNone(self.router._controller)


class BatchTests(Base):
    def test_queries_required(self):
        r = self.client.post("/api/learned-router/batch", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "queries list is required"})

    def test_batch_summary(self):
        self.router.route.side_effect = [_decision(True), _decision(False), _decision(True)]
        r = self.client.post("/api/learned-router/batch", json={"queries": ["a", "b", "c"]})
        body = r.get_json()
        self.assertEqual(body["summary"], {
            "total": 3, "strong": 2, "weak": 1, "strong_pct": 66.7,
        })
        self.assertEqual(len(body["decisions"]), 3)

    def test_batch_caps_at_50(self):
        self.router.route.return_value = _decision(True)
        r = self.client.post("/api/learned-router/batch", json={"queries": ["q"] * 60})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()["decisions"]), 50)
        self.assertEqual(self.router.route.call_count, 50)

    def test_batch_with_threshold(self):
        self.router.route.return_value = _decision(True)
        r = self.client.post("/api/learned-router/batch", json={"queries": ["q"], "threshold": 0.9})
        self.assertEqual(r.status_code, 200)
        self.router.route.assert_called_once_with("q", threshold=0.9)

    def test_batch_bad_body(self):
        r = self.client.post("/api/learned-router/batch", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
