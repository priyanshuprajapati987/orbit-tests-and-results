"""Deep tests for orbit/orbit/core/e2e_benchmark_bp.py (Loop 62/6)."""

import sys
import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import e2e_benchmark_bp as eb
from orbit.orbit.core.e2e_benchmark import TaskCategory, TaskStatus


def _task(**over):
    base = dict(
        task_id="t1",
        name="Task",
        description="desc",
        category=TaskCategory.CODING,
        timeout_seconds=30,
        input_prompt="do it",
        validation_criteria=[],
    )
    base.update(over)
    return types.SimpleNamespace(**base)


def _result(**over):
    base = dict(
        benchmark_id="b1",
        summary={"ok": 1},
        total_tasks=1,
        passed=1,
        failed=0,
        timeout=0,
        error=0,
        avg_latency_ms=12.5,
        category_results={"coding": 1},
        start_time="2026-01-01T00:00:00",
        end_time="2026-01-01T00:00:01",
    )
    base.update(over)
    return types.SimpleNamespace(**base)


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(eb.e2e_benchmark_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(eb, "get_e2e_benchmark")
        self.bench = p.start().return_value
        self.addCleanup(p.stop)


class StatusTasksTests(Base):
    def test_status(self):
        self.bench.get_stats.return_value = {"runs": 1}
        self.bench.get_tasks.return_value = [_task(), _task(task_id="t2")]
        r = self.client.get("/api/e2e/status")
        body = r.get_json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["stats"], {"runs": 1})
        self.assertEqual(body["available_tasks"], 2)
        self.assertEqual(body["categories"], [c.value for c in TaskCategory])

    def test_tasks_all(self):
        self.bench.get_tasks.return_value = [_task()]
        r = self.client.get("/api/e2e/tasks")
        body = r.get_json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["tasks"][0], {
            "task_id": "t1",
            "name": "Task",
            "description": "desc",
            "category": "coding",
            "timeout_seconds": 30,
        })
        self.bench.get_tasks.assert_called_once_with(category=None)

    def test_tasks_category_filter(self):
        self.bench.get_tasks.return_value = []
        r = self.client.get("/api/e2e/tasks?category=security")
        self.assertEqual(r.get_json(), {"tasks": [], "total": 0})
        self.bench.get_tasks.assert_called_once_with(category=TaskCategory.SECURITY)


class RunTests(Base):
    def test_no_tasks_400(self):
        self.bench.get_tasks.return_value = []
        r = self.client.post("/api/e2e/run", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "no tasks found"})

    def test_run_filters(self):
        self.bench.get_tasks.return_value = []
        r = self.client.post("/api/e2e/run", json={"category": "coding", "limit": 2})
        self.assertEqual(r.status_code, 400)
        self.bench.get_tasks.assert_called_once_with(category=TaskCategory.CODING, limit=2)

    def test_bad_body_uses_defaults(self):
        self.bench.get_tasks.return_value = []
        r = self.client.post("/api/e2e/run", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.bench.get_tasks.assert_called_once_with(category=None, limit=None)

    def _run_with(self, task, process):
        fake_assistant = types.SimpleNamespace(process=process)
        fake_mod = types.ModuleType("orbit.orbit.assistant")
        fake_mod.get_assistant = lambda: fake_assistant
        captured = {}

        def run_benchmark(runner, tasks):
            captured["result"] = runner(tasks[0])
            return _result()

        self.bench.get_tasks.return_value = [task]
        self.bench.run_benchmark.side_effect = run_benchmark
        with mock.patch.dict(sys.modules, {"orbit.orbit.assistant": fake_mod}):
            r = self.client.post("/api/e2e/run", json={})
        return r, captured["result"]

    def test_runner_quoted_criterion_pass(self):
        task = _task(validation_criteria=["Response contains 'blue'"])
        r, result = self._run_with(task, lambda prompt: "The sky is BLUE")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(result.status, TaskStatus.PASSED)
        self.assertTrue(result.validation_passed)
        self.assertTrue(result.validation_details["Response contains 'blue'"])
        self.assertEqual(result.agent_used, "assistant")

    def test_runner_keyword_overlap_pass(self):
        task = _task(validation_criteria=["mentions python language"])
        r, result = self._run_with(task, lambda prompt: "python is great")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(result.status, TaskStatus.PASSED)

    def test_runner_criterion_without_usable_words_passes(self):
        task = _task(validation_criteria=["shows that response contains"])
        r, result = self._run_with(task, lambda prompt: "anything")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(result.status, TaskStatus.PASSED)

    def test_runner_validation_failure(self):
        task = _task(validation_criteria=["Response contains 'nope'"])
        r, result = self._run_with(task, lambda prompt: "something else")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(result.status, TaskStatus.FAILED)
        self.assertFalse(result.validation_passed)

    def test_runner_exception_marks_error(self):
        task = _task(validation_criteria=["Response contains 'x'"])
        r, result = self._run_with(task, mock.Mock(side_effect=RuntimeError("llm down")))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(result.status, TaskStatus.ERROR)
        self.assertEqual(result.error, "llm down")
        self.assertEqual(result.agent_used, "none")

    def test_response_payload(self):
        self.bench.get_tasks.return_value = [_task(validation_criteria=[])]
        self.bench.run_benchmark.return_value = _result()
        fake_mod = types.ModuleType("orbit.orbit.assistant")
        fake_mod.get_assistant = lambda: types.SimpleNamespace(process=lambda p: "ok")
        with mock.patch.dict(sys.modules, {"orbit.orbit.assistant": fake_mod}):
            r = self.client.post("/api/e2e/run", json={})
        body = r.get_json()
        self.assertEqual(body["benchmark_id"], "b1")
        self.assertEqual(body["summary"], {"ok": 1})
        self.assertEqual(body["total_tasks"], 1)
        self.assertEqual(body["avg_latency_ms"], 12.5)
        self.assertEqual(body["category_results"], {"coding": 1})


class HistoryLatestTests(Base):
    def test_history_default(self):
        self.bench.get_history.return_value = [{"benchmark_id": "b1"}]
        r = self.client.get("/api/e2e/history")
        self.assertEqual(r.get_json(), {"history": [{"benchmark_id": "b1"}]})
        self.bench.get_history.assert_called_once_with(10)

    def test_history_custom(self):
        self.bench.get_history.return_value = []
        r = self.client.get("/api/e2e/history?limit=3")
        self.assertEqual(r.status_code, 200)
        self.bench.get_history.assert_called_once_with(3)

    def test_latest_missing_404(self):
        self.bench.get_latest.return_value = None
        r = self.client.get("/api/e2e/latest")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "no benchmarks run yet"})

    def test_latest_found(self):
        task_result = types.SimpleNamespace(
            task_id="t1", status=TaskStatus.PASSED, latency_ms=5.0,
            agent_used="assistant", validation_passed=True, error=None,
        )
        self.bench.get_latest.return_value = _result(task_results=[task_result])
        r = self.client.get("/api/e2e/latest")
        body = r.get_json()
        self.assertEqual(body["benchmark_id"], "b1")
        self.assertEqual(body["start_time"], "2026-01-01T00:00:00")
        self.assertEqual(body["task_results"], [{
            "task_id": "t1", "status": "passed", "latency_ms": 5.0,
            "agent_used": "assistant", "validation_passed": True, "error": None,
        }])


if __name__ == "__main__":
    unittest.main()
