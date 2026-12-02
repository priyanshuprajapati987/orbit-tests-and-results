"""Deep tests for orbit/orbit/core/workflow_bp.py (Loop 61/5)."""

import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import workflow_bp as wb


def _step(**over):
    base = dict(name="step", action="log", status="pending")
    base.update(over)
    return types.SimpleNamespace(**base)


def _workflow(**over):
    base = dict(name="WF", status="idle", steps={"s1": _step()})
    base.update(over)
    return types.SimpleNamespace(**base)


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(wb.workflow_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(wb, "get_workflow_engine")
        self.engine = p.start().return_value
        self.engine._lock = mock.MagicMock()
        self.engine.workflows = {}
        self.engine.instances = {}
        self.addCleanup(p.stop)


class ListTests(Base):
    def test_empty(self):
        r = self.client.get("/api/workflow/list")
        self.assertEqual(r.get_json(), {"workflows": [], "count": 0})

    def test_list_shape(self):
        self.engine.workflows = {"w1": _workflow(name="N", status="done", steps={"a": 1, "b": 2})}
        r = self.client.get("/api/workflow/list")
        self.assertEqual(r.get_json(), {
            "workflows": [{"id": "w1", "name": "N", "status": "done", "steps": 2}],
            "count": 1,
        })

    def test_plain_object_fallbacks(self):
        self.engine.workflows = {"w1": object()}
        r = self.client.get("/api/workflow/list")
        body = r.get_json()
        self.assertEqual(body["workflows"][0]["name"], "w1")
        self.assertEqual(body["workflows"][0]["status"], "unknown")
        self.assertEqual(body["workflows"][0]["steps"], 0)


class CreateTests(Base):
    def test_invalid_name(self):
        r = self.client.post("/api/workflow/create", json={"name": "   "})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "name must be a non-empty string"})

    def test_non_string_name(self):
        r = self.client.post("/api/workflow/create", json={"name": 5})
        self.assertEqual(r.status_code, 400)

    def test_invalid_description(self):
        r = self.client.post("/api/workflow/create", json={"name": "n", "description": 5})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "description must be a string"})

    def test_steps_not_list(self):
        r = self.client.post("/api/workflow/create", json={"name": "n", "steps": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "steps must be a list of at most 100"})

    def test_too_many_steps(self):
        r = self.client.post("/api/workflow/create", json={"name": "n", "steps": [{}] * 101})
        self.assertEqual(r.status_code, 400)

    def test_step_not_dict(self):
        r = self.client.post("/api/workflow/create", json={"name": "n", "steps": ["x"]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "each step must be an object"})

    def test_invalid_action(self):
        r = self.client.post("/api/workflow/create", json={
            "name": "n", "steps": [{"action": "evil"}],
        })
        self.assertEqual(r.status_code, 400)
        self.assertIn("invalid action", r.get_json()["error"])

    def test_bad_dependencies(self):
        r = self.client.post("/api/workflow/create", json={
            "name": "n", "steps": [{"dependencies": [1]}],
        })
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "dependencies must be a list of step ids"})

    def test_bad_config(self):
        r = self.client.post("/api/workflow/create", json={
            "name": "n", "steps": [{"config": "x"}],
        })
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "config must be an object"})

    def test_success_with_steps(self):
        self.engine.create_workflow.return_value = "w1"
        r = self.client.post("/api/workflow/create", json={
            "name": "  N  ",
            "description": "D",
            "steps": [{
                "id": "s1", "name": "Step", "action": "delay",
                "config": {"seconds": 1}, "dependencies": ["s0"],
            }],
        })
        self.assertEqual(r.get_json(), {"status": "ok", "workflow_id": "w1"})
        self.engine.create_workflow.assert_called_once_with("N", "D")
        self.engine.add_step.assert_called_once_with(
            "w1", step_id="s1", name="Step", action="delay",
            config={"seconds": 1}, dependencies=["s0"],
        )

    def test_success_step_defaults(self):
        self.engine.create_workflow.return_value = "w2"
        r = self.client.post("/api/workflow/create", json={"name": "n", "steps": [{}]})
        self.assertEqual(r.status_code, 200)
        kwargs = self.engine.add_step.call_args.kwargs
        self.assertTrue(kwargs["step_id"].startswith("step_"))
        self.assertEqual(kwargs["name"], "unnamed")
        self.assertEqual(kwargs["action"], "log")

    def test_bad_body_falls_back_to_default_name(self):
        self.engine.create_workflow.return_value = "w3"
        r = self.client.post("/api/workflow/create", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"status": "ok", "workflow_id": "w3"})
        self.engine.create_workflow.assert_called_once_with("unnamed", "")


class RunTests(Base):
    def test_context_must_be_object(self):
        r = self.client.post("/api/workflow/w1/run", json={"context": [1]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "context must be an object"})

    def test_success(self):
        self.engine.execute_workflow.return_value = "inst1"
        r = self.client.post("/api/workflow/w1/run", json={"context": {"x": 1}})
        self.assertEqual(r.get_json(), {"status": "ok", "instance_id": "inst1"})
        self.engine.execute_workflow.assert_called_once_with("w1", {"x": 1})

    def test_default_context(self):
        self.engine.execute_workflow.return_value = "inst2"
        r = self.client.post("/api/workflow/w1/run", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.engine.execute_workflow.assert_called_once_with("w1", {})

    def test_exception_500(self):
        self.engine.execute_workflow.side_effect = RuntimeError("boom")
        with mock.patch.object(wb.logger, "exception") as exc:
            r = self.client.post("/api/workflow/w1/run", json={"context": {}})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Workflow execution failed"})
        exc.assert_called_once()


class StatusDeleteTests(Base):
    def test_status_found(self):
        self.engine.workflows = {"w1": _workflow(name="N", status="running", steps={"s1": _step()})}
        r = self.client.get("/api/workflow/w1/status")
        self.assertEqual(r.get_json(), {
            "id": "w1", "name": "N", "status": "running",
            "steps": {"s1": {"name": "step", "action": "log", "status": "pending"}},
        })

    def test_status_missing_404(self):
        r = self.client.get("/api/workflow/x/status")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})

    def test_delete_ok(self):
        self.engine.workflows = {"w1": _workflow()}
        r = self.client.delete("/api/workflow/w1")
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.assertNotIn("w1", self.engine.workflows)

    def test_delete_missing_404(self):
        r = self.client.delete("/api/workflow/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})

    def test_stats(self):
        self.engine.workflows = {"w1": _workflow()}
        self.engine.instances = {"i1": 1, "i2": 2}
        r = self.client.get("/api/workflow/stats")
        self.assertEqual(r.get_json(), {"total_workflows": 1, "total_instances": 2})


if __name__ == "__main__":
    unittest.main()
