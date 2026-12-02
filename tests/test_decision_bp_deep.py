"""Deep tests for orbit/orbit/core/decision_bp.py (Loop 53/4)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import decision_bp as db


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(db.decision_bp)
        self.client = self.app.test_client()


class AnalyzeTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(db.decision_bp.name, "decision")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/decision/analyze", "/api/decision/history", "/api/decision/<decision_id>",
                  "/api/decision/stats", "/api/decision/personalities"):
            self.assertIn(p, rules)

    def test_validation(self):
        for payload in ({}, {"question": "q"}, {"options": [{"name": "A"}]},
                        {"question": "q", "options": "x"},
                        {"question": "q", "options": ["a"]}):
            r = self.client.post("/api/decision/analyze", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertIn("error", r.get_json())
        self.assertEqual(self.client.post("/api/decision/analyze").status_code, 400)

    def test_success(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.analyze.return_value = {"winner": "A"}
            body = self.client.post("/api/decision/analyze", json={
                "question": "q", "options": [{"name": "A"}], "category": "work",
                "criteria": ["cost"], "personality": "p"}).get_json()
        self.assertEqual(body, {"winner": "A"})
        g.return_value.analyze.assert_called_once_with(
            question="q", options=[{"name": "A"}], category="work",
            criteria=["cost"], personality="p")

    def test_defaults(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.analyze.return_value = {}
            self.client.post("/api/decision/analyze", json={"question": "q", "options": [{"name": "A"}]})
        g.return_value.analyze.assert_called_once_with(
            question="q", options=[{"name": "A"}], category="personal",
            criteria=None, personality="tony_stark")

    def test_error_500(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.analyze.side_effect = RuntimeError("boom")
            r = self.client.post("/api/decision/analyze", json={"question": "q", "options": [{"name": "A"}]})
        self.assertEqual(r.status_code, 500)


class ReadTests(Base):
    def test_history(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.get_history.return_value = [{"id": 1}]
            self.assertEqual(self.client.get("/api/decision/history?limit=5").get_json(),
                             {"decisions": [{"id": 1}]})
            self.client.get("/api/decision/history")
        self.assertEqual([c.args[0] for c in g.return_value.get_history.call_args_list], [5, 50])

    def test_history_error(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.get_history.side_effect = RuntimeError("boom")
            self.assertEqual(self.client.get("/api/decision/history").status_code, 500)

    def test_detail(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.get_decision.return_value = {"id": "d1"}
            self.assertEqual(self.client.get("/api/decision/d1").get_json(), {"id": "d1"})
            g.return_value.get_decision.return_value = None
            self.assertEqual(self.client.get("/api/decision/d1").status_code, 404)
            g.return_value.get_decision.side_effect = RuntimeError("boom")
            self.assertEqual(self.client.get("/api/decision/d1").status_code, 500)

    def test_stats(self):
        with mock.patch.object(db, "get_decision_engine") as g:
            g.return_value.get_stats.return_value = {"total": 5}
            self.assertEqual(self.client.get("/api/decision/stats").get_json(), {"total": 5})
            g.return_value.get_stats.side_effect = RuntimeError("boom")
            self.assertEqual(self.client.get("/api/decision/stats").status_code, 500)

    def test_personalities(self):
        with mock.patch.object(db, "PERSONALITY_FILTERS", {"a": 1}):
            self.assertEqual(self.client.get("/api/decision/personalities").get_json(),
                             {"personalities": {"a": 1}})

    def test_personalities_unserializable_500(self):
        # A non-JSON-serializable filter map makes jsonify raise inside the try,
        # exercising the except branch; the error response itself is serializable.
        with mock.patch.object(db, "PERSONALITY_FILTERS", object()):
            r = self.client.get("/api/decision/personalities")
        self.assertEqual(r.status_code, 500)
        self.assertIn("error", r.get_json())


if __name__ == "__main__":
    unittest.main()
