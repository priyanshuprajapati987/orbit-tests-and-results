"""Deep tests for orbit/orbit/core/performance_optimizer_bp.py (Loop 54/3)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import performance_optimizer_bp as pb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(pb.performance_optimizer_bp)
        self.client = self.app.test_client()


class MetricsTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(pb.performance_optimizer_bp.name, "performance_optimizer_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/performance/metrics", "/api/performance/metrics/record",
                  "/api/performance/suggestions", "/api/performance/suggestions/add",
                  "/api/performance/suggestions/<suggestion_id>/vote",
                  "/api/performance/suggestions/<suggestion_id>/implement",
                  "/api/performance/stats", "/api/performance/auto-suggest"):
            self.assertIn(p, rules)

    def test_list_ok_default_and_clamp(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.get_metrics.return_value = [{"m": 1}]
            self.assertEqual(self.client.get("/api/performance/metrics?category=c&limit=5").get_json(),
                             {"metrics": [{"m": 1}]})
            gp.return_value.get_metrics.assert_called_once_with("c", 5)
            self.client.get("/api/performance/metrics")
            gp.return_value.get_metrics.assert_called_with(None, 100)
            self.client.get("/api/performance/metrics?limit=abc")
            gp.return_value.get_metrics.assert_called_with(None, 100)
            self.client.get("/api/performance/metrics?limit=0")
            gp.return_value.get_metrics.assert_called_with(None, 1)
            self.client.get("/api/performance/metrics?limit=9999")
            gp.return_value.get_metrics.assert_called_with(None, 500)

    def test_list_limit_none_400(self):
        # Flask's type=int converter falls back to the default for junk input,
        # so force None at module level to hit the explicit guard.
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with mock.patch.object(pb, "request", fake), self.app.test_request_context():
            resp, status = pb.metrics_list()
        self.assertEqual(status, 400)
        self.assertEqual(resp.get_json(), {"error": "limit must be an integer"})

    def test_record_bad_value(self):
        for payload in ({"value": "abc"}, {"value": None}, {"value": [1]}):
            r = self.client.post("/api/performance/metrics/record", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "value must be a number"})

    def test_record_success_and_defaults(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.record_metric.return_value = {"recorded": True}
            body = self.client.post("/api/performance/metrics/record", json={
                "category": "c", "name": "n", "value": "1.5", "unit": "ms", "tags": ["t"]}).get_json()
            self.assertEqual(body, {"recorded": True})
            gp.return_value.record_metric.assert_called_once_with(
                category="c", name="n", value=1.5, unit="ms", tags=["t"])
            self.client.post("/api/performance/metrics/record")
            gp.return_value.record_metric.assert_called_with(
                category="", name="", value=0.0, unit="", tags=None)


class SuggestionTests(Base):
    def test_list_ok_default_and_clamp(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.get_suggestions.return_value = [{"s": 1}]
            self.assertEqual(self.client.get("/api/performance/suggestions?category=c&limit=5").get_json(),
                             {"suggestions": [{"s": 1}]})
            gp.return_value.get_suggestions.assert_called_once_with("c", 5)
            self.client.get("/api/performance/suggestions")
            gp.return_value.get_suggestions.assert_called_with(None, 50)
            self.client.get("/api/performance/suggestions?limit=abc")
            gp.return_value.get_suggestions.assert_called_with(None, 50)
            self.client.get("/api/performance/suggestions?limit=0")
            gp.return_value.get_suggestions.assert_called_with(None, 1)
            self.client.get("/api/performance/suggestions?limit=9999")
            gp.return_value.get_suggestions.assert_called_with(None, 500)

    def test_list_limit_none_400(self):
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with mock.patch.object(pb, "request", fake), self.app.test_request_context():
            resp, status = pb.suggestions_list()
        self.assertEqual(status, 400)
        self.assertEqual(resp.get_json(), {"error": "limit must be an integer"})

    def test_add_ok_defaults_no_body(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.add_suggestion.return_value = {"id": "s1"}
            self.assertEqual(self.client.post("/api/performance/suggestions/add", json={
                "title": "t", "description": "d", "expected_impact": "high",
                "category": "c"}).get_json(), {"id": "s1"})
            gp.return_value.add_suggestion.assert_called_once_with(
                title="t", description="d", expected_impact="high", category="c")
            self.client.post("/api/performance/suggestions/add")
            gp.return_value.add_suggestion.assert_called_with(
                title="", description="", expected_impact="medium", category="general")

    def test_vote_and_implement(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.vote_suggestion.return_value = True
            gp.return_value.mark_implemented.return_value = False
            self.assertEqual(self.client.post("/api/performance/suggestions/s1/vote").get_json(),
                             {"success": True})
            gp.return_value.vote_suggestion.assert_called_once_with("s1")
            self.assertEqual(self.client.post("/api/performance/suggestions/s1/implement").get_json(),
                             {"success": False})
            gp.return_value.mark_implemented.assert_called_once_with("s1")


class StatsAutoTests(Base):
    def test_stats(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.get_stats.return_value = {"total": 5}
            self.assertEqual(self.client.get("/api/performance/stats").get_json(), {"total": 5})

    def test_auto_suggest(self):
        with mock.patch.object(pb, "get_performance_optimizer") as gp:
            gp.return_value.generate_auto_suggestions.return_value = [{"s": 1}]
            self.assertEqual(self.client.post("/api/performance/auto-suggest").get_json(),
                             {"suggestions": [{"s": 1}]})


if __name__ == "__main__":
    unittest.main()
