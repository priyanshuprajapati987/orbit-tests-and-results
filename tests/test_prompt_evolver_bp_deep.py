"""Deep tests for orbit/orbit/core/prompt_evolver_bp.py (Loop 52/4)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import prompt_evolver_bp as pb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(pb.prompt_evolver_bp)
        self.client = self.app.test_client()


class RouteTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(pb.prompt_evolver_bp.name, "prompt_evolver_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for path in ("/api/prompts/variations", "/api/prompts/variations/<variation_id>",
                     "/api/prompts/variations/<variation_id>/results",
                     "/api/prompts/trials/record", "/api/prompts/decide", "/api/prompts/stats"):
            self.assertIn(path, rules)

    def test_variations_list(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.get_variations.return_value = [{"id": "v1"}]
            self.assertEqual(self.client.get("/api/prompts/variations?limit=5").get_json(),
                             {"variations": [{"id": "v1"}]})
        gp.return_value.get_variations.assert_called_once_with(5)

    def test_variations_list_clamped(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.get_variations.return_value = []
            self.client.get("/api/prompts/variations?limit=9999")
            self.client.get("/api/prompts/variations")
        self.assertEqual([c.args[0] for c in gp.return_value.get_variations.call_args_list], [500, 50])

    def test_variations_list_limit_none_400(self):
        # Flask's args.get(..., type=int) returns the default for junk input,
        # so force None at the module level to hit the explicit validation.
        fake_request = mock.MagicMock()
        fake_request.args.get.return_value = None
        with mock.patch.object(pb, "request", fake_request), self.app.test_request_context():
            resp, status = pb.variations_list()
        self.assertEqual(status, 400)
        self.assertIn("error", resp.get_json())

    def test_variations_create(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.register_variation.return_value = {"id": "v"}
            r = self.client.post("/api/prompts/variations", json={
                "task": "t", "prompt_a": "a", "prompt_b": "b", "tags": ["x"]})
        self.assertEqual(r.get_json()["id"], "v")
        gp.return_value.register_variation.assert_called_once_with(
            task="t", prompt_a="a", prompt_b="b", tags=["x"])

    def test_variations_create_defaults(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.register_variation.return_value = {"id": "v"}
            self.client.post("/api/prompts/variations")
        gp.return_value.register_variation.assert_called_once_with(
            task="", prompt_a="", prompt_b="", tags=None)

    def test_variation_detail_both(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.get_variation.return_value = {"id": "v"}
            self.assertEqual(self.client.get("/api/prompts/variations/v").get_json()["id"], "v")
            gp.return_value.get_variation.return_value = None
            self.assertEqual(self.client.get("/api/prompts/variations/v").status_code, 404)

    def test_variation_results_both(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.get_results.return_value = [1]
            self.assertEqual(self.client.get("/api/prompts/variations/v/results").get_json(), [1])
            gp.return_value.get_results.return_value = []
            self.assertEqual(self.client.get("/api/prompts/variations/v/results").status_code, 404)

    def test_trial_record_success(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.record_trial.return_value = {"trial": 1}
            r = self.client.post("/api/prompts/trials/record", json={
                "variation_id": "v", "version": "B", "score": "0.8", "latency_ms": "12"})
        self.assertEqual(r.get_json()["trial"], 1)
        gp.return_value.record_trial.assert_called_once_with(
            variation_id="v", version="B", score=0.8, latency_ms=12.0, metadata=None)

    def test_trial_record_bad_numbers(self):
        for key in ("score", "latency_ms"):
            r = self.client.post("/api/prompts/trials/record", json={key: "bad"})
            self.assertEqual(r.status_code, 400)

    def test_trial_record_not_found_and_defaults(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.record_trial.return_value = None
            self.assertEqual(self.client.post("/api/prompts/trials/record").status_code, 404)
            gp.return_value.record_trial.return_value = {"trial": 2}
            self.client.post("/api/prompts/trials/record")
        gp.return_value.record_trial.assert_called_with(
            variation_id="", version="A", score=0.0, latency_ms=0.0, metadata=None)

    def test_decide_and_stats(self):
        with mock.patch.object(pb, "get_prompt_evolver") as gp:
            gp.return_value.decide_variation.return_value = "A"
            gp.return_value.get_stats.return_value = {"total": 3}
            self.assertEqual(self.client.get("/api/prompts/decide?task=t").get_json(), {"decision": "A"})
            self.assertEqual(self.client.get("/api/prompts/decide").get_json(), {"decision": "A"})
            self.assertEqual(self.client.get("/api/prompts/stats").get_json(), {"total": 3})
        self.assertEqual([c.args[0] for c in gp.return_value.decide_variation.call_args_list], ["t", ""])


if __name__ == "__main__":
    unittest.main()
