"""Deep tests for orbit/orbit/core/workflow_templates.py (Loop 62/3)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import workflow_templates as wt


class ModelTests(unittest.TestCase):
    def test_workflow_step_defaults(self):
        step = wt.WorkflowStep("s", "coding", "run")
        self.assertEqual(step.name, "s")
        self.assertEqual(step.agent_type, "coding")
        self.assertEqual(step.action, "run")
        self.assertFalse(step.requires_approval)
        self.assertEqual(step.timeout, 300)

    def test_workflow_step_custom(self):
        step = wt.WorkflowStep("s", "a", "b", requires_approval=True, timeout=5)
        self.assertTrue(step.requires_approval)
        self.assertEqual(step.timeout, 5)

    def test_template_defaults(self):
        tpl = wt.WorkflowTemplate("n", "d", [])
        self.assertEqual(tpl.category, "general")
        self.assertEqual(tpl.tags, [])
        self.assertEqual(tpl.usage_count, 0)
        self.assertEqual(tpl.success_count, 0)

    def test_template_with_tags(self):
        tpl = wt.WorkflowTemplate("n", "d", [], category="coding", tags=["x"])
        self.assertEqual(tpl.category, "coding")
        self.assertEqual(tpl.tags, ["x"])


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "sub" / "templates.json")
        self.m = wt.WorkflowManager(self.path)

    def test_defaults_created_and_saved(self):
        self.assertIn("research_workflow", self.m.templates)
        self.assertIn("code_review", self.m.templates)
        self.assertIn("security_audit", self.m.templates)
        self.assertIn("system_maintenance", self.m.templates)
        self.assertIn("bug_investigation", self.m.templates)
        self.assertIn("performance_optimization", self.m.templates)
        self.assertIn("data_backup", self.m.templates)
        self.assertIn("code_refactor", self.m.templates)
        self.assertIn("api_integration", self.m.templates)
        self.assertTrue(Path(self.path).exists())

    def test_second_manager_skips_defaults(self):
        second = wt.WorkflowManager(self.path)
        self.assertEqual(len(second.templates), len(self.m.templates))

    def test_load_non_dict_resets(self):
        Path(self.path).write_text("[1, 2]", encoding="utf-8")
        m = wt.WorkflowManager(self.path)
        self.assertIn("research_workflow", m.templates)

    def test_load_error_logged(self):
        Path(self.path).write_text("{bad json", encoding="utf-8")
        with mock.patch.object(wt.logger, "error") as err:
            m = wt.WorkflowManager(self.path)
        self.assertIn("research_workflow", m.templates)
        err.assert_called()

    def test_save_error_logged(self):
        with mock.patch.object(wt.os, "replace", side_effect=OSError("disk")), \
                mock.patch.object(wt.logger, "error") as err:
            self.m._save_templates()
        err.assert_called_once()

    def test_create_and_get(self):
        with mock.patch.object(wt.logger, "info") as info:
            wf_id = self.m.create_workflow("N", "D", [{"name": "s"}], category="x", tags=["t"])
        self.assertTrue(wf_id.startswith("wf_"))
        self.assertEqual(self.m.get_workflow(wf_id)["name"], "N")
        info.assert_called_once()

    def test_create_defaults(self):
        wf_id = self.m.create_workflow("N", "D", [])
        tpl = self.m.get_workflow(wf_id)
        self.assertEqual(tpl["category"], "general")
        self.assertEqual(tpl["tags"], [])

    def test_get_missing(self):
        self.assertIsNone(self.m.get_workflow("nope"))

    def test_list_all_and_filters(self):
        self.m.create_workflow("N", "D", [{}, {}], category="custom", tags=["alpha"])
        self.assertEqual(len(self.m.list_workflows()), 10)
        filtered = self.m.list_workflows(category="custom")
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["steps"], 2)
        self.assertEqual(len(self.m.list_workflows(tag="alpha")), 1)
        self.assertEqual(self.m.list_workflows(tag="missing"), [])

    def test_list_tags_default_when_absent(self):
        self.m.templates["bare"] = {
            "name": "B", "description": "D", "category": "general",
            "steps": [], "usage_count": 0, "success_count": 0,
        }
        self.assertEqual(self.m.list_workflows(tag="x"), [])

    def test_start_missing_template(self):
        with mock.patch.object(wt.logger, "error") as err:
            self.assertIsNone(self.m.start_workflow("nope"))
        err.assert_called_once()

    def test_start_ok(self):
        with mock.patch.object(wt.logger, "info") as info:
            inst = self.m.start_workflow("research_workflow", {"k": 1})
        self.assertTrue(inst.startswith("inst_"))
        record = self.m.active_workflows[inst]
        self.assertEqual(record["parameters"], {"k": 1})
        self.assertEqual(record["status"], "running")
        self.assertEqual(self.m.templates["research_workflow"]["usage_count"], 1)
        info.assert_called_once()

    def test_start_default_parameters(self):
        inst = self.m.start_workflow("research_workflow")
        self.assertEqual(self.m.active_workflows[inst]["parameters"], {})

    def test_start_evicts_terminal_instances(self):
        for i in range(200):
            self.m.active_workflows[f"old{i}"] = {
                "status": "completed", "completed_at": "2026-01-01T00:00:00",
            }
        inst = self.m.start_workflow("research_workflow")
        self.assertIn(inst, self.m.active_workflows)
        self.assertEqual(len(self.m.active_workflows), 200)
        self.assertNotIn("old0", self.m.active_workflows)

    def test_start_eviction_without_terminal(self):
        for i in range(200):
            self.m.active_workflows[f"run{i}"] = {"status": "running"}
        inst = self.m.start_workflow("research_workflow")
        self.assertEqual(len(self.m.active_workflows), 201)
        self.assertIn(inst, self.m.active_workflows)

    def test_complete_step_unknown_instance(self):
        self.assertIsNone(self.m.complete_step("nope", 0))

    def test_complete_step_error_marks_failed(self):
        inst = self.m.start_workflow("research_workflow")
        with mock.patch.object(wt.logger, "error") as err:
            self.m.complete_step(inst, 0, error="boom")
        record = self.m.active_workflows[inst]
        self.assertEqual(record["status"], "failed")
        self.assertIsNotNone(record["completed_at"])
        err.assert_called_once()

    def test_complete_final_step_marks_completed(self):
        inst = self.m.start_workflow("research_workflow")
        with mock.patch.object(wt.logger, "info") as info:
            self.m.complete_step(inst, 3, result="done")
        record = self.m.active_workflows[inst]
        self.assertEqual(record["status"], "completed")
        self.assertEqual(self.m.templates["research_workflow"]["success_count"], 1)
        info.assert_called_once()

    def test_complete_intermediate_advances(self):
        inst = self.m.start_workflow("research_workflow")
        self.m.complete_step(inst, 0, result="first")
        record = self.m.active_workflows[inst]
        self.assertEqual(record["current_step"], 1)
        self.assertEqual(record["status"], "running")
        self.assertEqual(record["step_results"][0]["result"], "first")

    def test_status_missing_instance(self):
        self.assertIsNone(self.m.get_workflow_status("nope"))

    def test_status_missing_template(self):
        inst = self.m.start_workflow("research_workflow")
        del self.m.templates["research_workflow"]
        self.assertIsNone(self.m.get_workflow_status(inst))

    def test_status_progress(self):
        inst = self.m.start_workflow("research_workflow")
        self.m.complete_step(inst, 0)
        status = self.m.get_workflow_status(inst)
        self.assertEqual(status["instance_id"], inst)
        self.assertEqual(status["total_steps"], 4)
        self.assertEqual(status["progress"], 0.25)
        self.assertEqual(status["current_step"], 1)

    def test_status_zero_steps_progress(self):
        wf_id = self.m.create_workflow("N", "D", [])
        inst = self.m.start_workflow(wf_id)
        self.assertEqual(self.m.get_workflow_status(inst)["progress"], 0)

    def test_statistics(self):
        inst = self.m.start_workflow("research_workflow")
        self.m.complete_step(inst, 0, error="x")
        stats = self.m.get_statistics()
        self.assertEqual(stats["total_instances"], 1)
        self.assertEqual(stats["failed_instances"], 1)
        self.assertEqual(stats["completed_instances"], 0)
        self.assertEqual(stats["total_templates"], len(self.m.templates))
        self.assertEqual(stats["categories"]["research"], 1)


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(wt, "_workflow_manager", None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path_patch = mock.patch.object(
            wt, "data_dir", return_value=Path(self.tmp.name)
        )
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)

    def test_singleton(self):
        self.assertIs(wt.get_workflow_manager(), wt.get_workflow_manager())

    def test_wrappers(self):
        wf_id = wt.create_workflow("N", "D", [{}], category="c", tags=["t"])
        self.assertEqual(wt.get_workflow(wf_id)["name"], "N")
        self.assertEqual(len(wt.list_workflows(category="c")), 1)
        inst = wt.start_workflow(wf_id)
        self.assertIsNotNone(inst)
        self.assertIsNotNone(wt.get_workflow_status(inst))

    def test_wrapper_defaults(self):
        wf_id = wt.create_workflow("N", "D", [])
        self.assertEqual(len(wt.list_workflows()), 10)
        self.assertIsNone(wt.get_workflow("missing"))
        self.assertIsNone(wt.start_workflow("missing"))
        self.assertIsNone(wt.get_workflow_status("missing"))


if __name__ == "__main__":
    unittest.main()
