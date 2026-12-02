"""Deep tests for orbit/orbit/core/performance_metrics.py (Loop 62/2)."""

import unittest
from datetime import datetime, timedelta
from unittest import mock

from orbit.orbit.core import performance_metrics as pm


class MetricTypeTests(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(pm.MetricType.COUNTER, "counter")
        self.assertEqual(pm.MetricType.GAUGE, "gauge")
        self.assertEqual(pm.MetricType.HISTOGRAM, "histogram")


class RecordTaskTests(unittest.TestCase):
    def setUp(self):
        self.m = pm.PerformanceMetrics()

    def test_success_updates_agent_and_task(self):
        with mock.patch.object(pm.logger, "debug") as dbg:
            self.m.record_task("a1", "chat", True, 100, tokens_used=10, cost_usd=0.5)
        agent = self.m.agent_metrics["a1"]
        self.assertEqual(agent["tasks_completed"], 1)
        self.assertEqual(agent["tasks_failed"], 0)
        self.assertEqual(agent["avg_response_time_ms"], 100)
        self.assertEqual(agent["success_rate"], 1.0)
        self.assertEqual(agent["tokens_used"], 10)
        self.assertEqual(agent["cost_usd"], 0.5)
        task = self.m.task_metrics["chat"]
        self.assertEqual(task["count"], 1)
        self.assertEqual(task["success"], 1)
        self.assertEqual(task["avg_time_ms"], 100)
        self.assertEqual(self.m.metrics["task_history"][0]["metadata"], {})
        dbg.assert_called_once()

    def test_failure_updates_task_failed(self):
        self.m.record_task("a1", "chat", False, 50, metadata={"err": "x"})
        agent = self.m.agent_metrics["a1"]
        self.assertEqual(agent["tasks_failed"], 1)
        self.assertEqual(agent["success_rate"], 0.0)
        task = self.m.task_metrics["chat"]
        self.assertEqual(task["failed"], 1)
        self.assertEqual(self.m.metrics["task_history"][0]["metadata"], {"err": "x"})

    def test_mixed_rate(self):
        self.m.record_task("a1", "chat", True, 10)
        self.m.record_task("a1", "chat", False, 30)
        agent = self.m.agent_metrics["a1"]
        self.assertEqual(agent["success_rate"], 0.5)
        self.assertEqual(agent["avg_response_time_ms"], 20)

    def test_history_limit_trims(self):
        self.m.history_limit = 2
        for _ in range(3):
            self.m.record_task("a1", "chat", True, 1)
        self.assertEqual(len(self.m.metrics["task_history"]), 2)


class SimpleMetricTests(unittest.TestCase):
    def setUp(self):
        self.m = pm.PerformanceMetrics()

    def test_counter(self):
        self.m.increment_counter("c")
        self.m.increment_counter("c", 5)
        self.assertEqual(self.m.counters["c"], 6)

    def test_gauge(self):
        self.m.set_gauge("g", 1.5)
        self.assertEqual(self.m.gauges["g"], 1.5)

    def test_histogram_and_trim(self):
        self.m.history_limit = 2
        for value in (1.0, 2.0, 3.0):
            self.m.record_histogram("h", value)
        self.assertEqual(self.m.histograms["h"], [2.0, 3.0])


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.m = pm.PerformanceMetrics()

    def test_agent_stats_missing(self):
        self.assertIsNone(self.m.get_agent_stats("nope"))

    def test_agent_stats_found(self):
        self.m.record_task("a1", "chat", True, 40, tokens_used=3, cost_usd=0.1)
        stats = self.m.get_agent_stats("a1")
        self.assertEqual(stats["agent_id"], "a1")
        self.assertEqual(stats["tasks_completed"], 1)
        self.assertEqual(stats["total_tokens_used"], 3)
        self.assertEqual(stats["total_cost_usd"], 0.1)

    def test_task_stats_missing(self):
        self.assertIsNone(self.m.get_task_stats("nope"))

    def test_task_stats_found(self):
        self.m.record_task("a1", "chat", True, 20)
        stats = self.m.get_task_stats("chat")
        self.assertEqual(stats["total_count"], 1)
        self.assertEqual(stats["success_count"], 1)
        self.assertEqual(stats["success_rate"], 1.0)
        self.assertEqual(stats["avg_time_ms"], 20)

    def test_task_stats_zero_count_injected(self):
        self.m.task_metrics["ghost"] = {
            "count": 0, "success": 0, "failed": 0, "avg_time_ms": 0.0, "total_time_ms": 0,
        }
        stats = self.m.get_task_stats("ghost")
        self.assertEqual(stats["success_rate"], 0)

    def test_overall_empty(self):
        stats = self.m.get_overall_stats()
        self.assertEqual(stats["total_tasks"], 0)
        self.assertEqual(stats["overall_success_rate"], 0)
        self.assertEqual(stats["active_agents"], 0)
        self.assertEqual(stats["task_types"], 0)
        self.assertIn("uptime_seconds", stats)

    def test_overall_populated(self):
        self.m.record_task("a1", "chat", True, 10, tokens_used=5, cost_usd=0.2)
        self.m.record_task("a2", "plan", False, 20, tokens_used=7, cost_usd=0.3)
        stats = self.m.get_overall_stats()
        self.assertEqual(stats["total_tasks"], 2)
        self.assertEqual(stats["total_completed"], 1)
        self.assertEqual(stats["total_failed"], 1)
        self.assertEqual(stats["overall_success_rate"], 0.5)
        self.assertEqual(stats["total_tokens_used"], 12)
        self.assertAlmostEqual(stats["total_cost_usd"], 0.5)
        self.assertEqual(stats["active_agents"], 2)
        self.assertEqual(stats["task_types"], 2)

    def test_cost_breakdown(self):
        self.m.record_task("a1", "chat", True, 1, cost_usd=0.25)
        self.m.record_task("a2", "chat", True, 1, cost_usd=0.75)
        breakdown = self.m.get_cost_breakdown()
        self.assertAlmostEqual(breakdown["total"], 1.0)
        self.assertAlmostEqual(breakdown["by_agent"]["a1"], 0.25)


class LeaderboardTests(unittest.TestCase):
    def setUp(self):
        self.m = pm.PerformanceMetrics()
        self.m.record_task("fast", "chat", True, 10, cost_usd=1.0)
        self.m.record_task("slow", "chat", False, 100, cost_usd=0.1)
        self.m.record_task("mid", "chat", True, 50, cost_usd=0.5)
        self.m.record_task("mid", "chat", False, 50, cost_usd=0.5)

    def test_success_rate_sorted(self):
        rows = self.m.get_leaderboard()
        self.assertEqual([r["agent_id"] for r in rows], ["fast", "mid", "slow"])

    def test_speed_sorted(self):
        rows = self.m.get_leaderboard(metric="speed")
        self.assertEqual([r["agent_id"] for r in rows], ["fast", "mid", "slow"])

    def test_efficiency_sorted(self):
        rows = self.m.get_leaderboard(metric="efficiency")
        self.assertEqual([r["agent_id"] for r in rows], ["slow", "fast", "mid"])

    def test_unknown_metric_keeps_order(self):
        rows = self.m.get_leaderboard(metric="unknown")
        self.assertEqual(len(rows), 3)

    def test_limit(self):
        self.assertEqual(len(self.m.get_leaderboard(limit=1)), 1)

    def test_skips_agents_without_tasks(self):
        self.m.agent_metrics["idle"]
        rows = self.m.get_leaderboard()
        self.assertNotIn("idle", [r["agent_id"] for r in rows])


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.m = pm.PerformanceMetrics()

    def test_recent_activity_skips_bad_timestamps(self):
        self.m.record_task("a1", "chat", True, 1)
        self.m.metrics["task_history"].append({"timestamp": "not-a-date"})
        self.assertEqual(len(self.m.get_recent_activity()), 1)

    def test_recent_activity_window_filters_old(self):
        self.m.record_task("a1", "chat", True, 1)
        self.m.metrics["task_history"].append({
            "timestamp": (datetime.now() - timedelta(minutes=120)).isoformat(),
        })
        self.assertEqual(len(self.m.get_recent_activity(minutes=30)), 1)

    def test_recent_activity_caps_50(self):
        for _ in range(60):
            self.m.record_task("a1", "chat", True, 1)
        self.assertEqual(len(self.m.get_recent_activity()), 50)

    def test_hourly_stats_buckets(self):
        self.m.record_task("a1", "chat", True, 1)
        self.m.record_task("a1", "chat", False, 1)
        self.m.metrics["task_history"].append({"timestamp": "junk"})
        hourly = self.m.get_hourly_stats()
        self.assertEqual(len(hourly), 1)
        bucket = next(iter(hourly.values()))
        self.assertEqual(bucket, {"tasks": 2, "success": 1, "failed": 1})

    def test_hourly_stats_excludes_old(self):
        self.m.metrics["task_history"].append({
            "timestamp": (datetime.now() - timedelta(hours=48)).isoformat(),
            "success": True,
        })
        self.assertEqual(self.m.get_hourly_stats(hours=1), {})


class ResetTests(unittest.TestCase):
    def test_reset_clears_all(self):
        m = pm.PerformanceMetrics()
        m.record_task("a1", "chat", True, 1)
        m.increment_counter("c")
        m.set_gauge("g", 1.0)
        m.record_histogram("h", 1.0)
        with mock.patch.object(pm.logger, "info") as info:
            m.reset_metrics()
        self.assertEqual(m.metrics, {})
        self.assertEqual(m.counters, {})
        self.assertEqual(m.gauges, {})
        self.assertEqual(m.histograms, {})
        self.assertEqual(m.agent_metrics, {})
        self.assertEqual(m.task_metrics, {})
        info.assert_called_once_with("Metrics reset")


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(pm, "_perf_metrics", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_singleton(self):
        first = pm.get_performance_metrics()
        second = pm.get_performance_metrics()
        self.assertIs(first, second)

    def test_record_and_query_helpers(self):
        pm.record_task("a1", "chat", True, 30, tokens_used=1, cost_usd=0.1)
        stats = pm.get_agent_stats("a1")
        self.assertEqual(stats["tasks_completed"], 1)
        overall = pm.get_overall_stats()
        self.assertEqual(overall["total_tasks"], 1)
        rows = pm.get_leaderboard()
        self.assertEqual(rows[0]["agent_id"], "a1")
        self.assertAlmostEqual(pm.get_cost_breakdown()["total"], 0.1)

    def test_get_agent_stats_unknown(self):
        self.assertIsNone(pm.get_agent_stats("nobody"))


if __name__ == "__main__":
    unittest.main()
