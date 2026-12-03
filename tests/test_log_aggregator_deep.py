"""Deep tests for orbit/orbit/core/log_aggregator.py (Loop 64/6)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import log_aggregator as la


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "logs.json"
        self.agg = la.LogAggregator(storage_file=str(self.storage))


class InitTests(Base):
    def test_default_state(self):
        self.assertEqual(self.agg.logs, [])
        self.assertEqual(self.agg.sources, {})
        self.assertEqual(self.agg.max_logs, 10000)
        self.assertEqual(self.agg.retention_days, 30)
        self.assertEqual(len(self.agg.patterns), 4)
        self.assertIn("error_rate", self.agg.patterns)

    def test_uses_data_dir_when_no_storage_file(self):
        with mock.patch.object(la, "data_dir", return_value=self.dir):
            agg = la.LogAggregator()
        self.assertEqual(Path(agg.storage_file), self.dir / "logs.json")

    def test_load_existing_data(self):
        self.storage.write_text(
            json.dumps(
                {
                    "logs": [{"id": 1, "level": "INFO", "message": "x", "source": "s", "timestamp": "2026"}],
                    "sources": {"s": {"count": 1, "last_seen": "2026"}},
                }
            ),
            encoding="utf-8",
        )
        agg = la.LogAggregator(storage_file=str(self.storage))
        self.assertEqual(len(agg.logs), 1)
        self.assertEqual(agg.sources["s"]["count"], 1)
        self.assertEqual(agg._next_id, 2)

    def test_load_corrupt_logged(self):
        self.storage.write_text("{bad", encoding="utf-8")
        agg = la.LogAggregator(storage_file=str(self.storage))
        self.assertEqual(agg.logs, [])

    def test_save_failure_logged(self):
        self.agg.add_info("hello")
        with mock.patch.object(la.os, "replace", side_effect=OSError("disk")):
            self.agg._save_data()

    def test_ensure_storage_dir_creates_parent(self):
        nested = self.dir / "nested"
        la.LogAggregator(storage_file=str(nested / "logs.json"))
        self.assertTrue(nested.exists())


class AddLogTests(Base):
    def test_add_log_fields_and_source_tracking(self):
        self.agg.add_log("info", "hello", source="app", module="m", details={"k": 1})
        entry = self.agg.logs[0]
        self.assertEqual(entry["id"], 1)
        self.assertEqual(entry["level"], "INFO")
        self.assertEqual(entry["source"], "app")
        self.assertEqual(entry["module"], "m")
        self.assertEqual(entry["details"], {"k": 1})
        self.assertIn("T", entry["timestamp"])
        self.agg.add_log("ERROR", "again", source="app")
        self.assertEqual(self.agg.sources["app"]["count"], 2)
        self.assertEqual(self.agg.logs[1]["details"], {})

    def test_next_id_increments(self):
        self.agg.add_log("INFO", "a")
        self.agg.add_log("INFO", "b")
        self.assertEqual([x["id"] for x in self.agg.logs], [1, 2])

    def test_trim_to_max_logs(self):
        self.agg.max_logs = 3
        for i in range(5):
            self.agg.add_log("INFO", f"m{i}")
        self.assertEqual(len(self.agg.logs), 3)
        self.assertEqual(self.agg.logs[0]["message"], "m2")

    def test_level_helpers(self):
        self.agg.add_debug("d")
        self.agg.add_info("i")
        self.agg.add_warning("w")
        self.agg.add_error("e")
        self.agg.add_critical("c")
        levels = [log["level"] for log in self.agg.logs]
        self.assertEqual(levels, ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])

    def test_helper_passes_kwargs(self):
        self.agg.add_info("m", source="s", module="mod", details={"a": 1})
        entry = self.agg.logs[0]
        self.assertEqual(entry["source"], "s")
        self.assertEqual(entry["module"], "mod")
        self.assertEqual(entry["details"], {"a": 1})

    def test_check_patterns_matching_message(self):
        with mock.patch.object(la.logger, "info") as info:
            self.agg.add_log("ERROR", "something failed badly")
        info.assert_called_once()
        self.assertIn("Pattern detected", info.call_args[0][0])

    def test_check_patterns_missing_message(self):
        with mock.patch.object(la.logger, "info") as info:
            self.agg._check_patterns({})
        info.assert_not_called()


class SearchTests(Base):
    def setUp(self):
        super().setUp()
        self.agg.add_info("alpha message", source="app")
        self.agg.add_error("beta error", source="web")
        self.agg.add_warning("gamma timeout", source="app")

    def test_query_matches_message_and_source(self):
        self.assertEqual(len(self.agg.search_logs("alpha")), 1)
        self.assertEqual(len(self.agg.search_logs("web")), 1)
        self.assertEqual(len(self.agg.search_logs("APP")), 2)

    def test_level_and_source_filters(self):
        self.assertEqual(len(self.agg.search_logs("", level="error")), 1)
        self.assertEqual(len(self.agg.search_logs("", source="app")), 2)

    def test_time_filters(self):
        self.agg.logs[0]["timestamp"] = "2026-01-01T00:00:00"
        self.agg.logs[1]["timestamp"] = "2026-01-02T00:00:00"
        self.agg.logs[2]["timestamp"] = "2026-01-03T00:00:00"
        self.assertEqual(len(self.agg.search_logs("", start_time="2026-01-02")), 2)
        self.assertEqual(len(self.agg.search_logs("", end_time="2026-01-02T23:59:59")), 2)

    def test_limit_applied(self):
        self.assertEqual(len(self.agg.search_logs("", limit=2)), 2)

    def test_get_logs_by_level_and_source(self):
        self.assertEqual(len(self.agg.get_logs_by_level("error")), 1)
        self.assertEqual(len(self.agg.get_logs_by_source("app")), 2)
        self.assertEqual(len(self.agg.get_logs_by_level("error", limit=1)), 1)

    def test_get_recent_logs(self):
        self.assertEqual(len(self.agg.get_recent_logs(minutes=60)), 3)
        old = (datetime.now() - timedelta(days=5)).isoformat()
        self.agg.logs[0]["timestamp"] = old
        self.assertEqual(len(self.agg.get_recent_logs(minutes=60)), 2)


class StatisticsTests(Base):
    def test_statistics_counts(self):
        self.agg.add_info("a", source="app")
        self.agg.add_error("b", source="app")
        self.agg.add_warning("c", source="web")
        stats = self.agg.get_statistics()
        self.assertEqual(stats["total_logs"], 3)
        self.assertEqual(stats["by_level"]["INFO"], 1)
        self.assertEqual(stats["by_source"]["app"], 2)
        self.assertEqual(set(stats["sources"]), {"app", "web"})
        self.assertEqual(len(stats["patterns"]), 4)

    def test_statistics_empty(self):
        stats = self.agg.get_statistics()
        self.assertEqual(stats["total_logs"], 0)
        self.assertEqual(stats["by_level"], {})


class PatternTests(Base):
    def test_add_pattern(self):
        self.agg.add_pattern("custom", r"custom-\d+")
        self.assertIn("custom", self.agg.patterns)

    def test_get_pattern_matches_unknown(self):
        self.assertEqual(self.agg.get_pattern_matches("ghost"), [])

    def test_get_pattern_matches_recent_and_cutoff(self):
        self.agg.add_pattern("custom", r"boom")
        self.agg.add_info("boom happened")
        self.agg.add_info("nothing here")
        old = (datetime.now() - timedelta(hours=48)).isoformat()
        self.agg.logs[1]["timestamp"] = old
        matches = self.agg.get_pattern_matches("custom", hours=24)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["message"], "boom happened")

    def test_default_error_rate_pattern_matches(self):
        self.agg.add_error("connection failed")
        matches = self.agg.get_pattern_matches("error_rate")
        self.assertEqual(len(matches), 1)


class CleanupExportTests(Base):
    def test_cleanup_old_logs(self):
        self.agg.add_info("recent")
        self.agg.add_info("old")
        old = (datetime.now() - timedelta(days=60)).isoformat()
        self.agg.logs[1]["timestamp"] = old
        with mock.patch.object(self.agg, "_save_data") as save:
            self.agg.cleanup_old_logs()
        self.assertEqual([log["message"] for log in self.agg.logs], ["recent"])
        save.assert_called_once()

    def test_export_json(self):
        self.agg.add_info("hello")
        out = self.dir / "out.json"
        self.agg.export_logs(str(out), format="json")
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data[0]["message"], "hello")

    def test_export_csv(self):
        self.agg.add_info("hello", source="app")
        out = self.dir / "out.csv"
        self.agg.export_logs(str(out), format="csv")
        text = out.read_text(encoding="utf-8")
        self.assertIn("timestamp,level,source,message", text)
        self.assertIn("hello", text)

    def test_export_unsupported_format(self):
        with mock.patch.object(la.logger, "error") as error:
            self.agg.export_logs(str(self.dir / "x.xml"), format="xml")
        error.assert_called_once()
        self.assertFalse((self.dir / "x.xml").exists())

    def test_export_failure_logged(self):
        self.agg.add_info("hello")
        with mock.patch.object(la.os, "replace", side_effect=OSError("disk")):
            self.agg.export_logs(str(self.dir / "out.json"), format="json")


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = la._log_aggregator
        la._log_aggregator = None
        self.addCleanup(setattr, la, "_log_aggregator", self._saved)

    def test_creates_once(self):
        sentinel = object()
        with mock.patch.object(la, "LogAggregator", return_value=sentinel):
            self.assertIs(la.get_log_aggregator(), sentinel)
            self.assertIs(la.get_log_aggregator(), sentinel)

    def test_inner_double_check(self):
        sentinel = object()
        with mock.patch.object(la, "LogAggregator", return_value=sentinel):
            self.assertIs(la.get_log_aggregator(), sentinel)
        self.assertIs(la._log_aggregator, sentinel)

    def test_module_wrappers(self):
        fake = mock.MagicMock()
        with mock.patch.object(la, "get_log_aggregator", return_value=fake):
            la.add_log("INFO", "m", "s", "mod", {"a": 1})
            la.add_info("i", "s")
            la.add_error("e", "s")
            la.search_logs("q", limit=5)
            la.get_statistics()
        fake.add_log.assert_called_once_with("INFO", "m", "s", "mod", {"a": 1})
        fake.add_info.assert_called_once_with("i", "s")
        fake.add_error.assert_called_once_with("e", "s")
        fake.search_logs.assert_called_once_with("q", limit=5)
        fake.get_statistics.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
