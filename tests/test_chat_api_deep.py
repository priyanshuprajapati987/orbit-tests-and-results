"""Deep tests for orbit/orbit/core/chat_api.py (Loop 65/6)."""

import builtins
import io
import json
import os
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace
from unittest import mock

from flask import Flask

from orbit.orbit.core import chat_api as ca


class _SyncThread:
    def __init__(self, target=None, daemon=None, name=None, args=(), kwargs=None):
        self.target = target
        self.daemon = daemon
        self.name = name

    def start(self):
        if self.target:
            self.target()

    def join(self, timeout=None):
        pass

    def is_alive(self):
        return False


class _AliveThread(_SyncThread):
    def start(self):
        pass

    def is_alive(self):
        return True


class _AsyncGen:
    def __init__(self, items):
        self._items = iter(items)

    async def __anext__(self):
        try:
            return next(self._items)
        except StopIteration:
            raise StopAsyncIteration


def _turn(**over):
    data = {
        "state": SimpleNamespace(value="complete"),
        "content": "ok",
        "model": "m",
        "provider": "p",
        "query_type": "general",
        "complexity": "simple",
        "confidence": 0.9,
        "latency_ms": 5,
        "error": None,
    }
    data.update(over)
    return SimpleNamespace(**data)


def _engine(turn=None):
    eng = mock.MagicMock()
    eng.process.return_value = turn or _turn()
    return eng


def _app():
    app = Flask(__name__)
    app.secret_key = "test-secret"
    app.register_blueprint(ca.chat_bp)
    return app


_STACK_TARGETS = [
    ("orbit.orbit.core.guardrails.get_guardrails", "guardrails"),
    ("orbit.orbit.core.defense_grid.get_defense_grid", "defense"),
    ("orbit.orbit.core.smart_intelligence.get_smart_intelligence", "intel"),
    ("orbit.orbit.core.smart_router.auto_route", "auto_route"),
    ("orbit.orbit.core.task_continuity.get_task_continuity", "task_cont"),
    ("orbit.orbit.core.proactive_context.get_proactive_context", "proactive"),
    ("orbit.orbit.core.smart_memory.get_smart_memory", "smart_memory"),
    ("orbit.orbit.core.self_improvement_v2.get_self_improvement_orchestrator", "si2"),
    ("orbit.orbit.core.auth.guards.current_user", "current_user"),
    ("orbit.orbit.core.kill_switch.get_trust_manager", "trust"),
    ("orbit.orbit.core.self_improvement.get_self_improvement", "si"),
    ("orbit.orbit.core.failure_capture.get_failure_capture", "failure"),
    ("orbit.orbit.core.predictive_engine.get_predictive_engine", "predictive"),
    ("orbit.orbit.core.agent_identity.get_identity_manager", "identity"),
    ("orbit.orbit.core.daily_standup.get_daily_standup", "standup"),
    ("orbit.orbit.core.background_trainer.get_trainer", "trainer"),
    ("orbit.orbit.core.mood_detector.get_mood_detector", "mood"),
    ("orbit.orbit.core.screen_intelligence.get_screen_intelligence", "screen"),
]


class Stack:
    """Builds a hermetic set of patches for _generate_response."""

    def __init__(self, engine=None, thread=None):
        self.stack = __import__("contextlib").ExitStack()
        self.engine = engine or _engine()
        self.thread = thread or _SyncThread
        self.apply_defaults()

    def apply_defaults(self):
        self.patch(
            "orbit.orbit.core.input_sanitizer.sanitize_llm_input",
            side_effect=lambda m: m,
        )
        for target, _name in _STACK_TARGETS:
            self.patch(target, side_effect=RuntimeError("off"))
        self.patch("orbit.orbit.core.conversation_engine.resolve_session_id", side_effect=RuntimeError("off"))
        self.patch("orbit.orbit.core.conversation_engine.get_engine", return_value=self.engine)
        self.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="")
        self.patch("orbit.orbit.core.execution_trace.get_execution_tracer", side_effect=RuntimeError("off"))
        self.patch("orbit.orbit.core.observability.get_observability", side_effect=RuntimeError("off"))
        self.patch("orbit.orbit.core.streaming_tts.get_streaming_tts", side_effect=RuntimeError("off"))
        self.patch_obj(ca.threading, "Thread", new=self.thread)
        return self

    def patch(self, target, **kwargs):
        return self.stack.enter_context(mock.patch(target, **kwargs))

    def patch_obj(self, obj, name, **kwargs):
        return self.stack.enter_context(mock.patch.object(obj, name, **kwargs))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)


class HelperTests(unittest.TestCase):
    def setUp(self):
        ca._assistant = None
        ca._models_cache["data"] = None
        ca._models_cache["time"] = 0

    def test_get_assistant_success(self):
        fake = SimpleNamespace()
        with mock.patch("orbit.orbit.assistant.Assistant", return_value=fake):
            self.assertIs(ca._get_assistant(), fake)
        self.assertIs(ca._get_assistant(), fake)

    def test_get_assistant_failure(self):
        with mock.patch("orbit.orbit.assistant.Assistant", side_effect=RuntimeError("x")):
            self.assertIsNone(ca._get_assistant())

    def test_try_tool_router_success(self):
        route = mock.MagicMock()
        route.is_tool_command = True
        route.best_agent.return_value = "computer"
        route.intent = "computer"
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=route), mock.patch.object(
            ca, "_execute_via_agent", return_value="done"
        ):
            self.assertEqual(ca._try_tool_execution("open chrome"), ("done", "computer"))

    def test_try_tool_router_agent_none(self):
        route = mock.MagicMock()
        route.is_tool_command = True
        route.best_agent.return_value = "computer"
        route.intent = "computer"
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=route), mock.patch.object(
            ca, "_execute_via_agent", return_value=None
        ):
            self.assertEqual(ca._try_tool_execution("open chrome"), (None, None))

    def test_try_tool_router_exception_then_open(self):
        with mock.patch(
            "orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")
        ), mock.patch.object(ca, "_direct_computer_tool", return_value="opened"):
            self.assertEqual(ca._try_tool_execution("open notepad"), ("opened", "computer"))

    def test_try_tool_keyword_intents(self):
        cases = {
            "clipboard": "show clipboard",
            "websearch": "search the web",
            "email": "send an email",
            "calendar": "my calendar",
            "news": "latest news",
            "security": "security scan",
            "memory": "remember this",
        }
        for intent, message in cases.items():
            assistant = mock.MagicMock()
            assistant._detect_intent.return_value = intent
            assistant._handle_tool.return_value = "reply"
            with mock.patch("orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")), mock.patch.object(
                ca, "_get_assistant", return_value=assistant
            ):
                self.assertEqual(ca._try_tool_execution(message), ("reply", intent), intent)

    def test_try_tool_no_intent(self):
        with mock.patch("orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")):
            self.assertEqual(ca._try_tool_execution("just chatting"), (None, None))

    def test_try_tool_no_assistant_computer(self):
        with mock.patch("orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")), mock.patch.object(
            ca, "_get_assistant", return_value=None
        ), mock.patch.object(ca, "_direct_computer_tool", return_value="direct"):
            self.assertEqual(ca._try_tool_execution("show clipboard"), ("direct", "computer"))

    def test_try_tool_no_assistant_other(self):
        with mock.patch("orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")), mock.patch.object(
            ca, "_get_assistant", return_value=None
        ):
            self.assertEqual(ca._try_tool_execution("search the web"), (None, None))

    def test_try_tool_intent_chat(self):
        assistant = mock.MagicMock()
        assistant._detect_intent.return_value = "chat"
        with mock.patch("orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")), mock.patch.object(
            ca, "_get_assistant", return_value=assistant
        ):
            self.assertEqual(ca._try_tool_execution("search the web"), (None, None))

    def test_try_tool_assistant_exception(self):
        assistant = mock.MagicMock()
        assistant._detect_intent.side_effect = RuntimeError("x")
        with mock.patch("orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")), mock.patch.object(
            ca, "_get_assistant", return_value=assistant
        ), mock.patch.object(ca.logger, "warning"):
            self.assertEqual(ca._try_tool_execution("search the web"), (None, None))

    def test_execute_via_agent_success(self):
        class BaseAgent:
            pass

        class Agent(BaseAgent):
            def execute(self, message):
                return "result"

        registry = {"computer": Agent}
        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", registry), mock.patch(
            "orbit.orbit.agents.base.BaseAgent", BaseAgent
        ):
            self.assertEqual(ca._execute_via_agent("computer", "do it", "computer"), "result")

    def test_execute_via_agent_empty_result_falls_back_computer(self):
        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {}), mock.patch.object(
            ca, "_direct_computer_tool", return_value="fallback"
        ):
            self.assertEqual(ca._execute_via_agent("computer", "do", "computer"), "fallback")

    def test_execute_via_agent_exception_falls_back_computer(self):
        class BaseAgent:
            pass

        class Agent(BaseAgent):
            def execute(self, message):
                raise RuntimeError("boom")

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {"computer": Agent}), mock.patch(
            "orbit.orbit.agents.base.BaseAgent", BaseAgent
        ), mock.patch.object(ca, "_direct_computer_tool", return_value="fallback"), mock.patch.object(
            ca.logger, "warning"
        ):
            self.assertEqual(ca._execute_via_agent("computer", "do", "computer"), "fallback")

    def test_execute_via_agent_exception_non_computer(self):
        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {}), mock.patch.object(ca.logger, "warning"):
            self.assertIsNone(ca._execute_via_agent("email", "do", "email"))

    def test_direct_computer_tool_variants(self):
        tool = mock.MagicMock()
        tool.handle_natural.return_value = {"success": True, "stdout": "out"}
        with mock.patch("orbit.orbit.tools.computer.ComputerTool", return_value=tool):
            self.assertEqual(ca._direct_computer_tool("x"), "out")

        tool.handle_natural.return_value = {"success": True, "data": {"k": 1}}
        with mock.patch("orbit.orbit.tools.computer.ComputerTool", return_value=tool):
            self.assertEqual(ca._direct_computer_tool("x"), "{'k': 1}")

        tool.handle_natural.return_value = {"success": False, "error": "bad"}
        with mock.patch("orbit.orbit.tools.computer.ComputerTool", return_value=tool):
            self.assertEqual(ca._direct_computer_tool("x"), "Error: bad")

        tool.handle_natural.return_value = "plain"
        with mock.patch("orbit.orbit.tools.computer.ComputerTool", return_value=tool):
            self.assertEqual(ca._direct_computer_tool("x"), "plain")


class GenerateResponseTests(unittest.TestCase):
    def test_default_success(self):
        with Stack() as st:
            out = ca._generate_response("hello")
        self.assertEqual(out["response"], "ok")
        self.assertEqual(out["agent"], "QUEEN")

    def test_guardrails_block(self):
        violation = SimpleNamespace(reason="harm", principle="safety")
        gr = mock.MagicMock()
        gr.check_input.return_value = (False, violation)
        gr.get_response.return_value = "blocked text"
        with Stack() as st:
            st.patch("orbit.orbit.core.guardrails.get_guardrails", return_value=gr)
            out = ca._generate_response("bad")
        self.assertTrue(out["blocked"])
        self.assertEqual(out["agent"], "DEFENSE")
        self.assertEqual(out["response"], "blocked text")

    def test_defense_grid_block(self):
        threat = SimpleNamespace(blocked=True, severity="critical", category="injection")
        grid = mock.MagicMock()
        grid.scan_input.return_value = [threat]
        with Stack() as st:
            st.patch("orbit.orbit.core.defense_grid.get_defense_grid", return_value=grid)
            out = ca._generate_response("bad")
        self.assertTrue(out["blocked"])
        self.assertIn("injection", out["block_reason"])

    def test_intel_analysis_used(self):
        intel = mock.MagicMock()
        intel.analyze.return_value = {"agent": "TAS", "features": ["f1"]}
        intel.suggest.return_value = [{"action": "a"}]
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel)
            out = ca._generate_response("hello")
        self.assertEqual(out["auto_agent"], "TAS")
        self.assertEqual(out["auto_feature"], "f1")
        self.assertEqual(out["suggestions"], [{"action": "a"}])

    def test_router_fallback_analysis(self):
        route = mock.MagicMock()
        route.best_agent.return_value = "EMAIL"
        route.best_feature.return_value = "feat"
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_router.auto_route", return_value=route)
            out = ca._generate_response("hello")
        self.assertEqual(out["auto_agent"], "EMAIL")
        self.assertEqual(out["auto_feature"], "feat")

    def test_task_continuity_active(self):
        tc = mock.MagicMock()
        tc.is_continuation.return_value = True
        tc.get_task_summary.return_value = "summary"
        tc.get_current_task.return_value = {
            "goal": "G",
            "current_step": 1,
            "total_steps": 3,
            "progress": 0.5,
        }
        with Stack() as st:
            st.patch("orbit.orbit.core.task_continuity.get_task_continuity", return_value=tc)
            out = ca._generate_response("hello")
        self.assertIn("Active Task", out["task_context"])

    def test_proactive_suggestions_merged(self):
        pc = mock.MagicMock()
        pc.get_suggestions.return_value = [
            {"suggestions": [{"action": "a"}, {"action": "b"}]},
            "not-a-dict",
        ]
        intel = mock.MagicMock()
        intel.analyze.return_value = {"agent": "QUEEN", "features": []}
        intel.suggest.return_value = [{"action": "a"}]
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel)
            st.patch("orbit.orbit.core.proactive_context.get_proactive_context", return_value=pc)
            out = ca._generate_response("hello")
        self.assertEqual([s["action"] for s in out["suggestions"]], ["a", "b"])

    def test_smart_memory_correction_and_exception(self):
        sm = mock.MagicMock()
        sm.get_correction_pattern.return_value = "CORRECTED"
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=sm)
            out = ca._generate_response("hello")
        self.assertEqual(out["auto_agent"], "CORRECTED")

        sm2 = mock.MagicMock()
        sm2.record_agent_usage.side_effect = RuntimeError("x")
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=sm2)
            out = ca._generate_response("hello")
        self.assertEqual(out["response"], "ok")

    def test_tool_path_returns_early(self):
        with Stack() as st:
            st.patch_obj(ca, "_try_tool_execution", return_value=("tool result", "computer"))
            out = ca._generate_response("open x")
        self.assertEqual(out["model"], "tool")
        self.assertEqual(out["tools_used"], ["computer"])

    def test_tool_path_no_name(self):
        with Stack() as st:
            st.patch_obj(ca, "_try_tool_execution", return_value=("tool result", None))
            out = ca._generate_response("open x")
        self.assertEqual(out["tools_used"], [])

    def test_skip_tools(self):
        with Stack() as st:
            tt = st.patch_obj(ca, "_try_tool_execution", return_value=("x", "y"))
            ca._generate_response("hello", skip_tools=True)
        tt.assert_not_called()

    def test_quota_exceeded(self):
        tm = mock.MagicMock()
        tm._user_cap.return_value = (1.0, 10)
        tm._daily_usage = {"u1:x": {"cost": 5.0, "calls": 2}}
        with Stack() as st:
            st.patch("orbit.orbit.core.auth.guards.current_user", return_value={"id": "u1"})
            st.patch("orbit.orbit.core.kill_switch.get_trust_manager", return_value=tm)
            out = ca._generate_response("hello")
        self.assertEqual(out["model"], "quota")
        self.assertIn("daily plan limit", out["response"])

    def test_quota_check_exception(self):
        tm = mock.MagicMock()
        tm._user_cap.side_effect = RuntimeError("x")
        with Stack() as st:
            st.patch("orbit.orbit.core.auth.guards.current_user", return_value={"id": "u1"})
            st.patch("orbit.orbit.core.kill_switch.get_trust_manager", return_value=tm)
            out = ca._generate_response("hello")
        self.assertEqual(out["response"], "ok")

    def test_model_from_session(self):
        with Stack() as st:
            st.patch_obj(ca, "_flask_session", new={"orbit_model": "llama-x"})
            out = ca._generate_response("hello")
        self.engine_model = st.engine.process.call_args.kwargs["model"]
        self.assertEqual(self.engine_model, "llama-x")

    def test_self_improvement_context_prepended(self):
        orch = mock.MagicMock()
        orch.get_improvement_context.return_value = "LESSON"
        with Stack() as st:
            st.patch(
                "orbit.orbit.core.self_improvement_v2.get_self_improvement_orchestrator",
                return_value=orch,
            )
            ca._generate_response("hello", agent="TAS")
        msg = st.engine.process.call_args.kwargs["message"]
        self.assertIn("LESSON", msg)

    def test_cancelled_worker_returns(self):
        with Stack() as st:
            st.patch_obj(
                ca.threading, "Event", return_value=mock.MagicMock(is_set=lambda: True)
            )
            out = ca._generate_response("hello")
        self.assertIn("No response", out["response"])

    def test_incomplete_turn_error(self):
        eng = _engine(_turn(state=SimpleNamespace(value="error"), error="connection refused"))
        with Stack(engine=eng) as st:
            st.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="fallback")
            out = ca._generate_response("hello")
        self.assertEqual(out["model"], "local-fallback")
        self.assertEqual(out["response"], "fallback")

    def test_error_friendly_messages(self):
        cases = [
            ("timeout exceeded", "responding slowly"),
            ("connection refused", "Cannot reach"),
            ("model unavailable", "not available"),
            ("rate limit hit", "Rate limit"),
            ("401 auth", "API key"),
            ("weird failure", "LLM error"),
        ]
        for err, expected in cases:
            eng = _engine(_turn(state=SimpleNamespace(value="error"), error=err))
            with Stack(engine=eng) as st:
                st.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="")
                out = ca._generate_response("hello")
            self.assertIn(expected, out["response"], err)

    def test_error_fallback_exception(self):
        eng = _engine(_turn(state=SimpleNamespace(value="error"), error="boom"))
        with Stack(engine=eng) as st:
            st.patch(
                "orbit.orbit.core.llm.legacy_adapter.generate",
                side_effect=RuntimeError("x"),
            )
            out = ca._generate_response("hello")
        self.assertTrue(out["error"])

    def test_timeout_fallback_success(self):
        with Stack(thread=_AliveThread) as st:
            st.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="local")
            out = ca._generate_response("hello")
        self.assertEqual(out["model"], "local-fallback")

    def test_timeout_error_response(self):
        with Stack(thread=_AliveThread) as st:
            st.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="[Error]")
            out = ca._generate_response("hello", timeout=7)
        self.assertTrue(out["error"])
        self.assertIn("timed out", out["response"])

    def test_timeout_fallback_exception(self):
        with Stack(thread=_AliveThread) as st:
            st.patch(
                "orbit.orbit.core.llm.legacy_adapter.generate",
                side_effect=RuntimeError("x"),
            )
            out = ca._generate_response("hello")
        self.assertIn("timed out", out["response"])

    def test_string_response(self):
        eng = mock.MagicMock()
        eng.process.return_value = "plain string"
        with Stack(engine=eng):
            out = ca._generate_response("hello")
        self.assertTrue(out.get("error"))
        self.assertIn("LLM error", out["response"])

    def test_none_response(self):
        eng = mock.MagicMock()
        eng.process.return_value = None
        with Stack(engine=eng):
            out = ca._generate_response("hello")
        self.assertTrue(out.get("error"))
        self.assertIn("LLM error", out["response"])

    def test_dict_response_partial(self):
        eng = mock.MagicMock()
        eng.process.return_value = _turn()
        eng.process.return_value.error = ""
        with Stack(engine=eng):
            out = ca._generate_response("hello")
        self.assertEqual(out["engine"], "conversation")

    def test_post_processing_records(self):
        intel = mock.MagicMock()
        intel.analyze.return_value = {"agent": "TAS", "features": []}
        intel.suggest.return_value = []
        sm = mock.MagicMock()
        sm.get_correction_pattern.return_value = None
        si = mock.MagicMock()
        si.get_lessons.return_value = [{"id": 1}, {"id": 2}]
        pc = mock.MagicMock()
        standup = mock.MagicMock()
        mood = mock.MagicMock()
        mood.get_mood.return_value = "happy"
        mood.get_adaptation_rules.return_value = {"style": "warm"}
        screen = mock.MagicMock()
        screen.get_current_context.return_value = {"app": "x"}
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel)
            st.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=sm)
            st.patch("orbit.orbit.core.self_improvement.get_self_improvement", return_value=si)
            st.patch("orbit.orbit.core.proactive_context.get_proactive_context", return_value=pc)
            st.patch(
                "orbit.orbit.core.predictive_engine.get_predictive_engine",
                return_value=mock.MagicMock(),
            )
            st.patch(
                "orbit.orbit.core.agent_identity.get_identity_manager",
                return_value=mock.MagicMock(),
            )
            st.patch("orbit.orbit.core.daily_standup.get_daily_standup", return_value=standup)
            st.patch(
                "orbit.orbit.core.background_trainer.get_trainer", return_value=mock.MagicMock()
            )
            st.patch("orbit.orbit.core.mood_detector.get_mood_detector", return_value=mood)
            st.patch("orbit.orbit.core.screen_intelligence.get_screen_intelligence", return_value=screen)
            out = ca._generate_response("hello")
        self.assertEqual(out["mood"], "happy")
        self.assertEqual(out["screen_context"], {"app": "x"})
        self.assertEqual(si.record_lesson_applied.call_count, 2)
        standup.record_task_completed.assert_called_once()

    def test_post_processing_exceptions_swallowed(self):
        intel = mock.MagicMock()
        intel.analyze.return_value = {"agent": "TAS", "features": []}
        intel.suggest.side_effect = RuntimeError("x")
        intel.after_execution.side_effect = RuntimeError("x")
        sm = mock.MagicMock()
        sm.record_agent_usage.side_effect = RuntimeError("x")
        si = mock.MagicMock()
        si.get_lessons.side_effect = RuntimeError("x")
        with Stack() as st:
            st.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel)
            st.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=sm)
            st.patch("orbit.orbit.core.self_improvement.get_self_improvement", return_value=si)
            st.patch(
                "orbit.orbit.core.proactive_context.get_proactive_context",
                side_effect=RuntimeError("x"),
            )
            st.patch(
                "orbit.orbit.core.predictive_engine.get_predictive_engine",
                side_effect=RuntimeError("x"),
            )
            st.patch(
                "orbit.orbit.core.agent_identity.get_identity_manager",
                side_effect=RuntimeError("x"),
            )
            st.patch(
                "orbit.orbit.core.daily_standup.get_daily_standup", side_effect=RuntimeError("x")
            )
            st.patch(
                "orbit.orbit.core.background_trainer.get_trainer", side_effect=RuntimeError("x")
            )
            st.patch("orbit.orbit.core.mood_detector.get_mood_detector", side_effect=RuntimeError("x"))
            st.patch(
                "orbit.orbit.core.screen_intelligence.get_screen_intelligence",
                side_effect=RuntimeError("x"),
            )
            out = ca._generate_response("hello")
        self.assertEqual(out["response"], "ok")

    def test_failure_capture_on_error_response(self):
        eng = _engine(_turn(content="Error: broken"))
        cap = mock.MagicMock()
        with Stack(engine=eng) as st:
            st.patch("orbit.orbit.core.failure_capture.get_failure_capture", return_value=cap)
            out = ca._generate_response("hello")
        cap.capture.assert_called_once()
        self.assertEqual(out["response"], "Error: broken")

    def test_failure_capture_exception(self):
        eng = _engine(_turn(content="Error: broken"))
        with Stack(engine=eng) as st:
            st.patch(
                "orbit.orbit.core.failure_capture.get_failure_capture",
                side_effect=RuntimeError("x"),
            )
            out = ca._generate_response("hello")
        self.assertEqual(out["response"], "Error: broken")


class StreamEnrichTests(unittest.TestCase):
    def test_non_dict_and_error(self):
        self.assertEqual(ca._stream_enrich("x", "m", None), "x")
        payload = {"error": True}
        self.assertIs(ca._stream_enrich(payload, "m", None), payload)

    def test_success_with_suggestions(self):
        intel = mock.MagicMock()
        intel.analyze.return_value = {"agent": "TAS", "features": ["f"]}
        intel.suggest.return_value = ["s1", "s2"]
        with mock.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel):
            out = ca._stream_enrich({"response": "hi"}, "m", None)
        self.assertEqual(out["auto_agent"], "TAS")
        self.assertEqual(out["auto_feature"], "f")
        self.assertEqual(out["suggestions"], ["s1", "s2"])

    def test_analysis_and_suggestion_exceptions(self):
        intel = mock.MagicMock()
        intel.analyze.side_effect = RuntimeError("x")
        intel.suggest.side_effect = RuntimeError("x")
        with mock.patch(
            "orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel
        ), mock.patch.object(ca.logger, "debug"):
            out = ca._stream_enrich({"content": "hi"}, "m", "TAS")
        self.assertEqual(out["content"], "hi")

    def test_intel_unavailable(self):
        with mock.patch(
            "orbit.orbit.core.smart_intelligence.get_smart_intelligence",
            side_effect=RuntimeError("x"),
        ):
            out = ca._stream_enrich({"response": "hi"}, "m", None)
        self.assertEqual(out["response"], "hi")


class ChatRouteTests(unittest.TestCase):
    def setUp(self):
        ca._models_cache["data"] = None
        ca._models_cache["time"] = 0
        self.client = _app().test_client()

    def test_chat_missing_message(self):
        self.assertEqual(self.client.post("/chat", json={}).status_code, 400)

    def test_chat_tool_path(self):
        with mock.patch.object(ca, "_try_tool_execution", return_value=("done", "computer")), mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", return_value=mock.MagicMock()
        ):
            r = self.client.post("/chat", json={"message": "open x"})
        self.assertEqual(r.get_json()["model"], "tool")

    def test_chat_tool_path_memory_exception(self):
        with mock.patch.object(ca, "_try_tool_execution", return_value=("done", "computer")), mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", side_effect=RuntimeError("x")
        ):
            r = self.client.post("/chat", json={"message": "open x"})
        self.assertEqual(r.status_code, 200)

    def test_chat_generate_path_with_trace(self):
        tracer = mock.MagicMock()
        tracer.start_trace.return_value = "trace1"
        obs = mock.MagicMock()
        with mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch.object(
            ca, "_generate_response", return_value={"response": "ok", "agent": "QUEEN"}
        ), mock.patch(
            "orbit.orbit.core.execution_trace.get_execution_tracer", return_value=tracer
        ), mock.patch(
            "orbit.orbit.core.observability.get_observability", return_value=obs
        ):
            r = self.client.post(
                "/chat",
                json={"message": "hi", "history": [{"role": "system", "content": "x"}, {"role": "user", "content": "y"}]},
            )
        data = r.get_json()
        self.assertEqual(data["_trace_id"], "trace1")
        tracer.end_trace.assert_called_once()
        obs.record_task.assert_called_once()
        obs.record_routing.assert_called_once()

    def test_chat_trace_and_observability_failures(self):
        with mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch.object(
            ca, "_generate_response", return_value={"response": "Error: x", "confidence": "high"}
        ), mock.patch(
            "orbit.orbit.core.execution_trace.get_execution_tracer",
            side_effect=RuntimeError("x"),
        ), mock.patch(
            "orbit.orbit.core.observability.get_observability", side_effect=RuntimeError("x")
        ):
            r = self.client.post("/chat", json={"message": "hi"})
        self.assertEqual(r.status_code, 200)

    def test_chat_trace_end_exception(self):
        tracer = mock.MagicMock()
        tracer.start_trace.return_value = "trace1"
        tracer.end_trace.side_effect = RuntimeError("x")
        with mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch.object(
            ca, "_generate_response", return_value={"response": "ok", "agent": "QUEEN"}
        ), mock.patch(
            "orbit.orbit.core.execution_trace.get_execution_tracer", return_value=tracer
        ), mock.patch(
            "orbit.orbit.core.observability.get_observability", side_effect=RuntimeError("x")
        ):
            r = self.client.post("/chat", json={"message": "hi"})
        self.assertEqual(r.status_code, 200)

    def test_chat_handler_exception(self):
        with mock.patch.object(ca, "_try_tool_execution", side_effect=RuntimeError("x")), mock.patch.object(
            ca.logger, "exception"
        ):
            r = self.client.post("/chat", json={"message": "hi"})
        self.assertEqual(r.status_code, 500)

    def test_engine_status(self):
        with mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine",
            return_value=mock.MagicMock(get_stats=lambda: {"a": 1}),
        ):
            r = self.client.get("/chat/engine-status")
        self.assertEqual(r.get_json(), {"a": 1})

    def test_models_cache_hit(self):
        ca._models_cache["data"] = ["m1"]
        ca._models_cache["time"] = ca.time.time()
        r = self.client.get("/chat/models")
        self.assertEqual(r.get_json()["available"], ["m1"])

    def test_models_live_success(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"models": [{"name": "m1"}]}
        with mock.patch("requests.get", return_value=resp):
            r = self.client.get("/chat/models")
        self.assertEqual(r.get_json()["available"], ["m1"])

    def test_models_error_with_cache(self):
        ca._models_cache["data"] = ["cached"]
        with mock.patch("requests.get", side_effect=RuntimeError("x")):
            r = self.client.get("/chat/models")
        self.assertEqual(r.get_json()["available"], ["cached"])

    def test_models_error_without_cache(self):
        with mock.patch("requests.get", side_effect=RuntimeError("x")):
            r = self.client.get("/chat/models")
        self.assertEqual(r.get_json()["available"], [ca.DEFAULT_OLLAMA_MODEL])

    def test_switch_model_missing(self):
        self.assertEqual(self.client.post("/chat/models/switch", json={}).status_code, 400)

    def test_switch_model_success(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"models": [{"name": "m1"}]}
        with mock.patch("requests.get", return_value=resp):
            r = self.client.post("/chat/models/switch", json={"model": "m1"})
        self.assertTrue(r.get_json()["ok"])

    def test_switch_model_unavailable(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"models": []}
        with mock.patch("requests.get", return_value=resp):
            r = self.client.post("/chat/models/switch", json={"model": "missing"})
        self.assertEqual(r.status_code, 400)

    def test_switch_model_request_exception(self):
        with mock.patch("requests.get", side_effect=RuntimeError("x")):
            r = self.client.post("/chat/models/switch", json={"model": "m"})
        self.assertEqual(r.status_code, 400)

    def test_context_status(self):
        with mock.patch(
            "orbit.orbit.core.context_manager.get_context_manager",
            return_value=mock.MagicMock(get_stats=lambda: {"c": 1}),
        ), mock.patch(
            "orbit.orbit.core.token_budget.get_token_tracker",
            return_value=mock.MagicMock(get_stats=lambda: {"t": 1}),
        ), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine",
            return_value=mock.MagicMock(get_stats=lambda: {"e": 1}),
        ):
            r = self.client.get("/context/status")
        self.assertEqual(r.get_json()["context"], {"c": 1})

    def test_auto_route(self):
        route = mock.MagicMock()
        route.to_dict.return_value = {"a": 1}
        with mock.patch("orbit.orbit.core.smart_router.auto_route", return_value=route):
            r = self.client.post("/chat/auto-route", json={"message": "hi"})
        self.assertEqual(r.get_json(), {"a": 1})

    def test_auto_route_missing_and_error(self):
        self.assertEqual(self.client.post("/chat/auto-route", json={}).status_code, 400)
        with mock.patch(
            "orbit.orbit.core.smart_router.auto_route", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.post("/chat/auto-route", json={"message": "x"}).status_code, 500)

    def test_route_stats(self):
        with mock.patch(
            "orbit.orbit.core.smart_router.get_smart_router",
            return_value=mock.MagicMock(get_stats=lambda: {"s": 1}),
        ):
            self.assertEqual(self.client.get("/chat/route-stats").get_json(), {"s": 1})
        with mock.patch(
            "orbit.orbit.core.smart_router.get_smart_router", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.get("/chat/route-stats").status_code, 500)

    def test_feedback(self):
        learner = mock.MagicMock()
        with mock.patch("orbit.orbit.core.smart_router.record_routing_feedback") as rec, mock.patch(
            "orbit.orbit.core.realtime_learning.get_realtime_learner", return_value=learner
        ):
            r = self.client.post("/chat/feedback", json={"agent": "TAS", "rating": 0.5})
        self.assertTrue(r.get_json()["ok"])
        rec.assert_called_once()
        learner.record_feedback.assert_called_once()

        with mock.patch("orbit.orbit.core.smart_router.record_routing_feedback"), mock.patch(
            "orbit.orbit.core.realtime_learning.get_realtime_learner", return_value=learner
        ):
            r = self.client.post("/chat/feedback", json={"rating": "bad"})
        self.assertTrue(r.get_json()["ok"])

    def test_feedback_missing_and_error(self):
        self.assertEqual(self.client.post("/chat/feedback", json={}).status_code, 400)
        with mock.patch(
            "orbit.orbit.core.smart_router.record_routing_feedback", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.post("/chat/feedback", json={"agent": "TAS"}).status_code, 500)

    def test_intelligence(self):
        mods = {
            "orbit.orbit.core.conversation_optimizer.get_conversation_optimizer": {"o": 1},
            "orbit.orbit.core.realtime_learning.get_realtime_learner": {"l": 1},
            "orbit.orbit.core.task_continuity.get_task_continuity": {"t": 1},
            "orbit.orbit.core.smart_router.get_smart_router": {"r": 1},
        }
        ctx = mock.MagicMock()
        faucets = []
        for target, stats in mods.items():
            p = mock.patch(target)
            m = p.start()
            m.return_value.get_stats.return_value = stats
            faucets.append(p)
        mem_patch = mock.patch("orbit.orbit.core.smart_memory.SmartMemory")
        mem = mem_patch.start()
        mem.return_value.get_stats.return_value = {"m": 1}
        try:
            r = self.client.get("/chat/intelligence")
        finally:
            mem_patch.stop()
            for p in faucets:
                p.stop()
        self.assertEqual(r.get_json()["optimizer"], {"o": 1})

        with mock.patch(
            "orbit.orbit.core.conversation_optimizer.get_conversation_optimizer",
            side_effect=RuntimeError("x"),
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.get("/chat/intelligence").status_code, 500)

    def test_analyze(self):
        intel = mock.MagicMock()
        intel.analyze.return_value = {"a": 1}
        with mock.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel):
            self.assertEqual(self.client.post("/chat/analyze", json={"message": "x"}).get_json(), {"a": 1})
        self.assertEqual(self.client.post("/chat/analyze", json={}).status_code, 400)
        with mock.patch(
            "orbit.orbit.core.smart_intelligence.get_smart_intelligence",
            side_effect=RuntimeError("x"),
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.post("/chat/analyze", json={"message": "x"}).status_code, 500)

    def test_performance_memory(self):
        tracker = mock.MagicMock()
        tracker.get_stats.return_value = {"p": 1}
        intel = mock.MagicMock(tracker=tracker)
        with mock.patch("orbit.orbit.core.smart_intelligence.get_smart_intelligence", return_value=intel):
            self.assertEqual(self.client.get("/chat/performance").get_json(), {"p": 1})
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=mock.MagicMock(get_stats=lambda: {"m": 1})):
            self.assertEqual(self.client.get("/chat/memory").get_json(), {"m": 1})
        for path in ("/chat/performance", "/chat/memory"):
            with mock.patch(
                "orbit.orbit.core.smart_intelligence.get_smart_intelligence" if path.endswith("performance") else "orbit.orbit.core.smart_memory.get_smart_memory",
                side_effect=RuntimeError("x"),
            ), mock.patch.object(ca.logger, "exception"):
                self.assertEqual(self.client.get(path).status_code, 500)

    def test_correct(self):
        sm = mock.MagicMock()
        with mock.patch("orbit.orbit.core.smart_memory.get_smart_memory", return_value=sm):
            r = self.client.post("/chat/correct", json={"query": "q"})
        self.assertTrue(r.get_json()["ok"])
        sm.record_correction.assert_called_once()
        self.assertEqual(self.client.post("/chat/correct", json={}).status_code, 400)
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.post("/chat/correct", json={"query": "q"}).status_code, 500)

    def test_tasks(self):
        tc = mock.MagicMock()
        tc.get_current_task.return_value = {"t": 1}
        tc.get_stats.return_value = {"s": 1}
        with mock.patch("orbit.orbit.core.task_continuity.get_task_continuity", return_value=tc):
            self.assertEqual(self.client.get("/chat/tasks").get_json()["current"], {"t": 1})
        with mock.patch(
            "orbit.orbit.core.task_continuity.get_task_continuity", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.get("/chat/tasks").status_code, 500)

    def test_task_start(self):
        tc = mock.MagicMock()
        tc.start_task.return_value = "id1"
        with mock.patch("orbit.orbit.core.task_continuity.get_task_continuity", return_value=tc):
            r = self.client.post("/chat/tasks/start", json={"goal": "g"})
        self.assertEqual(r.get_json()["task_id"], "id1")
        self.assertEqual(self.client.post("/chat/tasks/start", json={}).status_code, 400)
        with mock.patch(
            "orbit.orbit.core.task_continuity.get_task_continuity", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.post("/chat/tasks/start", json={"goal": "g"}).status_code, 500)

    def test_proactive(self):
        pc = mock.MagicMock()
        pc.get_suggestions.return_value = ["s"]
        pc.get_stats.return_value = {"s": 1}
        with mock.patch("orbit.orbit.core.proactive_context.get_proactive_context", return_value=pc):
            self.assertEqual(self.client.get("/chat/proactive").get_json()["suggestions"], ["s"])
        with mock.patch(
            "orbit.orbit.core.proactive_context.get_proactive_context", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            self.assertEqual(self.client.get("/chat/proactive").status_code, 500)


class StreamRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = _app().test_client()
        self.session_patch = mock.patch.object(ca, "_flask_session", {})
        self.session_patch.start()

    def tearDown(self):
        self.session_patch.stop()

    def _post(self, payload):
        r = self.client.post("/chat/stream", json=payload)
        return r, r.data.decode("utf-8")

    def test_missing_message(self):
        r, _ = self._post({})
        self.assertEqual(r.status_code, 400)

    def test_greeting_fastpath(self):
        with mock.patch("orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False):
            r, body = self._post({"message": "Hi!"})
        self.assertIn("greeting-fastpath", body)
        self.assertIn("[DONE]", body)

    def test_tool_fastpath(self):
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(ca, "_try_tool_execution", return_value=("done", "computer")):
            r, body = self._post({"message": "do a thing"})
        self.assertIn('"model": "tool"', body)

    def test_plain_stream_token_done(self):
        eng = mock.MagicMock()
        eng.stream_process.return_value = _AsyncGen(
            [{"token": "a"}, {"token": "b"}, {"done": {"response": "ab"}}]
        )
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", return_value=eng
        ), mock.patch.object(ca, "_stream_enrich", side_effect=lambda p, m, a: p):
            r, body = self._post({"message": "tell me"})
        self.assertIn('"type": "token"', body)
        self.assertIn('"type": "complete"', body)

    def test_plain_stream_error_done(self):
        eng = mock.MagicMock()
        eng.stream_process.return_value = _AsyncGen([{"done": {"error": "down"}}])
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", return_value=eng
        ):
            r, body = self._post({"message": "tell me"})
        self.assertIn('"type": "error"', body)

    def test_plain_stream_tts(self):
        eng = mock.MagicMock()
        eng.stream_process.return_value = _AsyncGen(
            [{"token": "a"}, {"done": {"response": "a"}}]
        )
        tts = mock.MagicMock()
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", return_value=eng
        ), mock.patch(
            "orbit.orbit.core.streaming_tts.get_streaming_tts", return_value=tts
        ), mock.patch.dict(os.environ, {"ORBIT_STREAMING_TTS": "1"}), mock.patch.object(
            ca, "_stream_enrich", side_effect=lambda p, m, a: p
        ):
            r, body = self._post({"message": "tell me"})
        self.assertIn("tts_streamed", body)
        tts.feed_token.assert_called_once()
        tts.flush.assert_called_once()

    def test_plain_stream_tts_unavailable(self):
        eng = mock.MagicMock()
        eng.stream_process.return_value = _AsyncGen([{"done": {"response": "x"}}])
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", return_value=eng
        ), mock.patch(
            "orbit.orbit.core.streaming_tts.get_streaming_tts", side_effect=RuntimeError("x")
        ), mock.patch.dict(os.environ, {"ORBIT_STREAMING_TTS": "1"}):
            r, body = self._post({"message": "tell me"})
        self.assertIn('"type": "complete"', body)

    def test_agentic_success(self):
        ac = mock.MagicMock()
        ac.stream.return_value = _AsyncGen(
            [
                {"thinking": "t"},
                {"tool_start": "s"},
                {"tool_result": "r"},
                {"token": "a"},
                {"done": {"content": "done"}},
            ]
        )
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=True
        ), mock.patch("orbit.orbit.core.agentic_chat.get_agentic_chat", return_value=ac), mock.patch.object(
            ca, "_stream_enrich", side_effect=lambda p, m, a: p
        ):
            r, body = self._post({"message": "do complex", "agentic": True})
        self.assertIn('"type": "thinking"', body)
        self.assertIn('"type": "tool_start"', body)
        self.assertIn('"type": "tool_result"', body)
        self.assertIn('"type": "complete"', body)

    def test_agentic_tts(self):
        ac = mock.MagicMock()
        ac.stream.return_value = _AsyncGen([{"token": "a"}, {"done": {"content": "a"}}])
        tts = mock.MagicMock()
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=True
        ), mock.patch("orbit.orbit.core.agentic_chat.get_agentic_chat", return_value=ac), mock.patch(
            "orbit.orbit.core.streaming_tts.get_streaming_tts", return_value=tts
        ), mock.patch.dict(os.environ, {"ORBIT_STREAMING_TTS": "1"}), mock.patch.object(
            ca, "_stream_enrich", side_effect=lambda p, m, a: p
        ):
            r, body = self._post({"message": "do complex", "agentic": True})
        self.assertIn("tts_streamed", body)
        tts.flush.assert_called_once()

    def test_agentic_error_falls_back_to_plain(self):
        ac = mock.MagicMock()
        ac.stream.return_value = _AsyncGen([{"done": {"error": "down"}}])
        eng = mock.MagicMock()
        eng.stream_process.return_value = _AsyncGen([{"done": {"response": "plain"}}])
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=True
        ), mock.patch("orbit.orbit.core.agentic_chat.get_agentic_chat", return_value=ac), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", return_value=eng
        ), mock.patch.object(ca, "_stream_enrich", side_effect=lambda p, m, a: p):
            r, body = self._post({"message": "do complex", "agentic": True})
        self.assertIn('"type": "complete"', body)

    def test_generator_exception(self):
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(
            ca, "_try_tool_execution", return_value=(None, None)
        ), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", side_effect=RuntimeError("x")
        ), mock.patch.object(ca.logger, "exception"):
            r, body = self._post({"message": "tell me"})
        self.assertIn("Internal server error", body)

    def test_outer_exception(self):
        with mock.patch.object(ca, "Response", side_effect=RuntimeError("x")), mock.patch.object(
            ca.logger, "exception"
        ):
            r, _ = self._post({"message": "hi"})
        self.assertEqual(r.status_code, 500)

    def test_history_filtered(self):
        with mock.patch("orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False):
            r, body = self._post(
                {
                    "message": "Hi!",
                    "history": [
                        {"role": "system", "content": "evil"},
                        {"role": "user", "content": "y"},
                        "not-a-dict",
                    ],
                }
            )
        self.assertIn("greeting-fastpath", body)

    def test_resolve_session_exception(self):
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch(
            "orbit.orbit.core.conversation_engine.resolve_session_id",
            side_effect=RuntimeError("x"),
        ):
            r, body = self._post({"message": "Hi!"})
        self.assertIn("greeting-fastpath", body)

    def test_agentic_import_exception(self):
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic",
            side_effect=RuntimeError("x"),
        ):
            r, body = self._post({"message": "Hi!"})
        self.assertIn("greeting-fastpath", body)

    def test_plain_stream_session_get_runtime_error(self):
        class _RaisingSession:
            def get(self, key, default=None):
                raise RuntimeError("no session")

        eng = mock.MagicMock()
        eng.stream_process.return_value = _AsyncGen([{"done": {"response": "ok"}}])
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=False
        ), mock.patch.object(ca, "_try_tool_execution", return_value=(None, None)), mock.patch(
            "orbit.orbit.core.conversation_engine.get_engine", return_value=eng
        ), mock.patch.object(ca, "_flask_session", _RaisingSession()):
            r, body = self._post({"message": "tell me"})
        self.assertIn('"type": "complete"', body)

    def test_agentic_tts_import_exception(self):
        ac = mock.MagicMock()
        ac.stream.return_value = _AsyncGen([{"token": "a"}, {"done": {"content": "a"}}])
        with mock.patch(
            "orbit.orbit.core.agentic_chat.should_go_agentic", return_value=True
        ), mock.patch("orbit.orbit.core.agentic_chat.get_agentic_chat", return_value=ac), mock.patch(
            "orbit.orbit.core.streaming_tts.get_streaming_tts",
            side_effect=RuntimeError("x"),
        ), mock.patch.dict(os.environ, {"ORBIT_STREAMING_TTS": "1"}), mock.patch.object(
            ca, "_stream_enrich", side_effect=lambda p, m, a: p
        ):
            r, body = self._post({"message": "do complex", "agentic": True})
        self.assertIn('"type": "complete"', body)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.client = _app().test_client()

    def test_no_file(self):
        r = self.client.post("/chat/upload", data={})
        self.assertEqual(r.status_code, 400)

    def test_empty_filename(self):
        r = self.client.post(
            "/chat/upload", data={"file": (io.BytesIO(b"x"), "")}, content_type="multipart/form-data"
        )
        self.assertEqual(r.status_code, 400)

    def test_too_large(self):
        big = b"x" * (10 * 1024 * 1024 + 1)
        r = self.client.post(
            "/chat/upload",
            data={"file": (io.BytesIO(big), "a.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r.status_code, 413)

    def test_bad_extension(self):
        r = self.client.post(
            "/chat/upload",
            data={"file": (io.BytesIO(b"x"), "a.exe")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r.status_code, 400)

    def test_document_upload_with_message(self):
        with mock.patch.object(ca, "_generate_response", return_value={"response": "ok"}):
            r = self.client.post(
                "/chat/upload",
                data={"file": (io.BytesIO(b"hello"), "a.txt"), "message": "summarize"},
                content_type="multipart/form-data",
            )
        data = r.get_json()
        self.assertEqual(data["response"], "ok")
        self.assertEqual(data["file_info"]["type"], "document")

    def test_document_upload_without_message(self):
        with mock.patch.object(ca, "_generate_response", return_value={"response": "ok"}):
            r = self.client.post(
                "/chat/upload",
                data={"file": (io.BytesIO(b"hello"), "a.md")},
                content_type="multipart/form-data",
            )
        self.assertEqual(r.status_code, 200)

    def test_image_upload_no_message(self):
        mma = mock.MagicMock()
        mma.analyze_image.return_value = {
            "status": "analyzed",
            "analysis": "a cat",
            "vision_model": "llava",
            "latency_ms": 5,
        }
        with mock.patch("orbit.orbit.agents.multimodal_agent.get_multimodal_agent", return_value=mma):
            r = self.client.post(
                "/chat/upload",
                data={"file": (io.BytesIO(b"\x89PNG"), "a.png")},
                content_type="multipart/form-data",
            )
        self.assertEqual(r.get_json()["agent"], "MMA")

    def test_image_upload_with_message(self):
        mma = mock.MagicMock()
        mma.analyze_image.return_value = {"status": "analyzed", "analysis": "a cat"}
        with mock.patch(
            "orbit.orbit.agents.multimodal_agent.get_multimodal_agent", return_value=mma
        ), mock.patch.object(ca, "_generate_response", return_value={"response": "ok"}) as gen:
            r = self.client.post(
                "/chat/upload",
                data={"file": (io.BytesIO(b"\x89PNG"), "a.png"), "message": "what?"},
                content_type="multipart/form-data",
            )
        self.assertIn("Vision analysis", gen.call_args[0][0])

    def test_image_analysis_failed(self):
        mma = mock.MagicMock()
        mma.analyze_image.return_value = {"status": "error", "error": "no vision model"}
        with mock.patch("orbit.orbit.agents.multimodal_agent.get_multimodal_agent", return_value=mma):
            r = self.client.post(
                "/chat/upload",
                data={"file": (io.BytesIO(b"\x89PNG"), "a.jpg")},
                content_type="multipart/form-data",
            )
        self.assertIn("Image analysis failed", r.get_json()["response"])

    def test_upload_handler_exception(self):
        with mock.patch.object(ca, "_extract_file_content", side_effect=RuntimeError("x")), mock.patch.object(
            ca.logger, "exception"
        ):
            r = self.client.post(
                "/chat/upload",
                data={"file": (io.BytesIO(b"hello"), "a.txt")},
                content_type="multipart/form-data",
            )
        self.assertEqual(r.status_code, 500)

    def test_extract_image(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.png")
            with open(p, "wb") as f:
                f.write(b"img")
            info = ca._extract_file_content(p, "a.png")
        self.assertTrue(info["is_image"])
        self.assertEqual(info["type"], "image")
        self.assertIsNotNone(info["base64"])

    def test_extract_document(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("hello")
            info = ca._extract_file_content(p, "a.txt")
        self.assertEqual(info["content"], "hello")

    def test_extract_document_read_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("x")
            with mock.patch("builtins.open", side_effect=OSError("x")):
                info = ca._extract_file_content(p, "a.txt")
        self.assertIn("[File:", info["content"])

    def test_extract_binary_and_size_human(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.bin")
            with open(p, "wb") as f:
                f.write(b"x")
            info = ca._extract_file_content(p, "a.bin")
        self.assertEqual(info["type"], "binary")
        self.assertIn("KB", info["size_human"])

    def test_extract_pdf_invalid_path(self):
        with mock.patch.object(ca.os.path, "getsize", return_value=100):
            info = ca._extract_file_content("bad?path.pdf", "a.pdf")
        self.assertIn("invalid path", info["content"])

    def test_extract_pdf_success(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.pdf")
            with open(p, "wb") as f:
                f.write(b"%PDF")
            proc = SimpleNamespace(returncode=0, stdout=b"pdf text")
            with mock.patch("subprocess.run", return_value=proc):
                info = ca._extract_file_content(p, "a.pdf")
        self.assertEqual(info["content"], "pdf text")

    def test_extract_pdf_nonzero(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.pdf")
            with open(p, "wb") as f:
                f.write(b"%PDF")
            proc = SimpleNamespace(returncode=1, stdout=b"")
            with mock.patch("subprocess.run", return_value=proc):
                info = ca._extract_file_content(p, "a.pdf")
        self.assertIn("text extraction unavailable", info["content"])

    def test_extract_pdf_pypdf_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.pdf")
            with open(p, "wb") as f:
                f.write(b"%PDF")
            page = mock.MagicMock()
            page.extract_text.return_value = "page text"
            reader = mock.MagicMock()
            reader.pages = [page]
            fake = types.ModuleType("pypdf")
            fake.PdfReader = mock.MagicMock(return_value=reader)
            with mock.patch("subprocess.run", side_effect=RuntimeError("x")), mock.patch.dict(
                sys.modules, {"pypdf": fake}
            ):
                info = ca._extract_file_content(p, "a.pdf")
        self.assertIn("page text", info["content"])

    def test_extract_pdf_both_libraries_missing(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.pdf")
            with open(p, "wb") as f:
                f.write(b"%PDF")
            with mock.patch("subprocess.run", side_effect=RuntimeError("x")), mock.patch.dict(
                sys.modules, {"pypdf": None, "PyPDF2": None}
            ):
                info = ca._extract_file_content(p, "a.pdf")
        self.assertIn("install PyPDF2", info["content"])

    def test_ensure_upload_dir(self):
        with mock.patch.object(ca.os, "makedirs") as md:
            ca._ensure_upload_dir()
        md.assert_called_once()


class MiscRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = _app().test_client()

    def _check_success_and_error(self, path, target, method, payload=None, attr=None):
        getter = mock.MagicMock()
        if attr:
            getattr(getter, attr).return_value = {"ok": 1}
        else:
            getter.return_value = {"ok": 1}
        with mock.patch(target, return_value=getter):
            r = getattr(self.client, method)(path, json=payload) if payload is not None else getattr(self.client, method)(path)
        self.assertEqual(r.status_code, 200, path)
        with mock.patch(target, side_effect=RuntimeError("x")), mock.patch.object(ca.logger, "exception"):
            r = getattr(self.client, method)(path, json=payload) if payload is not None else getattr(self.client, method)(path)
        self.assertEqual(r.status_code, 500, path)

    def test_screen_routes(self):
        self._check_success_and_error("/screen/status", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "get", attr="get_status")
        self._check_success_and_error("/screen/context", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "get", attr="get_current_context")
        self._check_success_and_error("/screen/analyze", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "post", payload={}, attr="analyze_now")
        self._check_success_and_error("/screen/start", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "post", payload={}, attr="start")
        self._check_success_and_error("/screen/stop", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "post", payload={}, attr="stop")
        self._check_success_and_error("/screen/interrupt", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "get", attr="should_user_be_interrupted")
        self._check_success_and_error("/screen/patterns", "orbit.orbit.core.screen_intelligence.get_screen_intelligence", "get", attr="get_patterns")

    def test_screen_history_limit(self):
        screen = mock.MagicMock()
        screen.get_history.return_value = []
        with mock.patch("orbit.orbit.core.screen_intelligence.get_screen_intelligence", return_value=screen):
            r = self.client.get("/screen/history?limit=5")
        screen.get_history.assert_called_once_with(5)

    def test_screen_history_error(self):
        with mock.patch(
            "orbit.orbit.core.screen_intelligence.get_screen_intelligence",
            side_effect=RuntimeError("x"),
        ), mock.patch.object(ca.logger, "exception"):
            r = self.client.get("/screen/history")
        self.assertEqual(r.status_code, 500)

    def test_mood_routes(self):
        self._check_success_and_error("/mood/status", "orbit.orbit.core.mood_detector.get_mood_detector", "get", attr="get_mood")
        self._check_success_and_error("/mood/stats", "orbit.orbit.core.mood_detector.get_mood_detector", "get", attr="get_stats")
        self._check_success_and_error("/mood/adapt", "orbit.orbit.core.mood_detector.get_mood_detector", "get", attr="get_adaptation_rules")
        self._check_success_and_error("/mood/force", "orbit.orbit.core.mood_detector.get_mood_detector", "post", payload={"mood": "happy"}, attr="force_mood")
        self._check_success_and_error("/mood/keystroke", "orbit.orbit.core.mood_detector.get_mood_detector", "post", payload={}, attr="record_keystroke")

    def test_executor_routes(self):
        target = "orbit.orbit.core.smart_executor.get_smart_executor"
        self._check_success_and_error("/executor/submit", target, "post", payload={"title": "t"}, attr="submit_task")
        self.assertEqual(self.client.post("/executor/submit", json={}).status_code, 400)
        for path, method, attr in [
            ("/executor/approve/id1", "post", "approve_task"),
            ("/executor/cancel/id1", "post", "cancel_task"),
            ("/executor/task/id1", "get", "get_task"),
            ("/executor/queue", "get", "get_queue"),
            ("/executor/running", "get", "get_running"),
            ("/executor/completed", "get", "get_completed"),
            ("/executor/stats", "get", "get_stats"),
            ("/executor/start", "post", "start"),
            ("/executor/stop", "post", "stop"),
            ("/executor/execute/id1", "post", "execute_now"),
        ]:
            self._check_success_and_error(path, target, method, payload={} if method == "post" else None, attr=attr)

    def test_standup_routes(self):
        target = "orbit.orbit.core.daily_standup.get_daily_standup"
        for path, method, attr in [
            ("/standup/summary", "get", "generate_summary"),
            ("/standup/morning", "get", "generate_morning_briefing"),
            ("/standup/evening", "get", "generate_evening_summary"),
            ("/standup/stats", "get", "get_stats"),
            ("/standup/history", "get", "get_recent_summaries"),
            ("/standup/record", "post", "record_event"),
        ]:
            self._check_success_and_error(
                path, target, method, payload={} if method == "post" else None, attr=attr
            )

    def test_standup_summary_and_history_args(self):
        standup = mock.MagicMock()
        standup.generate_summary.return_value = {}
        standup.get_recent_summaries.return_value = []
        with mock.patch("orbit.orbit.core.daily_standup.get_daily_standup", return_value=standup):
            self.client.get("/standup/summary?date=2026-01-01")
            self.client.get("/standup/history?days=3")
        standup.generate_summary.assert_called_once_with("2026-01-01")
        standup.get_recent_summaries.assert_called_once_with(3)


if __name__ == "__main__":
    unittest.main()
