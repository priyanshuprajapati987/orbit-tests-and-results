"""Deep tests for orbit/orbit/agents/critic.py (Loop 80/2)."""

import json
import unittest
from unittest import mock

from orbit.agents import critic as cr


class FakeSearch:
    def __init__(self, result):
        self._result = result
        self.calls = []

    def search(self, query):
        self.calls.append(query)
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class ReviewValidationTests(unittest.TestCase):
    def setUp(self):
        self.agent = cr.CriticAgent()
        self.gen = mock.patch.object(cr.llm_router, "generate").start()
        self.addCleanup(mock.patch.stopall)
        self.gen.return_value = '{"quality": "pass", "score": 0.9}'

    def test_non_dict_subtask_fails(self):
        self.assertEqual(self.agent.review("not-a-dict", "ok")["quality"], "fail")

    def test_empty_result_fails(self):
        self.assertEqual(self.agent.review({"type": "general"}, "   ")["quality"], "fail")

    def test_error_result_fails(self):
        verdict = self.agent.review({"type": "general"}, "[Error] boom")
        self.assertEqual(verdict["quality"], "fail")
        self.assertEqual(verdict["feedback"], "Error result")

    def test_dict_result_is_serialized(self):
        self.agent.review({"type": "general"}, {"a": 1})
        prompt = self.gen.call_args[0][0]
        self.assertIn('{"a": 1}', prompt)

    def test_unserializable_result_falls_back_to_str(self):
        circular = {}
        circular["self"] = circular
        self.agent.review({"type": "general"}, circular)
        self.assertIn("{'self':", self.gen.call_args[0][0])

    def test_can_handle_always_true(self):
        self.assertTrue(self.agent.can_handle("anything"))


class ReviewVerdictTests(unittest.TestCase):
    def setUp(self):
        self.agent = cr.CriticAgent()
        self.gen = mock.patch.object(cr.llm_router, "generate").start()
        self.addCleanup(mock.patch.stopall)

    def review(self, response, result="Fine output", subtask=None):
        self.gen.return_value = response
        return self.agent.review(subtask or {"type": "general"}, result)

    def test_no_response_returns_retry(self):
        self.assertEqual(self.review("")["feedback"], "No response from critic")

    def test_fenced_json_block(self):
        verdict = self.review('here\n```json\n{"quality": "pass"}\n```\n')
        self.assertEqual(verdict, {"quality": "pass"})

    def test_plain_fenced_block(self):
        verdict = self.review('```\n{"quality": "retry"}\n```')
        self.assertEqual(verdict, {"quality": "retry"})

    def test_non_dict_verdict_returns_empty(self):
        self.assertEqual(self.review("[1, 2, 3]"), {})

    def test_verdict_without_quality_falls_through_to_fail(self):
        verdict = self.review('{"score": 1}', result="[Need input] please clarify")
        self.assertEqual(verdict["quality"], "fail")
        self.assertEqual(verdict["feedback"], "Empty or error result")

    def test_verdict_without_quality_falls_through_to_retry(self):
        verdict = self.review('{"score": 1}')
        self.assertEqual(verdict["quality"], "retry")
        self.assertEqual(verdict["suggested_fix"], "Retry review")

    def test_invalid_json_returns_retry(self):
        verdict = self.review("not json at all")
        self.assertEqual(verdict["quality"], "retry")
        self.assertEqual(verdict["feedback"], "Critic LLM returned invalid JSON")


class CompileCheckTests(unittest.TestCase):
    def setUp(self):
        self.agent = cr.CriticAgent()
        self.gen = mock.patch.object(cr.llm_router, "generate").start()
        self.gen.return_value = '{"quality": "pass"}'
        self.addCleanup(mock.patch.stopall)

    def test_valid_python_snippet(self):
        self.agent.review({"type": "code"}, "print('hello')")
        self.assertIn("Compile check: PASSED", self.gen.call_args[0][0])

    def test_invalid_python_snippet(self):
        self.agent.review({"type": "shell"}, "def broken(:")
        self.assertIn("Compile check: FAILED", self.gen.call_args[0][0])

    def test_temp_file_failure_logged(self):
        with mock.patch.object(cr, "logger") as log, \
                mock.patch("tempfile.NamedTemporaryFile", side_effect=OSError("no tmp")):
            self.agent.review({"type": "code"}, "print(1)")
        log.exception.assert_called_once()

    def test_cleanup_failure_is_swallowed(self):
        with mock.patch("os.unlink", side_effect=OSError("busy")):
            self.agent.review({"type": "code"}, "print(1)")
        self.assertIn("Compile check: PASSED", self.gen.call_args[0][0])


class ResearchCheckTests(unittest.TestCase):
    def setUp(self):
        self.agent = cr.CriticAgent()
        self.gen = mock.patch.object(cr.llm_router, "generate").start()
        self.gen.return_value = '{"quality": "pass"}'
        self.addCleanup(mock.patch.stopall)

    def verify(self, result):
        self.agent.review({"type": "research"}, "Some research output")
        return self.gen.call_args[0][0]

    def test_results_found_dict(self):
        self.agent._search_tool = FakeSearch({"results": [1, 2]})
        self.assertIn("2 results found", self.verify(None))

    def test_results_found_list(self):
        self.agent._search_tool = FakeSearch([1])
        self.assertIn("1 results found", self.verify(None))

    def test_no_results(self):
        self.agent._search_tool = FakeSearch({"results": []})
        self.assertIn("possible hallucination", self.verify(None))

    def test_empty_search_tool(self):
        self.agent._search_tool = FakeSearch(None)
        self.assertIn("possible hallucination", self.verify(None))

    def test_search_exception_logged(self):
        self.agent._search_tool = FakeSearch(RuntimeError("down"))
        with mock.patch.object(cr, "logger") as log:
            self.agent.review({"type": "research"}, "output")
        log.exception.assert_called_once()


class NeedsRetryTests(unittest.TestCase):
    def setUp(self):
        self.agent = cr.CriticAgent()

    def test_pass_never_retries(self):
        self.assertFalse(self.agent.needs_retry({"quality": "pass"}, 0))

    def test_fail_at_last_attempt_stops(self):
        self.assertFalse(self.agent.needs_retry({"quality": "fail"}, cr.CriticAgent.MAX_RETRIES - 1))

    def test_retry_until_max(self):
        self.assertTrue(self.agent.needs_retry({"quality": "retry"}, 0))
        self.assertFalse(self.agent.needs_retry({"quality": "retry"}, cr.CriticAgent.MAX_RETRIES - 1))

    def test_missing_quality_defaults_to_fail(self):
        self.assertTrue(self.agent.needs_retry({}, 0))


class RunTests(unittest.TestCase):
    def setUp(self):
        self.agent = cr.CriticAgent()
        self.gen = mock.patch.object(cr.llm_router, "generate").start()
        self.gen.return_value = '{"quality": "pass", "score": 0.8}'
        self.addCleanup(mock.patch.stopall)

    def test_plain_review(self):
        out = self.agent._run("please review this")
        self.assertEqual(json.loads(out)["quality"], "pass")

    def test_save_report_writes_file(self):
        ft = mock.Mock()
        ft.write.return_value = {"success": True}
        self.agent._file_tool = ft
        out = self.agent._run("save report to review.json", context="the report")
        ft.write.assert_called_once()
        self.assertIn("Review saved to review.json", out)

    def test_save_report_write_fails_falls_back(self):
        ft = mock.Mock()
        ft.write.return_value = {"success": False}
        self.agent._file_tool = ft
        out = self.agent._run("export review to review.json")
        self.assertTrue(out.startswith("```json"))

    def test_save_report_exception_logged(self):
        ft = mock.Mock()
        ft.write.side_effect = OSError("denied")
        self.agent._file_tool = ft
        with mock.patch.object(cr, "logger") as log:
            out = self.agent._run("write review to review.json")
        log.exception.assert_called_once()
        self.assertIn("```json", out)

    def test_save_report_without_filename(self):
        out = self.agent._run("save report")
        self.assertIn("```json", out)

    def test_execute_path(self):
        out = self.agent.execute("review output")
        self.assertEqual(json.loads(out)["quality"], "pass")


class ToolAccessorTests(unittest.TestCase):
    def test_file_tool_cached(self):
        agent = cr.CriticAgent()
        first = agent._get_file_tool()
        self.assertIs(first, agent._get_file_tool())

    def test_computer_tool_cached(self):
        agent = cr.CriticAgent()
        first = agent._get_computer_tool()
        self.assertIs(first, agent._get_computer_tool())

    def test_search_tool_cached(self):
        agent = cr.CriticAgent()
        first = agent._get_search_tool()
        self.assertIs(first, agent._get_search_tool())


if __name__ == "__main__":
    unittest.main()
