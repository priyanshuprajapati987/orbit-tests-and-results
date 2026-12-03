"""Deep tests for orbit/orbit/core/adaptive_rate_limiter.py (Loop 64/4)."""

import json
import sys
import tempfile
import types
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

from orbit.orbit.core import adaptive_rate_limiter as arl


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.limiter = arl.AdaptiveRateLimiter(data_dir=self.dir)

    def set_health(self, provider, successes, latencies=None):
        latencies = latencies if latencies is not None else [100] * len(successes)
        self.limiter._provider_health[provider] = {
            "latencies": deque(latencies, maxlen=100),
            "successes": deque(successes, maxlen=100),
        }


class InitTests(Base):
    def test_default_providers(self):
        for name in ("ollama", "openrouter", "gemini", "groq", "cloudflare"):
            self.assertIn(name, self.limiter._configs)
            self.assertEqual(self.limiter._current_rates[name], 60)

    def test_loads_saved_config(self):
        cfg = {
            "configs": {"custom": {"base_rate": 30, "burst_size": 5, "min_rate": 2, "max_rate": 50, "cooldown_seconds": 10}},
            "current_rates": {"ollama": 42},
            "stats": {"total_allowed": 7},
        }
        (self.dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        lim = arl.AdaptiveRateLimiter(data_dir=self.dir)
        self.assertEqual(lim._configs["custom"].base_rate, 30)
        self.assertEqual(lim._current_rates["ollama"], 42)
        self.assertEqual(lim._stats["total_allowed"], 7)

    def test_load_corrupt_ignored(self):
        (self.dir / "config.json").write_text("{bad", encoding="utf-8")
        lim = arl.AdaptiveRateLimiter(data_dir=self.dir)
        self.assertIn("ollama", lim._configs)

    def test_save_failure_logged(self):
        with mock.patch.object(arl.Path, "write_text", side_effect=OSError("x")):
            self.limiter._save()


class SystemLoadTests(Base):
    def test_load_thresholds(self):
        for cpu, mem, expected in (
            (95, 95, 0.2),
            (75, 75, 0.5),
            (55, 55, 0.8),
            (10, 10, 1.0),
        ):
            with self.subTest(cpu=cpu):
                self.limiter.update_system_load(cpu, mem)
                self.assertEqual(self.limiter._load_adjustment, expected)

    def test_probe_with_psutil(self):
        psutil = types.ModuleType("psutil")
        psutil.cpu_percent = lambda interval=0: 80.0
        psutil.virtual_memory = lambda: mock.MagicMock(percent=60.0)
        with mock.patch.dict(sys.modules, {"psutil": psutil}):
            self.limiter._probe_system_load()
        self.assertEqual(self.limiter._system_load, {"cpu": 80.0, "memory": 60.0})

    def test_probe_without_psutil(self):
        with mock.patch.dict(sys.modules, {"psutil": None}):
            self.limiter._probe_system_load()
        self.assertEqual(self.limiter._system_load, {"cpu": 0, "memory": 0})


class HealthTests(Base):
    def test_unknown_provider_no_config_returns(self):
        self.limiter.update_provider_health("ghost", 100, True)
        self.assertIn("ghost", self.limiter._provider_health)
        self.assertNotIn("ghost", self.limiter._current_rates)

    def test_low_success_rate_reduces_by_10(self):
        self.set_health("ollama", [False] * 20)
        self.limiter.update_provider_health("ollama", 100, False)
        self.assertEqual(self.limiter._current_rates["ollama"], 50)

    def test_mid_success_rate_reduces_by_5(self):
        self.set_health("ollama", [True] * 10 + [False] * 10)
        self.limiter.update_provider_health("ollama", 100, True)
        self.assertEqual(self.limiter._current_rates["ollama"], 55)

    def test_high_success_low_latency_increases_by_5(self):
        self.set_health("ollama", [True] * 20, [100] * 20)
        self.limiter.update_provider_health("ollama", 100, True)
        self.assertEqual(self.limiter._current_rates["ollama"], 65)

    def test_very_high_success_slower_latency_increases_by_2(self):
        self.set_health("ollama", [True] * 19 + [False], [900] * 20)
        self.limiter.update_provider_health("ollama", 900, True)
        self.assertEqual(self.limiter._current_rates["ollama"], 62)

    def test_boundary_success_rate_keeps_rate(self):
        self.set_health("ollama", [True] * 18 + [False] * 2, [100] * 20)
        self.limiter.update_provider_health("ollama", 100, True)
        self.assertEqual(self.limiter._current_rates["ollama"], 60)

    def test_reduction_clamped_to_min(self):
        self.limiter._current_rates["ollama"] = 10
        self.set_health("ollama", [False] * 20)
        self.limiter.update_provider_health("ollama", 100, False)
        self.assertEqual(self.limiter._current_rates["ollama"], 5)


class CanProceedTests(Base):
    def test_unknown_provider_allowed(self):
        self.assertEqual(
            self.limiter.can_proceed("ghost"), {"allowed": True, "reason": "no_config"}
        )

    def test_allowed_normal(self):
        out = self.limiter.can_proceed("ollama")
        self.assertTrue(out["allowed"])
        self.assertEqual(out["effective_rate"], 60)
        self.assertEqual(out["requests_remaining"], 60)

    def test_probes_load_on_boundary(self):
        self.limiter._probe_system_load = mock.MagicMock()
        with mock.patch.object(arl.time, "time", return_value=30.0):
            self.limiter.can_proceed("ollama")
        self.limiter._probe_system_load.assert_called_once()

    def test_cooldown_active(self):
        (self.dir / "ollama_cooldown").write_text("200", encoding="utf-8")
        with mock.patch.object(arl.time, "time", return_value=100.0):
            out = self.limiter.can_proceed("ollama")
        self.assertFalse(out["allowed"])
        self.assertEqual(out["reason"], "cooldown")
        self.assertEqual(out["retry_after"], 100.0)
        self.assertEqual(self.limiter._stats["total_throttled"], 1)

    def test_cooldown_expired_removed(self):
        f = self.dir / "ollama_cooldown"
        f.write_text("50", encoding="utf-8")
        with mock.patch.object(arl.time, "time", return_value=100.0):
            out = self.limiter.can_proceed("ollama")
        self.assertTrue(out["allowed"])
        self.assertFalse(f.exists())

    def test_cooldown_corrupt_ignored(self):
        (self.dir / "ollama_cooldown").write_text("garbage", encoding="utf-8")
        self.assertTrue(self.limiter.can_proceed("ollama")["allowed"])

    def test_rate_limit_hit(self):
        now = 1000.0
        self.limiter._request_windows["ollama"] = deque([now] * 60, maxlen=500)
        with mock.patch.object(arl.time, "time", return_value=now):
            out = self.limiter.can_proceed("ollama")
        self.assertFalse(out["allowed"])
        self.assertEqual(out["reason"], "rate_limit")
        self.assertEqual(out["requests_in_window"], 60)
        self.assertEqual(self.limiter._stats["total_throttled"], 1)

    def test_burst_limit_hit(self):
        now = 1000.0
        self.limiter._burst_windows["ollama"] = deque([now] * 10, maxlen=100)
        with mock.patch.object(arl.time, "time", return_value=now):
            out = self.limiter.can_proceed("ollama")
        self.assertFalse(out["allowed"])
        self.assertEqual(out["reason"], "burst_limit")
        self.assertEqual(self.limiter._stats["total_burst_throttled"], 1)

    def test_old_window_entries_pruned(self):
        now = 1000.0
        self.limiter._request_windows["ollama"] = deque([now - 120, now - 10], maxlen=500)
        with mock.patch.object(arl.time, "time", return_value=now):
            out = self.limiter.can_proceed("ollama")
        self.assertEqual(out["requests_remaining"], 59)

    def test_old_burst_entries_pruned(self):
        now = 1000.0
        self.limiter._burst_windows["ollama"] = deque([now - 10, now], maxlen=100)
        with mock.patch.object(arl.time, "time", return_value=now):
            out = self.limiter.can_proceed("ollama")
        self.assertTrue(out["allowed"])


class RecordTests(Base):
    def test_record_success(self):
        self.limiter.record_request("ollama", True, 120)
        self.assertEqual(len(self.limiter._request_windows["ollama"]), 1)
        self.assertEqual(len(self.limiter._burst_windows["ollama"]), 1)
        self.assertEqual(len(self.limiter._recent_requests), 1)

    def test_record_failure_writes_cooldown(self):
        self.limiter.record_request("ollama", False, 900)
        cooldown = self.dir / "ollama_cooldown"
        self.assertTrue(cooldown.exists())
        self.assertGreater(float(cooldown.read_text()), 0)

    def test_record_failure_unknown_provider_skips_cooldown(self):
        self.limiter.record_request("ghost", False)
        self.assertFalse((self.dir / "ghost_cooldown").exists())

    def test_cooldown_write_failure_logged(self):
        with mock.patch.object(arl.Path, "replace", side_effect=OSError("x")):
            self.limiter.record_request("ollama", False)


class ManualTests(Base):
    def test_set_rate_clamps(self):
        self.limiter.set_rate("ollama", 999)
        self.assertEqual(self.limiter._current_rates["ollama"], 120)
        self.limiter.set_rate("ollama", 0)
        self.assertEqual(self.limiter._current_rates["ollama"], 5)

    def test_set_rate_unknown_noop(self):
        self.limiter.set_rate("ghost", 50)
        self.assertNotIn("ghost", self.limiter._current_rates)

    def test_reset_provider(self):
        self.limiter._current_rates["ollama"] = 10
        self.limiter._request_windows["ollama"] = deque([1.0])
        self.limiter._burst_windows["ollama"] = deque([1.0])
        c = self.dir / "ollama_cooldown"
        c.write_text("999", encoding="utf-8")
        self.limiter.reset_provider("ollama")
        self.assertEqual(self.limiter._current_rates["ollama"], 60)
        self.assertNotIn("ollama", self.limiter._request_windows)
        self.assertNotIn("ollama", self.limiter._burst_windows)
        self.assertFalse(c.exists())

    def test_reset_unknown_noop(self):
        self.limiter.reset_provider("ghost")


class StatusTests(Base):
    def test_status(self):
        self.limiter.update_system_load(40, 40)
        (self.dir / "ollama_cooldown").write_text("9999999999", encoding="utf-8")
        (self.dir / "gemini_cooldown").write_text("garbage", encoding="utf-8")
        with mock.patch.object(arl.time, "time", return_value=1000.0):
            status = self.limiter.get_status()
        self.assertEqual(status["system_load"], {"cpu": 40, "memory": 40})
        self.assertEqual(status["load_adjustment"], 1.0)
        self.assertTrue(status["providers"]["ollama"]["cooldown_active"])
        self.assertFalse(status["providers"]["gemini"]["cooldown_active"])

    def test_status_prunes_old_windows(self):
        with mock.patch.object(arl.time, "time", return_value=1000.0):
            self.limiter._request_windows["ollama"] = deque([900.0, 990.0])
            status = self.limiter.get_status()
        self.assertEqual(status["providers"]["ollama"]["requests_in_window"], 1)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = arl._limiter
        arl._limiter = None
        self.addCleanup(setattr, arl, "_limiter", self._saved)

    def test_creates_once(self):
        sentinel = object()
        with mock.patch.object(arl, "AdaptiveRateLimiter", return_value=sentinel):
            self.assertIs(arl.get_adaptive_limiter(), sentinel)
            self.assertIs(arl.get_adaptive_limiter(), sentinel)


if __name__ == "__main__":
    unittest.main()
