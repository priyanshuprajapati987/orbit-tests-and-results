"""Deep tests for orbit/orbit/core/stress_test_bp.py (Loop 56/1)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import stress_test_bp as sb


def _result(**over):
    base = dict(
        test_name="t", status="passed", total_operations=10, successful=9,
        failed=1, avg_latency_ms=1.5, max_latency_ms=3.0, p95_latency_ms=2.5,
        duration_seconds=0.4, errors=["e"], details={"k": 1},
    )
    base.update(over)
    return mock.Mock(**base)


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(sb.stress_test_bp)
        self.client = self.app.test_client()


class StatusTests(Base):
    def test_routes_and_status(self):
        self.assertEqual(sb.stress_test_bp.name, "stress_test_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/stress/status", "/api/stress/run", "/api/stress/run-all"):
            self.assertIn(p, rules)
        body = self.client.get("/api/stress/status").get_json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(len(body["available_tests"]), 6)
        self.assertIn("concurrent_conversations", body["available_tests"])


class RunTests(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(sb, "get_stress_suite")
        self.suite = patcher.start().return_value
        self.addCleanup(patcher.stop)

    def _post(self, payload):
        return self.client.post("/api/stress/run", json=payload)

    def test_concurrent_conversations_clamps(self):
        self.suite.test_concurrent_conversations.return_value = _result()
        body = self._post({"test": "concurrent_conversations", "threads": 99, "ops": 0}).get_json()
        self.assertEqual(body["total_operations"], 10)
        self.suite.test_concurrent_conversations.assert_called_once_with(num_threads=50, ops_per_thread=1)

    def test_parallel_agents_defaults(self):
        self.suite.test_parallel_agents.return_value = _result()
        self._post({"test": "parallel_agents"})
        self.suite.test_parallel_agents.assert_called_once_with(num_agents=10, ops_per_agent=10)

    def test_memory_router_operations(self):
        self.suite.test_memory_router_operations.return_value = _result()
        self._post({"test": "memory_router_operations", "ops": 9999})
        self.suite.test_memory_router_operations.assert_called_once_with(num_operations=500)

    def test_file_contention_defaults(self):
        self.suite.test_file_contention.return_value = _result()
        self._post({"test": "file_contention"})
        self.suite.test_file_contention.assert_called_once_with(num_threads=10, ops_per_thread=10)

    def test_singleton_dcl_safety(self):
        self.suite.test_singleton_safety.return_value = _result()
        self._post({"test": "singleton_dcl_safety", "threads": "bad"})
        self.suite.test_singleton_safety.assert_called_once_with(num_threads=20)

    def test_rate_limiter_load(self):
        self.suite.test_rate_limiter_load.return_value = _result()
        self._post({"test": "rate_limiter_load", "threads": 3, "burst": 500})
        self.suite.test_rate_limiter_load.assert_called_once_with(num_threads=3, burst=200)

    def test_all_and_empty_run_all(self):
        self.suite.run_all.return_value = {"summary": True}
        self.assertEqual(self._post({"test": "all"}).get_json(), {"summary": True})
        self.assertEqual(self._post({}).get_json(), {"summary": True})
        self.assertEqual(self._post({}).get_json(), {"summary": True})
        self.assertEqual(self.suite.run_all.call_count, 3)

    def test_unknown_test_400(self):
        r = self._post({"test": "nope"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "unknown test: nope"})

    def test_run_all_route(self):
        self.suite.run_all.return_value = {"summary": 2}
        r = self.client.post("/api/stress/run-all")
        self.assertEqual(r.get_json(), {"summary": 2})


if __name__ == "__main__":
    unittest.main()
