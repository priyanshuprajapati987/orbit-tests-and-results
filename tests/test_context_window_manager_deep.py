"""Deep tests for orbit/orbit/core/context_window_manager.py (Loop 49/5)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import context_window_manager as cwm


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.file = self.d / "ctx.json"
        self.m = cwm.ContextWindowManager(storage_file=str(self.file), provider="default")


class LoadSaveTests(Base):
    def test_load_missing(self):
        self.assertEqual(self.m._allocations, {})
        self.assertEqual(self.m._requests, [])

    def test_load_existing(self):
        data = {
            "allocations": {
                "A": {"agent_id": "A", "allocated_tokens": 100, "used_tokens": 10, "priority": 5, "reserved": 0, "last_updated": 1.0}
            },
            "system_prompt_tokens": 200,
            "requests": [{"request_id": "r1", "agent_id": "A", "requested_tokens": 50, "granted_tokens": 50, "status": "granted", "timestamp": 1.0}],
        }
        self.file.write_text(json.dumps(data), encoding="utf-8")
        m2 = cwm.ContextWindowManager(storage_file=str(self.file))
        self.assertIn("A", m2._allocations)
        self.assertEqual(m2._system_prompt_tokens, 200)
        self.assertEqual(len(m2._requests), 1)

    def test_load_corrupt(self):
        self.file.write_text("{bad", encoding="utf-8")
        m2 = cwm.ContextWindowManager(storage_file=str(self.file))
        self.assertEqual(m2._allocations, {})

    def test_save_failure_logs(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("disk")), \
                mock.patch.object(cwm.logger, "error") as err:
            self.m.register_agent("A")
        err.assert_called()


class AllocationTests(Base):
    def test_provider_limit(self):
        m = cwm.ContextWindowManager(storage_file=str(self.d / "g.json"), provider="gemini")
        self.assertEqual(m._total_limit, 32000)
        m2 = cwm.ContextWindowManager(storage_file=str(self.d / "x.json"), provider="unknown")
        self.assertEqual(m2._total_limit, 16000)

    def test_register_and_priority(self):
        a = self.m.register_agent("QUEEN")
        self.assertEqual(a.priority, 10)
        self.m.register_agent("QUEEN", priority=1)
        self.assertEqual(self.m._allocations["QUEEN"].priority, 1)

    def test_register_default_priority(self):
        a = self.m.register_agent("UNKNOWN_AGENT")
        self.assertEqual(a.priority, 3)

    def test_set_system_prompt(self):
        self.m.register_agent("A")
        self.m.set_system_prompt(1000)
        self.assertEqual(self.m._system_prompt_tokens, 1000)

    def test_rebalance_reserves(self):
        self.m.register_agent("A", priority=5)
        self.m.register_agent("B", priority=1)
        self.m._allocations["A"].reserved = 5000
        self.m._rebalance()
        self.assertGreaterEqual(self.m._allocations["A"].allocated_tokens, 5000)

    def test_available_tokens_floor(self):
        self.m._system_prompt_tokens = 999999
        self.assertEqual(self.m._available_tokens(), 0)


class RequestUsageTests(Base):
    def test_request_registers_unknown_agent(self):
        cr = self.m.request_tokens("NEW", 100)
        self.assertIn("NEW", self.m._allocations)
        self.assertEqual(cr.status, "granted")
        self.assertGreater(cr.granted_tokens, 0)

    def test_request_denied_when_no_space(self):
        self.m._system_prompt_tokens = self.m._total_limit
        cr = self.m.request_tokens("A", 100)
        self.assertEqual(cr.status, "denied")
        self.assertEqual(cr.granted_tokens, 0)

    def test_request_cap_half_total(self):
        cr = self.m.request_tokens("A", 999999)
        self.assertLessEqual(cr.granted_tokens, self.m._total_limit // 2)

    def test_requests_trimmed(self):
        self.m._requests = [cwm.ContextRequest(request_id=str(i), agent_id="A", requested_tokens=1) for i in range(200)]
        self.m.request_tokens("A", 10)
        self.assertLessEqual(len(self.m._requests), 200)

    def test_report_usage(self):
        self.m.register_agent("A")
        self.m.report_usage("A", 42)
        self.assertEqual(self.m._allocations["A"].used_tokens, 42)
        self.m.report_usage("NOPE", 1)  # no-op

    def test_release(self):
        self.m.register_agent("A")
        self.m.request_tokens("A", 100)
        self.m.report_usage("A", 50)
        self.m.release("A")
        a = self.m._allocations["A"]
        self.assertEqual(a.allocated_tokens, 0)
        self.assertEqual(a.used_tokens, 0)
        self.m.release("NOPE")  # no-op

    def test_get_allocation(self):
        self.m.register_agent("A")
        d = self.m.get_allocation("A")
        self.assertEqual(d["agent_id"], "A")
        self.assertIsNone(self.m.get_allocation("NOPE"))


class OverviewStatsTests(Base):
    def test_overview(self):
        self.m.register_agent("A")
        self.m.request_tokens("A", 100)
        ov = self.m.get_overview()
        self.assertEqual(ov["provider"], "default")
        self.assertEqual(ov["agents"], 1)
        self.assertIn("A", ov["allocations"])

    def test_stats(self):
        self.m.register_agent("A")
        self.m.request_tokens("A", 100)
        self.m._system_prompt_tokens = self.m._total_limit
        self.m.request_tokens("B", 100)  # denied
        st = self.m.get_stats()
        self.assertEqual(st["total_requests"], 2)
        self.assertGreaterEqual(st["granted"], 1)
        self.assertGreaterEqual(st["denied"], 1)
        self.assertIn("available", st)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(cwm, "_manager", None):
            with mock.patch.object(cwm, "ContextWindowManager", side_effect=lambda **kw: mock.MagicMock()):
                a = cwm.get_context_manager()
                b = cwm.get_context_manager()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
