"""Deep tests for orbit/orbit/core/agent_contract.py (Loop 53/5)."""
import time
import unittest
from unittest import mock

from orbit.orbit.core import agent_contract as ac


class _Ok:
    label = "FAKE"
    metrics = {"calls": 1}

    def execute(self, text, context=None):
        self.seen = (text, context)
        return f"echo:{text}"


class _NonStr:
    label = "NUM"

    def execute(self, text, context=None):
        return 42


class _NoneAgent:
    label = "NONE"

    def execute(self, text, context=None):
        return None


class _Boom:
    label = "BOOM"

    def execute(self, text, context=None):
        raise RuntimeError("kaput")


class _Slow:
    label = "SLOW"

    def execute(self, text, context=None):
        time.sleep(0.4)
        return "late"


class RequestTests(unittest.TestCase):
    def test_validate(self):
        self.assertEqual(ac.AgentRequest(text="  ").validate(), "text must be a non-empty string")
        self.assertEqual(ac.AgentRequest(text=123).validate(), "text must be a non-empty string")
        self.assertIn("timeout_s", ac.AgentRequest(text="x", timeout_s=0).validate())
        self.assertIn("timeout_s", ac.AgentRequest(text="x", timeout_s=901).validate())
        self.assertIn("permissions", ac.AgentRequest(text="x", permissions="root").validate())
        self.assertIsNone(ac.AgentRequest(text="x", timeout_s=60).validate())

    def test_defaults(self):
        req = ac.AgentRequest(text="hi")
        self.assertEqual(req.permissions, "read")
        self.assertEqual(req.context, {})
        self.assertEqual(len(req.trace_id), 12)


class ResultTests(unittest.TestCase):
    def test_to_dict(self):
        r = ac.AgentResult(ok=True, output="x", agent_label="A", elapsed_ms=1.234,
                           trace_id="t", metrics_snapshot={"n": 1})
        self.assertEqual(r.to_dict(), {
            "ok": True, "output": "x", "agent_label": "A", "elapsed_ms": 1.2,
            "trace_id": "t", "error": "", "timed_out": False, "metrics": {"n": 1}})


class GetAgentTests(unittest.TestCase):
    def test_unknown(self):
        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {"QUEEN": object}), \
                self.assertRaises(KeyError) as cm:
            ac.get_agent("ghost")
        self.assertIn("unknown agent", str(cm.exception))

    def test_lookup_case_insensitive(self):
        made = []

        class FakeAgent:
            def __init__(self):
                made.append(1)

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {"QUEEN": FakeAgent}):
            agent = ac.get_agent("  queen ")
        self.assertIsInstance(agent, FakeAgent)
        self.assertEqual(made, [1])


class RunInstanceTests(unittest.TestCase):
    def test_invalid_request(self):
        res = ac.run_agent_instance(_Ok(), ac.AgentRequest(text=""))
        self.assertFalse(res.ok)
        self.assertEqual(res.elapsed_ms, 0.0)
        self.assertIn("invalid_request", res.error)

    def test_invalid_request_no_label(self):
        class NoLabel:
            def execute(self, text, context=None):
                return "x"

        res = ac.run_agent_instance(NoLabel(), ac.AgentRequest(text=""))
        self.assertEqual(res.agent_label, "?")

    def test_success(self):
        agent = _Ok()
        res = ac.run_agent_instance(agent, ac.AgentRequest(text="hi", context={"k": 1}))
        self.assertTrue(res.ok)
        self.assertEqual(res.output, "echo:hi")
        self.assertEqual(res.agent_label, "FAKE")
        self.assertEqual(res.metrics_snapshot, {"calls": 1})
        self.assertEqual(agent.seen, ("hi", {"k": 1}))

    def test_non_string_output(self):
        res = ac.run_agent_instance(_NonStr(), ac.AgentRequest(text="n"))
        self.assertTrue(res.ok)
        self.assertEqual(res.output, "42")
        self.assertEqual(res.metrics_snapshot, {})

    def test_none_output(self):
        res = ac.run_agent_instance(_NoneAgent(), ac.AgentRequest(text="n"))
        self.assertFalse(res.ok)
        self.assertEqual(res.output, "")
        self.assertEqual(res.error, "agent_returned_none")

    def test_truncation(self):
        with mock.patch.object(ac, "_MAX_OUTPUT_CHARS", 5):
            res = ac.run_agent_instance(_Ok(), ac.AgentRequest(text="abcdefgh"))
        self.assertEqual(res.output, "echo:…[truncated]")

    def test_timeout(self):
        with mock.patch.object(ac.logger, "warning") as warn:
            res = ac.run_agent_instance(_Slow(), ac.AgentRequest(text="x", timeout_s=0.05))
        self.assertFalse(res.ok)
        self.assertTrue(res.timed_out)
        self.assertEqual(res.error, "agent_timeout after 0s")
        warn.assert_called_once()

    def test_exception(self):
        with mock.patch.object(ac.logger, "exception"):
            res = ac.run_agent_instance(_Boom(), ac.AgentRequest(text="x"))
        self.assertFalse(res.ok)
        self.assertFalse(res.timed_out)
        self.assertEqual(res.error, "agent_error: RuntimeError: kaput")

    def test_diagnostics_failure_is_swallowed(self):
        # The except/pass in _diag_fire_and_forget must never leak into the call.
        with mock.patch("orbit.orbit.core.diagnostics.record_diag",
                        side_effect=RuntimeError("diag down")):
            res = ac.run_agent_instance(_Ok(), ac.AgentRequest(text="x"))
        self.assertTrue(res.ok)
        self.assertEqual(res.output, "echo:x")

    def test_diagnostics_records_event(self):
        with mock.patch("orbit.orbit.core.diagnostics.record_diag") as rec:
            ac.run_agent_instance(_Ok(), ac.AgentRequest(text="x"))
        rec.assert_called_once()
        self.assertEqual(rec.call_args.args[0], "agent_contract")


class RunAgentTests(unittest.TestCase):
    def test_invalid_request_short_circuits(self):
        called = []
        with mock.patch.object(ac, "get_agent", side_effect=lambda k: called.append(k)):
            res = ac.run_agent("FAKE", ac.AgentRequest(text=""))
        self.assertFalse(res.ok)
        self.assertIn("invalid_request", res.error)
        self.assertEqual(called, [])

    def test_unknown_agent(self):
        res = ac.run_agent("NOPE_NOT_AN_AGENT", ac.AgentRequest(text="x"))
        self.assertFalse(res.ok)
        self.assertIn("unknown agent", res.error)

    def test_success_and_context_defaults(self):
        agent = _Ok()

        class Registry(dict):
            def get(self, key, default=None):
                return type("C", (), {"__call__": lambda self: agent})

        with mock.patch.object(ac, "get_agent", return_value=agent) as ga:
            res = ac.run_agent("FAKE", ac.AgentRequest(text="hi", context={"keep": 1}))
        self.assertTrue(res.ok)
        ga.assert_called_once_with("FAKE")
        self.assertEqual(agent.seen[1]["keep"], 1)
        self.assertEqual(agent.seen[1]["permissions"], "read")
        self.assertTrue(agent.seen[1]["trace_id"])

    def test_existing_context_keys_preserved(self):
        agent = _Ok()
        with mock.patch.object(ac, "get_agent", return_value=agent):
            ac.run_agent("FAKE", ac.AgentRequest(
                text="hi", context={"permissions": "act", "trace_id": "fixed"}))
        self.assertEqual(agent.seen[1]["permissions"], "act")
        self.assertEqual(agent.seen[1]["trace_id"], "fixed")

    def test_non_dict_context_passed_through(self):
        agent = _Ok()
        with mock.patch.object(ac, "get_agent", return_value=agent):
            ac.run_agent("FAKE", ac.AgentRequest(text="hi", context="legacy"))
        self.assertEqual(agent.seen[1], "legacy")


if __name__ == "__main__":
    unittest.main()
