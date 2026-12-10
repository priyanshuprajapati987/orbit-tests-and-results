"""Deep tests for orbit/orbit/core/stress_test.py (Loop 74/3)."""

import types
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import stress_test as st


def _engine_ok():
    class Engine:
        def process(self, prompt):
            return types.SimpleNamespace(response="ok")

    return Engine()


def _engine_none():
    class Engine:
        def process(self, prompt):
            return None

    return Engine()


class PercentileTests(unittest.TestCase):
    def _suite(self):
        import tempfile

        return st.StressTestSuite(data_dir=Path(tempfile.mkdtemp()))

    def test_empty(self):
        self.assertEqual(self._suite()._percentile([], 95), 0.0)

    def test_values(self):
        vals = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(self._suite()._percentile(vals, 50), 3.0)
        self.assertEqual(self._suite()._percentile(vals, 100), 4.0)


class ConcurrentConversationTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.suite = st.StressTestSuite(data_dir=Path(tempfile.mkdtemp()))

    def test_success(self):
        with mock.patch("orbit.orbit.core.conversation_engine.get_engine", _engine_ok):
            r = self.suite.test_concurrent_conversations(num_threads=2, ops_per_thread=2)
        self.assertEqual(r.successful, 4)
        self.assertEqual(r.failed, 0)
        self.assertEqual(r.status, "passed")
        self.assertEqual(r.total_operations, 4)
        self.assertGreaterEqual(r.max_latency_ms, 0)

    def test_none_response_still_success(self):
        with mock.patch("orbit.orbit.core.conversation_engine.get_engine", _engine_none):
            r = self.suite.test_concurrent_conversations(num_threads=1, ops_per_thread=1)
        self.assertEqual(r.successful, 1)
        self.assertEqual(r.status, "passed")

    def test_degraded_and_failed_status(self):
        class Flaky:
            def process(self, prompt):
                if "thread0-" in prompt:
                    raise RuntimeError("boom thread0")
                return types.SimpleNamespace(response="ok")

        with mock.patch("orbit.orbit.core.conversation_engine.get_engine", lambda: Flaky()):
            r = self.suite.test_concurrent_conversations(num_threads=20, ops_per_thread=1)
        self.assertEqual(r.failed, 1)
        self.assertEqual(r.status, "degraded")
        self.assertTrue(r.errors[0].startswith("thread0"))

        with mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine",
            side_effect=RuntimeError("x" * 300),
        ):
            r2 = self.suite.test_concurrent_conversations(num_threads=10, ops_per_thread=1)
        self.assertEqual(r2.status, "failed")
        self.assertEqual(r2.successful, 0)
        self.assertTrue(r2.errors)


class ParallelAgentTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.suite = st.StressTestSuite(data_dir=Path(tempfile.mkdtemp()))

    def test_success(self):
        class Registry(dict):
            def get(self, key, default=None):
                return object()

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", Registry()):
            r = self.suite.test_parallel_agents(num_agents=2, ops_per_agent=2)
        self.assertEqual(r.successful, 4)
        self.assertEqual(r.status, "passed")

    def test_missing_agent_is_not_a_crash(self):
        class Registry(dict):
            def get(self, key, default=None):
                return None

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", Registry()):
            r = self.suite.test_parallel_agents(num_agents=1, ops_per_agent=1)
        self.assertEqual(r.successful, 1)
        self.assertEqual(r.failed, 0)

    def test_failure(self):
        class Registry(dict):
            def get(self, key, default=None):
                raise RuntimeError("registry down")

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", Registry()):
            r = self.suite.test_parallel_agents(num_agents=2, ops_per_agent=1)
        self.assertEqual(r.failed, 2)
        self.assertEqual(r.status, "failed")


class MemoryRouterTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.suite = st.StressTestSuite(data_dir=Path(tempfile.mkdtemp()))

    def test_success(self):
        class Router:
            def route(self, q):
                return {"intent": "chat"}

        with mock.patch("orbit.orbit.core.smart_router.get_smart_router", return_value=Router()):
            r = self.suite.test_memory_router_operations(num_operations=4)
        self.assertEqual(r.successful, 4)
        self.assertEqual(r.status, "passed")

    def test_failure(self):
        with mock.patch("orbit.orbit.core.smart_router.get_smart_router", side_effect=RuntimeError("no router")):
            r = self.suite.test_memory_router_operations(num_operations=4)
        self.assertEqual(r.failed, 4)
        self.assertEqual(r.status, "failed")


class FileContentionTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.dir = Path(tempfile.mkdtemp())
        self.suite = st.StressTestSuite(data_dir=self.dir)

    def test_success(self):
        r = self.suite.test_file_contention(num_threads=2, ops_per_thread=2)
        self.assertEqual(r.successful, 4)
        self.assertEqual(r.status, "passed")
        self.assertTrue((self.dir / "contention_test").is_dir())

    def test_failure(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")):
            r = self.suite.test_file_contention(num_threads=2, ops_per_thread=1)
        self.assertEqual(r.failed, 2)
        self.assertEqual(r.status, "failed")


class SingletonSafetyTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.suite = st.StressTestSuite(data_dir=Path(tempfile.mkdtemp()))

    def test_stable_singletons(self):
        single = object()

        def getter(*a, **k):
            return single

        with mock.patch("orbit.orbit.core.smart_router.get_smart_router", getter), \
                mock.patch("orbit.orbit.core.llm_cache.get_cache", getter), \
                mock.patch("orbit.orbit.core.conversation_engine.get_engine", getter), \
                mock.patch("orbit.orbit.core.memory_store.get_shared_memory", getter), \
                mock.patch("orbit.orbit.core.circuit_breaker.get_circuit_breaker", getter):
            r = self.suite.test_singleton_safety(num_threads=2)
        self.assertEqual(r.failed, 0)
        self.assertEqual(r.status, "passed")

    def test_broken_singleton(self):
        counter = {"n": 0}

        def unstable(*a, **k):
            counter["n"] += 1
            return object()

        with mock.patch("orbit.orbit.core.smart_router.get_smart_router", unstable), \
                mock.patch("orbit.orbit.core.llm_cache.get_cache", unstable), \
                mock.patch("orbit.orbit.core.conversation_engine.get_engine", unstable), \
                mock.patch("orbit.orbit.core.memory_store.get_shared_memory", unstable), \
                mock.patch("orbit.orbit.core.circuit_breaker.get_circuit_breaker", unstable):
            r = self.suite.test_singleton_safety(num_threads=1)
        self.assertGreater(r.failed, 0)
        self.assertEqual(r.status, "failed")

    def test_exception_path(self):
        with mock.patch(
            "orbit.orbit.core.circuit_breaker.get_circuit_breaker",
            side_effect=RuntimeError("cb down"),
        ):
            r = self.suite.test_singleton_safety(num_threads=1)
        self.assertGreaterEqual(r.failed, 1)


class RateLimiterTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.suite = st.StressTestSuite(data_dir=Path(tempfile.mkdtemp()))

    def test_tuple_result(self):
        class Limiter:
            def can_proceed(self, key):
                return (key.endswith("0"), {})

        with mock.patch("orbit.orbit.core.rate_limiter.get_limiter", return_value=Limiter()):
            r = self.suite.test_rate_limiter_load(num_threads=2, burst=2)
        self.assertEqual(r.details["allowed"] + r.details["blocked"], 4)
        self.assertEqual(r.status, "passed")

    def test_bool_result(self):
        class Limiter:
            def can_proceed(self, key):
                return True

        with mock.patch("orbit.orbit.core.rate_limiter.get_limiter", return_value=Limiter()):
            r = self.suite.test_rate_limiter_load(num_threads=1, burst=3)
        self.assertEqual(r.details["allowed"], 3)
        self.assertEqual(r.details["blocked"], 0)

    def test_limiter_exception(self):
        with mock.patch("orbit.orbit.core.rate_limiter.get_limiter", side_effect=RuntimeError("limiter down")):
            r = self.suite.test_rate_limiter_load(num_threads=2, burst=1)
        self.assertEqual(r.status, "failed")
        self.assertEqual(r.successful, 0)


class RunAllTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.dir = Path(tempfile.mkdtemp())
        self.suite = st.StressTestSuite(data_dir=self.dir)

    def _result(self, name, status="passed", ops=2, ok=2, fail=0, errors=None):
        return st.StressResult(
            test_name=name,
            total_operations=ops,
            successful=ok,
            failed=fail,
            errors=errors or [],
            avg_latency_ms=1.0,
            max_latency_ms=2.0,
            p95_latency_ms=1.5,
            duration_seconds=0.1,
            status=status,
        )

    def test_run_all_summary_and_persistence(self):
        statuses = [
            ("concurrent_conversations", "passed"),
            ("parallel_agents", "degraded"),
            ("memory_router_operations", "passed"),
            ("file_contention", "failed"),
            ("singleton_safety", "passed"),
            ("rate_limiter_load", "passed"),
        ]
        patches = []
        for name, status in statuses:
            p = mock.patch.object(
                self.suite, f"test_{name}", return_value=self._result(name, status=status, fail=1 if status != "passed" else 0)
            )
            patches.append(p)
            p.start()
            self.addCleanup(p.stop)

        summary = self.suite.run_all()
        self.assertEqual(summary["total_tests"], 6)
        self.assertEqual(summary["passed"], 4)
        self.assertEqual(summary["degraded"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(len(summary["results"]), 6)
        self.assertTrue(list(self.dir.glob("stress_*.json")))
        self.assertEqual(self.suite.get_latest(), {"results": "rate_limiter_load"})

    def test_run_all_report_write_failure(self):
        for name in [
            "concurrent_conversations",
            "parallel_agents",
            "memory_router_operations",
            "file_contention",
            "singleton_safety",
            "rate_limiter_load",
        ]:
            method = f"test_{name}"
            p = mock.patch.object(self.suite, method, return_value=self._result(name))
            p.start()
            self.addCleanup(p.stop)
        with mock.patch.object(Path, "write_text", side_effect=OSError("read-only")), \
                mock.patch.object(st, "logger") as lg:
            summary = self.suite.run_all()
        self.assertEqual(summary["failed"], 0)
        lg.warning.assert_called()

    def test_get_latest_none(self):
        self.assertIsNone(self.suite.get_latest())


class SingletonSuiteTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(st, "_stress_suite", None), \
                mock.patch.object(st.StressTestSuite, "__init__", return_value=None):
            first = st.get_stress_suite()
            self.assertIs(first, st.get_stress_suite())
