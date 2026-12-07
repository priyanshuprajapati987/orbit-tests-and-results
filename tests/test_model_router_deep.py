"""Deep tests for orbit/orbit/core/model_router.py (Loop 69)."""

import unittest
from unittest import mock

from orbit.orbit.core import model_router as mr


class EnumTests(unittest.TestCase):
    def test_task_type_values(self):
        self.assertEqual(mr.TaskType.CODING.value, "coding")
        self.assertEqual(mr.TaskType.REASONING.value, "reasoning")
        self.assertEqual(mr.TaskType.SEARCH.value, "search")
        self.assertEqual(mr.TaskType.VISION.value, "vision")
        self.assertEqual(mr.TaskType.WRITING.value, "writing")
        self.assertEqual(mr.TaskType.VOICE.value, "voice")
        self.assertEqual(mr.TaskType.FAST.value, "fast")
        self.assertEqual(mr.TaskType.CREATIVE.value, "creative")
        self.assertEqual(mr.TaskType.FACTS.value, "facts")
        self.assertEqual(mr.TaskType.GENERAL.value, "general")

    def test_complexity_values(self):
        self.assertEqual(mr.Complexity.SIMPLE.value, "simple")
        self.assertEqual(mr.Complexity.COMPLEX.value, "complex")
        self.assertEqual(mr.Complexity.ANY.value, "any")


class CachedStatusTests(unittest.TestCase):
    def setUp(self):
        self._cache = mr._status_cache
        self._ts = mr._status_cache_ts
        mr._status_cache = None
        mr._status_cache_ts = 0.0
        self.addCleanup(mr.__setattr__, "_status_cache", self._cache)
        self.addCleanup(mr.__setattr__, "_status_cache_ts", self._ts)

    def test_fresh_cache_returned(self):
        mr._status_cache = {"online": True}
        mr._status_cache_ts = 100.0
        with mock.patch("time.monotonic", return_value=101.0):
            self.assertEqual(mr._get_cached_status(), {"online": True})

    def test_stale_cache_refetched(self):
        mr._status_cache = {"online": False}
        mr._status_cache_ts = 0.0
        with mock.patch("time.monotonic", return_value=100.0):
            with mock.patch(
                "orbit.orbit.core.llm.legacy_adapter.get_status", return_value={"online": True}
            ) as status:
                result = mr._get_cached_status()
        status.assert_called_once()
        self.assertEqual(result, {"online": True})
        self.assertEqual(mr._status_cache, {"online": True})

    def test_status_exception_returns_offline_default(self):
        with mock.patch("time.monotonic", return_value=100.0):
            with mock.patch(
                "orbit.orbit.core.llm.legacy_adapter.get_status", side_effect=RuntimeError("down")
            ):
                with mock.patch.object(mr.logger, "debug") as dbg:
                    result = mr._get_cached_status()
        dbg.assert_called_once()
        self.assertFalse(result["online"])
        self.assertFalse(result["ollama"])


class InitTests(unittest.TestCase):
    def test_routing_table_and_chain(self):
        router = mr.ModelRouter()
        self.assertEqual(router.routing_table[("coding", "simple")], "deepseek-coder:cloudflare")
        self.assertEqual(router.fallback_chain[0], "groq")
        self.assertEqual(router.model_costs["llama3.2:ollama"], 0.0)
        self.assertEqual(router.task_history, {})


class RouteModelTests(unittest.TestCase):
    def setUp(self):
        self.router = mr.ModelRouter()

    def test_exact_key_available(self):
        with mock.patch.object(self.router, "_check_model_availability", return_value="m1"):
            self.assertEqual(self.router.route_model("coding", "simple"), "m1")

    def test_any_key_fallback(self):
        self.router.routing_table[("custom", "any")] = "custom-model:groq"
        with mock.patch.object(self.router, "_check_model_availability", return_value="custom-model:groq"):
            self.assertEqual(self.router.route_model("custom", "complex"), "custom-model:groq")

    def test_default_model_when_no_key(self):
        with mock.patch.object(self.router, "_check_model_availability", return_value="llama3.2:ollama") as avail:
            self.assertEqual(self.router.route_model("unknown", "simple"), "llama3.2:ollama")
        avail.assert_called_once_with("llama3.2:ollama")

    def test_unavailable_uses_fallback(self):
        with mock.patch.object(self.router, "_check_model_availability", return_value=None):
            with mock.patch.object(self.router, "_get_fallback_model", return_value="fb:groq"):
                with mock.patch.object(mr.logger, "warning") as warn:
                    self.assertEqual(self.router.route_model("coding", "complex"), "fb:groq")
        warn.assert_called_once()


class AvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.router = mr.ModelRouter()

    def _check(self, model, status):
        with mock.patch.object(mr, "_get_cached_status", return_value=status):
            return self.router._check_model_availability(model)

    def test_ollama_online(self):
        self.assertEqual(self._check("llama3.2:ollama", {"online": True}), "llama3.2:ollama")

    def test_ollama_offline(self):
        self.assertIsNone(self._check("llama3.2:ollama", {"online": False}))

    def test_ollama_empty_base(self):
        self.assertIsNone(self._check(":ollama", {"online": True}))

    def test_openrouter(self):
        self.assertEqual(
            self._check("deepseek-r1:openrouter", {"online": True, "openrouter_configured": True}),
            "deepseek-r1:openrouter",
        )
        self.assertIsNone(self._check("deepseek-r1:openrouter", {"online": True, "openrouter_configured": False}))

    def test_gemini(self):
        self.assertEqual(
            self._check("gemini:gemini", {"online": True, "gemini_configured": True}), "gemini:gemini"
        )
        self.assertIsNone(self._check("gemini:gemini", {"online": True, "gemini_configured": False}))

    def test_groq(self):
        self.assertEqual(self._check("x:groq", {"online": True, "groq_configured": True}), "x:groq")
        self.assertIsNone(self._check("x:groq", {"online": True, "groq_configured": False}))

    def test_cloudflare(self):
        self.assertEqual(
            self._check("x:cloudflare", {"online": True, "cloudflare_configured": True}), "x:cloudflare"
        )
        self.assertIsNone(self._check("x:cloudflare", {"online": True, "cloudflare_configured": False}))

    def test_generic_model_returned(self):
        self.assertEqual(self._check("custom:weird", {"online": True}), "custom:weird")

    def test_exception_returns_none(self):
        with mock.patch.object(mr, "_get_cached_status", side_effect=RuntimeError("boom")):
            with mock.patch.object(mr.logger, "warning") as warn:
                self.assertIsNone(self.router._check_model_availability("x:groq"))
        warn.assert_called_once()


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.router = mr.ModelRouter()

    def _fallback(self, status):
        with mock.patch.object(mr, "_get_cached_status", return_value=status):
            return self.router._get_fallback_model("coding", "simple")

    def test_prefers_groq(self):
        self.assertEqual(self._fallback({"online": True, "groq_configured": True}), "llama-3.3-70b-versatile:groq")

    def test_gemini(self):
        self.assertEqual(
            self._fallback({"online": True, "groq_configured": False, "gemini_configured": True}),
            "gemini-2.0-flash-exp:gemini",
        )

    def test_cloudflare(self):
        self.assertEqual(
            self._fallback(
                {"online": True, "groq_configured": False, "gemini_configured": False, "cloudflare_configured": True}
            ),
            "deepseek-coder:cloudflare",
        )

    def test_ollama_when_only_local(self):
        self.assertEqual(
            self._fallback(
                {
                    "online": True,
                    "groq_configured": False,
                    "gemini_configured": False,
                    "cloudflare_configured": False,
                    "ollama": True,
                }
            ),
            "llama3.2:ollama",
        )

    def test_offline_default(self):
        self.assertEqual(self._fallback({"online": False}), "llama3.2:ollama")


class CostAndHistoryTests(unittest.TestCase):
    def setUp(self):
        self.router = mr.ModelRouter()

    def test_cost_known_model(self):
        with mock.patch.object(self.router, "route_model", return_value="deepseek-r1:openrouter"):
            self.assertAlmostEqual(self.router.get_cost_estimate("reasoning", "complex", 2000), 0.002)

    def test_cost_unknown_model_default(self):
        with mock.patch.object(self.router, "route_model", return_value="mystery"):
            self.assertAlmostEqual(self.router.get_cost_estimate("x", "simple", 1000), 0.001)

    def test_log_task_creates_history(self):
        with mock.patch.object(self.router, "get_cost_estimate", return_value=0.5):
            self.router.log_task("coding", "simple", "m", 100, 20)
        entry = self.router.task_history["coding"][0]
        self.assertEqual(entry["model"], "m")
        self.assertEqual(entry["cost"], 0.5)

    def test_log_task_trims_history(self):
        with mock.patch.object(self.router, "get_cost_estimate", return_value=0.0):
            for i in range(105):
                self.router.log_task("coding", "simple", "m", 1, i)
        self.assertEqual(len(self.router.task_history["coding"]), 100)

    def test_get_stats_empty(self):
        stats = self.router.get_stats()
        self.assertEqual(stats["routing_table"], len(self.router.routing_table))
        self.assertEqual(stats["task_history"], {})

    def test_get_stats_populated(self):
        self.router.task_history["coding"] = [
            {"tokens": 10, "cost": 0.1, "duration_ms": 20},
            {"tokens": 30, "cost": 0.3, "duration_ms": 40},
        ]
        stats = self.router.get_stats()["task_history"]["coding"]
        self.assertEqual(stats["count"], 2)
        self.assertEqual(stats["total_tokens"], 40)
        self.assertAlmostEqual(stats["total_cost"], 0.4)
        self.assertAlmostEqual(stats["avg_duration_ms"], 30)

    def test_update_routing(self):
        self.router.update_routing("coding", "simple", "new:groq")
        self.assertEqual(self.router.routing_table[("coding", "simple")], "new:groq")


class AnalyzeTaskTests(unittest.TestCase):
    def setUp(self):
        self.router = mr.ModelRouter()

    def test_coding_simple(self):
        self.assertEqual(self.router.analyze_task("fix this python bug"), ("coding", "simple"))

    def test_coding_complex(self):
        self.assertEqual(self.router.analyze_task("x" * 201 + " code"), ("coding", "complex"))

    def test_reasoning(self):
        self.assertEqual(self.router.analyze_task("why is the sky blue"), ("reasoning", "complex"))

    def test_search(self):
        self.assertEqual(self.router.analyze_task("search the web for news"), ("search", "simple"))

    def test_vision(self):
        self.assertEqual(self.router.analyze_task("describe this image"), ("vision", "simple"))

    def test_writing_simple(self):
        self.assertEqual(self.router.analyze_task("write a short poem"), ("writing", "simple"))

    def test_writing_complex(self):
        self.assertEqual(self.router.analyze_task("write " + "x" * 301), ("writing", "complex"))

    def test_fast(self):
        self.assertEqual(self.router.analyze_task("quick tldr please"), ("fast", "simple"))

    def test_general(self):
        self.assertEqual(self.router.analyze_task("hello there"), ("general", "simple"))


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self.router = mr.ModelRouter()
        self._orig = mr._model_router
        mr._model_router = self.router
        self.addCleanup(setattr, mr, "_model_router", self._orig)

    def test_get_model_router(self):
        self.assertIs(mr.get_model_router(), self.router)

    def test_route_model_wrapper(self):
        with mock.patch.object(self.router, "route_model", return_value="m") as rm:
            self.assertEqual(mr.route_model("coding", "simple"), "m")
        rm.assert_called_once_with("coding", "simple")

    def test_analyze_and_route(self):
        with mock.patch.object(self.router, "analyze_task", return_value=("coding", "simple")):
            with mock.patch.object(self.router, "route_model", return_value="m"):
                self.assertEqual(mr.analyze_and_route("fix code"), ("coding", "simple", "m"))

    def test_get_cost_estimate_wrapper(self):
        with mock.patch.object(self.router, "get_cost_estimate", return_value=0.2) as ce:
            self.assertEqual(mr.get_cost_estimate("coding", "simple", 500), 0.2)
        ce.assert_called_once_with("coding", "simple", 500)

    def test_get_stats_wrapper(self):
        with mock.patch.object(self.router, "get_stats", return_value={"x": 1}):
            self.assertEqual(mr.get_stats(), {"x": 1})

    def test_singleton_created(self):
        mr._model_router = None
        created = mr.get_model_router()
        self.assertIsInstance(created, mr.ModelRouter)
        self.assertIs(mr.get_model_router(), created)


if __name__ == "__main__":
    unittest.main()
