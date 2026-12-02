"""Deep tests for orbit/orbit/core/task_scheduler_bp.py (Loop 61/2)."""

import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import task_scheduler_bp as tsb


def _task(**over):
    base = dict(
        task_id="t1", name="N", description="D", interval_seconds=60,
        enabled=True, priority=1, run_count=2, fail_count=0, next_run=123.0,
    )
    base.update(over)
    return types.SimpleNamespace(**base)


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(tsb.task_scheduler_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(tsb, "get_scheduler")
        self.sched = p.start().return_value
        self.addCleanup(p.stop)


class RequestUserIdTests(unittest.TestCase):
    def test_valid(self):
        fake = mock.MagicMock()
        fake.current_user.return_value = {"id": "u1"}
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.auth.guards": fake}):
            self.assertEqual(tsb._request_user_id(), "u1")

    def test_empty_falls_back(self):
        fake = mock.MagicMock()
        fake.current_user.return_value = {}
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.auth.guards": fake}):
            self.assertEqual(tsb._request_user_id(), "local")

    def test_exception_falls_back(self):
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.auth.guards": None}):
            self.assertEqual(tsb._request_user_id(), "local")


class ListAddTests(Base):
    def test_list_shape(self):
        self.sched.list_tasks.return_value = [_task()]
        with mock.patch.object(tsb, "_request_user_id", return_value="u1"):
            r = self.client.get("/api/scheduler/tasks")
        self.assertEqual(r.get_json(), [{
            "task_id": "t1", "name": "N", "description": "D", "interval_seconds": 60,
            "enabled": True, "priority": 1, "run_count": 2, "fail_count": 0, "next_run": 123.0,
        }])
        self.sched.list_tasks.assert_called_once_with(user_id="u1")

    def test_list_error_500(self):
        self.sched.list_tasks.side_effect = RuntimeError("db")
        r = self.client.get("/api/scheduler/tasks")
        self.assertEqual(r.status_code, 500)

    def test_add_requires_name(self):
        r = self.client.post("/api/scheduler/add", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "name required"})

    def test_add_defaults(self):
        self.sched.add_task.return_value = _task()
        with mock.patch.object(tsb, "_request_user_id", return_value="u1"):
            r = self.client.post("/api/scheduler/add", json={"name": "N"})
        self.assertEqual(r.get_json(), {"task_id": "t1", "status": "added"})
        self.sched.add_task.assert_called_once_with(
            name="N", description="", interval_seconds=0, delay_seconds=0,
            priority=0, payload={}, user_id="u1",
        )

    def test_add_custom_fields(self):
        self.sched.add_task.return_value = _task(task_id="t2")
        r = self.client.post("/api/scheduler/add", json={
            "name": "N", "description": "D", "interval_seconds": 5, "delay_seconds": 1,
            "priority": 3, "payload": {"k": 1},
        })
        self.assertEqual(r.status_code, 200)
        self.sched.add_task.assert_called_once()
        kwargs = self.sched.add_task.call_args.kwargs
        self.assertEqual(kwargs["payload"], {"k": 1})
        self.assertEqual(kwargs["priority"], 3)

    def test_add_bad_body(self):
        r = self.client.post("/api/scheduler/add", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)


class MutateTests(Base):
    def test_remove_ok(self):
        self.sched.remove_task.return_value = True
        r = self.client.post("/api/scheduler/remove/t1")
        self.assertEqual(r.get_json(), {"status": "removed"})

    def test_remove_missing(self):
        self.sched.remove_task.return_value = False
        r = self.client.post("/api/scheduler/remove/x")
        self.assertEqual(r.get_json(), {"status": "not_found"})

    def test_enable_default(self):
        self.sched.enable_task.return_value = True
        r = self.client.post("/api/scheduler/enable/t1", json={})
        self.assertEqual(r.get_json(), {"status": "enabled"})
        self.assertTrue(self.sched.enable_task.call_args.args[1])

    def test_enable_false(self):
        self.sched.enable_task.return_value = True
        r = self.client.post("/api/scheduler/enable/t1", json={"enabled": False})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.sched.enable_task.call_args.args[1])

    def test_enable_missing(self):
        self.sched.enable_task.return_value = False
        r = self.client.post("/api/scheduler/enable/x", json={})
        self.assertEqual(r.get_json(), {"status": "not_found"})

    def test_enable_bad_body(self):
        self.sched.enable_task.return_value = True
        r = self.client.post("/api/scheduler/enable/t1", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)


class RunTests(Base):
    def test_task_missing_404(self):
        self.sched.get_task.return_value = None
        r = self.client.post("/api/scheduler/run/x", json={})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "task not found"})

    def test_execution_none_404(self):
        self.sched.get_task.return_value = _task()
        self.sched.run_task_now.return_value = None
        r = self.client.post("/api/scheduler/run/t1", json={})
        self.assertEqual(r.status_code, 404)

    def test_execution_success(self):
        self.sched.get_task.return_value = _task()
        self.sched.run_task_now.return_value = types.SimpleNamespace(
            success=True, result={"out": 1}, start_time=10.0, end_time=10.5,
        )
        r = self.client.post("/api/scheduler/run/t1", json={"idempotency_key": "k"})
        self.assertEqual(r.get_json(), {"success": True, "result": {"out": 1}, "duration_ms": 500.0})

    def test_execution_failure(self):
        self.sched.get_task.return_value = _task()
        self.sched.run_task_now.return_value = types.SimpleNamespace(
            success=False, result=None, start_time=1.0, end_time=1.0,
        )
        r = self.client.post("/api/scheduler/run/t1", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()["success"])


class LifecycleTests(Base):
    def test_start_default(self):
        r = self.client.post("/api/scheduler/start", json={})
        self.assertEqual(r.get_json(), {"status": "started"})
        self.sched.start.assert_called_once_with(10)

    def test_start_custom(self):
        r = self.client.post("/api/scheduler/start", json={"interval": 2})
        self.assertEqual(r.status_code, 200)
        self.sched.start.assert_called_once_with(2)

    def test_start_bad_body(self):
        r = self.client.post("/api/scheduler/start", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.sched.start.assert_called_once_with(10)

    def test_stop(self):
        r = self.client.post("/api/scheduler/stop")
        self.assertEqual(r.get_json(), {"status": "stopped"})
        self.sched.stop.assert_called_once()

    def test_stats(self):
        self.sched.get_stats.return_value = {"tasks": 2}
        r = self.client.get("/api/scheduler/stats")
        self.assertEqual(r.get_json(), {"tasks": 2})

    def test_executions_default(self):
        self.sched.get_executions.return_value = [{"id": 1}]
        r = self.client.get("/api/scheduler/executions")
        self.assertEqual(r.get_json(), [{"id": 1}])
        self.sched.get_executions.assert_called_once_with(50)

    def test_executions_custom(self):
        self.sched.get_executions.return_value = []
        r = self.client.get("/api/scheduler/executions?limit=5")
        self.assertEqual(r.status_code, 200)
        self.sched.get_executions.assert_called_once_with(5)


if __name__ == "__main__":
    unittest.main()
