"""Deep tests for orbit/orbit/core/failover.py (Loop 68)."""

import time
import unittest
from unittest import mock

from orbit.orbit.core import failover as fo


class ProviderStatusTests(unittest.TestCase):
    def test_enum_values(self):
        self.assertEqual(fo.ProviderStatus.HEALTHY.value, "healthy")
        self.assertEqual(fo.ProviderStatus.DEGRADED.value, "degraded")
        self.assertEqual(fo.ProviderStatus.FAILED.value, "failed")
        self.assertEqual(fo.ProviderStatus.RECOVERING.value, "recovering")


class CheckHealthTests(unittest.TestCase):
    def setUp(self):
        self.fm = fo.FailoverManager()

    def test_healthy_provider_returns_current(self):
        self.assertEqual(self.fm.check_provider_health("groq"), fo.ProviderStatus.HEALTHY)

    def test_failed_provider_recovers_after_window(self):
        self.fm.provider_status["groq"] = fo.ProviderStatus.FAILED
        self.fm.last_failure_time["groq"] = 100
        with mock.patch.object(fo.time, "time", return_value=1000):
            status = self.fm.check_provider_health("groq")
        self.assertEqual(status, fo.ProviderStatus.RECOVERING)
        self.assertEqual(self.fm.provider_status["groq"], fo.ProviderStatus.RECOVERING)

    def test_failed_provider_still_failed_within_window(self):
        self.fm.provider_status["groq"] = fo.ProviderStatus.FAILED
        with mock.patch.object(fo.time, "time", return_value=1000):
            self.fm.last_failure_time["groq"] = 999
            status = self.fm.check_provider_health("groq")
        self.assertEqual(status, fo.ProviderStatus.FAILED)


class RecordSuccessTests(unittest.TestCase):
    def setUp(self):
        self.fm = fo.FailoverManager()

    def test_unknown_provider_initialized(self):
        self.fm.record_success("brandnew", 10)
        self.assertEqual(self.fm.provider_status["brandnew"], fo.ProviderStatus.HEALTHY)
        self.assertEqual(self.fm.failure_counts["brandnew"], 0)

    def test_already_healthy_no_recovery_count(self):
        self.fm.record_success("groq", 10)
        self.assertEqual(self.fm.stats["recoveries"], 0)

    def test_recovery_from_degraded(self):
        events = []
        self.fm.on_recovery = lambda p, old: events.append((p, old))
        self.fm.provider_status["groq"] = fo.ProviderStatus.DEGRADED
        self.fm.record_success("groq", 10)
        self.assertEqual(self.fm.provider_status["groq"], fo.ProviderStatus.HEALTHY)
        self.assertEqual(self.fm.stats["recoveries"], 1)
        self.assertEqual(events[0][0], "groq")


class RecordFailureTests(unittest.TestCase):
    def setUp(self):
        self.fm = fo.FailoverManager()

    def test_unknown_provider_initialized(self):
        self.fm.record_failure("brandnew", "boom")
        self.assertEqual(self.fm.failure_counts["brandnew"], 1)
        self.assertIn("brandnew", self.fm.provider_status)

    def test_below_degraded_threshold_keeps_healthy(self):
        self.fm.record_failure("groq", "e1")
        self.assertEqual(self.fm.provider_status["groq"], fo.ProviderStatus.HEALTHY)
        self.assertEqual(self.fm.incidents, [])

    def test_degrades_and_records_incident(self):
        events = []
        self.fm.on_failover = lambda p, old, new: events.append((p, old, new))
        for i in range(self.fm.max_failures_before_degraded):
            self.fm.record_failure("groq", f"e{i}")
        self.assertEqual(self.fm.provider_status["groq"], fo.ProviderStatus.DEGRADED)
        self.assertEqual(len(self.fm.incidents), 1)
        self.assertEqual(self.fm.stats["incidents"], 1)
        self.assertEqual(events[0][2], fo.ProviderStatus.DEGRADED)

    def test_fails_after_more_failures(self):
        for i in range(self.fm.max_failures_before_failed):
            self.fm.record_failure("groq", f"e{i}")
        self.assertEqual(self.fm.provider_status["groq"], fo.ProviderStatus.FAILED)
        # Only the first unhealthy transition creates an incident.
        self.assertEqual(len(self.fm.incidents), 1)

    def test_incident_list_trimmed(self):
        for i in range(105):
            self.fm._record_incident(
                "groq", fo.ProviderStatus.HEALTHY, fo.ProviderStatus.DEGRADED, str(i)
            )
        self.assertEqual(len(self.fm.incidents), 100)
        self.assertEqual(self.fm.stats["incidents"], 105)


class BestProviderTests(unittest.TestCase):
    def setUp(self):
        self.fm = fo.FailoverManager()

    def test_all_healthy_returns_first_in_chain(self):
        self.assertEqual(self.fm.get_best_provider(), "groq")

    def test_falls_back_to_recovering(self):
        for p in self.fm.priority_chain:
            self.fm.provider_status[p] = fo.ProviderStatus.FAILED
        self.fm.provider_status["ollama"] = fo.ProviderStatus.RECOVERING
        self.assertEqual(self.fm.get_best_provider(), "ollama")

    def test_falls_back_to_degraded(self):
        for p in self.fm.priority_chain:
            self.fm.provider_status[p] = fo.ProviderStatus.FAILED
        self.fm.provider_status["cloudflare"] = fo.ProviderStatus.DEGRADED
        self.assertEqual(self.fm.get_best_provider(), "cloudflare")

    def test_all_failed_returns_none(self):
        for p in self.fm.priority_chain:
            self.fm.provider_status[p] = fo.ProviderStatus.FAILED
        with mock.patch.object(fo.logger, "error") as err:
            self.assertIsNone(self.fm.get_best_provider())
        err.assert_called_once()


class StatusAndResetTests(unittest.TestCase):
    def setUp(self):
        self.fm = fo.FailoverManager()

    def test_get_provider_status(self):
        status = self.fm.get_provider_status()
        self.assertIn("groq", status["providers"])
        self.assertEqual(status["priority_chain"], self.fm.priority_chain)
        self.assertIn("stats", status)
        self.assertIsInstance(status["recent_incidents"], list)

    def test_reset_provider(self):
        self.fm.provider_status["groq"] = fo.ProviderStatus.FAILED
        self.fm.failure_counts["groq"] = 5
        self.fm.reset_provider("groq")
        self.assertEqual(self.fm.provider_status["groq"], fo.ProviderStatus.HEALTHY)
        self.assertEqual(self.fm.failure_counts["groq"], 0)

    def test_is_available_healthy(self):
        self.assertTrue(self.fm.is_available("groq"))

    def test_is_available_failed(self):
        self.fm.provider_status["groq"] = fo.ProviderStatus.FAILED
        self.fm.last_failure_time["groq"] = time.time()
        self.assertFalse(self.fm.is_available("groq"))


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self.fm = fo.FailoverManager()
        self._orig = fo._failover_manager
        fo._failover_manager = self.fm
        self.addCleanup(setattr, fo, "_failover_manager", self._orig)

    def test_singleton(self):
        self.assertIs(fo.get_failover_manager(), self.fm)

    def test_singleton_created_when_missing(self):
        fo._failover_manager = None
        mgr = fo.get_failover_manager()
        self.assertIsInstance(mgr, fo.FailoverManager)
        self.assertIs(fo._failover_manager, mgr)

    def test_module_wrappers(self):
        fo.record_failure("groq", "boom")
        self.assertEqual(self.fm.failure_counts["groq"], 1)
        fo.record_success("groq", 10)
        self.assertEqual(self.fm.failure_counts["groq"], 0)
        self.assertEqual(fo.get_best_provider(), "groq")
        self.assertIn("providers", fo.get_provider_status())
        self.assertTrue(fo.is_available("groq"))


if __name__ == "__main__":
    unittest.main()
