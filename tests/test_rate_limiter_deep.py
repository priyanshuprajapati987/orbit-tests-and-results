"""Deep tests for orbit/orbit/core/rate_limiter.py (Loop 47/3)."""
import time
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import rate_limiter as rl


class TokenBucketTests(unittest.TestCase):
    def test_consume_ok(self):
        b = rl.TokenBucket(rate=10, burst=5)
        self.assertTrue(b.consume(1))

    def test_consume_empty(self):
        b = rl.TokenBucket(rate=0, burst=1)
        self.assertTrue(b.consume(1))
        self.assertFalse(b.consume(1))

    def test_consume_invalid(self):
        b = rl.TokenBucket(rate=10, burst=5)
        self.assertFalse(b.consume("abc"))

    def test_consume_negative_clamped(self):
        b = rl.TokenBucket(rate=0, burst=2)
        self.assertTrue(b.consume(-5))
        self.assertEqual(b.tokens, 2.0)

    def test_refill(self):
        b = rl.TokenBucket(rate=100, burst=10)
        b.tokens = 0.0
        b.last_refill = time.monotonic() - 1.0
        self.assertTrue(b.consume(5))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.reg = rl.RateLimiterRegistry()

    def test_register_and_check(self):
        self.reg.register("a", 10, 2)
        self.assertTrue(self.reg.check("a"))
        self.assertTrue(self.reg.check("a"))
        self.assertFalse(self.reg.check("a"))

    def test_check_unknown_allows(self):
        self.assertTrue(self.reg.check("nope"))

    def test_register_endpoint(self):
        self.reg.register_endpoint("ep", rate=1, burst=1)
        self.assertIn("endpoint:ep", self.reg._buckets)

    def test_acquire_lazy(self):
        self.assertTrue(self.reg.acquire("lazy"))
        self.assertIn("lazy", self.reg._buckets)

    def test_can_proceed(self):
        self.reg.register("c", 10, 2)
        allowed, info = self.reg.can_proceed("c")
        self.assertTrue(allowed)
        self.assertEqual(info["burst"], 2)
        self.assertIn("tokens", info)

    def test_can_proceed_lazy(self):
        allowed, info = self.reg.can_proceed("new")
        self.assertTrue(allowed)
        self.assertEqual(info["rate"], 10.0)

    def test_can_proceed_missing_bucket_info(self):
        self.reg.register("gone", 10, 2)

        def sneaky(name, tokens=1.0):
            self.reg._buckets.pop(name, None)
            return True

        self.reg.check = sneaky
        allowed, info = self.reg.can_proceed("gone")
        self.assertTrue(allowed)
        self.assertEqual(info, {"tokens": 0.0, "burst": 0, "rate": 0.0})

    def test_get_usage(self):
        self.reg.register("u", 5, 5)
        info = self.reg.get_usage("u")
        self.assertEqual(info["rate"], 5)

    def test_get_usage_lazy(self):
        info = self.reg.get_usage("fresh")
        self.assertEqual(info["burst"], 20)
        self.assertIn("fresh", self.reg._buckets)

    def test_get_usage_none_bucket(self):
        with mock.patch.object(self.reg, "register"):
            info = self.reg.get_usage("ghost")
        self.assertEqual(info, {"tokens": 0.0, "burst": 0, "rate": 0.0})

    def test_get_status(self):
        self.reg.register("s", 4, 2)
        st = self.reg.get_status()
        self.assertEqual(st["s"]["burst"], 2)
        self.assertEqual(st["s"]["available_pct"], 100.0)

    def test_get_status_zero_burst(self):
        self.reg.register("z", 4, 0)
        st = self.reg.get_status()
        self.assertEqual(st["z"]["available_pct"], 0)


class ScopedTests(unittest.TestCase):
    def setUp(self):
        self.reg = rl.RateLimiterRegistry()

    def test_scoped_base_missing(self):
        self.assertTrue(self.reg.scoped_check("nobase", "1.2.3.4"))

    def test_scoped_creates_and_limits(self):
        self.reg.register("api", 0, 1)
        self.assertTrue(self.reg.scoped_check("api", "ip1"))
        self.assertFalse(self.reg.scoped_check("api", "ip1"))
        self.assertIn("api:ip1", self.reg._scoped)

    def test_scoped_prune_at_cap(self):
        self.reg.register("api", 10, 10)
        self.reg.MAX_SCOPED = 0
        try:
            self.assertTrue(self.reg.scoped_check("api", "ip2"))
        finally:
            self.reg.MAX_SCOPED = 2000

    def test_user_check_empty(self):
        self.assertTrue(self.reg.user_check("api", ""))

    def test_user_check(self):
        self.reg.register("api", 10, 10)
        self.assertTrue(self.reg.user_check("api", "u1"))
        self.assertIn("api:user:u1", self.reg._buckets)

    def test_prune_removes_ghost_and_force(self):
        self.reg._scoped.add("ghost")
        self.reg.register("api", 10, 10)
        self.reg.scoped_check("api", "live")
        self.reg._prune_scoped_locked()
        self.assertNotIn("ghost", self.reg._scoped)
        self.reg._prune_scoped_locked(force=True)
        self.assertEqual(self.reg._scoped, set())


class SingletonAndDecoratorTests(unittest.TestCase):
    def setUp(self):
        rl._registry = None
        self.app = Flask(__name__)

    def tearDown(self):
        rl._registry = None

    def test_get_limiter_singleton(self):
        self.assertIs(rl.get_limiter(), rl.get_limiter())
        self.assertIs(rl.get_rate_limiter(), rl.get_limiter())

    def test_decorator_allows(self):
        @rl.rate_limit(name="allowx", rate=10, burst=5)
        def view():
            return "ok"

        with self.app.test_request_context("/"):
            self.assertEqual(view(), "ok")

    def test_decorator_blocks(self):
        limiter = rl.get_limiter()
        limiter.register("blockx", rate=0, burst=0)

        @rl.rate_limit(name="blockx")
        def view2():
            return "never"

        with self.app.test_request_context("/", environ_base={"REMOTE_ADDR": "1.2.3.4"}):
            resp, code = view2()
        self.assertEqual(code, 429)
        self.assertEqual(resp.get_json()["error"], "rate_limit_exceeded")


if __name__ == "__main__":
    unittest.main()
