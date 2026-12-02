"""Deep tests for orbit/orbit/core/failure_learner_bp.py (Loop 57/3)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import failure_learner_bp as fb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(fb.failure_learner_bp)
        self.client = self.app.test_client()
        patcher = mock.patch.object(fb, "get_failure_learner")
        self.learner = patcher.start().return_value
        self.addCleanup(patcher.stop)


class RoutesTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(fb.failure_learner_bp.name, "failure_learner_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for path in (
            "/api/failures",
            "/api/failures/log",
            "/api/failures/search",
            "/api/failures/solutions",
            "/api/failures/solutions/add",
            "/api/failures/solutions/<solution_id>/apply",
            "/api/failures/solutions/<solution_id>/rate",
            "/api/failures/solutions/<solution_id>/share",
            "/api/failures/stats",
        ):
            self.assertIn(path, rules)


class ListTests(Base):
    def test_filters_forwarded(self):
        self.learner.get_failures.return_value = [{"id": 1}]
        body = self.client.get(
            "/api/failures?agent=queen&severity=high&limit=5"
        ).get_json()
        self.assertEqual(body, {"failures": [{"id": 1}]})
        self.learner.get_failures.assert_called_once_with("queen", "high", 5)

    def test_defaults(self):
        self.learner.get_failures.return_value = []
        self.client.get("/api/failures")
        self.learner.get_failures.assert_called_once_with(None, None, 50)

    def test_limit_clamped(self):
        self.learner.get_failures.return_value = []
        self.client.get("/api/failures?limit=0")
        self.learner.get_failures.assert_called_with(None, None, 1)
        self.client.get("/api/failures?limit=9999")
        self.learner.get_failures.assert_called_with(None, None, 500)

    def test_limit_not_integer_400(self):
        # Werkzeug falls back to the default for unparsable ints, so force None.
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with mock.patch.object(fb, "request", fake):
            with self.app.test_request_context("/api/failures"):
                resp, status = fb.failures_list()
        self.assertEqual(status, 400)
        self.assertEqual(resp.get_json(), {"error": "limit must be an integer"})


class LogTests(Base):
    def test_payload_forwarded(self):
        self.learner.log_failure.return_value = {"id": "f1"}
        body = self.client.post("/api/failures/log", json={
            "agent": "queen", "task": "t", "error": "boom",
            "context": {"k": 1}, "severity": "high",
        }).get_json()
        self.assertEqual(body, {"id": "f1"})
        self.learner.log_failure.assert_called_once_with(
            agent="queen", task="t", error="boom", context={"k": 1}, severity="high")

    def test_empty_body_defaults(self):
        self.learner.log_failure.return_value = {}
        self.client.post("/api/failures/log")
        self.learner.log_failure.assert_called_once_with(
            agent="", task="", error="", context=None, severity="medium")


class SearchTests(Base):
    def test_search_forwards(self):
        self.learner.find_similar_failures.return_value = [{"id": "a"}]
        body = self.client.get("/api/failures/search?q=timeout&limit=3").get_json()
        self.assertEqual(body, {"matches": [{"id": "a"}]})
        self.learner.find_similar_failures.assert_called_once_with("timeout", 3)

    def test_search_defaults_and_clamp(self):
        self.learner.find_similar_failures.return_value = []
        self.client.get("/api/failures/search")
        self.learner.find_similar_failures.assert_called_with("", 10)
        self.client.get("/api/failures/search?limit=-4")
        self.learner.find_similar_failures.assert_called_with("", 1)
        self.client.get("/api/failures/search?limit=100000")
        self.learner.find_similar_failures.assert_called_with("", 500)

    def test_search_bad_limit_400(self):
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with mock.patch.object(fb, "request", fake):
            with self.app.test_request_context("/api/failures/search"):
                resp, status = fb.failure_search()
        self.assertEqual(status, 400)
        self.assertEqual(resp.get_json(), {"error": "limit must be an integer"})


class SolutionTests(Base):
    def test_solutions_list(self):
        self.learner.get_solutions.return_value = [{"id": "s1"}]
        body = self.client.get("/api/failures/solutions?agent=x&limit=7").get_json()
        self.assertEqual(body, {"solutions": [{"id": "s1"}]})
        self.learner.get_solutions.assert_called_once_with("x", 7)

    def test_solutions_bad_limit_400(self):
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with mock.patch.object(fb, "request", fake):
            with self.app.test_request_context("/api/failures/solutions"):
                resp, status = fb.solutions_list()
        self.assertEqual(status, 400)
        self.assertEqual(resp.get_json(), {"error": "limit must be an integer"})

    def test_solutions_clamped(self):
        self.learner.get_solutions.return_value = []
        self.client.get("/api/failures/solutions?limit=0")
        self.learner.get_solutions.assert_called_with(None, 1)
        self.client.get("/api/failures/solutions?limit=999")
        self.learner.get_solutions.assert_called_with(None, 500)

    def test_add_solution_success(self):
        self.learner.add_solution.return_value = {"id": "s1"}
        body = self.client.post("/api/failures/solutions/add", json={
            "failure_id": "f1", "description": "d", "fix": "f", "author": "me",
        }).get_json()
        self.assertEqual(body, {"id": "s1"})
        self.learner.add_solution.assert_called_once_with(
            failure_id="f1", description="d", fix="f", author="me")

    def test_add_solution_defaults(self):
        self.learner.add_solution.return_value = {}
        self.client.post("/api/failures/solutions/add")
        self.learner.add_solution.assert_called_once_with(
            failure_id="", description="", fix="", author="system")

    def test_add_solution_missing_404(self):
        self.learner.add_solution.return_value = None
        r = self.client.post("/api/failures/solutions/add", json={"failure_id": "x"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "failure not found"})

    def test_apply_solution(self):
        self.learner.apply_solution.return_value = True
        body = self.client.post("/api/failures/solutions/s1/apply").get_json()
        self.assertEqual(body, {"success": True})
        self.learner.apply_solution.assert_called_once_with("s1")

    def test_rate_solution(self):
        self.learner.rate_solution.return_value = True
        body = self.client.post("/api/failures/solutions/s1/rate",
                                json={"rating": "4.5"}).get_json()
        self.assertEqual(body, {"success": True})
        self.learner.rate_solution.assert_called_once_with("s1", 4.5)

    def test_rate_solution_invalid_400(self):
        for payload in ({"rating": "abc"}, {"rating": None}):
            r = self.client.post("/api/failures/solutions/s1/rate", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "rating must be a number"})

    def test_rate_solution_defaults_zero(self):
        self.learner.rate_solution.return_value = False
        self.client.post("/api/failures/solutions/s1/rate")
        self.learner.rate_solution.assert_called_once_with("s1", 0.0)

    def test_share_solution(self):
        self.learner.share_solution.return_value = {"id": "s1", "shared": True}
        body = self.client.post("/api/failures/solutions/s1/share").get_json()
        self.assertEqual(body, {"id": "s1", "shared": True})

    def test_share_solution_missing_404(self):
        self.learner.share_solution.return_value = None
        r = self.client.post("/api/failures/solutions/s1/share")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "solution not found"})


class StatsTests(Base):
    def test_stats(self):
        self.learner.get_stats.return_value = {"total": 3}
        body = self.client.get("/api/failures/stats").get_json()
        self.assertEqual(body, {"total": 3})


if __name__ == "__main__":
    unittest.main()
