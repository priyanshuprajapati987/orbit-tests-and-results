"""Deep tests for orbit/orbit/core/task_budget.py (Loop 73)."""

from __future__ import annotations

import time

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def tb(monkeypatch):
    import orbit.orbit.core.task_budget as mod

    monkeypatch.setattr(mod, "_budget", None)
    return mod


def _budget(tb, **limits):
    return tb.TaskBudget(tb.BudgetLimits(**limits))


class TestEnvHelpers:
    def test_env_int_valid(self, tb, monkeypatch):
        monkeypatch.setenv("ORBIT_TEST_INT", "7")
        assert tb._env_int("ORBIT_TEST_INT", 3) == 7

    def test_env_int_invalid(self, tb, monkeypatch):
        monkeypatch.setenv("ORBIT_TEST_INT", "nope")
        monkeypatch.setenv("ORBIT_TEST_INT_NONE", "")
        assert tb._env_int("ORBIT_TEST_INT", 3) == 3
        assert tb._env_int("ORBIT_TEST_INT_NONE", 4) == 4
        assert tb._env_int("ORBIT_TEST_INT_MISSING", 5) == 5

    def test_env_float_valid(self, tb, monkeypatch):
        monkeypatch.setenv("ORBIT_TEST_FLOAT", "1.5")
        assert tb._env_float("ORBIT_TEST_FLOAT", 2.5) == 1.5

    def test_env_float_invalid(self, tb, monkeypatch):
        monkeypatch.setenv("ORBIT_TEST_FLOAT", "x")
        assert tb._env_float("ORBIT_TEST_FLOAT", 2.5) == 2.5
        assert tb._env_float("ORBIT_TEST_FLOAT_MISSING", 3.5) == 3.5


class TestLimits:
    def test_defaults_and_dict(self, tb):
        limits = tb.BudgetLimits()
        data = limits.as_dict()
        assert set(data) == {
            "max_iterations",
            "max_runtime_s",
            "max_retries",
            "max_cost_usd",
            "max_tool_calls",
            "max_agent_hops",
            "semantic_loop_threshold",
        }
        assert data["max_iterations"] == 12
        assert data["max_runtime_s"] == 300.0

    def test_env_overrides(self, tb, monkeypatch):
        monkeypatch.setenv("ORBIT_BUDGET_MAX_ITERATIONS", "3")
        monkeypatch.setenv("ORBIT_BUDGET_MAX_RUNTIME_S", "1.25")
        monkeypatch.setenv("ORBIT_BUDGET_MAX_RETRIES", "2")
        monkeypatch.setenv("ORBIT_BUDGET_MAX_COST_USD", "0.5")
        monkeypatch.setenv("ORBIT_BUDGET_MAX_TOOL_CALLS", "9")
        monkeypatch.setenv("ORBIT_BUDGET_MAX_AGENT_HOPS", "4")
        monkeypatch.setenv("ORBIT_BUDGET_SEMANTIC_LOOP_N", "6")
        limits = tb.BudgetLimits()
        assert limits.max_iterations == 3
        assert limits.max_runtime_s == 1.25
        assert limits.max_retries == 2
        assert limits.max_cost_usd == 0.5
        assert limits.max_tool_calls == 9
        assert limits.max_agent_hops == 4
        assert limits.semantic_loop_threshold == 6

    def test_set_limits_updates_known_keys_only(self, tb):
        budget = _budget(tb)
        data = budget.set_limits(max_iterations=50, unknown_key=1, max_cost_usd="wrong")
        assert data["max_iterations"] == 50
        assert data["max_cost_usd"] == 1.0
        assert "unknown_key" not in data
        assert budget.limits.max_iterations == 50
        assert budget.get_limits()["max_iterations"] == 50

    def test_usage_runtime_is_positive(self, tb):
        usage = tb.TaskUsage(task_id="t", started_at=time.time() - 2)
        assert usage.runtime_s() >= 1.9


class TestRecording:
    def test_record_iteration_accumulates_cost(self, tb):
        budget = _budget(tb)
        budget.record_iteration("t", 0.25)
        budget.record_iteration("t", 0.25)
        budget.record_iteration("t", -5.0)
        usage = budget.get_task("t")
        assert usage["iterations"] == 3
        assert usage["cost_usd"] == 0.5

    def test_record_counters(self, tb):
        budget = _budget(tb)
        budget.record_retry("t")
        budget.record_tool_call("t")
        budget.record_agent_hop("t")
        usage = budget.get_task("t")
        assert usage["retries"] == 1
        assert usage["tool_calls"] == 1
        assert usage["agent_hops"] == 1

    def test_record_action_sets_loop_at_threshold(self, tb):
        budget = _budget(tb, semantic_loop_threshold=2)
        budget.record_action("t", "agent", "act", "res")
        assert budget.get_task("t")["loop_detected"] is False
        budget.record_action("t", "agent", "act", "res")
        assert budget.get_task("t")["loop_detected"] is True

    def test_record_action_hashes_result_case(self, tb):
        budget = _budget(tb, semantic_loop_threshold=2)
        budget.record_action("t", "agent", "act", "same")
        budget.record_action("t", "agent", "act", "same")
        budget.record_action("t", "agent", "act", "different")
        usage = budget.get_task("t")
        assert usage["loop_detected"] is True
        assert len(budget._tasks["t"].action_hashes) == 2

    def test_record_action_none_result(self, tb):
        budget = _budget(tb)
        budget.record_action("t", "agent", "act", None)
        assert budget.get_task("t")["iterations"] == 0

    @pytest.mark.parametrize(
        "method",
        ["record_iteration", "record_retry", "record_tool_call", "record_agent_hop"],
    )
    def test_recording_failures_are_swallowed(self, tb, monkeypatch, method):
        budget = _budget(tb)

        def boom(task_id):
            raise RuntimeError("locked")

        monkeypatch.setattr(budget, "_usage_unlocked", boom)
        getattr(budget, method)("t")
        assert budget.get_active() == {}

    def test_record_action_failure_swallowed(self, tb, monkeypatch):
        budget = _budget(tb)

        def boom(task_id):
            raise RuntimeError("locked")

        monkeypatch.setattr(budget, "_usage_unlocked", boom)
        budget.record_action("t", "a", "b", "c")


class TestFinish:
    def test_finish_moves_to_finished(self, tb):
        budget = _budget(tb)
        budget.record_iteration("t")
        budget.finish("t")
        assert budget.get_active() == {}
        assert budget.get_task("t")["iterations"] == 1
        assert budget.get_stats()["finished_tasks"] == 1

    def test_finish_unknown_is_noop(self, tb):
        budget = _budget(tb)
        budget.finish("nope")
        assert budget.get_stats()["finished_tasks"] == 0

    def test_finish_rings_oldest(self, tb):
        budget = _budget(tb)
        budget._max_finished = 2
        for task_id in ("a", "b", "c"):
            budget.record_iteration(task_id)
            budget.finish(task_id)
        assert budget.get_stats()["finished_tasks"] == 2
        assert budget.get_task("a") is None
        assert budget.get_task("c") is not None

    def test_finish_failure_swallowed(self, tb):
        budget = _budget(tb)

        class BoomDict(dict):
            def pop(self, *args, **kwargs):
                raise RuntimeError("boom")

        budget._tasks = BoomDict()
        budget.finish("t")


class TestCheck:
    def test_no_active_task(self, tb):
        assert _budget(tb).check("nope") == {"allowed": True, "reason": "no_active_task"}

    def test_allowed_returns_usage_and_remaining(self, tb):
        budget = _budget(tb, max_iterations=5, max_retries=4, max_tool_calls=10, max_agent_hops=3)
        budget.record_iteration("t")
        budget.record_tool_call("t")
        result = budget.check("t")
        assert result["allowed"] is True
        assert result["reason"] == ""
        assert result["usage"]["iterations"] == 1
        assert result["remaining"]["iterations"] == 4
        assert result["remaining"]["tool_calls"] == 9
        assert result["remaining"]["agent_hops"] == 3

    def test_semantic_loop_blocks_first(self, tb):
        budget = _budget(tb, semantic_loop_threshold=1)
        budget.record_action("t", "a", "b", "c")
        result = budget.check("t")
        assert result["allowed"] is False
        assert result["reason"] == "semantic_loop"
        assert result["task_id"] == "t"

    @pytest.mark.parametrize(
        "limit_kwarg,method,value,reason",
        [
            ("max_iterations", "record_iteration", 1, "max_iterations"),
            ("max_retries", "record_retry", 1, "max_retries"),
            ("max_cost_usd", "record_iteration", 1.0, "max_cost"),
            ("max_tool_calls", "record_tool_call", 1, "max_tool_calls"),
            ("max_agent_hops", "record_agent_hop", 1, "max_agent_hops"),
        ],
    )
    def test_each_limit_blocks(self, tb, limit_kwarg, method, value, reason):
        budget = _budget(tb, **{limit_kwarg: 1})
        if method == "record_iteration" and isinstance(value, float):
            budget.record_iteration("t", value)
        else:
            getattr(budget, method)("t")
        result = budget.check("t")
        assert result["allowed"] is False
        assert result["reason"] == reason
        assert budget._tasks["t"].blocked_reason == reason

    def test_runtime_limit_blocks(self, tb):
        budget = _budget(tb, max_runtime_s=10.0)
        budget.record_iteration("t")
        budget._tasks["t"].started_at = time.time() - 100
        result = budget.check("t")
        assert result["allowed"] is False
        assert result["reason"] == "max_runtime"

    def test_blocked_reason_is_sticky(self, tb):
        budget = _budget(tb, max_iterations=1)
        budget.record_iteration("t")
        assert budget.check("t")["reason"] == "max_iterations"
        budget.limits.max_iterations = 99
        budget.limits.max_retries = 1
        budget.record_retry("t")
        result = budget.check("t")
        assert result["reason"] == "max_retries"
        assert budget._tasks["t"].blocked_reason == "max_iterations"

    def test_check_failure_is_fail_open(self, tb, monkeypatch):
        budget = _budget(tb)
        budget.record_iteration("t")

        def boom(usage):
            raise RuntimeError("boom")

        monkeypatch.setattr(budget, "_usage_locked", boom)
        assert budget.check("t") == {"allowed": True, "reason": "fail_open"}


class TestIntrospection:
    def test_get_active_and_stats(self, tb):
        budget = _budget(tb)
        budget.record_iteration("a")
        budget.record_retry("b")
        budget.record_action("c", "x", "y", "z")
        budget.record_action("c", "x", "y", "z")
        budget.record_action("c", "x", "y", "z")
        active = budget.get_active()
        assert set(active) == {"a", "b", "c"}
        stats = budget.get_stats()
        assert stats["active_tasks"] == 3
        assert stats["finished_tasks"] == 0
        assert stats["loop_detected_tasks"] == 1
        assert stats["limits"]["max_iterations"] == 12

    def test_get_task_unknown(self, tb):
        assert _budget(tb).get_task("missing") is None

    def test_reset_for_tests(self, tb):
        budget = _budget(tb)
        budget.record_iteration("a")
        budget.finish("a")
        budget.reset_for_tests()
        assert budget.get_active() == {}
        assert budget.get_stats()["finished_tasks"] == 0


class TestSingleton:
    def test_singleton(self, tb):
        first = tb.get_task_budget()
        second = tb.get_task_budget()
        assert first is second
        assert isinstance(first, tb.TaskBudget)
