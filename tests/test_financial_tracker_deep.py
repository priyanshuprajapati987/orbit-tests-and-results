"""Deep tests for orbit/orbit/core/financial_tracker.py (Loop 81/4)."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import financial_tracker as ft


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(ft, "DATA_DIR", self.dir)
        self.patch.start()
        self.addCleanup(mock.patch.stopall)
        self.tracker = ft.FinancialTracker()

    @property
    def storage(self):
        return self.dir / "financial.json"


class DataModelTests(unittest.TestCase):
    def test_expense_to_dict(self):
        e = ft.Expense(id="1", timestamp=1.0, category="api_call", description="x", amount_usd=0.5)
        self.assertEqual(e.to_dict()["category"], "api_call")

    def test_income_net_auto(self):
        i = ft.Income(id="1", timestamp=1.0, source="fiverr", description="x", amount_usd=100.0, platform_fee=10.0)
        self.assertAlmostEqual(i.net_amount, 90.0)

    def test_income_net_explicit(self):
        i = ft.Income(
            id="1",
            timestamp=1.0,
            source="fiverr",
            description="x",
            amount_usd=100.0,
            platform_fee=10.0,
            net_amount=50.0,
        )
        self.assertAlmostEqual(i.net_amount, 50.0)

    def test_project_to_dict(self):
        p = ft.Project(id="1", name="P", status="planning", created_at=1.0)
        self.assertEqual(p.to_dict()["status"], "planning")


class CoerceTests(Base):
    def test_valid(self):
        self.assertEqual(self.tracker._coerce_amount("12.5"), 12.5)
        self.assertEqual(self.tracker._coerce_amount(0), 0.0)

    def test_non_numeric(self):
        with self.assertRaises(ValueError):
            self.tracker._coerce_amount("abc")
        with self.assertRaises(ValueError):
            self.tracker._coerce_amount(None)

    def test_nan_and_inf(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                self.tracker._coerce_amount(bad)

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            self.tracker._coerce_amount(-1)
        with self.assertRaises(ValueError):
            self.tracker._coerce_amount(1_000_000_001)


class ExpenseIncomeTests(Base):
    def test_record_expense(self):
        row = self.tracker.record_expense("hosting", "VPS", 5.0, provider="hetzner")
        self.assertEqual(row["category"], "hosting")
        self.assertEqual(row["amount_usd"], 5.0)
        self.assertTrue(self.storage.exists())

    def test_record_expense_invalid_amount(self):
        with self.assertRaises(ValueError):
            self.tracker.record_expense("hosting", "bad", -5)

    def test_record_api_call_known_provider(self):
        row = self.tracker.record_api_call("gpt-4o", "openai", 1000, 2000)
        self.assertEqual(row["category"], "api_call")
        self.assertGreater(row["amount_usd"], 0)

    def test_record_api_call_unknown_provider(self):
        row = self.tracker.record_api_call("mystery", "unknown_provider", 1000, 1000)
        self.assertEqual(row["amount_usd"], 0.0)

    def test_record_income_with_fee(self):
        row = self.tracker.record_income("fiverr", "Logo", 100.0, platform_fee=20.0)
        self.assertAlmostEqual(row["net_amount"], 80.0)
        self.assertAlmostEqual(row["platform_fee"], 20.0)

    def test_record_income_invalid_fee(self):
        with self.assertRaises(ValueError):
            self.tracker.record_income("fiverr", "Logo", 100.0, platform_fee=-1)

    def test_deque_caps(self):
        for i in range(3):
            self.tracker.record_expense("other", f"e{i}", 1.0)
        self.assertEqual(len(self.tracker._expenses), 3)


class ProjectTests(Base):
    def test_create_and_get(self):
        p = self.tracker.create_project("Site", category="website", sale_price=1000, platform="fiverr")
        self.assertEqual(p["status"], "planning")
        self.assertEqual(self.tracker.get_project(p["id"])["name"], "Site")

    def test_update_project_fields(self):
        p = self.tracker.create_project("App")
        out = self.tracker.update_project(p["id"], status="completed", name="App v2", bogus="x")
        self.assertEqual(out["name"], "App v2")
        self.assertGreater(out["completed_at"], 0)
        self.assertNotIn("bogus", out)

    def test_update_missing(self):
        self.assertEqual(self.tracker.update_project("nope", status="completed"), {"error": "project not found"})

    def test_completed_at_not_overwritten(self):
        p = self.tracker.create_project("Done")
        self.tracker.update_project(p["id"], status="completed")
        first = self.tracker.get_project(p["id"])["completed_at"]
        again = self.tracker.update_project(p["id"], status="completed")
        self.assertEqual(again["completed_at"], first)

    def test_get_missing(self):
        self.assertEqual(self.tracker.get_project("nope"), {"error": "project not found"})

    def test_list_projects(self):
        self.tracker.create_project("A", sale_price=1)
        self.tracker.create_project("B", sale_price=2)
        completed = self.tracker.create_project("C")
        self.tracker.update_project(completed["id"], status="completed")
        self.assertEqual(len(self.tracker.list_projects()), 3)
        self.assertEqual(len(self.tracker.list_projects(status="completed")), 1)
        self.assertEqual(len(self.tracker.list_projects(limit=1)), 1)


class RoiBudgetTests(Base):
    def _seed(self):
        self.tracker.record_expense("api_call", "call", 10.0)
        self.tracker.record_income("fiverr", "job", 40.0)

    def test_roi_periods(self):
        self._seed()
        for period in ("day", "week", "month", "all"):
            out = self.tracker.calculate_roi(period)
            self.assertEqual(out["period"], period)
            self.assertEqual(out["expense_count"], 1)
            self.assertEqual(out["income_count"], 1)
        self.assertEqual(self.tracker.calculate_roi("day")["net_profit"], 30.0)

    def test_roi_no_expenses(self):
        out = self.tracker.calculate_roi("day")
        self.assertEqual(out["total_expenses"], 0.0)
        self.assertEqual(out["roi_pct"], 0.0)

    def test_set_budget_and_status(self):
        self.assertEqual(self.tracker.set_budget(250.0)["monthly_budget"], 250.0)
        self._seed()
        status = self.tracker.get_budget_status()
        self.assertEqual(status["monthly_budget"], 250.0)
        self.assertEqual(status["month_spent"], 10.0)
        self.assertEqual(status["remaining_budget"], 240.0)
        self.assertEqual(status["net_this_month"], 30.0)

    def test_budget_alert_warning(self):
        self.tracker.set_budget(12.0)
        self.tracker.record_expense("other", "x", 10.0)  # 83%
        self.assertEqual(self.tracker._budget_alerts[-1]["level"], "warning")

    def test_budget_alert_critical(self):
        self.tracker.set_budget(10.0)
        self.tracker.record_expense("other", "x", 10.0)  # 100%
        self.assertEqual(self.tracker._budget_alerts[-1]["level"], "critical")

    def test_alert_list_capped(self):
        self.tracker.set_budget(1.0)
        self.tracker._budget_alerts = [{}] * 100
        self.tracker.record_expense("other", "x", 5.0)
        self.assertEqual(len(self.tracker._budget_alerts), 100)


class StatsTests(Base):
    def setUp(self):
        super().setUp()
        self.exp = self.tracker.record_expense("api_call", "call", 4.0, provider="openai")
        self.inc = self.tracker.record_income("fiverr", "job", 20.0)
        self.tracker.create_project("P")

    def test_get_stats(self):
        stats = self.tracker.get_stats()
        self.assertEqual(stats["expense_count"], 1)
        self.assertEqual(stats["income_count"], 1)
        self.assertEqual(stats["project_count"], 1)
        self.assertEqual(stats["by_category"]["api_call"]["count"], 1)
        self.assertEqual(stats["by_source"]["fiverr"]["total"], 20.0)
        self.assertEqual(len(stats["daily_trend"]), 1)
        self.assertIn("budget", stats)

    def test_get_stats_income_on_other_day(self):
        old = ft.Income(
            id="old", timestamp=time.time() - 3 * 86400, source="direct", description="past", amount_usd=7.0
        )
        self.tracker._income.append(old)
        daily = self.tracker.get_stats()["daily_trend"]
        self.assertEqual(len(daily), 2)

    def test_get_summary(self):
        summary = self.tracker.get_summary()
        self.assertEqual(summary["total_spent"], 4.0)
        self.assertEqual(summary["total_earned"], 20.0)
        self.assertEqual(summary["profit"], 16.0)
        self.assertEqual(summary["projects"], 1)

    def test_transactions_filters(self):
        self.assertEqual(len(self.tracker.get_transactions()), 2)
        self.assertEqual(len(self.tracker.get_transactions(type="expense")), 1)
        self.assertEqual(len(self.tracker.get_transactions(type="income")), 1)
        self.assertEqual(len(self.tracker.get_transactions(category="api_call")), 1)
        self.assertEqual(len(self.tracker.get_transactions(limit=1)), 1)
        self.assertEqual(len(self.tracker.get_transactions(type="income", limit=1)), 1)

    def test_add_transaction_expense(self):
        row = self.tracker.add_transaction("expense", 2.5, "tools", "screwdriver")
        self.assertEqual(row["category"], "tools")

    def test_add_transaction_income(self):
        row = self.tracker.add_transaction("income", 5.0, "direct", "consult")
        self.assertEqual(row["source"], "direct")

    def test_add_transaction_invalid(self):
        self.assertIn("error", self.tracker.add_transaction("expense", "bad", "tools", "x"))

    def test_monthly_report_current(self):
        report = self.tracker.get_monthly_report()
        self.assertEqual(report["expense_count"], 1)
        self.assertIn("summary", report)

    def test_monthly_report_given_month(self):
        month = time.strftime("%Y-%m")
        report = self.tracker.get_monthly_report(month)
        self.assertEqual(report["month"], month)
        self.assertEqual(report["income_count"], 1)

    def test_monthly_report_invalid_month(self):
        report = self.tracker.get_monthly_report("bad")
        self.assertEqual(report["month"], "bad")
        self.assertEqual(report["expense_count"], 1)

    def test_orbit_cost(self):
        self.tracker.record_expense("hosting", "vps", 3.0, provider="hetzner")
        cost = self.tracker.get_orbit_cost()
        self.assertEqual(cost["total_requests"], 1)
        self.assertEqual(cost["by_provider"]["openai"], 4.0)

    def test_delete_transactions(self):
        self.assertTrue(self.tracker.delete_transaction(self.exp["id"]))
        self.assertTrue(self.tracker.delete_transaction(self.inc["id"]))
        self.assertFalse(self.tracker.delete_transaction("missing"))


class PersistenceTests(Base):
    def test_save_failure_debug_logged(self):
        blocker = self.dir / "blocker"
        blocker.write_text("x", encoding="utf-8")
        with mock.patch.object(ft, "DATA_DIR", blocker):
            with mock.patch.object(ft.logger, "debug") as dbg:
                self.tracker._save_data()
        dbg.assert_called_once()

    def test_load_corrupt_file_ignored(self):
        (self.dir / "financial.json").write_text("{bad", encoding="utf-8")
        t = ft.FinancialTracker()
        self.assertEqual(len(t._expenses), 0)

    def test_round_trip(self):
        self.tracker.record_expense("api_call", "call", 1.0, provider="openai")
        self.tracker.record_income("fiverr", "job", 10.0)
        project = self.tracker.create_project("P")
        self.tracker.set_budget(55.0)
        t = ft.FinancialTracker()
        self.assertEqual(len(t._expenses), 1)
        self.assertEqual(len(t._income), 1)
        self.assertIn(project["id"], t._projects)
        self.assertEqual(t._monthly_budget, 55.0)

    def test_round_trip_skips_unknown_fields(self):
        payload = {
            "expenses": [{"id": "1", "timestamp": 1.0, "category": "x", "description": "d", "amount_usd": 1.0, "bogus": 1}],
            "income": [{"id": "2", "timestamp": 1.0, "source": "s", "description": "d", "amount_usd": 2.0, "bogus": 2}],
            "projects": {"p1": {"id": "p1", "name": "P", "status": "planning", "created_at": 1.0, "bogus": 3}},
        }
        (self.dir / "financial.json").write_text(json.dumps(payload), encoding="utf-8")
        t = ft.FinancialTracker()
        self.assertEqual(len(t._expenses), 1)
        self.assertEqual(len(t._income), 1)
        self.assertEqual(t._projects["p1"].name, "P")


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        self.addCleanup(mock.patch.stopall)
        with mock.patch.object(ft, "DATA_DIR", Path(tempfile.mkdtemp())):
            with mock.patch.object(ft, "_instance", None):
                first = ft.get_financial_tracker()
                second = ft.get_financial_tracker()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
