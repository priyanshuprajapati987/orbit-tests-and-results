"""Deep tests for orbit/orbit/core/smart_file_watcher.py (Loop 77/5)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import smart_file_watcher as sfw


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "meta" / "watcher.json"
        self.workspace = self.dir / "work"
        self.workspace.mkdir()
        self.addCleanup(mock.patch.stopall)

    def make(self, **kwargs):
        return sfw.SmartFileWatcher(storage_file=str(self.storage), **kwargs)

    def patched_validate(self, allowed=True, reason=""):
        return mock.patch(
            "orbit.orbit.core._security_utils.validate_path",
            return_value=(allowed, reason),
        )


class DataModelTests(unittest.TestCase):
    def test_watch_config_defaults(self):
        c = sfw.WatchConfig(watch_id="w", path="/x")
        self.assertTrue(c.recursive)
        self.assertEqual(c.patterns, ["*"])
        self.assertEqual(c.debounce_ms, 500)
        self.assertTrue(c.active)

    def test_file_event_defaults(self):
        e = sfw.FileEvent(event_id="e", watch_id="w", event_type="created", file_path="/f")
        self.assertEqual(e.old_hash, "")
        self.assertGreater(e.timestamp, 0)


class InitLoadTests(Base):
    def test_empty_when_no_storage(self):
        watcher = self.make()
        self.assertEqual(watcher._watch_configs, {})
        self.assertEqual(watcher._events, [])

    def test_loads_watchers_hashes_events(self):
        self.storage.parent.mkdir(parents=True)
        payload = {
            "watchers": {"w1": {"watch_id": "w1", "path": str(self.workspace), "unknown": 1}},
            "file_hashes": {"w1": {"/f": "hash|1|2"}},
            "events": [
                {
                    "event_id": str(i),
                    "watch_id": "w1",
                    "event_type": "created",
                    "file_path": "/f",
                    "old_hash": "",
                    "new_hash": "h",
                    "timestamp": 1000.0 + i,
                }
                for i in range(250)
            ],
        }
        self.storage.write_text(json.dumps(payload), encoding="utf-8")
        watcher = self.make()
        self.assertEqual(watcher._watch_configs["w1"].path, str(self.workspace))
        self.assertEqual(watcher._file_hashes["w1"], {"/f": "hash|1|2"})
        self.assertEqual(len(watcher._events), 200)
        self.assertEqual(watcher._events[-1].event_id, "249")

    def test_corrupt_storage_ignored(self):
        self.storage.parent.mkdir(parents=True)
        self.storage.write_text("not json", encoding="utf-8")
        watcher = self.make()
        self.assertEqual(watcher._watch_configs, {})

    def test_save_failure_logged(self):
        watcher = self.make()
        watcher._storage_file = self.dir / "bad.json"
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(sfw.logger, "error") as log:
            watcher._save()
        log.assert_called_once()


class PatternTests(Base):
    def test_should_ignore(self):
        config = sfw.WatchConfig(watch_id="w", path="/x", ignore_patterns=[".git", "node_modules"])
        self.assertTrue(self.assert_helper(config, "/repo/.git/config"))
        self.assertFalse(self.assert_helper(config, "/repo/src/app.py"))

    def assert_helper(self, config, path):
        return self.make()._should_ignore(path, config)

    def test_matches_wildcard(self):
        self.assertTrue(self.make()._matches_patterns("a.txt", ["*"]))

    def test_matches_extension(self):
        w = self.make()
        self.assertTrue(w._matches_patterns("a.py", ["*.py"]))
        self.assertFalse(w._matches_patterns("a.js", ["*.py"]))

    def test_matches_exact_name(self):
        w = self.make()
        self.assertTrue(w._matches_patterns("Makefile", ["Makefile"]))
        self.assertFalse(w._matches_patterns("Otherfile", ["Makefile"]))


class WatchLifecycleTests(Base):
    def test_add_watch_creates_config_and_scans(self):
        target = self.workspace / "a.py"
        target.write_text("print(1)", encoding="utf-8")
        watcher = self.make()
        with self.patched_validate():
            config = watcher.add_watch(self.workspace, patterns=["*.py"])
        self.assertEqual(config.patterns, ["*.py"])
        self.assertIn(config.watch_id, watcher._watch_configs)
        self.assertEqual(len(watcher._events), 1)
        self.assertEqual(watcher._events[0].event_type, "created")
        self.assertTrue(self.storage.exists())

    def test_add_watch_rejected_path(self):
        watcher = self.make()
        with self.patched_validate(False, "outside sandbox"):
            with self.assertRaises(ValueError) as ctx:
                watcher.add_watch(self.workspace)
        self.assertIn("outside sandbox", str(ctx.exception))

    def test_add_watch_limit(self):
        watcher = self.make()
        watcher._watch_configs = {f"w{i}": None for i in range(50)}
        with self.patched_validate():
            with self.assertRaises(ValueError) as ctx:
                watcher.add_watch(self.workspace)
        self.assertIn("max 50", str(ctx.exception))

    def test_remove_watch(self):
        watcher = self.make()
        with self.patched_validate():
            config = watcher.add_watch(self.workspace)
        self.assertTrue(watcher.remove_watch(config.watch_id))
        self.assertNotIn(config.watch_id, watcher._watch_configs)
        self.assertFalse(watcher.remove_watch("missing"))

    def test_on_change_registers(self):
        watcher = self.make()
        cb = mock.Mock()
        watcher.on_change("w1", cb)
        self.assertEqual(watcher._callbacks["w1"], [cb])


class ScanTests(Base):
    def setUp(self):
        super().setUp()
        self.watcher = self.make()
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(self._cleanup_watcher)

    def _cleanup_watcher(self):
        self.watcher.stop()

    def test_unknown_watch_returns_empty(self):
        self.assertEqual(
            self.watcher._scan_watch("missing"),
            {"created": [], "modified": [], "deleted": []},
        )

    def test_inactive_watch_returns_empty(self):
        config = sfw.WatchConfig(watch_id="w1", path=str(self.workspace), active=False)
        self.watcher._watch_configs["w1"] = config
        self.assertEqual(
            self.watcher._scan_watch("w1"),
            {"created": [], "modified": [], "deleted": []},
        )

    def test_missing_path_returns_empty(self):
        config = sfw.WatchConfig(watch_id="w1", path=str(self.dir / "gone"))
        self.watcher._watch_configs["w1"] = config
        self.assertEqual(
            self.watcher._scan_watch("w1"),
            {"created": [], "modified": [], "deleted": []},
        )

    def test_single_file_watch(self):
        target = self.workspace / "solo.py"
        target.write_text("x = 1", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(
            watch_id="w1", path=str(target), patterns=["*.py"]
        )
        result = self.watcher._scan_watch("w1")
        self.assertEqual(result["created"], [str(target)])

    def test_single_file_not_matching(self):
        target = self.workspace / "solo.txt"
        target.write_text("x", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(
            watch_id="w1", path=str(target), patterns=["*.py"]
        )
        self.assertEqual(self.watcher._scan_watch("w1")["created"], [])

    def test_directory_recursive_and_ignore(self):
        (self.workspace / "src").mkdir()
        (self.workspace / "src" / "a.py").write_text("a", encoding="utf-8")
        (self.workspace / "__pycache__").mkdir()
        (self.workspace / "__pycache__" / "b.py").write_text("b", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(
            watch_id="w1", path=str(self.workspace), patterns=["*.py"], recursive=True
        )
        result = self.watcher._scan_watch("w1")
        self.assertEqual(len(result["created"]), 1)
        self.assertTrue(result["created"][0].endswith("a.py"))

    def test_directory_non_recursive(self):
        sub = self.workspace / "sub"
        sub.mkdir()
        (sub / "deep.py").write_text("d", encoding="utf-8")
        (self.workspace / "top.py").write_text("t", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(
            watch_id="w1", path=str(self.workspace), patterns=["*.py"], recursive=False
        )
        result = self.watcher._scan_watch("w1")
        self.assertEqual(len(result["created"]), 1)
        self.assertTrue(result["created"][0].endswith("top.py"))

    def test_large_files_skipped(self):
        big = self.workspace / "big.py"
        big.write_text("x" * 100, encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        with mock.patch.object(sfw, "MAX_WATCH_FILE_BYTES", 1):
            result = self.watcher._scan_watch("w1")
        self.assertEqual(result, {"created": [], "modified": [], "deleted": []})

    def test_unchanged_file_uses_fast_path(self):
        target = self.workspace / "a.py"
        target.write_text("x", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        first = self.watcher._scan_watch("w1")
        second = self.watcher._scan_watch("w1")
        self.assertEqual(len(first["created"]), 1)
        self.assertEqual(second, {"created": [], "modified": [], "deleted": []})
        self.assertIn("|", self.watcher._file_hashes["w1"][str(target)])

    def test_modified_detected(self):
        target = self.workspace / "a.py"
        target.write_text("one", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        self.watcher._scan_watch("w1")
        target.write_text("two", encoding="utf-8")
        os.utime(target, (1, 1))
        result = self.watcher._scan_watch("w1")
        self.assertEqual(result["modified"], [str(target)])
        self.assertEqual(self.watcher._events[-1].event_type, "modified")

    def test_plain_hash_entry_compared(self):
        target = self.workspace / "a.py"
        target.write_text("one", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        self.watcher._file_hashes["w1"] = {str(target): "deadbeef"}
        result = self.watcher._scan_watch("w1")
        self.assertEqual(result["modified"], [str(target)])
        self.assertEqual(self.watcher._events[-1].old_hash, "deadbeef")

    def test_deleted_detected(self):
        target = self.workspace / "a.py"
        target.write_text("one", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        self.watcher._scan_watch("w1")
        target.unlink()
        result = self.watcher._scan_watch("w1")
        self.assertEqual(result["deleted"], [str(target)])

    def test_stat_failure_skipped(self):
        fake = mock.Mock()
        fake.is_file.return_value = True
        fake.name = "a.py"
        fake.stat.side_effect = OSError("gone")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        with mock.patch.object(Path, "glob", return_value=[fake]):
            result = self.watcher._scan_watch("w1")
        self.assertEqual(result, {"created": [], "modified": [], "deleted": []})

    def test_scan_all_aggregates_and_saves(self):
        target = self.workspace / "a.py"
        target.write_text("x", encoding="utf-8")
        self.watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path=str(self.workspace))
        with mock.patch.object(self.watcher, "_save") as save:
            result = self.watcher.scan_all()
        save.assert_called_once()
        self.assertEqual(len(result["created"]), 1)

    def test_scan_all_without_changes_skips_save(self):
        with mock.patch.object(self.watcher, "_save") as save:
            result = self.watcher.scan_all()
        save.assert_not_called()
        self.assertEqual(result, {"created": [], "modified": [], "deleted": []})


class EmitEventTests(Base):
    def test_event_appended_and_capped(self):
        watcher = self.make()
        watcher._events = [sfw.FileEvent(event_id=str(i), watch_id="w", event_type="created", file_path="f") for i in range(500)]
        watcher._emit_event("w", "modified", "/f")
        self.assertEqual(len(watcher._events), 500)
        self.assertEqual(watcher._events[-1].event_type, "modified")

    def test_callbacks_for_watch_and_wildcard(self):
        watcher = self.make()
        specific = mock.Mock()
        wildcard = mock.Mock()
        watcher.on_change("w1", specific)
        watcher.on_change("*", wildcard)
        watcher._emit_event("w1", "created", "/f")
        specific.assert_called_once_with("created", "/f", "w1")
        wildcard.assert_called_once_with("created", "/f", "w1")

    def test_callback_exception_logged(self):
        watcher = self.make()
        watcher.on_change("w1", mock.Mock(side_effect=RuntimeError("bad")))
        with mock.patch.object(sfw.logger, "warning") as warn:
            watcher._emit_event("w1", "created", "/f")
        warn.assert_called_once()


class PollLoopTests(Base):
    def test_loop_runs_until_stopped(self):
        watcher = self.make()
        watcher._running = True

        def scan():
            watcher._running = False

        with mock.patch.object(watcher, "scan_all", side_effect=scan) as scan_all, \
                mock.patch.object(sfw.time, "sleep") as sleep:
            watcher._poll_loop()
        scan_all.assert_called_once()
        sleep.assert_called_once_with(watcher._poll_interval)

    def test_loop_logs_errors(self):
        watcher = self.make()
        watcher._running = True

        def scan():
            watcher._running = False
            raise RuntimeError("scan failed")

        with mock.patch.object(watcher, "scan_all", side_effect=scan), \
                mock.patch.object(sfw.time, "sleep"), \
                mock.patch.object(sfw.logger, "warning") as warn:
            watcher._poll_loop()
        warn.assert_called_once()

    def test_start_and_stop(self):
        watcher = self.make()
        thread = mock.Mock()
        with mock.patch.object(sfw.threading, "Thread", return_value=thread) as cls:
            watcher.start()
        self.assertTrue(watcher._running)
        cls.assert_called_once_with(target=watcher._poll_loop, daemon=True, name="file-watcher")
        thread.start.assert_called_once()
        watcher.stop()
        self.assertFalse(watcher._running)
        self.assertIsNone(watcher._thread)
        thread.join.assert_called_once_with(timeout=5)

    def test_start_idempotent(self):
        watcher = self.make()
        watcher._running = True
        with mock.patch.object(sfw.threading, "Thread") as cls:
            watcher.start()
        cls.assert_not_called()

    def test_stop_without_thread(self):
        watcher = self.make()
        watcher.stop()
        self.assertFalse(watcher._running)


class ReportingTests(Base):
    def test_get_events_limit(self):
        watcher = self.make()
        for i in range(5):
            watcher._emit_event("w", "created", f"/f{i}")
        events = watcher.get_events(limit=2)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[-1]["file"], "/f4")
        self.assertIn("event_id", events[0])

    def test_list_watches(self):
        watcher = self.make()
        watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path="/x")
        listed = watcher.list_watches()
        self.assertEqual(listed[0]["watch_id"], "w1")

    def test_get_stats(self):
        watcher = self.make()
        watcher._watch_configs["w1"] = sfw.WatchConfig(watch_id="w1", path="/x", active=True)
        watcher._watch_configs["w2"] = sfw.WatchConfig(watch_id="w2", path="/y", active=False)
        watcher._file_hashes = {"w1": {"a": 1, "b": 2}}
        watcher._emit_event("w1", "created", "/a")
        watcher._emit_event("w1", "modified", "/a")
        stats = watcher.get_stats()
        self.assertEqual(stats["active_watches"], 1)
        self.assertEqual(stats["total_watches"], 2)
        self.assertEqual(stats["tracked_files"], 2)
        self.assertEqual(stats["total_events"], 2)
        self.assertEqual(stats["events_by_type"], {"created": 1, "modified": 1})
        self.assertFalse(stats["running"])


class SingletonTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(sfw, "_watcher", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_returns_same_instance(self):
        first = sfw.get_file_watcher(storage_file=str(Path(tempfile.mkdtemp()) / "w.json"))
        second = sfw.get_file_watcher()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
