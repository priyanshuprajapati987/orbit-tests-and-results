"""Deep tests for orbit/orbit/core/llm/router.py (Loop 65/4)."""

import asyncio
import json
import os
import sys
import types
import unittest
from unittest import mock

from orbit.orbit.core.llm import router as rt


def run(coro):
    return asyncio.run(coro)


def resp(status=200, json_data=None, lines=None):
    r = mock.MagicMock()
    r.status_code = status
    r.json.return_value = {} if json_data is None else json_data
    r.iter_lines.return_value = lines or []
    return r


def key_patcher(**mapping):
    return mock.patch(
        "orbit.orbit.core.provider_keys.get_provider_key",
        side_effect=lambda p: mapping.get(p),
    )


def trust_patcher(allowed=True, reason="ok", record_side_effect=None):
    tm = mock.MagicMock()
    tm.can_act.return_value = {"allowed": allowed, "reason": reason}
    if record_side_effect is not None:
        tm.record_usage.side_effect = record_side_effect
    return mock.patch("orbit.orbit.core.kill_switch.get_trust_manager", return_value=tm)


def make_router():
    return rt.LLMRouter()


class DataTypeTests(unittest.TestCase):
    def test_provider_status_values(self):
        self.assertEqual(rt.ProviderStatus.UNKNOWN.value, "unknown")
        self.assertEqual(rt.ProviderStatus.AVAILABLE.value, "available")

    def test_request_defaults(self):
        req = rt.LLMRequest(prompt="hi")
        self.assertIsNone(req.model)
        self.assertTrue(req.use_cache)
        self.assertFalse(req.reflect)

    def test_response_defaults(self):
        r = rt.LLMResponse(content="x", provider="p", model="m", latency_ms=1)
        self.assertTrue(r.success)
        self.assertFalse(r.used_cache)


class EffectivePromptTests(unittest.TestCase):
    def test_none(self):
        self.assertIsNone(rt.LLMRouter._effective_system_prompt(rt.LLMRequest(prompt="p")))

    def test_extra_context_appended(self):
        req = rt.LLMRequest(prompt="p", system_prompt="SYS", extra_context="CTX")
        out = rt.LLMRouter._effective_system_prompt(req)
        self.assertIn("SYS", out)
        self.assertIn("CTX", out)
        self.assertIn("<context_data>", out)

    def test_extra_context_without_system_prompt(self):
        req = rt.LLMRequest(prompt="p", extra_context="CTX")
        out = rt.LLMRouter._effective_system_prompt(req)
        self.assertIn("CTX", out)


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_update_stats_new_provider_then_success(self):
        self.r._update_stats("brandnew", 100.0, True)
        self.assertEqual(self.r.provider_stats["brandnew"]["ok"], 1)
        self.r._update_stats("brandnew", 200.0, True)
        self.assertAlmostEqual(self.r.provider_stats["brandnew"]["avg_ms"], 150.0)

    def test_update_stats_failure(self):
        self.r._update_stats("ollama", 50.0, False)
        self.assertEqual(self.r.provider_stats["ollama"]["fail"], 1)

    def test_healthy_unknown_provider(self):
        self.assertEqual(self.r._healthy("nope"), rt.ProviderStatus.UNKNOWN)

    def test_healthy_few_trials(self):
        self.r.provider_stats["ollama"] = {"ok": 1, "fail": 0, "avg_ms": 0}
        self.assertEqual(self.r._healthy("ollama"), rt.ProviderStatus.UNKNOWN)

    def test_healthy_available_and_unavailable(self):
        self.r.provider_stats["ollama"] = {"ok": 3, "fail": 0, "avg_ms": 0}
        self.assertEqual(self.r._healthy("ollama"), rt.ProviderStatus.AVAILABLE)
        self.r.provider_stats["ollama"] = {"ok": 0, "fail": 3, "avg_ms": 0}
        self.assertEqual(self.r._healthy("ollama"), rt.ProviderStatus.UNAVAILABLE)


class InternetTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_cached(self):
        self.r._internet_cache = True
        self.r._internet_cache_time = rt.time.monotonic()
        with mock.patch("socket.socket") as sock:
            self.assertTrue(self.r._check_internet())
        sock.assert_not_called()

    def test_socket_success(self):
        self.r._internet_cache = None
        with mock.patch("socket.socket"):
            self.assertTrue(self.r._check_internet())

    def test_socket_oserror(self):
        self.r._internet_cache = None
        with mock.patch("socket.socket", side_effect=OSError("no net")):
            self.assertFalse(self.r._check_internet())


class GatewayModelTests(unittest.TestCase):
    def test_all_branches(self):
        self.assertEqual(rt.LLMRouter._gateway_model("qwen3-coder"), "auto/best-coding")
        self.assertEqual(rt.LLMRouter._gateway_model("deepseek-r1"), "auto/best-reasoning")
        self.assertEqual(rt.LLMRouter._gateway_model("llama-fast"), "auto/best-fast")
        self.assertEqual(rt.LLMRouter._gateway_model("mystery"), "auto/best-chat")


class ExtractContentTests(unittest.TestCase):
    def test_non_stream_ok(self):
        r = resp(json_data={"choices": [{"message": {"content": "hi"}}]})
        self.assertEqual(rt.LLMRouter._extract_content(r, stream=False), "hi")

    def test_non_stream_parse_fail(self):
        r = mock.MagicMock()
        r.json.side_effect = ValueError("bad")
        self.assertIsNone(rt.LLMRouter._extract_content(r, stream=False))

    def test_stream_accumulates(self):
        lines = [
            "",
            "not-data",
            'data: {"choices": [{"delta": {"content": "a"}}]}',
            'data: {"choices": [{"delta": {"reasoning_content": "b"}}]}',
            "data: [DONE]",
            "data: ",
            "data: garbage",
        ]
        r = resp(lines=lines)
        self.assertEqual(rt.LLMRouter._extract_content(r, stream=True), "ab")

    def test_stream_empty_returns_none(self):
        r = resp(lines=["data: [DONE]"])
        self.assertIsNone(rt.LLMRouter._extract_content(r, stream=True))


class CallOllamaTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_success(self):
        r = resp(json_data={"message": {"content": "hello"}})
        with mock.patch("requests.post", return_value=r):
            out = run(self.r._call_ollama(rt.LLMRequest(prompt="p", history=[{"role": "user", "content": "q"}])))
        self.assertTrue(out.success)
        self.assertEqual(out.content, "hello")

    def test_empty_content_falls_back_to_thinking(self):
        r = resp(json_data={"message": {"content": "  ", "thinking": "thoughts"}})
        with mock.patch("requests.post", return_value=r):
            out = run(self.r._call_ollama(rt.LLMRequest(prompt="p", system_prompt="S", max_tokens=10)))
        self.assertEqual(out.content, "thoughts")

    def test_disable_thinking_payload(self):
        r = resp(json_data={"message": {"content": "x"}})
        with mock.patch.object(rt, "OLLAMA_DISABLE_THINKING", True), mock.patch(
            "requests.post", return_value=r
        ) as post:
            run(self.r._call_ollama(rt.LLMRequest(prompt="p"), model="m"))
        self.assertFalse(post.call_args.kwargs["json"]["think"])

    def test_http_error(self):
        with mock.patch("requests.post", return_value=resp(status=500)):
            out = run(self.r._call_ollama(rt.LLMRequest(prompt="p")))
        self.assertFalse(out.success)
        self.assertIn("500", out.content)

    def test_exception(self):
        with mock.patch("requests.post", side_effect=RuntimeError("down")):
            out = run(self.r._call_ollama(rt.LLMRequest(prompt="p", model="m")))
        self.assertFalse(out.success)
        self.assertIn("down", out.error)


class CallGeminiTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_key(self):
        with key_patcher(gemini=None), mock.patch.object(rt, "GEMINI_API_KEY", ""):
            self.assertIsNone(run(self.r._call_gemini(rt.LLMRequest(prompt="p"), "gemini-1")))

    def test_placeholder_key(self):
        with key_patcher(gemini="your_gemini_api_key_here"):
            self.assertIsNone(run(self.r._call_gemini(rt.LLMRequest(prompt="p"), "g")))

    def test_success_with_history(self):
        data = {"candidates": [{"content": {"parts": [{"text": "gem"}]}}]}
        with key_patcher(gemini="k"), mock.patch("requests.post", return_value=resp(json_data=data)):
            out = run(
                self.r._call_gemini(
                    rt.LLMRequest(
                        prompt="p",
                        system_prompt="S",
                        history=[{"role": "assistant", "content": "a"}, {"role": "user", "content": "u"}],
                    ),
                    "g",
                )
            )
        self.assertEqual(out.content, "gem")

    def test_no_candidates(self):
        with key_patcher(gemini="k"), mock.patch("requests.post", return_value=resp(json_data={"candidates": []})):
            self.assertIsNone(run(self.r._call_gemini(rt.LLMRequest(prompt="p"), "g")))

    def test_non_200(self):
        with key_patcher(gemini="k"), mock.patch("requests.post", return_value=resp(status=400)):
            self.assertIsNone(run(self.r._call_gemini(rt.LLMRequest(prompt="p"), "g")))

    def test_exception(self):
        with key_patcher(gemini="k"), mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertIsNone(run(self.r._call_gemini(rt.LLMRequest(prompt="p"), "g")))


class CallOpenRouterTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_key(self):
        with key_patcher(openrouter=None), mock.patch.object(rt, "OPENROUTER_API_KEY", ""):
            self.assertIsNone(run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "m")))

    def test_placeholder_key(self):
        with key_patcher(openrouter="your_openrouter_api_key_here"):
            self.assertIsNone(run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "m")))

    def test_gateway_success_stream(self):
        lines = ['data: {"choices": [{"delta": {"content": "gate"}}]}']
        with key_patcher(openrouter="k"), mock.patch.object(
            rt, "OPENROUTER_BASE_URL", "http://localhost:20128/v1"
        ), mock.patch("requests.post", return_value=resp(lines=lines)):
            out = run(
                self.r._call_openrouter(
                    rt.LLMRequest(prompt="p", system_prompt="S", history=[{"role": "user", "content": "h"}], max_tokens=5),
                    "qwen3-coder",
                )
            )
        self.assertEqual(out.content, "gate")
        self.assertEqual(out.model, "auto/best-coding")

    def test_direct_adds_prefix(self):
        data = {"choices": [{"message": {"content": "direct"}}]}
        with key_patcher(openrouter="k"), mock.patch.object(
            rt, "OPENROUTER_BASE_URL", "https://openrouter.ai/api"
        ), mock.patch("requests.post", return_value=resp(json_data=data)) as post:
            out = run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "some-model"))
        self.assertEqual(out.content, "direct")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "openrouter/some-model")

    def test_direct_keeps_prefix(self):
        data = {"choices": [{"message": {"content": "d"}}]}
        with key_patcher(openrouter="k"), mock.patch.object(
            rt, "OPENROUTER_BASE_URL", "https://openrouter.ai/api"
        ), mock.patch("requests.post", return_value=resp(json_data=data)) as post:
            run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "openrouter/x"))
        self.assertEqual(post.call_args.kwargs["json"]["model"], "openrouter/x")

    def test_non_200(self):
        with key_patcher(openrouter="k"), mock.patch("requests.post", return_value=resp(status=502)):
            self.assertIsNone(run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "m")))

    def test_empty_content(self):
        with key_patcher(openrouter="k"), mock.patch("requests.post", return_value=resp(lines=[])):
            self.assertIsNone(run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "m")))

    def test_exception(self):
        with key_patcher(openrouter="k"), mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertIsNone(run(self.r._call_openrouter(rt.LLMRequest(prompt="p"), "m")))


class CallOpenAITests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_key(self):
        with key_patcher(openai=None), mock.patch.object(rt, "OPENAI_API_KEY", ""):
            self.assertIsNone(run(self.r._call_openai(rt.LLMRequest(prompt="p"), "m")))

    def test_reasoning_model(self):
        data = {"choices": [{"message": {"content": "r"}}]}
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(json_data=data)) as post:
            out = run(
                self.r._call_openai(
                    rt.LLMRequest(
                        prompt="p",
                        system_prompt="S",
                        history=[{"role": "user", "content": "h"}],
                        reasoning_effort="high",
                    ),
                    "gpt-6",
                )
            )
        self.assertEqual(out.content, "r")
        self.assertEqual(post.call_args.kwargs["json"]["reasoning_effort"], "high")

    def test_invalid_effort_defaults(self):
        data = {"choices": [{"message": {"content": "r"}}]}
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(json_data=data)) as post:
            run(self.r._call_openai(rt.LLMRequest(prompt="p", reasoning_effort="bogus"), "o1"))
        self.assertEqual(post.call_args.kwargs["json"]["reasoning_effort"], "medium")

    def test_non_reasoning_model(self):
        data = {"choices": [{"message": {"content": "r"}}]}
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(json_data=data)) as post:
            run(self.r._call_openai(rt.LLMRequest(prompt="p"), "gpt-4o"))
        self.assertIn("temperature", post.call_args.kwargs["json"])

    def test_reasoning_content_fallback(self):
        data = {"choices": [{"message": {"reasoning_content": "thinking"}}]}
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(json_data=data)):
            out = run(self.r._call_openai(rt.LLMRequest(prompt="p"), "o3"))
        self.assertEqual(out.content, "thinking")

    def test_non_200(self):
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(status=500)):
            self.assertIsNone(run(self.r._call_openai(rt.LLMRequest(prompt="p"), "m")))

    def test_no_choices(self):
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(json_data={"choices": []})):
            self.assertIsNone(run(self.r._call_openai(rt.LLMRequest(prompt="p"), "m")))

    def test_empty_content(self):
        data = {"choices": [{"message": {"content": "   "}}]}
        with key_patcher(openai="k"), mock.patch("requests.post", return_value=resp(json_data=data)):
            self.assertIsNone(run(self.r._call_openai(rt.LLMRequest(prompt="p"), "m")))

    def test_exception(self):
        with key_patcher(openai="k"), mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertIsNone(run(self.r._call_openai(rt.LLMRequest(prompt="p"), "m")))


class CallGroqTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_key(self):
        with key_patcher(groq=None), mock.patch.object(rt, "GROQ_API_KEY", ""):
            self.assertIsNone(run(self.r._call_groq(rt.LLMRequest(prompt="p"), "m")))

    def test_success(self):
        data = {"choices": [{"message": {"content": "fast"}}]}
        with key_patcher(groq="k"), mock.patch("requests.post", return_value=resp(json_data=data)):
            out = run(
                self.r._call_groq(
                    rt.LLMRequest(
                        prompt="p",
                        system_prompt="S",
                        history=[{"role": "user", "content": "h"}],
                        max_tokens=9,
                    ),
                    "m",
                )
            )
        self.assertEqual(out.content, "fast")

    def test_no_choices(self):
        with key_patcher(groq="k"), mock.patch(
            "requests.post", return_value=resp(json_data={"choices": []})
        ):
            self.assertIsNone(run(self.r._call_groq(rt.LLMRequest(prompt="p"), "m")))

    def test_empty_content(self):
        data = {"choices": [{"message": {"content": ""}}]}
        with key_patcher(groq="k"), mock.patch("requests.post", return_value=resp(json_data=data)):
            self.assertIsNone(run(self.r._call_groq(rt.LLMRequest(prompt="p"), "m")))

    def test_non_200(self):
        with key_patcher(groq="k"), mock.patch("requests.post", return_value=resp(status=429)):
            self.assertIsNone(run(self.r._call_groq(rt.LLMRequest(prompt="p"), "m")))

    def test_exception(self):
        with key_patcher(groq="k"), mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertIsNone(run(self.r._call_groq(rt.LLMRequest(prompt="p"), "m")))


class CallCloudflareTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_token(self):
        with key_patcher(cloudflare=None), mock.patch.object(rt, "CLOUDFLARE_API_TOKEN", ""):
            self.assertIsNone(run(self.r._call_cloudflare(rt.LLMRequest(prompt="p"), "m")))

    def test_success(self):
        data = {"result": {"response": "cf"}}
        with key_patcher(cloudflare="k"), mock.patch("requests.post", return_value=resp(json_data=data)):
            out = run(
                self.r._call_cloudflare(
                    rt.LLMRequest(prompt="p", system_prompt="S", history=[{"role": "user", "content": "h"}]),
                    "m",
                )
            )
        self.assertEqual(out.content, "cf")

    def test_no_content(self):
        with key_patcher(cloudflare="k"), mock.patch(
            "requests.post", return_value=resp(json_data={"result": {}})
        ):
            self.assertIsNone(run(self.r._call_cloudflare(rt.LLMRequest(prompt="p"), "m")))

    def test_non_200(self):
        with key_patcher(cloudflare="k"), mock.patch("requests.post", return_value=resp(status=500)):
            self.assertIsNone(run(self.r._call_cloudflare(rt.LLMRequest(prompt="p"), "m")))

    def test_exception(self):
        with key_patcher(cloudflare="k"), mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertIsNone(run(self.r._call_cloudflare(rt.LLMRequest(prompt="p"), "m")))


class CallPortkeyTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_key(self):
        with mock.patch("orbit.orbit.core.config.PORTKEY_API_KEY", ""), mock.patch(
            "orbit.orbit.core.config.PORTKEY_GATEWAY_URL", ""
        ):
            self.assertIsNone(run(self.r._call_portkey(rt.LLMRequest(prompt="p"))))

    def test_success_uses_response_model(self):
        data = {"choices": [{"message": {"content": "pk"}}], "model": "actual-model"}
        with mock.patch("orbit.orbit.core.config.PORTKEY_API_KEY", "k"), mock.patch(
            "requests.post", return_value=resp(json_data=data)
        ):
            out = run(
                self.r._call_portkey(
                    rt.LLMRequest(prompt="p", system_prompt="S", history=[{"role": "user", "content": "h"}]),
                    gateway_url="http://gw",
                    api_key="k",
                    model="m",
                )
            )
        self.assertEqual(out.content, "pk")
        self.assertEqual(out.model, "actual-model")

    def test_no_choices(self):
        with mock.patch("orbit.orbit.core.config.PORTKEY_API_KEY", "k"), mock.patch(
            "requests.post", return_value=resp(json_data={"choices": []})
        ):
            self.assertIsNone(run(self.r._call_portkey(rt.LLMRequest(prompt="p"), api_key="k", model="m")))

    def test_empty_content(self):
        data = {"choices": [{"message": {"content": ""}}]}
        with mock.patch("orbit.orbit.core.config.PORTKEY_API_KEY", "k"), mock.patch(
            "requests.post", return_value=resp(json_data=data)
        ):
            self.assertIsNone(run(self.r._call_portkey(rt.LLMRequest(prompt="p"), api_key="k", model="m")))

    def test_non_200(self):
        with mock.patch("orbit.orbit.core.config.PORTKEY_API_KEY", "k"), mock.patch(
            "requests.post", return_value=resp(status=500)
        ):
            self.assertIsNone(run(self.r._call_portkey(rt.LLMRequest(prompt="p"), api_key="k", model="m")))

    def test_exception(self):
        with mock.patch("orbit.orbit.core.config.PORTKEY_API_KEY", "k"), mock.patch(
            "requests.post", side_effect=RuntimeError("x")
        ):
            self.assertIsNone(run(self.r._call_portkey(rt.LLMRequest(prompt="p"), api_key="k", model="m")))


class AssessQualityTests(unittest.TestCase):
    def _assess(self, content, prompt="p"):
        return rt.LLMRouter._assess_quality(rt.LLMRequest(prompt=prompt), rt.LLMResponse(content, "p", "m", 1))

    def test_empty(self):
        score, needs, reason = self._assess("")
        self.assertEqual(score, 0.0)
        self.assertTrue(needs)

    def test_hedged(self):
        with mock.patch("orbit.orbit.core.reasoning_depth.analyze_reasoning", return_value={"depth_score": 50}):
            score, needs, reason = self._assess("I'm not sure about that, but maybe.")
        self.assertTrue(needs)
        self.assertEqual(reason, "hedged / refused")

    def test_short_and_truncated(self):
        with mock.patch("orbit.orbit.core.reasoning_depth.analyze_reasoning", return_value={"depth_score": 50}):
            score, needs, reason = self._assess("short", prompt="this is a much longer question here")
        self.assertIn("short", reason)
        self.assertFalse(needs)

    def test_truncated_reason(self):
        with mock.patch("orbit.orbit.core.reasoning_depth.analyze_reasoning", return_value={"depth_score": 50}):
            score, needs, reason = self._assess("a complete long answer without terminal punctuation")
        self.assertIn("truncated", reason)

    def test_reasoning_analysis_exception(self):
        with mock.patch(
            "orbit.orbit.core.reasoning_depth.analyze_reasoning", side_effect=RuntimeError("x")
        ):
            score, needs, reason = self._assess("A fine answer.")
        self.assertFalse(needs)
        self.assertGreater(score, 0)

    def test_clamped(self):
        with mock.patch("orbit.orbit.core.reasoning_depth.analyze_reasoning", return_value={"depth_score": 999}):
            score, _, _ = self._assess("A fine answer.")
        self.assertLessEqual(score, 1.0)


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_audit_success(self):
        req = rt.LLMRequest(prompt="hello world", category="c", user_id="u1")
        response = rt.LLMResponse("some output", "ollama", "llama3", 10)
        audit = mock.MagicMock()
        tm = mock.MagicMock()
        pricing = {"ollama": {"llama3": {"output": 1.0}, "default": {}}}
        with mock.patch("orbit.orbit.core.llm_audit.get_llm_audit", return_value=audit), mock.patch(
            "orbit.orbit.core.cost_optimizer.PROVIDER_PRICING", pricing
        ), mock.patch("orbit.orbit.core.kill_switch.get_trust_manager", return_value=tm):
            self.r._audit_call(req, response)
        audit.log.assert_called_once()
        tm.record_usage.assert_called_once()

    def test_audit_cost_failure_still_logs(self):
        req = rt.LLMRequest(prompt="p")
        response = rt.LLMResponse("out", "p", "m", 1)
        audit = mock.MagicMock()
        pricing = mock.MagicMock()
        pricing.get.side_effect = RuntimeError("no pricing")
        with mock.patch("orbit.orbit.core.llm_audit.get_llm_audit", return_value=audit), mock.patch(
            "orbit.orbit.core.cost_optimizer.PROVIDER_PRICING", pricing
        ), mock.patch("orbit.orbit.core.kill_switch.get_trust_manager", return_value=mock.MagicMock()):
            self.r._audit_call(req, response)
        audit.log.assert_called_once()

    def test_audit_outer_exception(self):
        with mock.patch("orbit.orbit.core.llm_audit.get_llm_audit", side_effect=RuntimeError("x")):
            # Should not raise
            self.r._audit_call(rt.LLMRequest(prompt="p"), rt.LLMResponse("", "p", "m", 1))


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def _plan(self, qtype="general"):
        plan = mock.MagicMock()
        plan.query_type.value = qtype
        plan.chain = [("ollama", "llama3")]
        return plan

    def test_gate_error_allows(self):
        req = rt.LLMRequest(prompt="p", use_cache=False, system_prompt="S", category="general")
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with mock.patch(
            "orbit.orbit.core.kill_switch.get_trust_manager", side_effect=RuntimeError("gate down")
        ), mock.patch.object(self.r, "_generate_with_failover", return_value=good), mock.patch.object(
            self.r, "_audit_call"
        ), mock.patch.object(self.r, "_maybe_reflect", return_value=good):
            out = run(self.r.generate(req))
        self.assertTrue(out.success)

    def test_gate_blocked(self):
        req = rt.LLMRequest(prompt="p")
        with trust_patcher(allowed=False, reason="budget"):
            out = run(self.r.generate(req))
        self.assertFalse(out.success)
        self.assertIn("blocked", out.error)

    def test_classifies_and_sets_system_prompt(self):
        req = rt.LLMRequest(prompt="p", use_cache=False)
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with trust_patcher(), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ), mock.patch.object(rt, "get_orchestrator") as orch, mock.patch(
            "orbit.orbit.core.prompts.system_prompt_for", return_value="SYS"
        ):
            orch.return_value.plan.return_value = self._plan("coding")
            out = run(self.r.generate(req))
        self.assertEqual(req.category, "coding")
        self.assertEqual(req.system_prompt, "SYS")

    def test_partial_classification_keeps_system_prompt(self):
        req = rt.LLMRequest(prompt="p", use_cache=False, system_prompt="MINE")
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with trust_patcher(), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ), mock.patch.object(rt, "get_orchestrator") as orch:
            orch.return_value.plan.return_value = self._plan("news")
            run(self.r.generate(req))
        self.assertEqual(req.category, "news")
        self.assertEqual(req.system_prompt, "MINE")

    def test_trace_span_start_and_end(self):
        req = rt.LLMRequest(prompt="p", use_cache=False, system_prompt="S", category="general")
        req._trace_id = "trace1"
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        tracer = mock.MagicMock()
        tracer.start_span.return_value = "span1"
        with trust_patcher(), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ), mock.patch("orbit.orbit.core.execution_trace.get_execution_tracer", return_value=tracer):
            run(self.r.generate(req))
        tracer.start_span.assert_called_once()
        tracer.end_span.assert_called_once()

    def test_trace_start_failure_ignored(self):
        req = rt.LLMRequest(prompt="p", use_cache=False, system_prompt="S", category="general")
        req._trace_id = "trace1"
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with trust_patcher(), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ), mock.patch(
            "orbit.orbit.core.execution_trace.get_execution_tracer", side_effect=RuntimeError("x")
        ):
            out = run(self.r.generate(req))
        self.assertTrue(out.success)

    def test_end_span_exception_swallowed(self):
        req = rt.LLMRequest(prompt="p", use_cache=False, system_prompt="S", category="general")
        req._trace_id = "trace1"
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        tracer = mock.MagicMock()
        tracer.start_span.return_value = "span1"
        tracer.end_span.side_effect = RuntimeError("x")
        with trust_patcher(), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ), mock.patch("orbit.orbit.core.execution_trace.get_execution_tracer", return_value=tracer):
            out = run(self.r.generate(req))
        self.assertTrue(out.success)

    def test_rate_limiter_exception_ignored(self):
        req = rt.LLMRequest(prompt="p", use_cache=False, system_prompt="S", category="general")
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with trust_patcher(), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ), mock.patch.object(rt, "get_limiter") as lim:
            lim.return_value.scoped_check.side_effect = RuntimeError("x")
            out = run(self.r.generate(req))
        self.assertTrue(out.success)

    def test_cache_hit(self):
        req = rt.LLMRequest(prompt="p", use_cache=True, system_prompt="S", category="general")
        req._trace_id = "trace1"
        cached = rt.LLMResponse("cached", "ollama", "m", 1)
        cache = mock.MagicMock()
        cache.get.return_value = cached
        tracer = mock.MagicMock()
        tracer.start_span.return_value = "span1"
        with trust_patcher(), mock.patch.object(rt, "is_cacheable", return_value=True), mock.patch.object(
            rt, "get_cache", return_value=cache
        ), mock.patch.object(self.r, "_audit_call"), mock.patch(
            "orbit.orbit.core.execution_trace.get_execution_tracer", return_value=tracer
        ):
            out = run(self.r.generate(req))
        self.assertTrue(out.used_cache)
        self.assertEqual(out.content, "cached")
        tracer.end_span.assert_called_once()

    def test_cache_shared_miss(self):
        req = rt.LLMRequest(prompt="p", use_cache=True, system_prompt="S", category="general")
        shared = rt.LLMResponse("shared", "ollama", "m", 1)
        cache = mock.MagicMock()
        cache.get.return_value = None
        cache.aclaim_miss = mock.AsyncMock(return_value=(False, shared))
        with trust_patcher(), mock.patch.object(rt, "is_cacheable", return_value=True), mock.patch.object(
            rt, "get_cache", return_value=cache
        ), mock.patch.object(self.r, "_audit_call"):
            out = run(self.r.generate(req))
        self.assertTrue(out.used_cache)
        self.assertEqual(out.content, "shared")

    def test_cache_miss_computes(self):
        req = rt.LLMRequest(prompt="p", use_cache=True, system_prompt="S", category="general")
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        cache = mock.MagicMock()
        cache.get.return_value = None
        cache.aclaim_miss = mock.AsyncMock(return_value=(False, None))
        with trust_patcher(), mock.patch.object(rt, "is_cacheable", return_value=True), mock.patch.object(
            rt, "get_cache", return_value=cache
        ), mock.patch.object(self.r, "_generate_with_failover", return_value=good), mock.patch.object(
            self.r, "_audit_call"
        ), mock.patch.object(self.r, "_maybe_reflect", return_value=good):
            out = run(self.r.generate(req))
        cache.set.assert_called_once()
        self.assertTrue(out.success)

    def test_not_cacheable(self):
        req = rt.LLMRequest(prompt="p", use_cache=True, system_prompt="S", category="general")
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with trust_patcher(), mock.patch.object(rt, "is_cacheable", return_value=False), mock.patch.object(
            self.r, "_generate_with_failover", return_value=good
        ), mock.patch.object(self.r, "_audit_call"), mock.patch.object(
            self.r, "_maybe_reflect", return_value=good
        ):
            out = run(self.r.generate(req))
        self.assertTrue(out.success)


class MaybeReflectTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_skips_when_not_requested(self):
        req = rt.LLMRequest(prompt="p")
        response = rt.LLMResponse("ok", "p", "m", 1)
        self.assertIs(run(self.r._maybe_reflect(req, response)), response)

    def test_skips_on_failure(self):
        req = rt.LLMRequest(prompt="p", reflect=True)
        response = rt.LLMResponse("bad", "p", "m", 1, success=False)
        self.assertIs(run(self.r._maybe_reflect(req, response)), response)

    def test_skips_on_cache(self):
        req = rt.LLMRequest(prompt="p", reflect=True)
        response = rt.LLMResponse("ok", "p", "m", 1, used_cache=True)
        self.assertIs(run(self.r._maybe_reflect(req, response)), response)

    def test_no_refine_needed(self):
        req = rt.LLMRequest(prompt="p", reflect=True)
        response = rt.LLMResponse("ok", "p", "m", 1)
        with mock.patch.object(self.r, "_assess_quality", return_value=(0.9, False, "fine")):
            out = run(self.r._maybe_reflect(req, response))
        self.assertEqual(out.confidence, 0.9)

    def test_refines_once(self):
        req = rt.LLMRequest(prompt="p", reflect=True, max_reflections=1)
        response = rt.LLMResponse("weak", "p", "m", 1)
        refined = rt.LLMResponse("better", "p", "m", 1)
        with mock.patch.object(
            self.r,
            "_assess_quality",
            side_effect=[(0.3, True, "weak answer"), (0.9, False, "good")],
        ), mock.patch.object(self.r, "_generate_with_failover", return_value=refined):
            out = run(self.r._maybe_reflect(req, response))
        self.assertTrue(out.refined)
        self.assertEqual(out.content, "better")
        self.assertEqual(out.critique, "weak answer")

    def test_loop_detector_high_breaks(self):
        req = rt.LLMRequest(prompt="p", reflect=True, max_reflections=1)
        response = rt.LLMResponse("weak", "p", "m", 1)
        det = mock.MagicMock()
        det.record_correction.return_value = {"severity": "high"}
        with mock.patch.object(
            self.r, "_assess_quality", return_value=(0.3, True, "x")
        ), mock.patch("orbit.orbit.core.loop_detector.get_loop_detector", return_value=det):
            out = run(self.r._maybe_reflect(req, response))
        self.assertEqual(out.content, "weak")

    def test_refined_failure_breaks(self):
        req = rt.LLMRequest(prompt="p", reflect=True, max_reflections=1)
        response = rt.LLMResponse("weak", "p", "m", 1)
        bad = rt.LLMResponse("", "p", "m", 1, success=False)
        with mock.patch.object(
            self.r, "_assess_quality", return_value=(0.3, True, "x")
        ), mock.patch.object(self.r, "_generate_with_failover", return_value=bad), mock.patch(
            "orbit.orbit.core.loop_detector.get_loop_detector", side_effect=RuntimeError("x")
        ):
            out = run(self.r._maybe_reflect(req, response))
        self.assertEqual(out.content, "weak")

    def test_debate_path(self):
        req = rt.LLMRequest(prompt="p", debate=True)
        response = rt.LLMResponse("ok", "p", "m", 1)
        debated = rt.LLMResponse("debated", "p", "m", 1)
        with mock.patch.object(
            self.r, "_assess_quality", return_value=(0.9, False, "fine")
        ), mock.patch.object(self.r, "_debate_pass", return_value=debated):
            out = run(self.r._maybe_reflect(req, response))
        self.assertEqual(out.content, "debated")


class DebateTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_not_success(self):
        response = rt.LLMResponse("x", "p", "m", 1, success=False)
        self.assertIs(run(self.r._debate_pass(rt.LLMRequest(prompt="p"), response)), response)

    def test_no_counter_arguments(self):
        response = rt.LLMResponse("ok", "p", "m", 1)
        critic = rt.LLMResponse("NO STRONG COUNTER-ARGUMENTS", "p", "m", 1)
        with mock.patch.object(self.r, "_generate_with_failover", return_value=critic):
            out = run(self.r._debate_pass(rt.LLMRequest(prompt="p"), response))
        self.assertIs(out, response)

    def test_critic_failure(self):
        response = rt.LLMResponse("ok", "p", "m", 1)
        bad = rt.LLMResponse("", "p", "m", 1, success=False)
        with mock.patch.object(self.r, "_generate_with_failover", return_value=bad):
            out = run(self.r._debate_pass(rt.LLMRequest(prompt="p"), response))
        self.assertIsNone(out.counter_arguments)

    def test_reconcile_success(self):
        response = rt.LLMResponse("ok", "p", "m", 1)
        response.confidence = 0.5
        critic = rt.LLMResponse("it is wrong because X", "p", "m", 1)
        reconciled = rt.LLMResponse("fixed", "p", "m", 1)
        with mock.patch.object(
            self.r, "_generate_with_failover", side_effect=[critic, reconciled]
        ):
            out = run(self.r._debate_pass(rt.LLMRequest(prompt="p"), response))
        self.assertEqual(out.content, "fixed")
        self.assertTrue(out.refined)
        self.assertEqual(out.counter_arguments, "it is wrong because X")

    def test_reconcile_fails_returns_original(self):
        response = rt.LLMResponse("ok", "p", "m", 1)
        critic = rt.LLMResponse("critique", "p", "m", 1)
        bad = rt.LLMResponse("", "p", "m", 1, success=False)
        with mock.patch.object(
            self.r, "_generate_with_failover", side_effect=[critic, bad]
        ):
            out = run(self.r._debate_pass(rt.LLMRequest(prompt="p"), response))
        self.assertIs(out, response)


class FailoverChainTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def _cb(self, state="closed"):
        cb = mock.MagicMock()
        cb.state.value = state
        return cb

    def _orch(self):
        orch = mock.MagicMock()
        orch.record_quality = mock.MagicMock()
        orch.get_stats.return_value = {}
        return orch

    def test_explicit_openai_online(self):
        req = rt.LLMRequest(prompt="p", model="gpt-6-turbo", category="general")
        good = rt.LLMResponse("ok", "openai", "gpt-6-turbo", 1)
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_call_route", return_value=good
        ) as call, mock.patch.object(rt, "get_circuit_breaker", return_value=self._cb()), mock.patch.object(
            rt, "get_orchestrator", return_value=self._orch()
        ):
            out = run(self.r._run_failover_chain(req))
        self.assertTrue(out.success)
        self.assertEqual(call.call_args[0][0], "openai")

    def test_explicit_other_online_uses_openrouter(self):
        req = rt.LLMRequest(prompt="p", model="mystery-model", category="general")
        good = rt.LLMResponse("ok", "openrouter", "mystery-model", 1)
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_call_route", return_value=good
        ) as call, mock.patch.object(rt, "get_circuit_breaker", return_value=self._cb()), mock.patch.object(
            rt, "get_orchestrator", return_value=self._orch()
        ):
            run(self.r._run_failover_chain(req))
        self.assertEqual(call.call_args[0][0], "openrouter")

    def test_explicit_offline_only_ollama(self):
        req = rt.LLMRequest(prompt="p", model="x", category="general", force_offline=True)
        good = rt.LLMResponse("ok", "ollama", "x", 1)
        with mock.patch.object(self.r, "_call_route", return_value=good) as call, mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=self._orch()):
            run(self.r._run_failover_chain(req))
        providers = [c[0][0] for c in call.call_args_list]
        self.assertEqual(providers, ["ollama"])

    def test_battle_chain_used(self):
        req = rt.LLMRequest(prompt="p", category="general")
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[("ollama", "m")]
        ), mock.patch.object(self.r, "_call_route", return_value=good) as call, mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=self._orch()):
            run(self.r._run_failover_chain(req))
        call.assert_called_once()

    def test_cached_plan_used(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route", return_value=good), mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=self._orch()):
            out = run(self.r._run_failover_chain(req))
        self.assertTrue(out.success)

    def test_plan_computed(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        orch = self._orch()
        orch.plan.return_value = plan
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route", return_value=good), mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=orch):
            out = run(self.r._run_failover_chain(req))
        self.assertTrue(out.success)

    def test_circuit_open_skipped(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route") as call, mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb("open")
        ), mock.patch.object(rt, "get_orchestrator", return_value=self._orch()):
            out = run(self.r._run_failover_chain(req))
        self.assertFalse(out.success)
        call.assert_not_called()

    def test_error_response_then_all_fail(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        bad = rt.LLMResponse("[err]", "ollama", "m", 1, success=False, error="e")
        det = mock.MagicMock()
        orch = self._orch()
        orch.record_quality.side_effect = RuntimeError("quality fail")
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route", return_value=bad), mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=orch), mock.patch(
            "orbit.orbit.core.loop_detector.get_loop_detector", return_value=det
        ):
            out = run(self.r._run_failover_chain(req))
        self.assertFalse(out.success)
        det.record_provider_failure.assert_called_once()

    def test_error_response_loop_detector_exception_swallowed(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        bad = rt.LLMResponse("[err]", "ollama", "m", 1, success=False, error="e")
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route", return_value=bad), mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=self._orch()), mock.patch(
            "orbit.orbit.core.loop_detector.get_loop_detector", side_effect=RuntimeError("x")
        ):
            out = run(self.r._run_failover_chain(req))
        self.assertFalse(out.success)

    def test_circuit_breaker_open_error_skips(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(
            self.r, "_call_route", side_effect=rt.CircuitBreakerOpenError("ollama", 0.0)
        ), mock.patch.object(rt, "get_circuit_breaker", return_value=self._cb()), mock.patch.object(
            rt, "get_orchestrator", return_value=self._orch()
        ):
            out = run(self.r._run_failover_chain(req))
        self.assertFalse(out.success)

    def test_generic_exception_skips(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route", side_effect=RuntimeError("boom")), mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=self._orch()):
            out = run(self.r._run_failover_chain(req))
        self.assertFalse(out.success)

    def test_record_quality_exception_swallowed(self):
        req = rt.LLMRequest(prompt="p", category="general")
        plan = mock.MagicMock()
        plan.chain = [("ollama", "m")]
        req._cached_plan = plan
        good = rt.LLMResponse("ok", "ollama", "m", 1)
        orch = self._orch()
        orch.record_quality.side_effect = RuntimeError("x")
        with mock.patch.object(self.r, "_check_internet", return_value=True), mock.patch.object(
            self.r, "_get_battle_optimized_chain", return_value=[]
        ), mock.patch.object(self.r, "_call_route", return_value=good), mock.patch.object(
            rt, "get_circuit_breaker", return_value=self._cb()
        ), mock.patch.object(rt, "get_orchestrator", return_value=orch):
            out = run(self.r._run_failover_chain(req))
        self.assertTrue(out.success)


class FailoverDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_timeout_returns_error(self):
        with mock.patch("asyncio.wait_for", side_effect=asyncio.TimeoutError):
            out = run(self.r._generate_with_failover(rt.LLMRequest(prompt="p")))
        self.assertFalse(out.success)
        self.assertIn("timeout", out.error)

    def test_invalid_deadline_env_uses_default(self):
        good = rt.LLMResponse("ok", "p", "m", 1)
        with mock.patch.dict(os.environ, {"ORBIT_CHAIN_DEADLINE_S": "not-a-number"}), mock.patch.object(
            self.r, "_run_failover_chain", return_value=good
        ):
            out = run(self.r._generate_with_failover(rt.LLMRequest(prompt="p")))
        self.assertTrue(out.success)

    def test_deadline_clamped(self):
        good = rt.LLMResponse("ok", "p", "m", 1)
        with mock.patch.dict(os.environ, {"ORBIT_CHAIN_DEADLINE_S": "9999"}), mock.patch.object(
            self.r, "_run_failover_chain", return_value=good
        ), mock.patch("asyncio.wait_for", return_value=good) as wf:
            run(self.r._generate_with_failover(rt.LLMRequest(prompt="p")))
        self.assertLessEqual(wf.call_args.kwargs["timeout"], 600.0)


class BattleChainTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def _opt(self, playbooks, pref=None):
        mod = types.ModuleType("orbit.orbit.core.optimization")
        mod.PLAYBOOKS = playbooks
        mod.local_model_preference = pref or (lambda cat: ["pref-a", "pref-b"])
        return mock.patch.dict(sys.modules, {"orbit.orbit.core.optimization": mod})

    def test_no_playbook(self):
        with self._opt({}):
            self.assertEqual(self.r._get_battle_optimized_chain("general", True), [])

    def test_empty_routes(self):
        with self._opt({"general": {"routes": []}}):
            self.assertEqual(self.r._get_battle_optimized_chain("general", True), [])

    def test_code_alias(self):
        playbooks = {"coding": {"routes": [("ollama", "pref-a")]}}
        with self._opt(playbooks), mock.patch.object(
            self.r, "_installed_ollama_models", return_value=["pref-a"]
        ):
            chain = self.r._get_battle_optimized_chain("code", False)
        self.assertEqual(chain, [("ollama", "pref-a")])

    def test_short_entry_skipped(self):
        with self._opt({"general": {"routes": [("only-provider",)]}}):
            self.assertEqual(self.r._get_battle_optimized_chain("general", True), [])

    def test_ollama_model_replaced_with_preference(self):
        playbooks = {"general": {"routes": [("ollama", "missing")]}}
        with self._opt(playbooks, lambda c: ["pref-a"]), mock.patch.object(
            self.r, "_installed_ollama_models", return_value=["pref-a", "other"]
        ):
            chain = self.r._get_battle_optimized_chain("general", False)
        self.assertEqual(chain, [("ollama", "pref-a")])

    def test_ollama_replacement_default(self):
        playbooks = {"general": {"routes": [("ollama", "missing")]}}
        with self._opt(playbooks, lambda c: []), mock.patch.object(
            self.r, "_installed_ollama_models", return_value=["installed-one"]
        ), mock.patch.object(rt, "DEFAULT_OLLAMA_MODEL", "not-installed"):
            chain = self.r._get_battle_optimized_chain("general", False)
        self.assertEqual(chain, [("ollama", "installed-one")])

    def test_ollama_unresolvable_continued(self):
        class NeverContains(list):
            def __contains__(self, item):
                return False

        playbooks = {"general": {"routes": [("ollama", "missing")]}}
        with self._opt(playbooks, lambda c: ["pref-a"]), mock.patch.object(
            self.r, "_installed_ollama_models", return_value=NeverContains(["x"])
        ), mock.patch.object(rt, "DEFAULT_OLLAMA_MODEL", "dflt"):
            chain = self.r._get_battle_optimized_chain("general", False)
        self.assertEqual(chain, [])

    def test_online_provider_unavailable_skipped(self):
        playbooks = {"general": {"routes": [("groq", "g")]}}
        with self._opt(playbooks), mock.patch.object(rt, "provider_available", return_value=False):
            self.assertEqual(self.r._get_battle_optimized_chain("general", True), [])

    def test_offline_skips_online_provider(self):
        playbooks = {"general": {"routes": [("groq", "g")]}}
        with self._opt(playbooks):
            self.assertEqual(self.r._get_battle_optimized_chain("general", False), [])

    def test_appends_local_fallback(self):
        playbooks = {"general": {"routes": [("groq", "g")]}}
        with self._opt(playbooks, lambda c: ["pref-a"]), mock.patch.object(
            rt, "provider_available", return_value=True
        ), mock.patch.object(
            self.r, "_installed_ollama_models", return_value=["pref-a"]
        ):
            chain = self.r._get_battle_optimized_chain("general", True)
        self.assertIn(("groq", "g"), chain)
        self.assertEqual(chain[-1], ("ollama", "pref-a"))

    def test_appends_default_local_fallback(self):
        playbooks = {"general": {"routes": [("groq", "g")]}}
        with self._opt(playbooks, lambda c: []), mock.patch.object(
            rt, "provider_available", return_value=True
        ), mock.patch.object(
            self.r, "_installed_ollama_models", return_value=[]
        ), mock.patch.object(rt, "DEFAULT_OLLAMA_MODEL", "dflt"):
            chain = self.r._get_battle_optimized_chain("general", True)
        self.assertEqual(chain[-1], ("ollama", "dflt"))

    def test_exception_returns_empty(self):
        mod = types.ModuleType("orbit.orbit.core.optimization")
        mod.PLAYBOOKS = mock.MagicMock()
        mod.PLAYBOOKS.get.side_effect = RuntimeError("x")
        mod.local_model_preference = lambda c: []
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.optimization": mod}):
            self.assertEqual(self.r._get_battle_optimized_chain("general", True), [])


class InstalledOllamaTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()
        rt.LLMRouter._ollama_models_cache = None

    def test_cache_hit(self):
        rt.LLMRouter._ollama_models_cache = (rt.time.time(), ["cached"])
        with mock.patch("requests.get") as get:
            self.assertEqual(self.r._installed_ollama_models(), ["cached"])
        get.assert_not_called()

    def test_success(self):
        data = {"models": [{"name": "a"}, {"name": "b"}]}
        with mock.patch("requests.get", return_value=resp(json_data=data)):
            self.assertEqual(self.r._installed_ollama_models(), ["a", "b"])

    def test_non_200(self):
        with mock.patch("requests.get", return_value=resp(status=500)):
            self.assertEqual(self.r._installed_ollama_models(), [])

    def test_exception(self):
        with mock.patch("requests.get", side_effect=RuntimeError("x")):
            self.assertEqual(self.r._installed_ollama_models(), [])


class CallRouteTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_each_provider_dispatch(self):
        req = rt.LLMRequest(prompt="p")
        for provider, method in (
            ("ollama", "_call_ollama"),
            ("openai", "_call_openai"),
            ("groq", "_call_groq"),
            ("gemini", "_call_gemini"),
            ("cloudflare", "_call_cloudflare"),
            ("openrouter", "_call_openrouter"),
            ("portkey", "_call_portkey"),
        ):
            with mock.patch.object(self.r, method, new=mock.AsyncMock(return_value="R")) as m:
                out = run(self.r._call_route(provider, req, "m"))
            self.assertEqual(out, "R", provider)

    def test_unknown_provider(self):
        self.assertIsNone(run(self.r._call_route("mystery", rt.LLMRequest(prompt="p"), "m")))

    def test_exception_returns_none(self):
        with mock.patch.object(self.r, "_call_ollama", side_effect=RuntimeError("x")):
            self.assertIsNone(run(self.r._call_route("ollama", rt.LLMRequest(prompt="p"), "m")))


class StreamOrderTests(unittest.TestCase):
    def test_ollama_model(self):
        order = rt.LLMRouter()._stream_order(rt.LLMRequest(prompt="p", model="ollama-x"))
        self.assertEqual(order[0][0], "ollama")

    def test_default_model_name(self):
        order = rt.LLMRouter()._stream_order(rt.LLMRequest(prompt="p", model=rt.DEFAULT_OLLAMA_MODEL))
        self.assertEqual(order[0][0], "ollama")

    def test_openrouter_model(self):
        order = rt.LLMRouter()._stream_order(rt.LLMRequest(prompt="p", model="openrouter/x"))
        self.assertEqual(order[0][0], "openrouter")

    def test_slash_model(self):
        order = rt.LLMRouter()._stream_order(rt.LLMRequest(prompt="p", model="meta/llama"))
        self.assertEqual(order[0][0], "openrouter")

    def test_default_order(self):
        order = rt.LLMRouter()._stream_order(rt.LLMRequest(prompt="p"))
        self.assertEqual(order[0][0], "ollama")


async def _collect(agen):
    return [x async for x in agen]


class StreamGenerateTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_ollama_streams(self):
        async def gen(*a, **k):
            yield "a"
            yield "b"

        req = rt.LLMRequest(prompt="p")
        with mock.patch.object(self.r, "_stream_ollama", new=gen):
            pieces = run(_collect(self.r.stream_generate(req)))
        self.assertEqual(pieces, ["a", "b"])

    def test_openrouter_streams(self):
        async def gen(*a, **k):
            yield "x"

        req = rt.LLMRequest(prompt="p", model="openrouter/x")
        with mock.patch.object(self.r, "_stream_openrouter", new=gen):
            pieces = run(_collect(self.r.stream_generate(req)))
        self.assertEqual(pieces, ["x"])

    def test_failure_before_yield_falls_over(self):
        async def fail(*a, **k):
            raise RuntimeError("no")
            yield  # pragma: no cover

        async def ok(*a, **k):
            yield "from-openrouter"

        req = rt.LLMRequest(prompt="p")
        with mock.patch.object(self.r, "_stream_ollama", new=fail), mock.patch.object(
            self.r, "_stream_openrouter", new=ok
        ):
            pieces = run(_collect(self.r.stream_generate(req)))
        self.assertEqual(pieces, ["from-openrouter"])

    def test_failure_after_yield_stops(self):
        async def fail(*a, **k):
            yield "partial"
            raise RuntimeError("no")

        req = rt.LLMRequest(prompt="p")
        with mock.patch.object(self.r, "_stream_ollama", new=fail), mock.patch.object(
            self.r, "_stream_openrouter"
        ) as orouter:
            pieces = run(_collect(self.r.stream_generate(req)))
        self.assertEqual(pieces, ["partial"])
        orouter.assert_not_called()

    def test_no_streams_falls_back_to_generate(self):
        async def fail(*a, **k):
            raise RuntimeError("down")
            yield  # pragma: no cover

        req = rt.LLMRequest(prompt="p")
        good = rt.LLMResponse("fallback", "p", "m", 1)
        with mock.patch.object(self.r, "_stream_ollama", new=fail), mock.patch.object(
            self.r, "_stream_openrouter", new=fail
        ), mock.patch.object(self.r, "generate", new=mock.AsyncMock(return_value=good)):
            pieces = run(_collect(self.r.stream_generate(req)))
        self.assertEqual(pieces, ["fallback"])

    def test_fallback_generate_exception(self):
        async def fail(*a, **k):
            raise RuntimeError("down")
            yield  # pragma: no cover

        req = rt.LLMRequest(prompt="p")
        with mock.patch.object(self.r, "_stream_ollama", new=fail), mock.patch.object(
            self.r, "_stream_openrouter", new=fail
        ), mock.patch.object(self.r, "generate", new=mock.AsyncMock(side_effect=RuntimeError("x"))):
            pieces = run(_collect(self.r.stream_generate(req)))
        self.assertEqual(pieces, [])

    def test_system_prompt_added(self):
        async def empty(*a, **k):
            if False:
                yield

        req = rt.LLMRequest(prompt="p")
        with mock.patch.object(self.r, "_stream_ollama", new=empty), mock.patch.object(
            self.r, "generate", new=mock.AsyncMock(return_value=rt.LLMResponse("", "p", "m", 1))
        ), mock.patch("orbit.orbit.core.prompts.system_prompt_for", return_value="SYS"):
            run(_collect(self.r.stream_generate(req)))
        self.assertEqual(req.system_prompt, "SYS")


class StreamOllamaTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def _lines(self):
        return [
            "",
            json.dumps({"message": {"content": "a"}}),
            json.dumps({"message": {"content": ""}}),
            "garbage",
            json.dumps({"message": {"content": "b"}}),
        ]

    def test_success(self):
        with mock.patch("requests.post", return_value=resp(lines=self._lines())):
            pieces = run(_collect(self.r._stream_ollama(rt.LLMRequest(prompt="p", max_tokens=5), "m")))
        self.assertEqual(pieces, ["a", "b"])

    def test_thinking_disabled(self):
        with mock.patch.object(rt, "OLLAMA_DISABLE_THINKING", True), mock.patch(
            "requests.post", return_value=resp(lines=[])
        ) as post:
            run(_collect(self.r._stream_ollama(rt.LLMRequest(prompt="p"), "m")))
        self.assertFalse(post.call_args.kwargs["json"]["think"])

    def test_non_200(self):
        with mock.patch("requests.post", return_value=resp(status=500)):
            self.assertEqual(run(_collect(self.r._stream_ollama(rt.LLMRequest(prompt="p"), "m"))), [])

    def test_exception(self):
        with mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertEqual(run(_collect(self.r._stream_ollama(rt.LLMRequest(prompt="p"), "m"))), [])

    def test_history_and_system(self):
        with mock.patch("requests.post", return_value=resp(lines=[])) as post:
            run(
                _collect(
                    self.r._stream_ollama(
                        rt.LLMRequest(prompt="p", system_prompt="S", history=[{"role": "user", "content": "h"}]),
                        "m",
                    )
                )
            )
        messages = post.call_args.kwargs["json"]["messages"]
        self.assertEqual(messages[0]["role"], "system")


class StreamOpenRouterTests(unittest.TestCase):
    def setUp(self):
        self.r = make_router()

    def test_no_key(self):
        with key_patcher(openrouter=None), mock.patch.object(rt, "OPENROUTER_API_KEY", ""):
            self.assertEqual(run(_collect(self.r._stream_openrouter(rt.LLMRequest(prompt="p"), None))), [])

    def test_placeholder_key(self):
        with key_patcher(openrouter="your_openrouter_api_key_here"):
            self.assertEqual(run(_collect(self.r._stream_openrouter(rt.LLMRequest(prompt="p"), None))), [])

    def test_gateway_success(self):
        lines = [
            "",
            "not-data",
            'data: {"choices": [{"delta": {"content": "a"}}]}',
            "data: [DONE]",
            "data: ",
            "data: garbage",
        ]
        with key_patcher(openrouter="k"), mock.patch.object(
            rt, "OPENROUTER_BASE_URL", "http://localhost:20128/v1"
        ), mock.patch("requests.post", return_value=resp(lines=lines)) as post:
            pieces = run(
                _collect(
                    self.r._stream_openrouter(
                        rt.LLMRequest(prompt="p", system_prompt="S", history=[{"role": "user", "content": "h"}], max_tokens=5),
                        "qwen3-coder",
                    )
                )
            )
        self.assertEqual(pieces, ["a"])
        self.assertEqual(post.call_args.kwargs["json"]["model"], "auto/best-coding")

    def test_direct_prefix(self):
        with key_patcher(openrouter="k"), mock.patch.object(
            rt, "OPENROUTER_BASE_URL", "https://openrouter.ai/api"
        ), mock.patch("requests.post", return_value=resp(lines=[])) as post:
            run(_collect(self.r._stream_openrouter(rt.LLMRequest(prompt="p"), "m")))
        self.assertEqual(post.call_args.kwargs["json"]["model"], "openrouter/m")

    def test_non_200(self):
        with key_patcher(openrouter="k"), mock.patch("requests.post", return_value=resp(status=500)):
            self.assertEqual(run(_collect(self.r._stream_openrouter(rt.LLMRequest(prompt="p"), "m"))), [])

    def test_exception(self):
        with key_patcher(openrouter="k"), mock.patch("requests.post", side_effect=RuntimeError("x")):
            self.assertEqual(run(_collect(self.r._stream_openrouter(rt.LLMRequest(prompt="p"), "m"))), [])

    def test_default_model(self):
        with key_patcher(openrouter="k"), mock.patch.object(
            rt, "OPENROUTER_BASE_URL", "http://localhost:20128/v1"
        ), mock.patch("requests.post", return_value=resp(lines=[])) as post:
            run(_collect(self.r._stream_openrouter(rt.LLMRequest(prompt="p"), None)))
        self.assertEqual(
            post.call_args.kwargs["json"]["model"],
            rt.LLMRouter._gateway_model(rt.DEFAULT_OLLAMA_MODEL),
        )


class StatusTests(unittest.TestCase):
    def test_get_status(self):
        r = make_router()
        orch = mock.MagicMock()
        orch.get_stats.return_value = {"x": 1}
        with mock.patch.object(r, "_check_internet", return_value=True), mock.patch.object(
            rt, "get_orchestrator", return_value=orch
        ):
            status = r.get_status()
        self.assertTrue(status["online"])
        self.assertIn("ollama", status["provider_health"])
        self.assertEqual(status["orchestrator"], {"x": 1})


class ModuleFunctionTests(unittest.TestCase):
    def test_get_router_singleton(self):
        with mock.patch.object(rt, "_router_instance", None):
            a = rt.get_router()
            b = rt.get_router()
        self.assertIs(a, b)

    def test_module_generate(self):
        good = rt.LLMResponse("ok", "p", "m", 1)
        with mock.patch.object(rt, "get_router") as gr:
            gr.return_value.generate = mock.AsyncMock(return_value=good)
            out = run(rt.generate(rt.LLMRequest(prompt="p")))
        self.assertTrue(out.success)

    def test_generate_offline_sync(self):
        good = rt.LLMResponse("offline", "ollama", "m", 1)
        with mock.patch.object(rt, "get_router") as gr:
            gr.return_value.generate = mock.AsyncMock(return_value=good)
            out = rt.generate_offline("p", model="m", max_tokens=5, use_cache=False)
        self.assertEqual(out, "offline")

    def test_generate_offline_running_loop_fallback(self):
        good = rt.LLMResponse("offline2", "ollama", "m", 1)
        loop = mock.MagicMock()
        loop.run_until_complete.return_value = good
        with mock.patch.object(rt, "get_router") as gr, mock.patch(
            "asyncio.run", side_effect=RuntimeError("running event loop")
        ), mock.patch("asyncio.new_event_loop", return_value=loop):
            gr.return_value.generate = mock.AsyncMock(return_value=good)
            out = rt.generate_offline("p")
        self.assertEqual(out, "offline2")
        loop.close.assert_called_once()

    def test_generate_offline_other_runtime_error_raises(self):
        with mock.patch.object(rt, "get_router") as gr, mock.patch(
            "asyncio.run", side_effect=RuntimeError("other problem")
        ):
            gr.return_value.generate = mock.AsyncMock()
            with self.assertRaises(RuntimeError):
                rt.generate_offline("p")

    def test_get_provider_models(self):
        self.assertEqual(rt.get_provider_models("ollama"), rt.AVAILABLE_MODELS)
        self.assertTrue(rt.get_provider_models("openrouter"))
        self.assertTrue(rt.get_provider_models("gemini"))
        self.assertTrue(rt.get_provider_models("groq"))
        self.assertTrue(rt.get_provider_models("cloudflare"))
        self.assertTrue(rt.get_provider_models("portkey"))
        self.assertEqual(rt.get_provider_models("unknown"), [])

    def test_analyze_prompt(self):
        plan = mock.MagicMock()
        plan.query_type.value = "general"
        plan.complexity = 2
        plan.confidence = 0.91234
        plan.chain = [("ollama", "m")]
        plan.skipped = [("groq", "g")]
        with mock.patch.object(rt, "get_router") as gr, mock.patch(
            "orbit.orbit.core.llm.orchestrator.plan_route", return_value=plan
        ):
            gr.return_value._check_internet.return_value = True
            out = rt.analyze_prompt("hello")
        self.assertEqual(out["query_type"], "general")
        self.assertEqual(out["confidence"], 0.91)
        self.assertEqual(out["chain"], [{"provider": "ollama", "model": "m"}])
        self.assertEqual(out["skipped"], [{"provider": "groq", "model": "g"}])

    def test_analyze_prompt_offline(self):
        plan = mock.MagicMock()
        plan.query_type.value = "general"
        plan.complexity = 1
        plan.confidence = 0.5
        plan.chain = []
        plan.skipped = []
        with mock.patch.object(rt, "get_router") as gr, mock.patch(
            "orbit.orbit.core.llm.orchestrator.plan_route", return_value=plan
        ) as pr:
            gr.return_value._check_internet.return_value = False
            rt.analyze_prompt("hello")
        self.assertTrue(pr.call_args.kwargs["offline"])


if __name__ == "__main__":
    unittest.main()
