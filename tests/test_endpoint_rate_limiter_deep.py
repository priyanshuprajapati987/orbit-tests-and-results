"""Deep tests for orbit/orbit/core/endpoint_rate_limiter.py (Loop 52/3)."""
import os
import time
import unittest
from unittest import mock

from orbit.orbit.core import endpoint_rate_limiter as erl


class _FlipList:
    """Yields the matching prefix on first iteration, nothing on the second."""

    def __init__(self, entry):
        self.entry = entry
        self.n = 0

    def __iter__(self):
        self.n += 1
        return iter([self.entry] if self.n == 1 else [])


class TokenBucketTests(unittest.TestCase):
    def test_initial_and_consume(self):
        b = erl.TokenBucket(1.0, 3)
        self.assertEqual(b.tokens, 3.0)
        self.assertTrue(b.consume())
        self.assertEqual(b.tokens, 2.0)

    def test_refill_and_cap(self):
        b = erl.TokenBucket(10.0, 2)
        b.consume(2)
        self.assertFalse(b.consume())
        b.last_refill = time.monotonic() - 5
        self.assertTrue(b.consume())
        self.assertEqual(b.tokens, 1.0)
        b.last_refill = time.monotonic() - 500
        b.consume(0)
        self.assertEqual(b.tokens, 2.0)

    def test_insufficient_and_slots(self):
        b = erl.TokenBucket(1.0, 1)
        self.assertFalse(b.consume(2))
        with self.assertRaises(AttributeError):
            b.other = 1


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.lim = erl.EndpointRateLimiter()
        self.pt = mock.patch.object(erl, "_TESTING", False)
        self.pt.start()

    def tearDown(self):
        self.pt.stop()

    def test_unmatched_and_stats(self):
        for _ in range(3):
            self.assertTrue(self.lim.check("/api/unknown"))
        self.assertEqual(self.lim.get_stats()["checked"], 3)
        self.assertEqual(self.lim.get_stats()["blocked"], 0)

    def test_burst_block_and_log(self):
        with self.assertLogs("orbit.orbit.core.endpoint_rate_limiter", level="WARNING") as cm:
            for _ in range(3):
                self.lim.check("/api/email/send", ip="1.2.3.4")
        self.assertIn("rate limit hit", cm.output[0])
        self.assertEqual(self.lim.get_stats()["blocked"], 1)

    def test_per_ip_independent(self):
        self.assertTrue(self.lim.check("/api/email/send", ip="a"))
        self.assertTrue(self.lim.check("/api/email/send", ip="a"))
        self.assertTrue(self.lim.check("/api/email/send", ip="b"))
        self.assertFalse(self.lim.check("/api/email/send", ip="a"))

    def test_no_matching_config_after_prefix_found(self):
        # Hit the defensive `else: return True` at line 117: the first scan
        # over ENDPOINT_LIMITS finds /api/flip, the second scan (used to build
        # a new bucket) is empty.
        entry = ("/api/flip", 1.0, 1)
        flip = _FlipList(entry)
        with mock.patch.object(erl, "ENDPOINT_LIMITS", flip), \
                mock.patch.object(self.lim, "_prune_locked"):
            self.assertTrue(self.lim.check("/api/flip"))
        self.assertEqual(flip.n, 2)

    def test_testing_mode_skips_everything(self):
        with mock.patch.object(erl, "_TESTING", True), \
                mock.patch.object(erl, "_TESTING_WARNED", True):
            self.assertTrue(self.lim.check("/api/email/send"))
        self.assertEqual(self.lim.get_stats()["checked"], 0)

    def test_testing_warns_once_without_pytest(self):
        def fake_getenv(key, default=None):
            return {"PYTEST_CURRENT_TEST": None, "TESTING": "1"}.get(key, default)

        with mock.patch.object(erl, "_TESTING", True), \
                mock.patch.object(erl, "_TESTING_WARNED", False), \
                mock.patch.object(erl.os, "getenv", side_effect=fake_getenv):
            with self.assertLogs("orbit.orbit.core.endpoint_rate_limiter", level="ERROR") as cm:
                self.lim.check("/api/chat")
                self.lim.check("/api/chat")
        self.assertEqual(len(cm.output), 1)
        self.assertIn("DISABLED", cm.output[0])

    def test_testing_warn_suppressed_during_pytest(self):
        with mock.patch.object(erl, "_TESTING", True), \
                mock.patch.object(erl, "_TESTING_WARNED", False), \
                mock.patch.object(erl.logger, "error") as err:
            self.lim.check("/api/chat")
        err.assert_not_called()


class PruneTests(unittest.TestCase):
    def test_under_limit_noop(self):
        lim = erl.EndpointRateLimiter()
        with lim._lock:
            lim._prune_locked()
        self.assertTrue(all(p in lim._buckets for p, _, _ in erl.ENDPOINT_LIMITS))

    def test_evicts_idle_and_none_last_used(self):
        lim = erl.EndpointRateLimiter()
        with lim._lock:
            for i in range(erl._MAX_BUCKETS + 10):
                key = f"/api/chat:10.0.0.{i}"
                lim._buckets[key] = erl.TokenBucket(1.0, 1)
                lim._buckets[key].last_used = time.monotonic() - erl._BUCKET_IDLE_SEC - 1
            lim._buckets["/api/chat:no-last"] = mock.Mock(spec=[])
            lim._prune_locked()
        self.assertLessEqual(len(lim._buckets), erl._MAX_BUCKETS)
        self.assertTrue(all(p in lim._buckets for p, _, _ in erl.ENDPOINT_LIMITS))

    def test_recent_buckets_kept(self):
        lim = erl.EndpointRateLimiter()
        with lim._lock:
            for i in range(erl._MAX_BUCKETS + 10):
                lim._buckets[f"/api/chat:10.0.0.{i}"] = erl.TokenBucket(1.0, 1)
            lim._prune_locked()
        self.assertGreater(len(lim._buckets), erl._MAX_BUCKETS)


class RetryAfterTests(unittest.TestCase):
    def setUp(self):
        self.lim = erl.EndpointRateLimiter()
        self.pt = mock.patch.object(erl, "_TESTING", False)
        self.pt.start()

    def tearDown(self):
        self.pt.stop()

    def test_no_bucket_and_full(self):
        self.assertEqual(self.lim.get_retry_after("/unknown"), 0.0)
        self.assertEqual(self.lim.get_retry_after("/api/email/send"), 0.0)

    def test_empty_bucket_positive(self):
        for _ in range(3):
            self.lim.check("/api/email/send", ip="z")
        self.assertGreater(self.lim.get_retry_after("/api/email/send", ip="z"), 0.0)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(erl, "_singleton", None):
            a = erl.get_endpoint_limiter()
            b = erl.get_endpoint_limiter()
        self.assertIs(a, b)
        self.assertIsInstance(a, erl.EndpointRateLimiter)


if __name__ == "__main__":
    unittest.main()
