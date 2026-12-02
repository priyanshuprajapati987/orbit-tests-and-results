"""Deep tests for orbit/orbit/core/observability_bp.py (Loop 59/4)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import observability_bp as obp


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(obp.observability_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(obp, "get_observability")
        self.obs = p.start().return_value
        self.addCleanup(p.stop)


class ReadRoutesTests(Base):
    def _check(self, path, accessor, payload):
        getattr(self.obs, accessor).return_value = payload
        r = self.client.get(path)
        self.assertEqual(r.get_json(), payload)
        getattr(self.obs, accessor).assert_called_once()

    def test_dashboard(self):
        self._check("/api/observability/dashboard", "get_dashboard", {"ok": 1})

    def test_routing(self):
        self._check("/api/observability/routing", "get_routing_accuracy", {"acc": 0.9})

    def test_tasks(self):
        self._check("/api/observability/tasks", "get_task_completion", {"done": 3})

    def test_tools(self):
        self._check("/api/observability/tools", "get_tool_success", {"ok": 5})

    def test_recovery(self):
        self._check("/api/observability/recovery", "get_recovery_rate", {"rate": 0.5})

    def test_memory(self):
        self._check("/api/observability/memory", "get_memory_accuracy", {"acc": 0.7})

    def test_latency(self):
        self._check("/api/observability/latency", "get_latency", {"p95": 12})

    def test_interventions(self):
        self._check("/api/observability/interventions", "get_interventions", {"n": 2})


class RecordRouteTests(Base):
    def test_unknown_type_400(self):
        r = self.client.post("/api/observability/record", json={"type": "nope"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "unknown event type: nope"})

    def test_empty_body_unknown_type(self):
        r = self.client.post("/api/observability/record", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "unknown event type: "})

    def test_routing(self):
        r = self.client.post("/api/observability/record", json={
            "type": "routing", "query": "q", "routed_to": "a", "correct": False, "confidence": 0.3,
        })
        self.assertEqual(r.get_json(), {"status": "recorded"})
        self.obs.record_routing.assert_called_once_with(
            query="q", routed_to="a", correct=False, confidence=0.3,
        )

    def test_routing_defaults(self):
        r = self.client.post("/api/observability/record", json={"type": "routing"})
        self.assertEqual(r.status_code, 200)
        self.obs.record_routing.assert_called_once_with(
            query="", routed_to="", correct=True, confidence=0,
        )

    def test_task(self):
        r = self.client.post("/api/observability/record", json={
            "type": "task", "task_id": "t", "success": False, "latency_ms": 50, "agent": "a",
        })
        self.assertEqual(r.status_code, 200)
        self.obs.record_task.assert_called_once_with(
            task_id="t", success=False, latency_ms=50, agent="a",
        )

    def test_tool(self):
        r = self.client.post("/api/observability/record", json={
            "type": "tool", "tool_name": "shell", "success": True, "latency_ms": 5, "agent": "a",
        })
        self.assertEqual(r.status_code, 200)
        self.obs.record_tool.assert_called_once_with(
            tool_name="shell", success=True, latency_ms=5, agent="a",
        )

    def test_recovery(self):
        r = self.client.post("/api/observability/record", json={
            "type": "recovery", "attempt": 2, "success": True, "strategy": "retry", "latency_ms": 9,
        })
        self.assertEqual(r.status_code, 200)
        self.obs.record_recovery.assert_called_once_with(
            attempt=2, success=True, strategy="retry", latency_ms=9,
        )

    def test_memory(self):
        r = self.client.post("/api/observability/record", json={
            "type": "memory", "query": "q", "relevant": False, "score": 0.2,
        })
        self.assertEqual(r.status_code, 200)
        self.obs.record_memory.assert_called_once_with(query="q", relevant=False, score=0.2)

    def test_intervention(self):
        r = self.client.post("/api/observability/record", json={
            "type": "intervention", "reason": "r", "agent": "a", "corrected_to": "b",
        })
        self.assertEqual(r.status_code, 200)
        self.obs.record_intervention.assert_called_once_with(
            reason="r", agent="a", corrected_to="b",
        )

    def test_intervention_without_corrected_to(self):
        r = self.client.post("/api/observability/record", json={"type": "intervention"})
        self.assertEqual(r.status_code, 200)
        self.obs.record_intervention.assert_called_once_with(
            reason="", agent="", corrected_to=None,
        )


if __name__ == "__main__":
    unittest.main()
