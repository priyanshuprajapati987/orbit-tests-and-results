"""Deep tests for orbit/orbit/core/circuit_breaker.py (Loop 70)."""

import asyncio
import unittest
from unittest import mock

from orbit.orbit.core import circuit_breaker as cb


def _run(coro):
    return asyncio.run(coro)


class EnumAndDataTests(unittest.TestCase):
    def test_circuit_state_values(self):
        self.assertEqual(cb.CircuitState.CLOSED.value, "closed")
        self.assertEqual(cb.CircuitState.OPEN.value, "open")
        self.assertEqual(cb.CircuitState.HALF_OPEN.value, "half_open")

    def test_config_defaults(self):
        config = cb.CircuitBreakerConfig()
        self.assertEqual(config.failure_threshold, 5)
        self.assertEqual(config.recovery_timeout, 30.0)
        self.assertEqual(config.half_open_max_calls, 3)
        self.assertEqual(config.consecutive_success_threshold, 2)

    def test_state_defaults(self):
        state = cb.CircuitBreakerState()
        self.assertEqual(state.state, cb.CircuitState.CLOSED)
        self.assertEqual(state.failure_count, 0)
        self.assertEqual(state.total_calls, 0)
        self.assertEqual(len(state.last_errors), 0)

    def test_open_error_attributes(self):
        err = cb.CircuitBreakerOpenError("prov", 1234.0)
        self.assertEqual(err.circuit_name, "prov")
        self.assertEqual(err.last_failure, 1234.0)
        self.assertIn("prov", str(err))


class CallTests(unittest.TestCase):
    def setUp(self):
        self.breaker = cb.CircuitBreaker("prov", cb.CircuitBreakerConfig(failure_threshold=2))

    def test_sync_success(self):
        self.assertEqual(_run(self.breaker.call(lambda: 42)), 42)
        state = self.breaker.get_state()
        self.assertEqual(state["total_successes"], 1)
        self.assertEqual(state["state"], "closed")

    def test_async_success(self):
        async def ok():
            return "value"

        self.assertEqual(_run(self.breaker.call(ok)), "value")

    def test_sync_failure_reraises(self):
        def boom():
            raise ValueError("nope")

        with self.assertRaises(ValueError):
            _run(self.breaker.call(boom))
        self.assertEqual(self.breaker.get_state()["failure_count"], 1)

    def test_async_failure_reraises(self):
        async def boom():
            raise RuntimeError("nope")

        with self.assertRaises(RuntimeError):
            _run(self.breaker.call(boom))

    def test_failure_threshold_opens_circuit(self):
        def boom():
            raise ValueError("x")

        for _ in range(2):
            with self.assertRaises(ValueError):
                _run(self.breaker.call(boom))
        self.assertEqual(self.breaker.state, cb.CircuitState.OPEN)

    def test_open_circuit_raises(self):
        self.breaker._state.state = cb.CircuitState.OPEN
        self.breaker._state.last_failure_time = cb.time.time()
        with self.assertRaises(cb.CircuitBreakerOpenError):
            _run(self.breaker.call(lambda: 1))

    def test_open_circuit_recovers_to_half_open(self):
        self.breaker._state.state = cb.CircuitState.OPEN
        self.breaker._state.last_failure_time = cb.time.time() - 100
        self.assertEqual(_run(self.breaker.call(lambda: 1)), 1)
        self.assertEqual(self.breaker.state, cb.CircuitState.HALF_OPEN)
        self.assertEqual(self.breaker._state.success_count, 1)

    def test_half_open_failure_reopens(self):
        self.breaker._state.state = cb.CircuitState.HALF_OPEN

        def boom():
            raise ValueError("recovery failed")

        with self.assertRaises(ValueError):
            _run(self.breaker.call(boom))
        self.assertEqual(self.breaker.state, cb.CircuitState.OPEN)

    def test_half_open_closes_after_successes(self):
        self.breaker._state.state = cb.CircuitState.HALF_OPEN
        self.breaker._state.failure_count = 3
        _run(self.breaker.call(lambda: 1))
        self.assertEqual(self.breaker.state, cb.CircuitState.HALF_OPEN)
        _run(self.breaker.call(lambda: 2))
        self.assertEqual(self.breaker.state, cb.CircuitState.CLOSED)
        self.assertEqual(self.breaker._state.failure_count, 0)
        self.assertEqual(self.breaker._state.success_count, 0)

    def test_provider_success_false_counts_as_failure(self):
        result = mock.Mock(success=False, error="provider down")
        returned = _run(self.breaker.call(lambda: result))
        self.assertIs(returned, result)
        self.assertEqual(self.breaker._state.failure_count, 1)
        self.assertIn("provider down", self.breaker._state.last_errors[-1][1])

    def test_provider_success_false_without_error_message(self):
        result = mock.Mock(success=False, error=None)
        _run(self.breaker.call(lambda: result))
        self.assertIn("success=False", self.breaker._state.last_errors[-1][1])

    def test_provider_success_true_counts_success(self):
        result = mock.Mock(success=True)
        _run(self.breaker.call(lambda: result))
        self.assertEqual(self.breaker._state.success_count, 1)


class ForceAndStateTests(unittest.TestCase):
    def setUp(self):
        self.breaker = cb.CircuitBreaker("x")

    def test_force_open(self):
        _run(self.breaker.force_open())
        self.assertEqual(self.breaker.state, cb.CircuitState.OPEN)
        self.assertGreater(self.breaker._state.last_failure_time, 0)

    def test_force_close(self):
        self.breaker._state.state = cb.CircuitState.OPEN
        self.breaker._state.failure_count = 4
        _run(self.breaker.force_close())
        self.assertEqual(self.breaker.state, cb.CircuitState.CLOSED)
        self.assertEqual(self.breaker._state.failure_count, 0)

    def test_get_state_limits_last_errors_to_five(self):
        for i in range(7):
            _run(self.breaker._on_failure(Exception(f"e{i}")))
        state = self.breaker.get_state()
        self.assertEqual(len(state["last_errors"]), 5)
        self.assertTrue(state["last_errors"][-1][1].startswith("e6"))
        self.assertEqual(state["total_failures"], 7)

    def test_on_failure_sync(self):
        self.breaker._on_failure_sync(Exception("boom"))
        self.assertEqual(self.breaker._state.failure_count, 1)
        self.assertEqual(self.breaker._state.total_calls, 1)

    def test_on_failure_sync_opens_half_open(self):
        self.breaker._state.state = cb.CircuitState.HALF_OPEN
        self.breaker._on_failure_sync(Exception("boom"))
        self.assertEqual(self.breaker.state, cb.CircuitState.OPEN)

    def test_on_failure_sync_threshold(self):
        self.breaker.config.failure_threshold = 1
        self.breaker._on_failure_sync(Exception("boom"))
        self.assertEqual(self.breaker.state, cb.CircuitState.OPEN)

    def test_on_success_sync(self):
        self.breaker._on_success_sync()
        self.assertEqual(self.breaker._state.success_count, 1)

    def test_on_success_sync_closes_half_open(self):
        self.breaker._state.state = cb.CircuitState.HALF_OPEN
        self.breaker._state.failure_count = 2
        self.breaker._on_success_sync()
        self.breaker._on_success_sync()
        self.assertEqual(self.breaker.state, cb.CircuitState.CLOSED)
        self.assertEqual(self.breaker._state.failure_count, 0)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self._saved = cb.circuit_breakers
        cb.circuit_breakers = {}
        self.addCleanup(setattr, cb, "circuit_breakers", self._saved)

    def test_get_circuit_breaker_is_cached(self):
        first = cb.get_circuit_breaker("a")
        second = cb.get_circuit_breaker("a")
        self.assertIs(first, second)
        self.assertIsInstance(first, cb.CircuitBreaker)

    def test_get_circuit_breaker_uses_config_on_creation(self):
        config = cb.CircuitBreakerConfig(failure_threshold=9)
        breaker = cb.get_circuit_breaker("b", config)
        self.assertEqual(breaker.config.failure_threshold, 9)
        self.assertEqual(breaker.name, "b")

    def test_get_all_circuit_states(self):
        cb.get_circuit_breaker("a")
        cb.get_circuit_breaker("b")
        states = cb.get_all_circuit_states()
        self.assertEqual({s["name"] for s in states}, {"a", "b"})


class RetryTests(unittest.TestCase):
    def test_first_attempt_success(self):
        calls = []

        @cb.retry(max_retries=2, base_delay=0.01)
        async def fn():
            calls.append(1)
            return "ok"

        self.assertEqual(_run(fn()), "ok")
        self.assertEqual(len(calls), 1)

    def test_retries_then_succeeds(self):
        attempts = {"n": 0}

        async def flaky():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise ValueError("transient")
            return "done"

        wrapped = cb.retry(max_retries=3, base_delay=0.01, backoff=2.0, jitter=0.0)(flaky)
        with mock.patch.object(cb.asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            self.assertEqual(_run(wrapped()), "done")
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(sleep.await_count, 2)

    def test_exhausted_retries_raise_last_error(self):
        async def always_fail():
            raise ValueError("still broken")

        wrapped = cb.retry(max_retries=2, base_delay=0.01, jitter=0.0)(always_fail)
        with mock.patch.object(cb.asyncio, "sleep", new=mock.AsyncMock()):
            with self.assertRaises(ValueError):
                _run(wrapped())

    def test_sync_function_support(self):
        def sync_fn():
            return "sync-ok"

        wrapped = cb.retry(max_retries=1)(sync_fn)
        self.assertEqual(_run(wrapped()), "sync-ok")

    def test_non_matching_exception_propagates(self):
        async def boom():
            raise TypeError("wrong type")

        wrapped = cb.retry(max_retries=3, exceptions=(ValueError,))(boom)
        with self.assertRaises(TypeError):
            _run(wrapped())

    def test_backoff_delay_and_jitter(self):
        async def always_fail():
            raise ValueError("x")

        wrapped = cb.retry(max_retries=1, base_delay=2.0, backoff=3.0, jitter=0.5, max_delay=10.0)(always_fail)
        with mock.patch.object(cb.asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            with mock.patch.object(cb.random, "random", return_value=0.5):
                with self.assertRaises(ValueError):
                    _run(wrapped())
        sleep.assert_awaited_once_with(2.0 + 2.0 * 0.5 * 0.5)

    def test_max_delay_caps_backoff(self):
        async def always_fail():
            raise ValueError("x")

        wrapped = cb.retry(max_retries=1, base_delay=100.0, backoff=2.0, jitter=0.0, max_delay=5.0)(always_fail)
        with mock.patch.object(cb.asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            with self.assertRaises(ValueError):
                _run(wrapped())
        sleep.assert_awaited_once_with(5.0)

    def test_wrapper_preserves_name(self):
        @cb.retry()
        async def named():
            return 1

        self.assertEqual(named.__name__, "named")


if __name__ == "__main__":
    unittest.main()
