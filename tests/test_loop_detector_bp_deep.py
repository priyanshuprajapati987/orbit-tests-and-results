"""Deep tests for orbit/orbit/core/loop_detector_bp.py (Loop 58/6)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import loop_detector_bp as lbp


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(lbp.loop_detector_bp)
        self.client = self.app.test_client()
        detector = mock.patch.object(lbp, "get_loop_detector")
        self.detector = detector.start().return_value
        self.addCleanup(detector.stop)


class LoopRoutesTests(Base):
    def test_active_loops(self):
        self.detector.get_active_loops.return_value = [{"id": 1}]
        self.assertEqual(self.client.get("/api/loops/active").get_json(), {"loops": [{"id": 1}]})

    def test_incidents_defaults(self):
        self.detector.get_incidents.return_value = []
        self.assertEqual(self.client.get("/api/loops/incidents").get_json(), {"incidents": []})
        self.detector.get_incidents.assert_called_once_with(50, "", "")

    def test_incidents_filters(self):
        self.detector.get_incidents.return_value = [{"id": "i"}]
        body = self.client.get("/api/loops/incidents?limit=5&type=llm&severity=critical").get_json()
        self.assertEqual(body, {"incidents": [{"id": "i"}]})
        self.detector.get_incidents.assert_called_once_with(5, "llm", "critical")

    def test_stats(self):
        self.detector.get_stats.return_value = {"total": 3}
        self.assertEqual(self.client.get("/api/loops/stats").get_json(), {"total": 3})

    def test_health(self):
        self.detector.get_health.return_value = {"healthy": True}
        self.assertEqual(self.client.get("/api/loops/health").get_json(), {"healthy": True})

    def test_clear_with_params(self):
        r = self.client.post("/api/loops/clear", json={"loop_type": "llm", "component": "x"})
        self.assertEqual(r.get_json(), {"status": "cleared"})
        self.detector.clear_active.assert_called_once_with("llm", "x")

    def test_clear_empty_body(self):
        r = self.client.post("/api/loops/clear", data="not-json", content_type="application/json")
        self.assertEqual(r.get_json(), {"status": "cleared"})
        self.detector.clear_active.assert_called_once_with("", "")

    def test_record_llm_failure_requires_provider(self):
        r = self.client.post("/api/loops/record/llm-failure", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "provider required"})

    def test_record_llm_failure(self):
        self.detector.record_llm_failure.return_value = {"id": "i1"}
        r = self.client.post("/api/loops/record/llm-failure", json={
            "provider": "ollama", "trace_id": "t", "error": "500",
        })
        self.assertEqual(r.get_json(), {"incident": {"id": "i1"}})
        self.detector.record_llm_failure.assert_called_once_with("ollama", "t", "500")

    def test_record_agent_dispatch_requires_id(self):
        r = self.client.post("/api/loops/record/agent-dispatch", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "agent_id required"})

    def test_record_agent_dispatch(self):
        self.detector.record_agent_dispatch.return_value = {"id": "i2"}
        r = self.client.post("/api/loops/record/agent-dispatch", json={
            "agent_id": "queen", "query": "hi", "trace_id": "t2",
        })
        self.assertEqual(r.get_json(), {"incident": {"id": "i2"}})
        self.detector.record_agent_dispatch.assert_called_once_with("queen", "hi", "t2")

    def test_record_tool_call_requires_name(self):
        r = self.client.post("/api/loops/record/tool-call", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "tool_name required"})

    def test_record_tool_call(self):
        self.detector.record_tool_call.return_value = {"id": "i3"}
        r = self.client.post("/api/loops/record/tool-call", json={
            "tool_name": "shell", "action": "run", "trace_id": "t3",
        })
        self.assertEqual(r.get_json(), {"incident": {"id": "i3"}})
        self.detector.record_tool_call.assert_called_once_with("shell", "run", "t3")


class BudgetRoutesTests(Base):
    def setUp(self):
        super().setUp()
        self.budget = mock.MagicMock()
        patcher = mock.patch("orbit.orbit.core.task_budget.get_task_budget", return_value=self.budget)
        self.get_budget = patcher.start()
        self.addCleanup(patcher.stop)

    def test_budget_all(self):
        self.budget.get_stats.return_value = {"tasks": 1}
        self.budget.get_active.return_value = [{"task_id": "a"}]
        body = self.client.get("/api/loops/budget").get_json()
        self.assertEqual(body, {"stats": {"tasks": 1}, "active": [{"task_id": "a"}]})

    def test_budget_limits(self):
        self.budget.get_limits.return_value = {"max_calls": 10}
        self.assertEqual(self.client.get("/api/loops/budget/limits").get_json(), {"max_calls": 10})

    def test_budget_task_found(self):
        self.budget.get_task.return_value = {"calls": 2}
        body = self.client.get("/api/loops/budget/t1").get_json()
        self.assertEqual(body, {"task_id": "t1", "usage": {"calls": 2}})
        self.budget.get_task.assert_called_once_with("t1")

    def test_budget_task_unknown_404(self):
        self.budget.get_task.return_value = None
        r = self.client.get("/api/loops/budget/missing")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "unknown task_id", "task_id": "missing"})

    def test_budget_reset_single_task(self):
        r = self.client.post("/api/loops/budget/reset", json={"task_id": "t1"})
        self.assertEqual(r.get_json(), {"status": "cleared", "task_id": "t1"})
        self.budget.finish.assert_called_once_with("t1")

    def test_budget_reset_limits(self):
        self.budget.set_limits.return_value = {"max_calls": 99}
        r = self.client.post("/api/loops/budget/reset", json={"limits": {"max_calls": 99}})
        self.assertEqual(r.get_json(), {"status": "limits_updated", "limits": {"max_calls": 99}})
        self.budget.set_limits.assert_called_once_with(max_calls=99)

    def test_budget_reset_all(self):
        r = self.client.post("/api/loops/budget/reset", json={})
        self.assertEqual(r.get_json(), {"status": "all_cleared"})
        self.budget.reset_for_tests.assert_called_once()

    def test_budget_reset_bad_body(self):
        r = self.client.post("/api/loops/budget/reset", data="junk", content_type="application/json")
        self.assertEqual(r.get_json(), {"status": "all_cleared"})


if __name__ == "__main__":
    unittest.main()
