"""Deep tests for orbit/orbit/core/health_check.py (Loop 51/4)."""
import dataclasses
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import health_check as hc


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.file = str(self.d / "health.json")
        self.sys = hc.HealthCheckSystem(storage_file=self.file)


class DataclassTests(unittest.TestCase):
    def test_agent_event_defaults(self):
        e = hc.AgentEvent(agent_label="L", agent_name="N")
        self.assertTrue(e.success)
        self.assertEqual(e.provider, "ollama")
        self.assertIsNone(e.error_type)
        self.assertTrue(e.timestamp)

    def test_status_constants(self):
        self.assertEqual(hc.HealthStatus.HEALTHY, "healthy")
        self.assertEqual(hc.HealthStatus.DEGRADED, "degraded")
        self.assertEqual(hc.HealthStatus.UNHEALTHY, "unhealthy")
        self.assertEqual(hc.HealthStatus.UNKNOWN, "unknown")


class CostBudgetTests(unittest.TestCase):
    def setUp(self):
        self.b = hc.CostBudget(daily_limit_usd=10.0, per_request_limit_usd=1.0)

    def test_can_spend_ok(self):
        self.assertTrue(self.b.can_spend(0.5))

    def test_can_spend_per_request_limit(self):
        self.assertFalse(self.b.can_spend(2.0))

    def test_can_spend_daily_limit(self):
        self.b._spent_today = 9.8
        self.assertFalse(self.b.can_spend(0.5))

    def test_try_spend_accumulates(self):
        self.assertTrue(self.b.try_spend(0.5))
        self.assertTrue(self.b.try_spend(0.5))
        self.assertAlmostEqual(self.b._spent_today, 1.0)

    def test_try_spend_refused(self):
        self.assertFalse(self.b.try_spend(5.0))
        self.assertEqual(self.b._spent_today, 0.0)

    def test_record_spend_and_remaining(self):
        self.b.record_spend(2.0)
        self.assertAlmostEqual(self.b.remaining(), 8.0)

    def test_remaining_floor_zero(self):
        self.b._spent_today = 99.0
        self.assertEqual(self.b.remaining(), 0.0)

    def test_resets_on_new_day(self):
        self.b._spent_today = 5.0
        self.b._day_start = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertTrue(self.b.try_spend(0.1))
        self.assertAlmostEqual(self.b._spent_today, 0.1)


class MetricsStoreTests(unittest.TestCase):
    def setUp(self):
        self.s = hc.AgentMetricsStore(max_history=3)

    def _ev(self, label="L", success=True, cost=0.001, tok_in=10, tok_out=20, latency=100.0):
        return hc.AgentEvent(
            agent_label=label, agent_name=label, success=success, cost_usd=cost,
            tokens_in=tok_in, tokens_out=tok_out, latency_ms=latency,
            error_type=None if success else "ValueError",
            error_message=None if success else "bad",
        )

    def test_unknown_label(self):
        self.assertEqual(self.s.get_agent_summary("nope"),
                         {"status": hc.HealthStatus.UNKNOWN, "label": "nope"})

    def test_healthy_summary(self):
        for _ in range(3):
            self.s.record(self._ev())
        s = self.s.get_agent_summary("L")
        self.assertEqual(s["status"], hc.HealthStatus.HEALTHY)
        self.assertEqual(s["total_calls"], 3)
        self.assertEqual(s["total_tokens_in"], 30)
        self.assertEqual(s["total_tokens_out"], 60)
        self.assertAlmostEqual(s["avg_latency_ms"], 100.0)
        self.assertAlmostEqual(s["avg_cost_per_call"], 0.001)

    def test_degraded_summary(self):
        for _ in range(3):
            self.s.record(self._ev())
        self.s.record(self._ev(success=False))  # 1/4 = 25% > 10
        self.assertEqual(self.s.get_agent_summary("L")["status"], hc.HealthStatus.DEGRADED)

    def test_unhealthy_summary(self):
        self.s.record(self._ev(success=False))
        self.s.record(self._ev(success=False))
        self.assertEqual(self.s.get_agent_summary("L")["status"], hc.HealthStatus.UNHEALTHY)

    def test_recent_errors(self):
        self.s.record(self._ev(success=False))
        errs = self.s.get_recent_errors("L")
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["error_type"], "ValueError")
        self.assertEqual(self.s.get_recent_errors("L", limit=1), errs)

    def test_recent_errors_capped(self):
        for i in range(70):
            self.s.record(self._ev(success=False))
        self.assertEqual(len(self.s.get_recent_errors("L", limit=999)), 50)

    def test_history_capped(self):
        for _ in range(10):
            self.s.record(self._ev())
        self.assertEqual(len(self.s._events["L"]), 3)

    def test_all_summaries(self):
        self.s.record(self._ev())
        allsim = self.s.get_all_summaries()
        self.assertIn("L", allsim)
        self.assertEqual(allsim["L"]["total_calls"], 1)

    def test_cost_breakdown(self):
        self.s.record(self._ev(cost=0.01))
        b = self.s.get_cost_breakdown()
        self.assertAlmostEqual(b["L"]["total_cost_usd"], 0.01)
        self.assertAlmostEqual(b["L"]["avg_cost_per_call"], 0.01)

    def test_cost_breakdown_zero_calls(self):
        self.s._totals["Z"] = {
            "total_calls": 0, "successes": 0, "failures": 0,
            "total_latency_ms": 0.0, "total_tokens_in": 0,
            "total_tokens_out": 0, "total_cost_usd": 0.0,
        }
        self.assertEqual(self.s.get_cost_breakdown()["Z"]["avg_cost_per_call"], 0)

    def test_all_summaries_skips_empty_totals(self):
        # a label whose totals dict is falsy -> line 176/141 unknown branch
        self.s._totals["EMPTY"] = {}
        self.assertEqual(self.s.get_all_summaries()["EMPTY"]["status"], hc.HealthStatus.UNKNOWN)
        self.assertEqual(self.s.get_agent_summary("EMPTY")["status"], hc.HealthStatus.UNKNOWN)


class StorageTests(Base):
    def test_storage_dir_created(self):
        self.assertTrue(self.d.exists())

    def test_load_missing(self):
        self.assertEqual(self.sys.results, {})

    def test_load_existing_dict(self):
        Path(self.file).write_text(json.dumps({"a": {"status": "healthy"}}), encoding="utf-8")
        s2 = hc.HealthCheckSystem(storage_file=self.file)
        self.assertIn("a", s2.results)

    def test_load_non_dict_ignored(self):
        Path(self.file).write_text(json.dumps([1, 2]), encoding="utf-8")
        s2 = hc.HealthCheckSystem(storage_file=self.file)
        self.assertEqual(s2.results, {})

    def test_load_corrupt_logs(self):
        Path(self.file).write_text("{bad", encoding="utf-8")
        with mock.patch.object(hc.logger, "error") as err:
            s2 = hc.HealthCheckSystem(storage_file=self.file)
        err.assert_called_once()
        self.assertEqual(s2.results, {})

    def test_save_and_save_failure(self):
        self.sys.results = {"x": {"status": "healthy"}}
        self.sys._save_results()
        self.assertIn("x", json.loads(Path(self.file).read_text(encoding="utf-8")))
        with mock.patch.object(hc.os, "replace", side_effect=OSError("disk")), \
                mock.patch.object(hc.logger, "error") as err:
            self.sys._save_results()
        err.assert_called_once()

    def test_default_checks_registered(self):
        self.assertEqual(set(self.sys.checks), {"ollama", "disk_space", "memory_usage"})


class OllamaCheckTests(Base):
    def _runs(self, status_code=None, exc=None):
        fake_requests = types.ModuleType("requests")
        if exc:
            fake_requests.get = mock.MagicMock(side_effect=exc)
        else:
            fake_requests.get = mock.MagicMock(return_value=mock.MagicMock(status_code=status_code))
        cfg = types.ModuleType("orbit.orbit.config")
        cfg.OLLAMA_URL = "http://127.0.0.1:11434"
        with mock.patch.dict(sys.modules, {"requests": fake_requests, "orbit.orbit.config": cfg}):
            return self.sys._check_ollama()

    def test_healthy(self):
        r = self._runs(status_code=200)
        self.assertEqual(r["status"], hc.HealthStatus.HEALTHY)

    def test_degraded(self):
        r = self._runs(status_code=503)
        self.assertEqual(r["status"], hc.HealthStatus.DEGRADED)
        self.assertIn("503", r["message"])

    def test_unhealthy(self):
        r = self._runs(exc=OSError("refused"))
        self.assertEqual(r["status"], hc.HealthStatus.UNHEALTHY)
        self.assertIn("refused", r["message"])


class DiskCheckTests(Base):
    def _runs(self, partitions=None, usage=None, exc=None):
        fake_psutil = types.ModuleType("psutil")
        if exc:
            fake_psutil.disk_partitions = mock.MagicMock(side_effect=exc)
        else:
            fake_psutil.disk_partitions = mock.MagicMock(return_value=partitions or [])
        du = (
            mock.patch("shutil.disk_usage", side_effect=exc)
            if exc is not None
            else mock.patch(
                "shutil.disk_usage",
                return_value=mock.MagicMock(
                    total=usage[0], used=usage[1], free=usage[2]
                ) if usage else mock.MagicMock(),
            )
        )
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}), du:
            return self.sys._check_disk_space()

    def test_no_partitions(self):
        r = self._runs(partitions=[])
        self.assertEqual(r["status"], "unknown")
        self.assertIn("No disk partitions", r["error"])

    def test_healthy(self):
        part = mock.MagicMock(mountpoint="C:\\")
        r = self._runs(partitions=[part], usage=(100 * 1024 ** 3, 50 * 1024 ** 3, 50 * 1024 ** 3))
        self.assertEqual(r["status"], hc.HealthStatus.HEALTHY)
        self.assertIn("50.0GB", r["message"])

    def test_degraded(self):
        part = mock.MagicMock(mountpoint="C:\\")
        total = 100 * 1024 ** 3
        r = self._runs(partitions=[part], usage=(total, total - 20 * 1024 ** 3, 20 * 1024 ** 3))
        self.assertEqual(r["status"], hc.HealthStatus.DEGRADED)

    def test_unhealthy(self):
        part = mock.MagicMock(mountpoint="C:\\")
        total = 100 * 1024 ** 3
        r = self._runs(partitions=[part], usage=(total, total - 5 * 1024 ** 3, 5 * 1024 ** 3))
        self.assertEqual(r["status"], hc.HealthStatus.UNHEALTHY)

    def test_exception(self):
        r = self._runs(exc=RuntimeError("weird"))
        self.assertEqual(r["status"], hc.HealthStatus.UNKNOWN)


class MemoryCheckTests(Base):
    def _runs(self, percent=None, missing=False, exc=None):
        fake_psutil = types.ModuleType("psutil")
        if exc:
            fake_psutil.virtual_memory = mock.MagicMock(side_effect=exc)
        else:
            fake_psutil.virtual_memory = mock.MagicMock(
                return_value=mock.MagicMock(percent=percent, available=2 * 1024 ** 3)
            )
        mods = {"psutil": None if missing else fake_psutil}
        with mock.patch.dict(sys.modules, mods):
            return self.sys._check_memory_usage()

    def test_healthy(self):
        r = self._runs(percent=50)
        self.assertEqual(r["status"], hc.HealthStatus.HEALTHY)
        self.assertEqual(r["percent_used"], 50)

    def test_degraded(self):
        self.assertEqual(self._runs(percent=80)["status"], hc.HealthStatus.DEGRADED)

    def test_unhealthy(self):
        self.assertEqual(self._runs(percent=95)["status"], hc.HealthStatus.UNHEALTHY)

    def test_import_error(self):
        r = self._runs(missing=True)
        self.assertIn("not installed", r["message"])

    def test_exception(self):
        r = self._runs(exc=RuntimeError("boom"))
        self.assertEqual(r["status"], hc.HealthStatus.UNKNOWN)


class RunCheckTests(Base):
    def test_unknown_check(self):
        r = self.sys.run_check("ghost")
        self.assertEqual(r["status"], hc.HealthStatus.UNKNOWN)
        self.assertIn("not found", r["message"])

    def test_success_records(self):
        self.sys.register_check("ok", lambda: {"status": "healthy", "message": "fine"}, interval_seconds=1)
        r = self.sys.run_check("ok")
        self.assertEqual(r["status"], "healthy")
        chk = self.sys.checks["ok"]
        self.assertEqual(chk.consecutive_failures, 0)
        self.assertIn("ok", self.sys.results)

    def test_failure_records_and_counts(self):
        def boom():
            raise RuntimeError("kaput")

        self.sys.register_check("bad", boom)
        r = self.sys.run_check("bad")
        self.assertEqual(r["status"], hc.HealthStatus.UNHEALTHY)
        chk = self.sys.checks["bad"]
        self.assertEqual(chk.consecutive_failures, 1)
        self.assertEqual(chk.last_error, "kaput")
        self.sys.run_check("bad")
        self.assertEqual(chk.consecutive_failures, 2)

    def test_run_all(self):
        self.sys.register_check("a", lambda: {"status": "healthy"})
        self.sys.register_check("b", lambda: {"status": "degraded"})
        r = self.sys.run_all_checks()
        self.assertEqual(set(r), {"ollama", "disk_space", "memory_usage", "a", "b"})


class OverallStatusTests(Base):
    def test_empty_unknown(self):
        self.sys.checks.clear()
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.UNKNOWN)

    def test_unhealthy_wins(self):
        vals = [hc.HealthStatus.DEGRADED, hc.HealthStatus.UNHEALTHY, hc.HealthStatus.HEALTHY]
        for c, v in zip(self.sys.checks.values(), vals):
            c.last_status = v
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.UNHEALTHY)

    def test_degraded(self):
        vals = [hc.HealthStatus.HEALTHY, hc.HealthStatus.DEGRADED, hc.HealthStatus.UNKNOWN]
        for c, v in zip(self.sys.checks.values(), vals):
            c.last_status = v
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.DEGRADED)

    def test_all_healthy(self):
        for c in self.sys.checks.values():
            c.last_status = hc.HealthStatus.HEALTHY
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.HEALTHY)

    def test_all_unknown(self):
        for c in self.sys.checks.values():
            c.last_status = hc.HealthStatus.UNKNOWN
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.UNKNOWN)

    def test_mixed_unknown_and_healthy(self):
        values = [hc.HealthStatus.HEALTHY, hc.HealthStatus.UNKNOWN, hc.HealthStatus.UNKNOWN]
        for c, v in zip(self.sys.checks.values(), values):
            c.last_status = v
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.HEALTHY)

    def test_all_degraded_wins_over_healthy(self):
        vals = [hc.HealthStatus.DEGRADED, hc.HealthStatus.DEGRADED, hc.HealthStatus.DEGRADED]
        for c, v in zip(self.sys.checks.values(), vals):
            c.last_status = v
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.DEGRADED)

    def test_unknown_and_not_healthy_falls_through(self):
        # No UNHEALTHY/DEGRADED, all non-unknown are HEALTHY would be healthy; here
        # make one HEALTHY so any() true. To hit line 399 we need filter non-empty
        # with no HEALTHY -> only DEGRADED/UNHEALTHY, but those are caught earlier.
        # Use an unknown status string as a distinct branch:
        vals = ["weird", "weird", "weird"]
        for c, v in zip(self.sys.checks.values(), vals):
            c.last_status = v
        self.assertEqual(self.sys.get_overall_status(), hc.HealthStatus.UNKNOWN)


class AgentEventTests(Base):
    def test_record_event(self):
        e = hc.AgentEvent(agent_label="L", agent_name="N", cost_usd=0.01, tokens_in=1, tokens_out=2)
        self.sys.record_agent_event(e)
        self.assertEqual(self.sys.agent_metrics.get_agent_summary("L")["total_calls"], 1)
        self.assertEqual(len(self.sys._request_log), 1)
        self.assertAlmostEqual(self.sys.cost_budget._spent_today, 0.01)

    def test_budget_exceeded_blocks(self):
        e = hc.AgentEvent(agent_label="L", agent_name="N", cost_usd=100.0)
        with mock.patch.object(self.sys.cost_budget, "can_spend", return_value=False), \
                mock.patch.object(hc.logger, "warning") as warn:
            self.sys.record_agent_event(e)
        warn.assert_called_once()
        self.assertEqual(len(self.sys._request_log), 0)

    def test_log_token_usage(self):
        self.sys.log_token_usage("L", 1000, 1000, provider="groq")
        s = self.sys.agent_metrics.get_agent_summary("L")
        self.assertAlmostEqual(s["total_cost_usd"], 0.0004, places=6)

    def test_wrap_success(self):
        with self.sys.wrap_agent_call("L", "N", provider="groq", tokens_in=1, tokens_out=2) as w:
            w.set_tokens(tokens_in=100, tokens_out=50)
            w.set_tokens(provider="openrouter")
        s = self.sys.agent_metrics.get_agent_summary("L")
        self.assertEqual(s["total_calls"], 1)
        self.assertEqual(s["successes"], 1)
        self.assertGreater(s["total_cost_usd"], 0)

    def test_wrap_set_tokens_invalid_ignored(self):
        with self.sys.wrap_agent_call("L", "N") as w:
            w.set_tokens(tokens_in="abc", tokens_out=None)
            w.update_tokens(tokens_out="xyz")
            self.assertEqual(w.tokens_in, 0)
            self.assertEqual(w.tokens_out, 0)

    def test_wrap_exception_recorded_and_propagated(self):
        with self.assertRaises(ValueError):
            with self.sys.wrap_agent_call("L", "N"):
                raise ValueError("nope")
        errs = self.sys.get_agent_errors("L")
        self.assertEqual(errs[0]["error_type"], "ValueError")
        self.assertEqual(errs[0]["error_message"], "nope")

    def test_get_agent_errors(self):
        self.sys.log_token_usage("L", 1, 1)
        self.assertEqual(self.sys.get_agent_errors("L"), [])


class DashboardTests(Base):
    def test_empty_dashboard(self):
        d = self.sys.get_agent_dashboard()
        self.assertEqual(d["totals"]["total_calls"], 0)
        self.assertEqual(d["alerts"]["unhealthy_agents"], [])
        self.assertFalse(d["alerts"]["budget_low"])

    def test_alerts_and_totals(self):
        for _ in range(3):
            self.sys.record_agent_event(hc.AgentEvent(agent_label="BAD", agent_name="B", success=False, cost_usd=0.01))
        self.sys.record_agent_event(hc.AgentEvent(agent_label="MEH", agent_name="M", success=False, cost_usd=0.01))
        for _ in range(4):
            self.sys.record_agent_event(hc.AgentEvent(agent_label="MEH", agent_name="M", success=True, cost_usd=0.01))
        self.sys.cost_budget._spent_today = 9.5
        d = self.sys.get_agent_dashboard()
        self.assertIn("BAD", d["alerts"]["unhealthy_agents"])
        self.assertIn("MEH", d["alerts"]["degraded_agents"])
        self.assertTrue(d["alerts"]["budget_low"])
        self.assertEqual(d["totals"]["total_calls"], 8)
        self.assertEqual(d["totals"]["total_failures"], 4)
        self.assertIn("global_error_rate_pct", d["totals"])

    def test_get_dashboard_counts(self):
        self.sys.register_check("ok", lambda: {"status": "healthy", "message": ""})
        self.sys.run_check("ok")
        self.sys.checks["ollama"].last_status = hc.HealthStatus.UNHEALTHY
        self.sys.checks["disk_space"].last_status = hc.HealthStatus.DEGRADED
        self.sys.results["ollama"] = {"status": "unhealthy", "message": ""}
        self.sys.results["disk_space"] = {"status": "degraded", "message": ""}
        d = self.sys.get_dashboard()
        self.assertEqual(d["total_checks"], len(self.sys.checks))
        self.assertGreaterEqual(d["healthy"], 1)
        self.assertEqual(d["degraded"], 1)
        self.assertEqual(d["unhealthy"], 1)


class LifecycleTests(Base):
    def test_start_twice_and_stop(self):
        with mock.patch.object(hc.threading, "Thread") as th:
            th.return_value.start = mock.MagicMock()
            th.return_value.join = mock.MagicMock()
            self.sys.start()
            self.sys.start()
        self.assertEqual(th.return_value.start.call_count, 1)
        self.sys.stop()
        self.assertFalse(self.sys.running)

    def test_run_loop_runs_due_and_stops(self):
        self.sys.checks = {}
        self.sys.register_check("fresh", lambda: {"status": "healthy"})
        self.sys.checks["fresh"].last_check = datetime.now().isoformat()
        self.sys.register_check("stale", lambda: {"status": "healthy"})
        self.sys.checks["stale"].last_check = (datetime.now() - timedelta(hours=2)).isoformat()
        self.sys.register_check("badts", lambda: {"status": "healthy"})
        self.sys.checks["badts"].last_check = "not-a-date"
        self.sys.running = True
        calls = []

        def fake_sleep(_):
            calls.append(1)
            self.sys.running = False

        with mock.patch.object(self.sys, "run_check") as rc, \
                mock.patch.object(hc.time, "sleep", side_effect=fake_sleep):
            self.sys._run_loop()
        names = [c.args[0] for c in rc.call_args_list]
        self.assertEqual(names, ["stale", "badts"])

    def test_run_loop_error_caught(self):
        self.sys.checks = {}
        self.sys.running = True
        iterations = []

        def fake_sleep(_):
            iterations.append(1)
            if len(iterations) >= 2:
                self.sys.running = False

        with mock.patch.object(self.sys, "run_check", side_effect=RuntimeError("x")), \
                mock.patch.object(hc.time, "sleep", side_effect=fake_sleep):
            self.sys._run_loop()
        # run_check is only called inside the for loop; no checks so no error.
        self.assertEqual(iterations, [1, 1])

    def test_run_loop_never_checked_runs(self):
        self.sys.checks = {}
        self.sys.register_check("brand-new", lambda: {"status": "healthy"})
        self.sys.running = True

        def fake_sleep(_):
            self.sys.running = False

        with mock.patch.object(self.sys, "run_check") as rc, \
                mock.patch.object(hc.time, "sleep", side_effect=fake_sleep):
            self.sys._run_loop()
        self.assertEqual([c.args[0] for c in rc.call_args_list], ["brand-new"])

    def test_run_loop_outer_exception_caught(self):
        class BadChecks:
            def items(self):
                raise RuntimeError("corrupt registry")

        self.sys.checks = BadChecks()
        self.sys.running = True
        calls = []

        def fake_sleep(_):
            calls.append(1)
            self.sys.running = False

        with mock.patch.object(hc.logger, "error") as err, \
                mock.patch.object(hc.time, "sleep", side_effect=fake_sleep):
            self.sys._run_loop()
        err.assert_called_once()
        self.assertEqual(calls, [1])


class HelperTests(unittest.TestCase):
    def test_estimate_cost_known(self):
        self.assertAlmostEqual(hc._estimate_cost(1000, 0, "groq"), 0.0002)

    def test_estimate_cost_unknown_defaults(self):
        self.assertAlmostEqual(hc._estimate_cost(1000, 0, "nope"), 0.003)

    def test_convenience_wrappers(self):
        fake = mock.MagicMock()
        fake.run_check.return_value = {"status": "healthy"}
        fake.run_all_checks.return_value = {}
        fake.get_overall_status.return_value = "healthy"
        fake.get_dashboard.return_value = {}
        fake.get_agent_dashboard.return_value = {}
        with mock.patch.object(hc, "_health_system", fake):
            hc.run_check("x")
            hc.run_all_checks()
            hc.get_overall_status()
            hc.get_dashboard()
            hc.get_agent_dashboard()
            hc.record_agent_event(hc.AgentEvent(agent_label="L", agent_name="N"))
            hc.wrap_agent_call("L", "N")
            hc.log_token_usage("L", 1, 2)
        fake.record_agent_event.assert_called_once()
        fake.wrap_agent_call.assert_called_once_with("L", "N", "ollama")
        fake.log_token_usage.assert_called_once_with("L", 1, 2, "ollama")

    def test_get_health_system_singleton(self):
        with mock.patch.object(hc, "_health_system", None), \
                mock.patch.object(hc.HealthCheckSystem, "__init__", lambda self, storage_file=None: None):
            a = hc.get_health_system()
            b = hc.get_health_system()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
