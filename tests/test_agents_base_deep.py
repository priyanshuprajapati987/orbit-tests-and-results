"""Deep tests for orbit/orbit/agents/base.py (Loop 58/1)."""

import sys
import unittest
from unittest import mock

from orbit.orbit.agents.base import BaseAgent


class DummyAgent(BaseAgent):
    label = "DUM"
    name = "Dummy"
    DEFAULT_PROMPT = "You are Dummy."
    _task_type = "general"

    def _run(self, text, context=None):
        if text == "boom":
            raise RuntimeError("kaboom")
        return f"ok:{text}"


class BareAgent(BaseAgent):
    name = "Bare"

    def _run(self, text, context=None):
        return text


class InitTests(unittest.TestCase):
    def test_defaults(self):
        agent = DummyAgent(assistant="a")
        self.assertEqual(agent.assistant, "a")
        self.assertEqual(agent.history, [])
        self.assertEqual(agent.metrics["calls"], 0)
        self.assertIsNone(agent.metrics["last_call"])


class PromptTests(unittest.TestCase):
    def test_system_prompt_uses_personality(self):
        fake = mock.MagicMock()
        fake.get_system_prompt.return_value = "personality prompt"
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.personality": fake}):
            self.assertEqual(DummyAgent().get_system_prompt("ctx"), "personality prompt")
        fake.get_system_prompt.assert_called_once_with("You are Dummy.", "general")

    def test_system_prompt_falls_back_on_import_error(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.personality": None}):
            self.assertEqual(DummyAgent().get_system_prompt(), "You are Dummy.")

    def test_system_prompt_fallback_without_default_prompt(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.personality": None}):
            self.assertEqual(BareAgent().get_system_prompt(), "You are Bare agent.")


class LearningHookTests(unittest.TestCase):
    def test_learning_context(self):
        fake = mock.MagicMock()
        fake.get_improvement_context.return_value = "learned"
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.learning_system": fake}):
            self.assertEqual(DummyAgent().get_learning_context("hi"), "learned")
        fake.get_improvement_context.assert_called_once_with("DUM", "Dummy", "hi")

    def test_learning_context_error_returns_empty(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.learning_system": None}):
            self.assertEqual(DummyAgent().get_learning_context("hi"), "")

    def test_record_mistake(self):
        fake = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.learning_system": fake}):
            DummyAgent().record_mistake("q", "exp", "act", "err", "cat")
        fake.record_mistake.assert_called_once_with("DUM", "Dummy", "q", "exp", "act", "err", "cat")

    def test_record_mistake_logs_failure(self):
        agent = DummyAgent()
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.learning_system": None}), \
                mock.patch("orbit.orbit.agents.base.logger") as log:
            agent.record_mistake("q", "e", "a")
        log.exception.assert_called_once()

    def test_record_success(self):
        fake = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.learning_system": fake}):
            DummyAgent().record_success("q", "out")
        fake.record_success.assert_called_once_with("DUM", "Dummy", "q", "out")

    def test_record_success_logs_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.learning_system": None}), \
                mock.patch("orbit.orbit.agents.base.logger") as log:
            DummyAgent().record_success("q", "out")
        log.exception.assert_called_once()


class ExecuteTests(unittest.TestCase):
    def test_can_handle_is_false(self):
        self.assertFalse(DummyAgent().can_handle("hi", "chat", 0.9))

    def test_execute_success_updates_metrics(self):
        agent = DummyAgent()
        self.assertEqual(agent.execute("hi"), "ok:hi")
        metrics = agent.get_metrics()
        self.assertEqual(metrics["calls"], 1)
        self.assertIsNotNone(metrics["last_call"])
        self.assertGreaterEqual(metrics["total_ms"], 0)
        self.assertEqual(metrics["avg_ms"], metrics["total_ms"])

    def test_execute_collects_error(self):
        agent = DummyAgent()
        with mock.patch("orbit.orbit.agents.base.logger") as log:
            result = agent.execute("boom")
        self.assertEqual(result, "Agent DUM encountered an error. Check server logs.")
        log.exception.assert_called_once()
        self.assertEqual(agent.get_metrics()["calls"], 1)

    def test_run_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            BaseAgent()._run("x")

    def test_get_metrics_returns_copy(self):
        agent = DummyAgent()
        copy = agent.get_metrics()
        copy["calls"] = 99
        self.assertEqual(agent.metrics["calls"], 0)


if __name__ == "__main__":
    unittest.main()
