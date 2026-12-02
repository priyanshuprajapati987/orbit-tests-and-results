"""Deep tests for orbit/orbit/core/failure_capture.py (Loop 47/5)."""
import sys
import time
import types
import unittest
from unittest import mock

from orbit.orbit.core import failure_capture as fc


def _orch(result=None):
    orch = mock.MagicMock()
    orch.process_failure.return_value = result if result is not None else {
        "lesson_id": "L1", "test_id": "T1", "skill_id": "S1",
    }
    return orch


class _FakeModMixin:
    def fake_module(self, orch):
        mod = types.ModuleType("orbit.orbit.core.self_improvement_v2")
        mod.get_self_improvement_orchestrator = lambda: orch
        return mock.patch.dict(sys.modules, {"orbit.orbit.core.self_improvement_v2": mod})


class ClassifyTests(unittest.TestCase):
    def test_categories(self):
        self.assertEqual(fc.classify_error("request timeout"), "timeout")
        self.assertEqual(fc.classify_error("empty response from model"), "empty_response")
        self.assertEqual(fc.classify_error("HTTP 429 rate limit"), "provider_error")
        self.assertEqual(fc.classify_error("I refuse to do that"), "refusal")
        self.assertEqual(fc.classify_error("tool execution failed"), "tool_failure")
        self.assertEqual(fc.classify_error("blocked by kill switch"), "blocked")

    def test_unknown(self):
        self.assertEqual(fc.classify_error("something odd"), "unknown")

    def test_empty(self):
        self.assertEqual(fc.classify_error(""), "unknown")
        self.assertEqual(fc.classify_error(None), "unknown")


class CaptureTests(_FakeModMixin, unittest.TestCase):
    def setUp(self):
        self.c = fc.FailureCapture()
        self.c.reset_for_tests()
        self.orch = _orch()
        self.p = self.fake_module(self.orch)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_capture_success(self):
        r = self.c.capture("chat", "A1", "prompt", "output", error="timeout")
        self.assertEqual(r["lesson_id"], "L1")
        st = self.c.get_status()["stats"]
        self.assertEqual(st["captured"], 1)
        self.assertEqual(st["processed"], 1)
        self.assertEqual(st["by_category"]["timeout"], 1)
        self.assertEqual(st["by_source"]["chat"], 1)

    def test_capture_passes_args(self):
        self.c.capture("s", "", "p" * 3000, "o" * 3000, error="e" * 900)
        kw = self.orch.process_failure.call_args.kwargs
        self.assertEqual(kw["agent_id"], "QUEEN")
        self.assertEqual(len(kw["input_text"]), 2000)
        self.assertEqual(len(kw["actual_output"]), 2000)
        self.assertEqual(len(kw["error_message"]), 500)
        self.assertEqual(len(kw["failure_id"]), 8)

    def test_category_hint(self):
        self.c.capture("s", "a", "p", "o", error="timeout", category_hint="manual")
        self.assertEqual(self.c.get_status()["stats"]["by_category"]["manual"], 1)

    def test_dedupe(self):
        self.assertIsNotNone(self.c.capture("s", "a", "p", "o", error="timeout"))
        self.assertIsNone(self.c.capture("s", "a", "p", "o", error="timeout"))
        self.assertEqual(self.c.get_status()["stats"]["deduped"], 1)

    def test_cooldown_expired_allows(self):
        self.c.capture("s", "a", "p", "o")
        self.c._recent = {k: v - 9999 for k, v in self.c._recent.items()}
        self.assertIsNotNone(self.c.capture("s", "a", "p", "o"))

    def test_recent_pruning(self):
        now = time.time()
        self.c._recent = {f"k{i}": now - 9999 for i in range(501)}
        self.c.capture("new", "a", "p", "o")
        self.assertLess(len(self.c._recent), 502)
        self.assertTrue(all(v >= now - self.c.COOLDOWN_SEC for v in self.c._recent.values()))

    def test_last_captures_capped(self):
        self.c._last_captures = [{"i": i} for i in range(101)]
        self.c.capture("s", "a", "p2", "o")
        self.assertEqual(len(self.c._last_captures), 100)

    def test_orchestrator_failure_fail_open(self):
        self.orch.process_failure.side_effect = RuntimeError("boom")
        self.assertIsNone(self.c.capture("s", "a", "p", "o"))
        self.assertEqual(self.c.get_status()["stats"]["errors"], 1)

    def test_get_status_shape(self):
        st = self.c.get_status()
        self.assertIn("stats", st)
        self.assertIn("recent", st)
        self.assertEqual(st["cooldown_sec"], fc.FailureCapture.COOLDOWN_SEC)

    def test_reset(self):
        self.c.capture("s", "a", "p", "o")
        self.c.reset_for_tests()
        st = self.c.get_status()
        self.assertEqual(st["stats"]["captured"], 0)
        self.assertEqual(st["recent"], [])


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(fc, "_capture", None):
            a = fc.get_failure_capture()
            b = fc.get_failure_capture()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
