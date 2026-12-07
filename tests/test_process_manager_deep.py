"""Deep tests for orbit/orbit/core/process_manager.py (Loop 69)."""

import io
import json
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

from orbit.orbit.core import process_manager as pm


def _make_manager():
    tmp = Path(tempfile.mkdtemp())
    return pm.ProcessManager(storage_file=str(tmp / "pm.json")), tmp


class InitAndStorageTests(unittest.TestCase):
    def test_creates_dir_and_empty_state(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "nested" / "pm.json"
        mgr = pm.ProcessManager(storage_file=str(target))
        self.assertEqual(mgr.processes, {})
        self.assertEqual(mgr.max_processes, 10)
        self.assertTrue(target.parent.exists())

    def test_load_existing(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "pm.json"
        target.write_text(json.dumps({"processes": {"a": {"pid": 1}}}), encoding="utf-8")
        mgr = pm.ProcessManager(storage_file=str(target))
        self.assertIn("a", mgr.processes)

    def test_load_corrupt_logs(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "pm.json"
        target.write_text("not-json", encoding="utf-8")
        with mock.patch.object(pm.logger, "error") as err:
            mgr = pm.ProcessManager(storage_file=str(target))
        err.assert_called_once()
        self.assertEqual(mgr.processes, {})

    def test_save_skips_private_and_serializes_deques(self):
        mgr, _ = _make_manager()
        mgr.processes["w"] = {
            "pid": 1,
            "status": "running",
            "output": deque(["a", "b"], maxlen=500),
            "errors": deque(["e"], maxlen=500),
            "_process": object(),
        }
        mgr._save_data()
        data = json.loads(Path(mgr.storage_file).read_text(encoding="utf-8"))
        saved = data["processes"]["w"]
        self.assertNotIn("_process", saved)
        self.assertEqual(saved["output"], ["a", "b"])
        self.assertEqual(saved["errors"], ["e"])

    def test_save_error_logs(self):
        mgr, _ = _make_manager()
        with mock.patch("builtins.open", side_effect=OSError("disk")):
            with mock.patch.object(pm.logger, "error") as err:
                mgr._save_data()
        err.assert_called_once()


class StartProcessTests(unittest.TestCase):
    def setUp(self):
        self.mgr, _ = _make_manager()

    def _fake_process(self):
        proc = mock.Mock(pid=4321)
        proc.stdout = io.StringIO("line1\nline2\n")
        proc.stderr = io.StringIO("err\n")
        return proc

    def test_start_success(self):
        proc = self._fake_process()
        with mock.patch("orbit.orbit.core.process_manager.subprocess.Popen", return_value=proc) as popen:
            name = self.mgr.start_process("worker", "python", args=["-c", "x"], env={"A": "B"})
        self.assertEqual(name, "worker")
        self.assertEqual(self.mgr.processes["worker"]["pid"], 4321)
        self.assertEqual(popen.call_args.kwargs["env"]["A"], "B")

    def test_start_defaults_without_args_env(self):
        proc = self._fake_process()
        with mock.patch("orbit.orbit.core.process_manager.subprocess.Popen", return_value=proc) as popen:
            self.assertIsNotNone(self.mgr.start_process("w2", "echo"))
        self.assertEqual(popen.call_args.args[0], ["echo"])

    def test_start_max_limit(self):
        self.mgr.max_processes = 1
        self.mgr.processes["a"] = {"pid": 1}
        with mock.patch.object(pm.logger, "warning") as warn:
            self.assertIsNone(self.mgr.start_process("b", "echo"))
        warn.assert_called_once()

    def test_start_duplicate_name(self):
        self.mgr.processes["dup"] = {"pid": 1, "status": "running"}
        with mock.patch.object(pm.logger, "warning") as warn:
            self.assertIsNone(self.mgr.start_process("dup", "echo"))
        warn.assert_called_once()

    def test_drain_swallows_stream_errors(self):
        class BoomStream:
            def __iter__(self):
                raise RuntimeError("stream broke")

        proc = mock.Mock(pid=999)
        proc.stdout = BoomStream()
        proc.stderr = io.StringIO("")

        def make_thread(target, args=(), daemon=None, **kwargs):
            thread = mock.Mock()
            thread.start.side_effect = lambda: target(*args)
            return thread

        with mock.patch("orbit.orbit.core.process_manager.subprocess.Popen", return_value=proc):
            with mock.patch("orbit.orbit.core.process_manager.threading.Thread", side_effect=make_thread):
                self.assertEqual(self.mgr.start_process("boom", "x"), "boom")

    def test_start_failure(self):
        with mock.patch(
            "orbit.orbit.core.process_manager.subprocess.Popen", side_effect=RuntimeError("no")
        ):
            with mock.patch.object(pm.logger, "error") as err:
                self.assertIsNone(self.mgr.start_process("bad", "nope"))
        err.assert_called_once()


class StopProcessTests(unittest.TestCase):
    def setUp(self):
        self.mgr, _ = _make_manager()

    def test_stop_missing(self):
        self.assertFalse(self.mgr.stop_process("ghost"))

    def test_stop_force_windows(self):
        self.mgr.processes["w"] = {"pid": 123, "status": "running", "exit_code": None}
        with mock.patch.object(pm.subprocess, "run") as run:
            self.assertTrue(self.mgr.stop_process("w", force=True))
        run.assert_called_once()
        self.assertEqual(self.mgr.processes["w"]["status"], "stopped")
        self.assertEqual(self.mgr.processes["w"]["exit_code"], -1)

    def test_stop_graceful(self):
        self.mgr.processes["w"] = {"pid": 123, "status": "running", "exit_code": None}
        with mock.patch.object(pm.os, "kill") as kill:
            self.assertTrue(self.mgr.stop_process("w"))
        kill.assert_called_once()

    def test_stop_process_lookup_swallowed(self):
        self.mgr.processes["w"] = {"pid": 123, "status": "running", "exit_code": None}
        with mock.patch.object(pm.os, "kill", side_effect=ProcessLookupError):
            self.assertTrue(self.mgr.stop_process("w"))

    def test_stop_outer_error(self):
        self.mgr.processes["w"] = {"pid": 123, "status": "running", "exit_code": None}
        with mock.patch.object(pm.os, "kill", side_effect=RuntimeError("boom")):
            with mock.patch.object(pm.logger, "error") as err:
                self.assertFalse(self.mgr.stop_process("w"))
        err.assert_called_once()

    def test_kill_process_uses_force(self):
        with mock.patch.object(self.mgr, "stop_process", return_value=True) as stop:
            self.assertTrue(self.mgr.kill_process("w"))
        stop.assert_called_once_with("w", force=True)


class IsRunningTests(unittest.TestCase):
    def setUp(self):
        self.mgr, _ = _make_manager()

    def test_missing(self):
        self.assertFalse(self.mgr.is_running("ghost"))

    def test_running(self):
        self.mgr.processes["w"] = {"pid": 5, "status": "running"}
        with mock.patch.object(pm.os, "kill"):
            self.assertTrue(self.mgr.is_running("w"))

    def test_not_running_marks_stopped(self):
        self.mgr.processes["w"] = {"pid": 5, "status": "running"}
        with mock.patch.object(pm.os, "kill", side_effect=ProcessLookupError):
            self.assertFalse(self.mgr.is_running("w"))
        self.assertEqual(self.mgr.processes["w"]["status"], "stopped")


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.mgr, _ = _make_manager()

    def test_get_process_info(self):
        self.mgr.processes["w"] = {"pid": 1}
        self.assertEqual(self.mgr.get_process_info("w"), {"pid": 1})
        self.assertIsNone(self.mgr.get_process_info("ghost"))

    def test_list_processes(self):
        self.mgr.processes["w"] = {"pid": 1}
        listed = self.mgr.list_processes()
        self.assertEqual(listed[0]["name"], "w")
        self.assertEqual(listed[0]["pid"], 1)

    def test_get_running_processes(self):
        self.mgr.processes["a"] = {"pid": 1}
        self.mgr.processes["b"] = {"pid": 2}
        with mock.patch.object(self.mgr, "is_running", side_effect=lambda n: n == "a"):
            self.assertEqual(self.mgr.get_running_processes(), ["a"])

    def test_cleanup_stopped(self):
        self.mgr.processes["a"] = {"status": "stopped"}
        self.mgr.processes["b"] = {"status": "running"}
        with mock.patch.object(self.mgr, "_save_data") as save:
            self.mgr.cleanup_stopped()
        self.assertNotIn("a", self.mgr.processes)
        self.assertIn("b", self.mgr.processes)
        save.assert_called_once()

    def test_cleanup_stopped_noop(self):
        self.mgr.processes["b"] = {"status": "running"}
        with mock.patch.object(self.mgr, "_save_data") as save:
            self.mgr.cleanup_stopped()
        save.assert_not_called()

    def test_stop_all(self):
        self.mgr.processes["a"] = {"pid": 1}
        self.mgr.processes["b"] = {"pid": 2}
        with mock.patch.object(self.mgr, "stop_process") as stop:
            self.mgr.stop_all()
        self.assertEqual(stop.call_count, 2)

    def test_get_statistics(self):
        self.mgr.processes["a"] = {"pid": 1}
        with mock.patch.object(self.mgr, "get_running_processes", return_value=["a"]):
            stats = self.mgr.get_statistics()
        self.assertEqual(stats["total_processes"], 1)
        self.assertEqual(stats["running_processes"], 1)
        self.assertEqual(stats["process_names"], ["a"])


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self.mgr, _ = _make_manager()
        self._orig = pm._process_manager
        pm._process_manager = self.mgr
        self.addCleanup(setattr, pm, "_process_manager", self._orig)

    def test_wrappers(self):
        with mock.patch.object(self.mgr, "start_process", return_value="w"):
            self.assertEqual(pm.start_process("w", "echo"), "w")
        with mock.patch.object(self.mgr, "stop_process", return_value=True):
            self.assertTrue(pm.stop_process("w"))
        with mock.patch.object(self.mgr, "is_running", return_value=True):
            self.assertTrue(pm.is_running("w"))
        with mock.patch.object(self.mgr, "list_processes", return_value=[{"name": "w"}]):
            self.assertEqual(pm.list_processes(), [{"name": "w"}])
        with mock.patch.object(self.mgr, "get_statistics", return_value={"x": 1}):
            self.assertEqual(pm.get_statistics(), {"x": 1})

    def test_get_process_manager(self):
        self.assertIs(pm.get_process_manager(), self.mgr)

    def test_singleton_created(self):
        pm._process_manager = None
        sentinel = object()
        with mock.patch.object(pm, "ProcessManager", return_value=sentinel) as ctor:
            self.assertIs(pm.get_process_manager(), sentinel)
            self.assertIs(pm.get_process_manager(), sentinel)
        ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
