"""Deep tests for orbit/orbit/core/mission_engine.py (Task 2 wiring).

Covers goal routing through SmartRouter (best-effort, capped, never raising)
and the pre-dispatch step gate (fail-closed: an unverifiable step is refused
before the executor sees it).
"""

import unittest
from unittest import mock

from orbit.core import mission_engine as me

# ── fakes ───────────────────────────────────────────────────────────────


class FakeRouter:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def route(self, text, history=None):
        self.calls.append(text)
        return self.payload


class FakeOrchestrator:
    """Minimal orchestrator exposing only the callback hook."""

    def __init__(self):
        self.cb = None
        self.set_callback_calls = 0

    def set_callback(self, cb=None):
        self.set_callback_calls += 1
        self.cb = cb


class StubResult:
    def __init__(self, data):
        self._data = data

    def to_dict(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


def _router_patch(router):
    """Patch the router factory on both import styles of the module."""
    return mock.patch(
        "orbit.core.smart_router.get_smart_router", return_value=router
    )


# ── StepApprovalRequired ────────────────────────────────────────────────


class StepApprovalRequiredTests(unittest.TestCase):
    def test_defaults(self):
        exc = me.StepApprovalRequired("because")
        self.assertEqual(str(exc), "because")
        self.assertEqual(exc.reason, "because")
        self.assertEqual(exc.stage, "executing")

    def test_custom_stage(self):
        exc = me.StepApprovalRequired("nope", stage="planning")
        self.assertEqual(exc.stage, "planning")


# ── route_goal ──────────────────────────────────────────────────────────


class RouteGoalTests(unittest.TestCase):
    def test_none_goal(self):
        self.assertEqual(me.route_goal(None), {})

    def test_blank_goal(self):
        self.assertEqual(me.route_goal("   "), {})

    def test_empty_string(self):
        self.assertEqual(me.route_goal(""), {})

    def test_router_unavailable_is_fail_open(self):
        with mock.patch(
            "orbit.core.smart_router.get_smart_router",
            side_effect=RuntimeError("no router"),
        ):
            self.assertEqual(me.route_goal("build a website"), {})

    def test_result_without_to_dict_is_dropped(self):
        with _router_patch(FakeRouter(object())):
            self.assertEqual(me.route_goal("build a website"), {})

    def test_to_dict_raising_is_dropped(self):
        with _router_patch(FakeRouter(StubResult(RuntimeError("boom")))):
            self.assertEqual(me.route_goal("build a website"), {})

    def test_to_dict_non_dict_is_dropped(self):
        with _router_patch(FakeRouter(StubResult(["nope"]))):
            self.assertEqual(me.route_goal("build a website"), {})

    def test_agents_are_capped(self):
        payload = StubResult(
            {
                "agents": [{"label": f"a{i}", "score": 1.0, "reason": "r"} for i in range(9)],
                "features": [],
                "intent": "chat",
            }
        )
        with _router_patch(FakeRouter(payload)):
            data = me.route_goal("build a website")
        self.assertEqual(len(data["agents"]), me.MAX_ROUTE_AGENTS)
        self.assertEqual(data["agents"][0]["label"], "a0")
        self.assertEqual(data["source"], "smart_router")

    def test_non_list_agents_become_empty(self):
        with _router_patch(FakeRouter(StubResult({"agents": "nope"}))):
            data = me.route_goal("build a website")
        self.assertEqual(data["agents"], [])

    def test_missing_agents_become_empty(self):
        with _router_patch(FakeRouter(StubResult({"intent": "chat"}))):
            data = me.route_goal("build a website")
        self.assertEqual(data["agents"], [])

    def test_existing_source_is_preserved(self):
        with _router_patch(FakeRouter(StubResult({"agents": [], "source": "cached"}))):
            data = me.route_goal("build a website")
        self.assertEqual(data["source"], "cached")

    def test_real_router_is_used_for_a_real_goal(self):
        data = me.route_goal("scan the ports on this machine")
        self.assertIsInstance(data, dict)
        self.assertEqual(data.get("source"), "smart_router")
        self.assertIsInstance(data.get("agents"), list)
        self.assertLessEqual(len(data["agents"]), me.MAX_ROUTE_AGENTS)


# ── install_step_gate ───────────────────────────────────────────────────


class InstallStepGateTests(unittest.TestCase):
    def test_none_orchestrator(self):
        self.assertFalse(me.install_step_gate(None, lambda t, n: None))

    def test_orchestrator_without_set_callback(self):
        self.assertFalse(me.install_step_gate(object(), lambda t, n: None))

    def test_set_callback_raising(self):
        orch = mock.MagicMock()
        orch.set_callback.side_effect = RuntimeError("nope")
        self.assertFalse(me.install_step_gate(orch, lambda t, n: None))

    def test_happy_path_installs_callback(self):
        orch = FakeOrchestrator()
        self.assertTrue(me.install_step_gate(orch, lambda t, n: None))
        self.assertEqual(orch.set_callback_calls, 1)
        self.assertIsNotNone(orch.cb)

    def test_non_executing_stage_is_ignored(self):
        assessor = mock.MagicMock(return_value="dangerous")
        orch = FakeOrchestrator()
        me.install_step_gate(orch, assessor)
        orch.cb("planning", "Creating execution plan...")
        orch.cb("reviewing", "Reviewing subtask 1...")
        assessor.assert_not_called()

    def test_safe_step_is_dispatched(self):
        orch = FakeOrchestrator()
        me.install_step_gate(orch, lambda text, name: None)
        orch.cb("executing", "Subtask 1: memory")  # must not raise

    def test_no_assessor_means_no_gate(self):
        orch = FakeOrchestrator()
        me.install_step_gate(orch, None)
        orch.cb("executing", "Subtask 1: delete all files")

    def test_dangerous_step_is_refused(self):
        orch = FakeOrchestrator()
        me.install_step_gate(orch, lambda text, name: "delete is dangerous")
        with self.assertRaises(me.StepApprovalRequired) as ctx:
            orch.cb("executing", "Subtask 1: delete all files")
        self.assertEqual(ctx.exception.reason, "delete is dangerous")
        self.assertEqual(ctx.exception.stage, "executing")

    def test_assessor_receives_text_and_name(self):
        seen = {}

        def assessor(text, name):
            seen["text"] = text
            seen["name"] = name
            return None

        orch = FakeOrchestrator()
        me.install_step_gate(orch, assessor)
        orch.cb("executing", "Subtask 7: system_change")
        self.assertEqual(seen["text"], "Subtask 7: system_change")
        self.assertEqual(seen["name"], "step")

    def test_assessor_failure_fails_closed(self):
        def assessor(text, name):
            raise RuntimeError("assessor broken")

        orch = FakeOrchestrator()
        me.install_step_gate(orch, assessor)
        with self.assertRaises(me.StepApprovalRequired) as ctx:
            orch.cb("executing", "Subtask 1: memory")
        self.assertIn("approval check failed", ctx.exception.reason)

    def test_on_event_sees_every_stage(self):
        events = []
        orch = FakeOrchestrator()
        me.install_step_gate(
            orch, lambda t, n: None, on_event=lambda st, msg: events.append((st, msg))
        )
        orch.cb("planning", "plan")
        orch.cb("executing", "Subtask 1: memory")
        orch.cb("synthesizing", "synth")
        self.assertEqual([e[0] for e in events], ["planning", "executing", "synthesizing"])

    def test_on_event_failure_never_blocks_dispatch(self):
        def on_event(stage, msg):
            raise RuntimeError("ui broken")

        orch = FakeOrchestrator()
        me.install_step_gate(orch, lambda t, n: None, on_event=on_event)
        orch.cb("executing", "Subtask 1: memory")  # must not raise

    def test_on_event_failure_still_gates_dangerous_step(self):
        def on_event(stage, msg):
            raise RuntimeError("ui broken")

        orch = FakeOrchestrator()
        me.install_step_gate(orch, lambda t, n: "high impact", on_event=on_event)
        with self.assertRaises(me.StepApprovalRequired):
            orch.cb("executing", "Subtask 1: system_change")


if __name__ == "__main__":
    unittest.main()
