"""Deep tests for orbit/orbit/agents/planner.py (Loop 58/5)."""

import json
import unittest
from unittest import mock

from orbit.orbit.agents import planner as planner_mod
from orbit.orbit.agents.planner import PlannerAgent


def _plan(**over):
    plan = {"subtasks": [{"id": 1, "type": "research", "description": "x", "dependencies": []}], "parallel": False}
    plan.update(over)
    return plan


class InitTests(unittest.TestCase):
    def test_attrs(self):
        agent = PlannerAgent()
        self.assertEqual(agent.label, "PLN")
        self.assertEqual(agent.name, "Planner")
        self.assertIsNone(agent._file_tool)
        self.assertTrue(agent.can_handle("anything"))
        self.assertTrue(agent.can_handle("anything", "chat", 0.1))


class FileToolTests(unittest.TestCase):
    def test_lazy_singleton(self):
        agent = PlannerAgent()
        fake_cls = mock.MagicMock()
        inst = fake_cls.return_value
        with mock.patch("orbit.orbit.tools.file_tools.FileTools", fake_cls):
            first = agent._get_file_tool()
            second = agent._get_file_tool()
        self.assertIs(first, inst)
        self.assertIs(second, inst)
        fake_cls.assert_called_once()


class RunTests(unittest.TestCase):
    def test_plain_plan_returned(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())):
            plan = agent._run("do something")
        self.assertEqual(plan["subtasks"][0]["type"], "research")

    def test_fenced_json_stripped(self):
        agent = PlannerAgent()
        text = "```json\n" + json.dumps(_plan(parallel=True)) + "\n```"
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=text):
            plan = agent._run("task")
        self.assertTrue(plan["parallel"])

    def test_generic_fence_stripped(self):
        agent = PlannerAgent()
        text = "```\n" + json.dumps(_plan()) + "\n```"
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=text):
            plan = agent._run("task")
        self.assertIn("subtasks", plan)

    def test_braces_escaped_in_prompt(self):
        agent = PlannerAgent()
        captured = {}

        def fake_generate(prompt, force_offline=False):
            captured["prompt"] = prompt
            return json.dumps(_plan())

        with mock.patch.object(planner_mod.llm_router, "generate", side_effect=fake_generate):
            agent._run("use {placeholder} now")
        self.assertIn("{placeholder}", captured["prompt"])

    def test_empty_response_defaults(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=None):
            plan = agent._run("task")
        self.assertEqual(plan["subtasks"][0]["type"], "ask")
        self.assertEqual(plan["subtasks"][0]["description"], "Could not parse task")

    def test_non_dict_plan_returns_empty(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value="[1, 2, 3]"):
            plan = agent._run("task")
        self.assertEqual(plan, {})

    def test_dict_without_subtasks_invalid(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value='{"parallel": true}'):
            plan = agent._run("task")
        self.assertEqual(plan["subtasks"][0]["description"], "Invalid plan format")

    def test_exception_returns_default(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", side_effect=RuntimeError("llm down")):
            plan = agent._run("task")
        self.assertEqual(plan["subtasks"][0]["type"], "ask")

    def test_bad_json_returns_default(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value="{not json"):
            plan = agent._run("task")
        self.assertEqual(plan["subtasks"][0]["description"], "Could not parse task")


class SavePlanTests(unittest.TestCase):
    def test_save_plan_success(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        file_tool.write.return_value = {"success": True}
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            plan = agent._run("save plan to plan.json")
        self.assertEqual(plan["_saved_to"], "plan.json")
        file_tool.write.assert_called_once()
        self.assertIn('"subtasks"', file_tool.write.call_args[0][1])

    def test_save_plan_unquoted_path(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        file_tool.write.return_value = {"success": False}
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            plan = agent._run("export plan to out.md")
        self.assertNotIn("_saved_to", plan)
        self.assertEqual(file_tool.write.call_args[0][0], "out.md")

    def test_save_plan_no_path_writes_nothing(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            plan = agent._run("write plan")
        file_tool.write.assert_not_called()
        self.assertIn("subtasks", plan)

    def test_save_plan_no_file_tool(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())), \
                mock.patch.object(agent, "_get_file_tool", return_value=None):
            plan = agent._run("save plan to plan.json")
        self.assertNotIn("_saved_to", plan)

    def test_save_plan_write_exception_logged(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        file_tool.write.side_effect = OSError("disk full")
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool), \
                mock.patch.object(planner_mod.logger, "exception") as exc:
            plan = agent._run("save plan to plan.json")
        exc.assert_called_once()
        self.assertIn("subtasks", plan)

    def test_save_plan_fenced_response(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        file_tool.write.return_value = {"success": True}
        text = "```json\n" + json.dumps(_plan()) + "\n```"
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=text), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            plan = agent._run("save plan to plan.json")
        self.assertEqual(plan["_saved_to"], "plan.json")

    def test_save_plan_generic_fence(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        file_tool.write.return_value = {"success": True}
        text = "```\n" + json.dumps(_plan()) + "\n```"
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=text), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            agent._run("write plan to plan.json")
        file_tool.write.assert_called_once()

    def test_save_plan_empty_response_falls_through(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        with mock.patch.object(planner_mod.llm_router, "generate", side_effect=[None, json.dumps(_plan())]), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            plan = agent._run("save plan to plan.json")
        self.assertIn("subtasks", plan)
        file_tool.write.assert_not_called()

    def test_save_plan_llm_exception_logged(self):
        agent = PlannerAgent()
        with mock.patch.object(planner_mod.llm_router, "generate", side_effect=RuntimeError("boom")), \
                mock.patch.object(planner_mod.logger, "exception") as exc:
            plan = agent._run("save plan to plan.json")
        self.assertTrue(exc.called)
        self.assertEqual(plan["subtasks"][0]["type"], "ask")

    def test_saved_filename_with_backticks(self):
        agent = PlannerAgent()
        file_tool = mock.MagicMock()
        file_tool.write.return_value = {"success": True}
        with mock.patch.object(planner_mod.llm_router, "generate", return_value=json.dumps(_plan())), \
                mock.patch.object(agent, "_get_file_tool", return_value=file_tool):
            agent._run("save plan to `notes.json`")
        self.assertEqual(file_tool.write.call_args[0][0], "notes.json")


if __name__ == "__main__":
    unittest.main()
