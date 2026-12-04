"""Deep coverage tests for orbit/orbit/core/quant_router.py (Loop 67/4)."""

import unittest
from unittest import mock

import orbit.orbit.core.quant_router as qr


class QuantRouterDeepTests(unittest.TestCase):
    def test_is_quant_query_and_conceptual_guard(self):
        self.assertFalse(qr.is_quant_query(""))
        self.assertFalse(qr.is_quant_query("x" * 600))
        self.assertFalse(qr.is_quant_query("explain what calculus theorem means"))
        self.assertTrue(qr.is_quant_query("what is 2+2"))
        self.assertTrue(qr.is_quant_query("convert 10 km to miles"))

    def test_generate_code_pattern_based(self):
        code = qr._generate_code("what is 15% of 200")
        self.assertIn("print(", code)
        self.assertIn("15", code)

        code2 = qr._generate_code("square root of 144")
        self.assertIn("math.sqrt", code2)
        self.assertIn("import math", code2)

        code3 = qr._generate_code("5 to the power of 3")
        self.assertIn("**", code3)

    def test_generate_code_direct_factorial_sqrt_prime_day_and_none(self):
        self.assertEqual(qr._generate_code("2+2"), "print(2+2)")
        self.assertIn("math.factorial", qr._generate_code("factorial of 5"))
        self.assertIn("math.factorial", qr._generate_code("! 6"))
        self.assertIn("math.sqrt", qr._generate_code("sqrt 81"))
        prime_code = qr._generate_code("is 17 a prime")
        self.assertIn("is prime", prime_code)
        day_code = qr._generate_code("what day is 2026-05-08?")
        self.assertIn("datetime.strptime", day_code)
        self.assertIsNone(qr._generate_code("tell me a joke"))

    def test_quant_result_formatting(self):
        ok = qr.QuantResult(query="q", code="c", output="42", latency_ms=12.3, success=True)
        d = ok.to_dict()
        self.assertEqual(d["output"], "42")
        self.assertIn("Exact answer", ok.format_answer())
        err = qr.QuantResult(query="q", code="c", output="", error="boom")
        self.assertIn("Could not compute", err.format_answer())
        empty = qr.QuantResult(query="q", code="c", output="")
        self.assertEqual(empty.format_answer(), "")

    def test_router_solve_success_blocked_error_and_cache(self):
        router = qr.QuantRouter()
        self.assertTrue(router.should_route("2+2"))
        self.assertEqual(router.get_stats()["total"], 0)

        # no code path
        no = router.solve("tell me a joke")
        self.assertFalse(no.success)
        self.assertEqual(no.source, "llm")

        fake_interp = mock.Mock()
        # success
        fake_interp.execute.return_value = mock.Mock(status="success", output="4", error="")
        with mock.patch("orbit.orbit.core.code_interpreter.get_code_interpreter", return_value=fake_interp):
            r1 = router.solve("2+2", use_cache=True)
            self.assertTrue(r1.success)
            self.assertEqual(r1.output, "4")
            # cache hit
            r2 = router.solve("2+2", use_cache=True)
            self.assertIs(r2, r1)

        # blocked
        router2 = qr.QuantRouter()
        fake_interp2 = mock.Mock()
        fake_interp2.execute.return_value = mock.Mock(status="blocked", output="", error="bad")
        with mock.patch("orbit.orbit.core.code_interpreter.get_code_interpreter", return_value=fake_interp2):
            rb = router2.solve("3+3")
        self.assertFalse(rb.success)
        self.assertIn("blocked", rb.error.lower())

        # error/no output
        router3 = qr.QuantRouter()
        fake_interp3 = mock.Mock()
        fake_interp3.execute.return_value = mock.Mock(status="error", output="", error="oops")
        with mock.patch("orbit.orbit.core.code_interpreter.get_code_interpreter", return_value=fake_interp3):
            re_ = router3.solve("4+4")
        self.assertFalse(re_.success)
        self.assertIn("oops", re_.error)

        # exception path
        router4 = qr.QuantRouter()
        with mock.patch("orbit.orbit.core.code_interpreter.get_code_interpreter", side_effect=RuntimeError("boom")):
            rx = router4.solve("5+5")
        self.assertFalse(rx.success)
        self.assertIn("boom", rx.error)

    def test_cache_eviction_and_singleton_route_quant(self):
        router = qr.QuantRouter()
        router._cache_max = 1
        fake_interp = mock.Mock()
        fake_interp.execute.side_effect = [
            mock.Mock(status="success", output="2", error=""),
            mock.Mock(status="success", output="4", error=""),
        ]
        with mock.patch("orbit.orbit.core.code_interpreter.get_code_interpreter", return_value=fake_interp):
            a = router.solve("1+1")
            b = router.solve("2+2")
        self.assertTrue(a.success and b.success)
        self.assertLessEqual(len(router._cache), 1)

        with mock.patch.object(qr, "_router", None):
            with mock.patch.object(qr, "QuantRouter") as ctor:
                fake = mock.Mock()
                fake.should_route.return_value = True
                fake.solve.return_value = "ok"
                ctor.return_value = fake
                self.assertEqual(qr.route_quant("2+2"), "ok")
                fake2 = mock.Mock()
                fake2.should_route.return_value = False
                ctor.return_value = fake2
                # second call uses existing _router if not reset; reset to test false branch
            with mock.patch.object(qr, "_router", fake2):
                self.assertIsNone(qr.route_quant("hello"))


if __name__ == "__main__":
    unittest.main()
