"""Deep tests for orbit/orbit/core/domain_mastery_bp.py (Loop 61/4)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import domain_mastery_bp as db


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(db.domain_mastery_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(db, "get_domain_mastery")
        self.mastery = p.start().return_value
        self.addCleanup(p.stop)


class ListCreateTests(Base):
    def test_list_domains(self):
        self.mastery.get_domains.return_value = [{"name": "ml"}]
        r = self.client.get("/api/domain-mastery/domains")
        self.assertEqual(r.get_json(), {"domains": [{"name": "ml"}]})

    def test_create_defaults(self):
        self.mastery.register_domain.return_value = {"name": "ml"}
        r = self.client.post("/api/domain-mastery/domains", json={"name": "ml"})
        self.assertEqual(r.get_json(), {"name": "ml"})
        self.mastery.register_domain.assert_called_once_with(
            name="ml", description="", tags=None,
        )

    def test_create_all_fields(self):
        self.mastery.register_domain.return_value = {"name": "ai"}
        r = self.client.post("/api/domain-mastery/domains", json={
            "name": "ai", "description": "D", "tags": ["x"],
        })
        self.assertEqual(r.status_code, 200)
        self.mastery.register_domain.assert_called_once_with(
            name="ai", description="D", tags=["x"],
        )

    def test_create_bad_body(self):
        self.mastery.register_domain.return_value = {"name": ""}
        r = self.client.post("/api/domain-mastery/domains", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.mastery.register_domain.assert_called_once_with(name="", description="", tags=None)


class DetailTests(Base):
    def test_found(self):
        self.mastery.get_domain.return_value = {"name": "ml"}
        r = self.client.get("/api/domain-mastery/domains/ml")
        self.assertEqual(r.get_json(), {"name": "ml"})

    def test_missing_404(self):
        self.mastery.get_domain.return_value = None
        r = self.client.get("/api/domain-mastery/domains/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "domain not found"})

    def test_progress_found(self):
        self.mastery.get_phase_progress.return_value = {"phase": 2}
        r = self.client.get("/api/domain-mastery/domains/ml/progress")
        self.assertEqual(r.get_json(), {"phase": 2})

    def test_progress_missing_404(self):
        self.mastery.get_phase_progress.return_value = {}
        r = self.client.get("/api/domain-mastery/domains/x/progress")
        self.assertEqual(r.status_code, 404)

    def test_next_action_found(self):
        self.mastery.suggest_next_action.return_value = "practice"
        r = self.client.get("/api/domain-mastery/domains/ml/next-action")
        self.assertEqual(r.get_json(), {"action": "practice"})

    def test_next_action_missing_404(self):
        self.mastery.suggest_next_action.return_value = None
        r = self.client.get("/api/domain-mastery/domains/x/next-action")
        self.assertEqual(r.status_code, 404)


class KnowledgeTests(Base):
    def test_add_defaults(self):
        self.mastery.add_knowledge.return_value = {"id": "k1"}
        r = self.client.post("/api/domain-mastery/domains/ml/knowledge", json={"title": "T"})
        self.assertEqual(r.get_json(), {"id": "k1"})
        self.mastery.add_knowledge.assert_called_once_with(
            domain_name="ml", title="T", source="", content_type="article",
            summary="", tags=None,
        )

    def test_add_all_fields(self):
        self.mastery.add_knowledge.return_value = {"id": "k2"}
        r = self.client.post("/api/domain-mastery/domains/ml/knowledge", json={
            "title": "T", "source": "S", "content_type": "paper",
            "summary": "sum", "tags": ["a"],
        })
        self.assertEqual(r.status_code, 200)
        self.mastery.add_knowledge.assert_called_once_with(
            domain_name="ml", title="T", source="S", content_type="paper",
            summary="sum", tags=["a"],
        )

    def test_add_missing_domain_404(self):
        self.mastery.add_knowledge.return_value = None
        r = self.client.post("/api/domain-mastery/domains/x/knowledge", json={})
        self.assertEqual(r.status_code, 404)

    def test_add_bad_body(self):
        self.mastery.add_knowledge.return_value = {"id": "k3"}
        r = self.client.post("/api/domain-mastery/domains/ml/knowledge", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.mastery.add_knowledge.assert_called_once()


class PracticeBenchmarkInsightTests(Base):
    def test_practice_defaults(self):
        self.mastery.add_practice.return_value = {"id": "p1"}
        r = self.client.post("/api/domain-mastery/domains/ml/practice", json={"task": "t"})
        self.assertEqual(r.get_json(), {"id": "p1"})
        self.mastery.add_practice.assert_called_once_with(
            domain_name="ml", task="t", score=0.0, latency_ms=0.0,
            notes="", agent="system",
        )

    def test_practice_numeric_coercion(self):
        self.mastery.add_practice.return_value = {"id": "p2"}
        r = self.client.post("/api/domain-mastery/domains/ml/practice", json={
            "task": "t", "score": "0.8", "latency_ms": "12", "notes": "n", "agent": "queen",
        })
        self.assertEqual(r.status_code, 200)
        kwargs = self.mastery.add_practice.call_args.kwargs
        self.assertEqual(kwargs["score"], 0.8)
        self.assertEqual(kwargs["latency_ms"], 12.0)
        self.assertEqual(kwargs["agent"], "queen")

    def test_practice_bad_number_400(self):
        r = self.client.post("/api/domain-mastery/domains/ml/practice", json={"score": "abc"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "score and latency_ms must be numbers"})

    def test_practice_missing_domain_404(self):
        self.mastery.add_practice.return_value = None
        r = self.client.post("/api/domain-mastery/domains/x/practice", json={})
        self.assertEqual(r.status_code, 404)

    def test_benchmark_defaults(self):
        self.mastery.add_benchmark.return_value = {"id": "b1"}
        r = self.client.post("/api/domain-mastery/domains/ml/benchmarks", json={"benchmark_name": "b"})
        self.assertEqual(r.get_json(), {"id": "b1"})
        self.mastery.add_benchmark.assert_called_once_with(
            domain_name="ml", benchmark_name="b", score=0.0,
            expert_score=100.0, metrics=None,
        )

    def test_benchmark_all_fields(self):
        self.mastery.add_benchmark.return_value = {"id": "b2"}
        r = self.client.post("/api/domain-mastery/domains/ml/benchmarks", json={
            "benchmark_name": "b", "score": "90", "expert_score": "95", "metrics": {"x": 1},
        })
        self.assertEqual(r.status_code, 200)
        kwargs = self.mastery.add_benchmark.call_args.kwargs
        self.assertEqual(kwargs["score"], 90.0)
        self.assertEqual(kwargs["expert_score"], 95.0)

    def test_benchmark_bad_number_400(self):
        r = self.client.post("/api/domain-mastery/domains/ml/benchmarks", json={"score": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "score and expert_score must be numbers"})

    def test_benchmark_missing_domain_404(self):
        self.mastery.add_benchmark.return_value = None
        r = self.client.post("/api/domain-mastery/domains/x/benchmarks", json={})
        self.assertEqual(r.status_code, 404)

    def test_insight_defaults(self):
        self.mastery.add_insight.return_value = {"id": "i1"}
        r = self.client.post("/api/domain-mastery/domains/ml/insights", json={"title": "T"})
        self.assertEqual(r.get_json(), {"id": "i1"})
        self.mastery.add_insight.assert_called_once_with(
            domain_name="ml", title="T", content="", category="pattern", tags=None,
        )

    def test_insight_all_fields(self):
        self.mastery.add_insight.return_value = {"id": "i2"}
        r = self.client.post("/api/domain-mastery/domains/ml/insights", json={
            "title": "T", "content": "C", "category": "risk", "tags": ["t"],
        })
        self.assertEqual(r.status_code, 200)

    def test_insight_missing_domain_404(self):
        self.mastery.add_insight.return_value = None
        r = self.client.post("/api/domain-mastery/domains/x/insights", json={})
        self.assertEqual(r.status_code, 404)

    def test_insight_bad_body(self):
        self.mastery.add_insight.return_value = {"id": "i3"}
        r = self.client.post("/api/domain-mastery/domains/ml/insights", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)


class DeleteResetTests(Base):
    def test_delete_ok(self):
        self.mastery.delete_domain.return_value = True
        r = self.client.delete("/api/domain-mastery/domains/ml")
        self.assertEqual(r.get_json(), {"success": True})
        self.mastery.delete_domain.assert_called_once_with("ml")

    def test_delete_missing(self):
        self.mastery.delete_domain.return_value = False
        r = self.client.delete("/api/domain-mastery/domains/x")
        self.assertEqual(r.get_json(), {"success": False})

    def test_reset(self):
        r = self.client.post("/api/domain-mastery/reset")
        self.assertEqual(r.get_json(), {"success": True})
        self.mastery.reset.assert_called_once()


if __name__ == "__main__":
    unittest.main()
