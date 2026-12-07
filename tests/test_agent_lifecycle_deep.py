"""Deep tests for orbit/orbit/core/agent_lifecycle.py (Loop 68)."""

import unittest
from datetime import datetime, timedelta
from unittest import mock

import orbit.orbit.agents as agents_mod
from orbit.orbit.core import agent_lifecycle as al
from orbit.orbit.core.circuit_breaker import CircuitState


class GoodAgent:
    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def can_handle(self, *_a):
        return True

    def execute(self, *_a):
        return "ok"

    def _run(self, *_a):
        return "ran"


class RaisingAgent:
    def __init__(self, **kwargs):
        raise RuntimeError("cannot build")


class ManyToolsAgent:
    # Tool limits are enforced on the class, before instantiation.
    tools = list(range(9))

    def __init__(self, **kwargs):
        self.tools = list(range(9))


class WithCleanup:
    def __init__(self):
        self.cleaned = False

    def cleanup(self):
        self.cleaned = True


class WithClose:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class RaisingCleanup:
    def cleanup(self):
        raise RuntimeError("cleanup failed")


def _registry(**extra):
    return mock.patch.dict(agents_mod.AGENT_REGISTRY, extra)


class AgentInstanceTests(unittest.TestCase):
    def test_defaults_and_busy(self):
        inst = al.AgentInstance(label="A", instance=object())
        self.assertFalse(inst.is_busy())
        self.assertIsNone(inst.task_id)
        self.assertIsInstance(inst.created_at, datetime)
        self.assertGreaterEqual(inst.idle_seconds, 0)

    def test_busy_when_task_set(self):
        inst = al.AgentInstance(label="A", instance=object(), task_id="t1")
        self.assertTrue(inst.is_busy())


class CheckToolLimitTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def test_unlimited_label(self):
        self.assertTrue(self.mgr._check_tool_limit("QUEEN", object()))

    def test_default_limit_no_tools(self):
        self.assertTrue(self.mgr._check_tool_limit("UNKNOWN", object()))

    def test_tools_within_limit(self):
        class Small:
            tools = [1, 2]

        self.assertTrue(self.mgr._check_tool_limit("TAS", Small))

    def test_tools_over_limit(self):
        self.assertFalse(self.mgr._check_tool_limit("TAS", ManyToolsAgent))

    def test_dict_and_set_attributes(self):
        class DictTools:
            _tools = {"a": 1}

        class SetTools:
            _toolkit = {"a", "b"}

        self.assertTrue(self.mgr._check_tool_limit("COD", DictTools))
        self.assertTrue(self.mgr._check_tool_limit("COD", SetTools))


class CheckCircularTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def test_no_caller(self):
        self.assertTrue(self.mgr._check_circular("A", None))

    def test_cycle_detected(self):
        self.mgr._call_graph = {"B": {"A"}}
        self.assertFalse(self.mgr._check_circular("A", "B"))

    def test_no_cycle_with_loop_back(self):
        self.mgr._call_graph = {"B": {"C"}, "C": {"B"}}
        self.assertTrue(self.mgr._check_circular("Z", "B"))


class CreateOrGetTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def test_unknown_label(self):
        self.assertIsNone(self.mgr.create_or_get("NOPE"))

    def test_circuit_breaker_open(self):
        with _registry(TEST_CB=GoodAgent):
            self.mgr._get_cb("TEST_CB")._state.state = CircuitState.OPEN
            self.assertIsNone(self.mgr.create_or_get("TEST_CB"))

    def test_circular_dependency(self):
        self.mgr._call_graph = {"B": {"TEST_CYC"}}
        with _registry(TEST_CYC=GoodAgent):
            self.assertIsNone(self.mgr.create_or_get("TEST_CYC", caller="B"))

    def test_create_and_reuse_same_thread(self):
        with _registry(TEST_REUSE=GoodAgent):
            first = self.mgr.create_or_get("TEST_REUSE", foo=1)
            second = self.mgr.create_or_get("TEST_REUSE")
        self.assertIs(first, second)
        self.assertEqual(first.kwargs, {"foo": 1})
        self.assertEqual(len(self.mgr._pool), 1)

    def test_instantiate_failure_opens_breaker(self):
        with _registry(TEST_FAIL=RaisingAgent):
            self.assertIsNone(self.mgr.create_or_get("TEST_FAIL"))
        self.assertGreater(self.mgr._get_cb("TEST_FAIL")._state.failure_count, 0)

    def test_tool_limit_blocks_creation(self):
        with _registry(TAS=ManyToolsAgent):
            self.assertIsNone(self.mgr.create_or_get("TAS"))

    def test_caller_recorded_in_graph(self):
        with _registry(TEST_CALLER=GoodAgent):
            self.mgr.create_or_get("TEST_CALLER", caller="PARENT")
        self.assertIn("TEST_CALLER", self.mgr._call_graph["PARENT"])

    def test_type_limit_evicts_oldest(self):
        for i in range(al.MAX_AGENTS_PER_TYPE):
            self.mgr._pool[f"z{i}"] = al.AgentInstance(label="TEST_TYPE", instance=object())
        with _registry(TEST_TYPE=GoodAgent):
            created = self.mgr.create_or_get("TEST_TYPE")
        self.assertIsNotNone(created)

    def test_total_limit_evicts_lru(self):
        mgr = al.AgentLifecycleManager(max_concurrent=1)
        mgr._pool["x"] = al.AgentInstance(label="TEST_LRU_X", instance=object())
        with _registry(TEST_LRU_X=GoodAgent, TEST_LRU_Y=GoodAgent):
            self.assertIsNotNone(mgr.create_or_get("TEST_LRU_Y"))
        self.assertNotIn("x", mgr._pool)


class EvictionTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def test_evict_oldest_skips_busy(self):
        busy = al.AgentInstance(label="A", instance=object(), task_id="t")
        self.mgr._pool["b"] = busy
        self.mgr._evict_oldest("A")
        self.assertIn("b", self.mgr._pool)

    def test_evict_oldest_removes_idle(self):
        self.mgr._pool["a"] = al.AgentInstance(label="A", instance=object())
        self.mgr._evict_oldest("A")
        self.assertNotIn("a", self.mgr._pool)

    def test_evict_lru_all_busy(self):
        self.mgr._pool["a"] = al.AgentInstance(label="A", instance=object(), task_id="t")
        self.mgr._evict_lru()
        self.assertIn("a", self.mgr._pool)

    def test_evict_lru_removes_idle(self):
        self.mgr._pool["a"] = al.AgentInstance(label="A", instance=object())
        self.mgr._evict_lru()
        self.assertNotIn("a", self.mgr._pool)


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def test_cleanup_instance_cleanup(self):
        obj = WithCleanup()
        self.mgr._cleanup_instance(obj)
        self.assertTrue(obj.cleaned)

    def test_cleanup_instance_close(self):
        obj = WithClose()
        self.mgr._cleanup_instance(obj)
        self.assertTrue(obj.closed)

    def test_cleanup_instance_swallows_errors(self):
        with mock.patch.object(al.logger, "warning") as warn:
            self.mgr._cleanup_instance(RaisingCleanup())
        warn.assert_called_once()

    def test_cleanup_instance_no_hooks(self):
        self.mgr._cleanup_instance(object())

    def test_cleanup_idle_removes_expired(self):
        obj = WithCleanup()
        inst = al.AgentInstance(label="A", instance=obj)
        inst.last_used = datetime.now() - timedelta(seconds=al.IDLE_TIMEOUT_SECONDS + 10)
        self.mgr._pool["a"] = inst
        self.mgr._cleanup_idle()
        self.assertNotIn("a", self.mgr._pool)
        self.assertTrue(obj.cleaned)

    def test_cleanup_idle_keeps_fresh(self):
        inst = al.AgentInstance(label="A", instance=object())
        self.mgr._pool["a"] = inst
        self.mgr._cleanup_idle()
        self.assertIn("a", self.mgr._pool)


class PoolStateTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()
        self.obj = object()
        self.mgr._pool["a"] = al.AgentInstance(label="A", instance=self.obj)

    def test_mark_busy_and_idle(self):
        self.mgr.mark_busy(self.obj, "task-1")
        self.assertTrue(self.mgr._pool["a"].is_busy())
        self.mgr.mark_idle(self.obj)
        self.assertFalse(self.mgr._pool["a"].is_busy())

    def test_mark_busy_unknown_instance_is_noop(self):
        self.mgr.mark_busy(object(), "task")
        self.assertFalse(self.mgr._pool["a"].is_busy())

    def test_mark_idle_unknown_instance_is_noop(self):
        self.mgr._pool["a"].task_id = "t"
        self.mgr.mark_idle(object())
        self.assertTrue(self.mgr._pool["a"].is_busy())

    def test_record_success(self):
        self.mgr.record_success("A")
        self.assertEqual(self.mgr._pool["a"].success_count, 1)

    def test_record_failure(self):
        self.mgr.record_failure("A", "boom")
        self.assertEqual(self.mgr._pool["a"].error_count, 1)

    def test_remove_idle_agent(self):
        obj = WithCleanup()
        self.mgr._pool["a"].instance = obj
        self.assertTrue(self.mgr.remove_agent("A"))
        self.assertTrue(obj.cleaned)

    def test_remove_busy_agent_fails(self):
        self.mgr._pool["a"].task_id = "t"
        with mock.patch.object(al.logger, "warning"):
            self.assertFalse(self.mgr.remove_agent("A"))

    def test_remove_missing_agent_fails(self):
        self.assertFalse(self.mgr.remove_agent("missing"))

    def test_get_status(self):
        status = self.mgr.get_status()
        self.assertEqual(status["total_instances"], 1)
        self.assertEqual(status["by_type"], {"A": 1})
        self.assertEqual(status["max_concurrent"], al.MAX_CONCURRENT_AGENTS)

    def test_get_status_with_breaker(self):
        self.mgr._get_cb("A")
        self.assertIn("A", self.mgr.get_status()["circuit_breakers"])


class AuthorizeTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def _patch(self, allowed, policy_allowed):
        gcm = mock.patch("orbit.orbit.core.capabilities.get_capability_manager")
        gpe = mock.patch("orbit.orbit.core.policy_engine.get_policy_engine")
        m1, m2 = gcm.start(), gpe.start()
        self.addCleanup(mock.patch.stopall)
        m1.return_value.check.return_value = allowed
        m2.return_value.check.return_value = mock.Mock(allowed=policy_allowed)

    def test_authorized(self):
        self._patch(True, True)
        self.assertTrue(self.mgr.authorize_task("A", "t", "cap"))

    def test_capability_denied_warns(self):
        self._patch(False, True)
        with mock.patch.object(al.logger, "warning") as warn:
            self.assertFalse(self.mgr.authorize_task("A", "t", "cap"))
        warn.assert_called_once()

    def test_policy_denied(self):
        self._patch(True, False)
        self.assertFalse(self.mgr.authorize_task("A", "t", "cap"))


class RunTestSuiteTests(unittest.TestCase):
    def setUp(self):
        self.mgr = al.AgentLifecycleManager()

    def test_unknown_label(self):
        result = self.mgr.run_test_suite("NOPE")
        self.assertFalse(result["passed"])
        self.assertEqual(result["tests"], [])

    def test_instantiate_failure(self):
        with _registry(TEST_BAD=RaisingAgent):
            result = self.mgr.run_test_suite("TEST_BAD")
        self.assertFalse(result["passed"])
        self.assertFalse(result["tests"][0]["passed"])

    def test_success(self):
        with _registry(TEST_GOOD=GoodAgent):
            result = self.mgr.run_test_suite("TEST_GOOD")
        self.assertTrue(result["passed"])
        names = {t["name"] for t in result["tests"]}
        self.assertIn("instantiate", names)
        self.assertIn("has_execute", names)

    def test_missing_methods_fail(self):
        class Bare:
            def __init__(self, **kwargs):
                pass

        with _registry(TEST_BARE=Bare):
            result = self.mgr.run_test_suite("TEST_BARE")
        self.assertFalse(result["passed"])


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._orig = al._lifecycle
        al._lifecycle = None
        self.addCleanup(setattr, al, "_lifecycle", self._orig)

    def test_get_lifecycle_singleton(self):
        first = al.get_lifecycle()
        second = al.get_lifecycle()
        self.assertIs(first, second)

    def test_init_lifecycle_replaces(self):
        al.get_lifecycle()
        new = al.init_lifecycle(max_concurrent=5)
        self.assertEqual(new._max_concurrent, 5)
        self.assertIs(al.get_lifecycle(), new)


if __name__ == "__main__":
    unittest.main()
