"""Deep tests for orbit/orbit/core/fallback_chain.py (Loop 48/2)."""
import asyncio
import time
import unittest
from unittest import mock

from orbit.orbit.core import fallback_chain as fbc


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.d = fbc.ProviderDeathDetector(ttl=30)

    def test_register_and_check(self):
        self.d.register("p", lambda: True)
        self.assertTrue(self.d.run_check("p"))
        self.assertTrue(self.d.is_registered("p"))
        self.assertFalse(self.d.is_registered("q"))

    def test_check_false(self):
        self.d.register("p", lambda: False)
        self.assertFalse(self.d.run_check("p"))

    def test_check_exception_records_error(self):
        def boom():
            raise RuntimeError("dead")
        self.d.register("p", boom)
        self.assertFalse(self.d.run_check("p"))
        st = self.d.get_status()
        self.assertEqual(st[0]["last_error"], "dead")
        self.assertFalse(st[0]["alive"])

    def test_unknown_provider_defaults_alive(self):
        self.assertTrue(self.d.run_check("ghost"))

    def test_unknown_false_alive_recorded(self):
        self.d._alive["ghost"] = False
        self.assertFalse(self.d.run_check("ghost"))

    def test_run_all(self):
        self.d.register("a", lambda: True)
        self.d.register("b", lambda: False)
        self.assertEqual(self.d.run_all(), {"a": True, "b": False})

    def test_is_alive_uses_cache(self):
        self.d.register("p", lambda: True)
        self.d.run_check("p")
        with mock.patch.object(self.d, "run_check") as rc:
            self.assertTrue(self.d.is_alive("p"))
        rc.assert_not_called()

    def test_is_alive_stale_rechecks(self):
        self.d.register("p", lambda: False)
        self.d._alive["p"] = True
        self.d._checked_at["p"] = time.time() - 999
        self.assertFalse(self.d.is_alive("p"))

    def test_get_status_shape(self):
        self.d.register("p", lambda: True)
        self.d.run_check("p")
        st = self.d.get_status()[0]
        self.assertEqual(st["provider"], "p")
        self.assertIsNotNone(st["last_checked_at"])
        self.assertIsNone(st["last_error"])


class RaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty(self):
        c = fbc.FallbackChain()
        r = await c.race([])
        self.assertEqual(r, {"winner": None, "switch_ms": 0.0, "results": {}, "attempts": 0})

    async def test_sync_success(self):
        c = fbc.FallbackChain(stagger_ms=0)
        r = await c.race([("a", lambda: "A")])
        self.assertEqual(r["winner"], "a")
        self.assertEqual(r["results"]["a"]["result"], "A")
        self.assertEqual(r["attempts"], 1)

    async def test_async_success(self):
        async def call():
            return "async-A"
        c = fbc.FallbackChain(stagger_ms=0)
        r = await c.race([("a", call)])
        self.assertEqual(r["winner"], "a")
        self.assertEqual(r["results"]["a"]["result"], "async-A")

    async def test_failure_then_success(self):
        async def bad():
            raise ValueError("nope")

        async def good():
            return "good"

        c = fbc.FallbackChain(stagger_ms=0)
        r = await c.race([("bad", bad), ("good", good)])
        self.assertEqual(r["winner"], "good")
        self.assertFalse(r["results"]["bad"]["success"])
        self.assertEqual(r["results"]["bad"]["error"], "nope")

    async def test_all_fail(self):
        def bad():
            raise RuntimeError("x")
        c = fbc.FallbackChain(stagger_ms=0)
        r = await c.race([("a", bad), ("b", bad)])
        self.assertIsNone(r["winner"])
        self.assertEqual(r["attempts"], 2)

    async def test_stagger_delay(self):
        async def fast():
            return 1
        c = fbc.FallbackChain(stagger_ms=10)
        r = await c.race([("first", fast), ("second", fast)])
        self.assertEqual(r["winner"], "first")

    async def test_metrics_after_runs(self):
        c = fbc.FallbackChain(stagger_ms=0)
        await c.race([("a", lambda: 1)])
        await c.race([("a", lambda: 1)])
        m = c.get_metrics()
        self.assertEqual(m["runs"], 2)
        self.assertEqual(m["wins_by_provider"], {"a": 2})
        self.assertGreaterEqual(m["avg_switch_ms"], 0)
        self.assertEqual(m["target_switch_ms"], 0)


class MetricsAndChainTests(unittest.TestCase):
    def test_metrics_empty(self):
        m = fbc.FallbackChain().get_metrics()
        self.assertEqual(m["runs"], 0)
        self.assertEqual(m["p50_switch_ms"], 0.0)
        self.assertEqual(m["p95_switch_ms"], 0.0)
        self.assertEqual(m["avg_switch_ms"], 0.0)

    def test_metrics_percentiles(self):
        c = fbc.FallbackChain()
        c._switch_times.extend([1.0, 2.0, 3.0, 4.0])
        m = c.get_metrics()
        self.assertEqual(m["runs"], 4)
        self.assertEqual(m["p50_switch_ms"], 3.0)
        self.assertEqual(m["avg_switch_ms"], 2.5)

    def test_run_chain_sync(self):
        c = fbc.FallbackChain(stagger_ms=0)
        r = c.run_chain([("a", lambda: "ok")])
        self.assertEqual(r["winner"], "a")

    def test_singletons(self):
        with mock.patch.object(fbc, "_detector", None), mock.patch.object(fbc, "_chain", None):
            self.assertIs(fbc.get_death_detector(), fbc.get_death_detector())
            self.assertIs(fbc.get_fallback_chain(), fbc.get_fallback_chain())
            self.assertEqual(fbc.get_switch_metrics(), fbc.get_fallback_chain().get_metrics())


if __name__ == "__main__":
    unittest.main()
