"""Deep tests for orbit/orbit/core/financial_api_bp.py (Loop 63/1)."""

import sys
import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import financial_api_bp as fb


def _mod(name, **attrs):
    m = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(m, key, value)
    return m


def _boom():
    raise RuntimeError("boom")


GETTERS = {
    "cost_optimizer": ("orbit.orbit.core.cost_optimizer", "get_cost_optimizer"),
    "financial_tracker": ("orbit.orbit.core.financial_tracker", "get_financial_tracker"),
    "ai_orchestrator": ("orbit.orbit.core.ai_orchestrator", "get_ai_orchestrator"),
    "self_improver": ("orbit.orbit.core.self_improver_v2", "get_self_improver_v2"),
    "multi_ai": ("orbit.orbit.core.multi_ai_coordinator", "get_multi_ai_coordinator"),
}


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(fb.financial_api_bp)
        self.client = self.app.test_client()

        self.cost = self._install("cost_optimizer")
        self.fin = self._install("financial_tracker")
        self.ai = self._install("ai_orchestrator")
        self.imp = self._install("self_improver")
        self.coord = self._install("multi_ai")

        self.cost.get_stats.return_value = {"total": 1}
        self.cost.optimize_prompt.return_value = {"optimized": "p"}
        self.cost.select_model.return_value = {"model": "m"}
        self.cost.estimate_cost.return_value = {"usd": 0.1}
        self.cost.set_budget.return_value = {"limit": 10}
        self.cost.get_budget_status.return_value = {"spent": 0}
        self.cost.get_recommendations.return_value = [{"tip": "x"}]
        self.cost.get_recent.return_value = [{"entry": 1}]

        self.fin.get_stats.return_value = {"income": 0}
        self.fin.record_expense.return_value = {"ok": True}
        self.fin.record_income.return_value = {"ok": True}
        self.fin.calculate_roi.return_value = {"roi": 0}
        self.fin.set_budget.return_value = {"limit": 100}
        self.fin.get_budget_status.return_value = {"used": 0}
        self.fin.create_project.return_value = {"id": "p1"}
        self.fin.list_projects.return_value = []

        self.ai.classify.return_value = {"type": "chat"}
        self.ai.get_model_rankings.return_value = []
        self.ai.get_stats.return_value = {"calls": 0}

        self.imp.benchmark_model.return_value = {"score": 1}
        self.imp.compare_models.return_value = []
        self.imp.check_for_upgrades.return_value = []
        self.imp.apply_upgrade.return_value = {"applied": True}
        self.imp.rollback.return_value = {"rolled_back": True}
        self.imp.get_stats.return_value = {"n": 0}
        self.imp.get_current_models.return_value = {"chat": "m"}

        self.coord.create_workflow.return_value = {"id": "wf1"}
        self.coord.execute_workflow.return_value = {"done": True}
        self.coord.run_parallel.return_value = []
        self.coord.get_workflow.return_value = {"id": "wf1"}
        self.coord.list_workflows.return_value = []
        self.coord.get_stats.return_value = {"n": 0}

    def _install(self, key):
        modname, getter = GETTERS[key]
        service = mock.MagicMock()
        fake = _mod(modname, **{getter: lambda: service})
        patcher = mock.patch.dict(sys.modules, {modname: fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        return service

    def _install_failing(self, key):
        modname, getter = GETTERS[key]
        fake = _mod(modname, **{getter: _boom})
        patcher = mock.patch.dict(sys.modules, {modname: fake})
        patcher.start()
        self.addCleanup(patcher.stop)


class CostTests(Base):
    def test_stats(self):
        self.assertEqual(self.client.get("/cost/stats").get_json(), {"total": 1})

    def test_optimize_missing_prompt(self):
        r = self.client.post("/cost/optimize", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "prompt required"})

    def test_optimize_success(self):
        r = self.client.post("/cost/optimize", json={"prompt": "p", "task_type": "code"})
        self.assertEqual(r.get_json(), {"optimized": "p"})
        self.cost.optimize_prompt.assert_called_once_with("p", "code")

    def test_select_model_missing(self):
        r = self.client.post("/cost/select-model", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "task_type required"})

    def test_select_model_success(self):
        r = self.client.post("/cost/select-model", json={"task_type": "chat"})
        self.assertEqual(r.get_json(), {"model": "m"})
        self.cost.select_model.assert_called_once_with("chat", "medium", 0.05)

    def test_estimate(self):
        r = self.client.post("/cost/estimate", json={"model": "m", "tokens_in": 1, "tokens_out": 2})
        self.assertEqual(r.get_json(), {"usd": 0.1})
        self.cost.estimate_cost.assert_called_once_with("m", 1, 2)

    def test_budget_get(self):
        self.assertEqual(self.client.get("/cost/budget").get_json(), {"spent": 0})

    def test_budget_post(self):
        r = self.client.post("/cost/budget", json={"limit": 5})
        self.assertEqual(r.get_json(), {"limit": 10})
        self.cost.set_budget.assert_called_once_with(5)

    def test_recommendations(self):
        self.assertEqual(self.client.get("/cost/recommendations").get_json(), [{"tip": "x"}])

    def test_recent(self):
        r = self.client.get("/cost/recent?limit=5")
        self.assertEqual(r.get_json(), [{"entry": 1}])
        self.cost.get_recent.assert_called_once_with(5)


class FinanceTests(Base):
    def test_stats(self):
        self.assertEqual(self.client.get("/finance/stats").get_json(), {"income": 0})

    def test_expense(self):
        r = self.client.post(
            "/finance/expense",
            json={
                "category": "api",
                "description": "d",
                "amount": 1.5,
                "model": "m",
                "provider": "p",
                "project_id": "x",
            },
        )
        self.assertEqual(r.get_json(), {"ok": True})
        self.fin.record_expense.assert_called_once_with(
            category="api",
            description="d",
            amount_usd=1.5,
            model="m",
            provider="p",
            project_id="x",
        )

    def test_income(self):
        r = self.client.post(
            "/finance/income",
            json={"source": "s", "description": "d", "amount": 2, "fee": 0.1, "project_id": "p"},
        )
        self.assertEqual(r.get_json(), {"ok": True})
        self.fin.record_income.assert_called_once_with(
            source="s",
            description="d",
            amount_usd=2,
            platform_fee=0.1,
            project_id="p",
        )

    def test_expense_defaults(self):
        self.client.post("/finance/expense", json={})
        self.fin.record_expense.assert_called_once_with(
            category="other",
            description="",
            amount_usd=0,
            model="",
            provider="",
            project_id="",
        )

    def test_roi(self):
        r = self.client.get("/finance/roi?period=week")
        self.assertEqual(r.get_json(), {"roi": 0})
        self.fin.calculate_roi.assert_called_once_with("week")

    def test_budget_get(self):
        self.assertEqual(self.client.get("/finance/budget").get_json(), {"used": 0})

    def test_budget_post(self):
        r = self.client.post("/finance/budget", json={"limit": 50})
        self.assertEqual(r.get_json(), {"limit": 100})
        self.fin.set_budget.assert_called_once_with(50)

    def test_project_create(self):
        r = self.client.post(
            "/finance/project",
            json={"name": "n", "category": "c", "sale_price": 9, "platform": "p"},
        )
        self.assertEqual(r.get_json(), {"id": "p1"})
        self.fin.create_project.assert_called_once_with(
            name="n", category="c", sale_price=9, platform="p"
        )

    def test_projects_list(self):
        r = self.client.get("/finance/projects?status=open&limit=3")
        self.assertEqual(r.get_json(), [])
        self.fin.list_projects.assert_called_once_with("open", 3)


class OrchestrateTests(Base):
    def test_classify_missing(self):
        r = self.client.post("/orchestrate/classify", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "task required"})

    def test_classify_success(self):
        r = self.client.post("/orchestrate/classify", json={"task": "t"})
        self.assertEqual(r.get_json(), {"type": "chat"})
        self.ai.classify.assert_called_once_with("t")

    def test_rankings(self):
        self.assertEqual(self.client.get("/orchestrate/rankings").get_json(), [])

    def test_stats(self):
        self.assertEqual(self.client.get("/orchestrate/stats").get_json(), {"calls": 0})


class ImproveTests(Base):
    def test_benchmark(self):
        r = self.client.post("/improve/benchmark", json={"model": "m", "prompts": ["p"]})
        self.assertEqual(r.get_json(), {"score": 1})
        self.imp.benchmark_model.assert_called_once_with("m", ["p"])

    def test_benchmark_defaults(self):
        self.client.post("/improve/benchmark", json={})
        self.imp.benchmark_model.assert_called_once_with("qwen2.5:14b", None)

    def test_compare(self):
        r = self.client.post("/improve/compare", json={"models": ["a"]})
        self.assertEqual(r.get_json(), [])
        self.imp.compare_models.assert_called_once_with(["a"])

    def test_compare_defaults(self):
        self.client.post("/improve/compare", json={})
        self.imp.compare_models.assert_called_once_with(["qwen2.5:14b", "gpt-4o-mini"])

    def test_upgrades(self):
        self.assertEqual(self.client.get("/improve/upgrades").get_json(), [])

    def test_apply(self):
        r = self.client.post("/improve/apply", json={"task_type": "chat", "model": "m"})
        self.assertEqual(r.get_json(), {"applied": True})
        self.imp.apply_upgrade.assert_called_once_with("chat", "m")

    def test_apply_defaults(self):
        self.client.post("/improve/apply", json={})
        self.imp.apply_upgrade.assert_called_once_with("chat", "")

    def test_rollback(self):
        r = self.client.post("/improve/rollback", json={"task_type": "code"})
        self.assertEqual(r.get_json(), {"rolled_back": True})
        self.imp.rollback.assert_called_once_with("code")

    def test_rollback_default(self):
        self.client.post("/improve/rollback", json={})
        self.imp.rollback.assert_called_once_with("chat")

    def test_stats(self):
        self.assertEqual(self.client.get("/improve/stats").get_json(), {"n": 0})

    def test_models(self):
        self.assertEqual(self.client.get("/improve/models").get_json(), {"chat": "m"})


class CoordinateTests(Base):
    def test_workflow_no_execute(self):
        r = self.client.post("/coordinate/workflow", json={"name": "n", "tasks": []})
        self.assertEqual(r.get_json(), {"id": "wf1"})
        self.coord.execute_workflow.assert_not_called()

    def test_workflow_execute(self):
        r = self.client.post(
            "/coordinate/workflow",
            json={"name": "n", "description": "d", "tasks": [], "execute": True},
        )
        self.assertEqual(r.get_json(), {"id": "wf1", "execution": {"done": True}})
        self.coord.execute_workflow.assert_called_once_with("wf1")

    def test_workflow_defaults(self):
        self.client.post("/coordinate/workflow", json={})
        self.coord.create_workflow.assert_called_once_with(
            name="unnamed", description="", tasks=[]
        )

    def test_execute(self):
        r = self.client.post("/coordinate/execute/wf1")
        self.assertEqual(r.get_json(), {"done": True})
        self.coord.execute_workflow.assert_called_once_with("wf1")

    def test_parallel(self):
        r = self.client.post("/coordinate/parallel", json={"tasks": [{"a": 1}]})
        self.assertEqual(r.get_json(), [])
        self.coord.run_parallel.assert_called_once_with([{"a": 1}])

    def test_parallel_default(self):
        self.client.post("/coordinate/parallel", json={})
        self.coord.run_parallel.assert_called_once_with([])

    def test_get_workflow(self):
        r = self.client.get("/coordinate/workflow/wf1")
        self.assertEqual(r.get_json(), {"id": "wf1"})

    def test_workflows_list(self):
        r = self.client.get("/coordinate/workflows?limit=3")
        self.assertEqual(r.get_json(), [])
        self.coord.list_workflows.assert_called_once_with(3)

    def test_stats(self):
        self.assertEqual(self.client.get("/coordinate/stats").get_json(), {"n": 0})


ERROR_ROUTES = [
    ("GET", "/cost/stats", None, "cost_optimizer"),
    ("POST", "/cost/optimize", {"prompt": "p"}, "cost_optimizer"),
    ("POST", "/cost/select-model", {"task_type": "chat"}, "cost_optimizer"),
    ("POST", "/cost/estimate", {}, "cost_optimizer"),
    ("GET", "/cost/budget", None, "cost_optimizer"),
    ("POST", "/cost/budget", {}, "cost_optimizer"),
    ("GET", "/cost/recommendations", None, "cost_optimizer"),
    ("GET", "/cost/recent", None, "cost_optimizer"),
    ("GET", "/finance/stats", None, "financial_tracker"),
    ("POST", "/finance/expense", {}, "financial_tracker"),
    ("POST", "/finance/income", {}, "financial_tracker"),
    ("GET", "/finance/roi", None, "financial_tracker"),
    ("GET", "/finance/budget", None, "financial_tracker"),
    ("POST", "/finance/budget", {}, "financial_tracker"),
    ("POST", "/finance/project", {}, "financial_tracker"),
    ("GET", "/finance/projects", None, "financial_tracker"),
    ("POST", "/orchestrate/classify", {"task": "t"}, "ai_orchestrator"),
    ("GET", "/orchestrate/rankings", None, "ai_orchestrator"),
    ("GET", "/orchestrate/stats", None, "ai_orchestrator"),
    ("POST", "/improve/benchmark", {}, "self_improver"),
    ("POST", "/improve/compare", {}, "self_improver"),
    ("GET", "/improve/upgrades", None, "self_improver"),
    ("POST", "/improve/apply", {}, "self_improver"),
    ("POST", "/improve/rollback", {}, "self_improver"),
    ("GET", "/improve/stats", None, "self_improver"),
    ("GET", "/improve/models", None, "self_improver"),
    ("POST", "/coordinate/workflow", {}, "multi_ai"),
    ("POST", "/coordinate/execute/wf1", None, "multi_ai"),
    ("POST", "/coordinate/parallel", {}, "multi_ai"),
    ("GET", "/coordinate/workflow/wf1", None, "multi_ai"),
    ("GET", "/coordinate/workflows", None, "multi_ai"),
    ("GET", "/coordinate/stats", None, "multi_ai"),
]


class ErrorPathTests(Base):
    def test_all_endpoints_return_500_on_engine_failure(self):
        for method, path, payload, key in ERROR_ROUTES:
            with self.subTest(path=path, method=method):
                self._install_failing(key)
                if method == "GET":
                    r = self.client.get(path)
                else:
                    r = self.client.post(path, json=payload)
                self.assertEqual(r.status_code, 500)
                self.assertEqual(r.get_json(), {"error": "Internal server error"})


if __name__ == "__main__":
    unittest.main()
