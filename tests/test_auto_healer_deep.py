"""Deep tests for orbit/orbit/core/auto_healer.py (Loop 64/2)."""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import auto_healer as ah


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.healer = ah.AutoHealer(data_dir=self.dir)

    def _fake_urllib(self, resp):
        req = types.ModuleType("urllib.request")
        req.Request = mock.MagicMock()
        req.urlopen = mock.MagicMock(return_value=resp)
        patcher = mock.patch.dict(sys.modules, {"urllib.request": req})
        patcher.start()
        self.addCleanup(patcher.stop)
        return req


class RehydrateTests(unittest.TestCase):
    def _row(self, **over):
        row = {
            "action_id": "a1",
            "component": "c",
            "issue": "i",
            "severity": "warning",
            "status": "success",
            "description": "d",
        }
        row.update(over)
        return row

    def test_valid_values(self):
        r = ah.AutoHealer._rehydrate(self._row())
        self.assertEqual(r.severity, ah.Severity.WARNING)
        self.assertEqual(r.status, ah.RecoveryStatus.SUCCESS)

    def test_unknown_severity_and_status_fall_back(self):
        r = ah.AutoHealer._rehydrate(self._row(severity="bogus", status="bogus"))
        self.assertEqual(r.severity, ah.Severity.INFO)
        self.assertEqual(r.status, ah.RecoveryStatus.PENDING)

    def test_unknown_fields_dropped(self):
        r = ah.AutoHealer._rehydrate(self._row(future_field="x"))
        self.assertEqual(r.action_id, "a1")


class InitTests(Base):
    def test_default_probes_registered(self):
        self.assertEqual(
            set(self.healer._probes),
            {"ollama", "flask_api", "memory_store", "disk_space"},
        )

    def test_load_history(self):
        row = {
            "action_id": "a1",
            "component": "c",
            "issue": "i",
            "severity": "warning",
            "status": "success",
            "description": "d",
        }
        (self.dir / "history.json").write_text(
            json.dumps({"history": [row]}), encoding="utf-8"
        )
        h = ah.AutoHealer(data_dir=self.dir)
        self.assertEqual(len(h._recovery_history), 1)

    def test_load_corrupt_ignored(self):
        (self.dir / "history.json").write_text("{bad", encoding="utf-8")
        h = ah.AutoHealer(data_dir=self.dir)
        self.assertEqual(h._recovery_history, [])

    def test_save_failure_logged(self):
        with mock.patch.object(ah, "atomic_write_text", side_effect=OSError("x")):
            self.healer.trigger_heal("unknown")


class CheckOllamaTests(Base):
    def test_healthy(self):
        resp = mock.MagicMock()
        resp.read.return_value = json.dumps({"models": [{"name": "a"}, {"name": "b"}]}).encode()
        with mock.patch("orbit.orbit.config.OLLAMA_URL", "http://localhost:11434"), mock.patch(
            "urllib.request.urlopen", return_value=resp
        ), mock.patch("urllib.request.Request"):
            self.assertEqual(self.healer._check_ollama(), {"status": "healthy", "models": 2})

    def test_non_dict_returns_empty(self):
        resp = mock.MagicMock()
        resp.read.return_value = b"[1,2]"
        with mock.patch("orbit.orbit.config.OLLAMA_URL", "http://localhost"), mock.patch(
            "urllib.request.urlopen", return_value=resp
        ), mock.patch("urllib.request.Request"):
            self.assertEqual(self.healer._check_ollama(), {})

    def test_error_returns_unhealthy(self):
        with mock.patch("orbit.orbit.config.OLLAMA_URL", "http://localhost"), mock.patch(
            "urllib.request.urlopen", side_effect=OSError("down")
        ), mock.patch("urllib.request.Request"):
            out = self.healer._check_ollama()
        self.assertEqual(out["status"], "unhealthy")
        self.assertIn("down", out["error"])


class CheckFlaskTests(Base):
    def test_healthy(self):
        resp = mock.MagicMock(status=200)
        with mock.patch("urllib.request.urlopen", return_value=resp), mock.patch(
            "urllib.request.Request"
        ):
            self.assertEqual(self.healer._check_flask(), {"status": "healthy", "code": 200})

    def test_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("nope")), mock.patch(
            "urllib.request.Request"
        ):
            out = self.healer._check_flask()
        self.assertEqual(out["status"], "unhealthy")


class CheckMemoryStoreTests(Base):
    def _fake_mem(self, stats=None, raises=False):
        mod = types.ModuleType("orbit.orbit.core.memory_store")
        svc = mock.MagicMock()
        if raises:
            svc.stats.side_effect = RuntimeError("bad")
        else:
            svc.stats.return_value = stats or {"total_entries": 3}
        mod.get_shared_memory = lambda: svc
        patcher = mock.patch.dict(sys.modules, {"orbit.orbit.core.memory_store": mod})
        patcher.start()
        self.addCleanup(patcher.stop)
        return mod

    def test_healthy(self):
        self._fake_mem()
        self.assertEqual(
            self.healer._check_memory_store(), {"status": "healthy", "entries": 3}
        )

    def test_error(self):
        self._fake_mem(raises=True)
        self.assertEqual(self.healer._check_memory_store()["status"], "unhealthy")


class CheckDiskTests(Base):
    def usage(self, free_gb):
        return SimpleNamespace(free=int(free_gb * (1024**3)))

    def test_healthy(self):
        with mock.patch("shutil.disk_usage", return_value=self.usage(20)):
            self.assertEqual(self.healer._check_disk_space()["status"], "healthy")

    def test_warning(self):
        with mock.patch("shutil.disk_usage", return_value=self.usage(3)):
            self.assertEqual(self.healer._check_disk_space()["status"], "warning")

    def test_critical(self):
        with mock.patch("shutil.disk_usage", return_value=self.usage(0.5)):
            self.assertEqual(self.healer._check_disk_space()["status"], "critical")

    def test_app_usage_failure_falls_back(self):
        with mock.patch(
            "shutil.disk_usage", side_effect=[self.usage(10), OSError("no")]
        ):
            out = self.healer._check_disk_space()
        self.assertEqual(out["status"], "healthy")
        self.assertEqual(out["free_gb"], 10.0)

    def test_outer_error(self):
        with mock.patch("shutil.disk_usage", side_effect=OSError("no")):
            self.assertEqual(self.healer._check_disk_space()["status"], "unhealthy")


class ProbeTests(Base):
    def test_unknown_probe(self):
        self.assertEqual(
            self.healer.run_probe("ghost"), {"error": "probe 'ghost' not found"}
        )

    def test_probe_without_check_fn(self):
        self.healer.register_probe(ah.HealthProbe(name="custom", description="d"))
        out = self.healer.run_probe("custom")
        self.assertEqual(out["status"], "no_check_fn")
        self.assertEqual(out["consecutive_failures"], 0)

    def test_probe_exception(self):
        probe = ah.HealthProbe(
            name="boom", description="d", check_fn=lambda: (_ for _ in ()).throw(RuntimeError("x"))
        )
        self.healer.register_probe(probe)
        out = self.healer.run_probe("boom")
        self.assertEqual(out["status"], "error")
        self.assertEqual(out["consecutive_failures"], 1)

    def test_failures_accumulate_then_reset(self):
        state = {"status": "unhealthy"}
        probe = ah.HealthProbe(name="p", description="d", check_fn=lambda: dict(state))
        self.healer.register_probe(probe)
        self.healer.run_probe("p")
        self.healer.run_probe("p")
        self.assertEqual(probe.consecutive_failures, 2)
        state["status"] = "healthy"
        self.healer.run_probe("p")
        self.assertEqual(probe.consecutive_failures, 0)

    def test_run_all_probes(self):
        out = self.healer.run_all_probes()
        self.assertEqual(set(out), {"ollama", "flask_api", "memory_store", "disk_space"})


class HealTests(Base):
    def test_heal_ollama_success(self):
        with mock.patch.object(self.healer, "_heal_ollama", return_value={"success": True, "message": "ok"}):
            action = self.healer.trigger_heal("ollama")
        self.assertEqual(action.status, ah.RecoveryStatus.SUCCESS)
        self.assertEqual(action.result, "ok")
        self.assertEqual(len(self.healer._recovery_history), 1)

    def test_heal_memory_and_disk(self):
        with mock.patch.object(self.healer, "_heal_memory_store", return_value={"success": False, "message": "no"}):
            self.assertEqual(self.healer.trigger_heal("memory_store").status, ah.RecoveryStatus.FAILED)
        with mock.patch.object(self.healer, "_heal_disk_space", return_value={"success": True, "message": "freed"}):
            self.assertEqual(self.healer.trigger_heal("disk_space").status, ah.RecoveryStatus.SUCCESS)

    def test_heal_unknown_component(self):
        action = self.healer.trigger_heal("ghost")
        self.assertEqual(action.status, ah.RecoveryStatus.FAILED)
        self.assertIn("No recovery strategy", action.result)

    def test_heal_exception_path(self):
        with mock.patch.object(self.healer, "_heal_ollama", side_effect=RuntimeError("boom")):
            action = self.healer.trigger_heal("ollama")
        self.assertEqual(action.status, ah.RecoveryStatus.FAILED)
        self.assertEqual(action.result, "boom")

    def test_history_trimmed_to_200(self):
        self.healer._recovery_history = [
            ah.RecoveryAction("a", "c", "i", ah.Severity.INFO, ah.RecoveryStatus.SUCCESS, "d")
        ] * 200
        self.healer.trigger_heal("ghost")
        self.assertEqual(len(self.healer._recovery_history), 200)


class HealStrategiesTests(Base):
    def test_heal_ollama_restarts(self):
        subprocess = types.ModuleType("subprocess")
        subprocess.Popen = mock.MagicMock()
        subprocess.DEVNULL = -3
        subprocess.CREATE_NO_WINDOW = 0x08000000
        with mock.patch.dict(sys.modules, {"subprocess": subprocess}), mock.patch.object(
            ah.time, "sleep"
        ), mock.patch.object(self.healer, "_check_ollama", return_value={"status": "healthy"}):
            out = self.healer._heal_ollama()
        self.assertTrue(out["success"])
        subprocess.Popen.assert_called_once()

    def test_heal_ollama_failure(self):
        subprocess = types.ModuleType("subprocess")
        subprocess.Popen = mock.MagicMock(side_effect=OSError("no ollama"))
        subprocess.DEVNULL = -3
        subprocess.CREATE_NO_WINDOW = 0x08000000
        with mock.patch.dict(sys.modules, {"subprocess": subprocess}):
            out = self.healer._heal_ollama()
        self.assertFalse(out["success"])
        self.assertIn("failed", out["message"])

    def test_heal_memory_store(self):
        mod = types.ModuleType("orbit.orbit.core.memory_store")
        svc = mock.MagicMock()
        svc.stats.return_value = {"total_entries": 5}
        mod.get_shared_memory = lambda: svc
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.memory_store": mod}):
            out = self.healer._heal_memory_store()
        self.assertTrue(out["success"])
        self.assertIn("5 entries", out["message"])

    def test_heal_memory_store_failure(self):
        mod = types.ModuleType("orbit.orbit.core.memory_store")
        mod.get_shared_memory = mock.MagicMock(side_effect=RuntimeError("x"))
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.memory_store": mod}):
            out = self.healer._heal_memory_store()
        self.assertFalse(out["success"])

    def test_heal_disk_space_removes_orbit_files(self):
        tmp = Path(tempfile.mkdtemp())
        f = tmp / "orbit_junk.log"
        f.write_text("x" * 100, encoding="utf-8")
        data_dir = tmp / "data"
        (data_dir / "logs").mkdir(parents=True)
        f2 = data_dir / "logs" / "a.log"
        f2.write_text("y" * 50, encoding="utf-8")
        with mock.patch("tempfile.gettempdir", return_value=str(tmp)), mock.patch(
            "orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=data_dir
        ):
            out = self.healer._heal_disk_space()
        self.assertTrue(out["success"])
        self.assertFalse(f.exists())
        self.assertFalse(f2.exists())

    def test_heal_disk_space_skips_unremovable_file(self):
        tmp = Path(tempfile.mkdtemp())
        bad = tmp / "orbit_bad.log"
        good = tmp / "orbit_good.log"
        bad.write_text("x", encoding="utf-8")
        good.write_text("y", encoding="utf-8")
        real_unlink = Path.unlink

        def fake_unlink(path, *args, **kwargs):
            if path.name == "orbit_bad.log":
                raise OSError("locked")
            return real_unlink(path, *args, **kwargs)

        with mock.patch("tempfile.gettempdir", return_value=str(tmp)), mock.patch(
            "orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=tmp / "nodata"
        ), mock.patch.object(Path, "unlink", autospec=True, side_effect=fake_unlink):
            out = self.healer._heal_disk_space()
        self.assertTrue(out["success"])
        self.assertTrue(bad.exists())
        self.assertFalse(good.exists())

    def test_heal_disk_space_failure(self):
        with mock.patch("glob.glob", side_effect=RuntimeError("x")):
            out = self.healer._heal_disk_space()
        self.assertFalse(out["success"])


class MonitorTests(Base):
    def test_start_monitor_twice(self):
        thread = mock.MagicMock()
        thread.is_alive.return_value = True
        with mock.patch.object(ah.threading, "Thread", return_value=thread) as ctor:
            self.healer.start_monitor(1)
            self.healer.start_monitor(1)
        ctor.assert_called_once()
        thread.start.assert_called_once()

    def test_stop_monitor(self):
        self.healer._monitor_thread = mock.MagicMock()
        self.healer.stop_monitor()
        self.healer._monitor_thread.join.assert_called_once()
        self.assertFalse(self.healer._monitor_thread is None)

    def _run_loop_once(self, failures):
        probe = ah.HealthProbe(name="p", description="d", max_failures_before_heal=3)
        probe.consecutive_failures = failures
        self.healer.register_probe(probe)
        self.healer.run_all_probes = mock.MagicMock(return_value={"p": {"status": "unhealthy"}})
        self.healer._heal = mock.MagicMock(
            side_effect=lambda *a, **k: self.healer._stop_event.set()
        )
        self.healer._stop_event.wait = mock.MagicMock(return_value=True)
        self.healer._monitor_loop(1)
        return probe

    def test_monitor_loop_warning(self):
        self._run_loop_once(3)
        self.healer._heal.assert_called_once()
        self.assertEqual(self.healer._heal.call_args[0][2], ah.Severity.WARNING)

    def test_monitor_loop_critical(self):
        self._run_loop_once(5)
        self.assertEqual(self.healer._heal.call_args[0][2], ah.Severity.CRITICAL)

    def test_monitor_loop_skips_missing_probe(self):
        self.healer.run_all_probes = mock.MagicMock(return_value={"missing": {}})
        self.healer._heal = mock.MagicMock()
        self.healer._stop_event.wait = mock.MagicMock(
            side_effect=lambda i: self.healer._stop_event.set()
        )
        self.healer._monitor_loop(1)
        self.healer._heal.assert_not_called()

    def test_monitor_loop_disabled(self):
        self.healer.set_enabled(False)
        self.healer.run_all_probes = mock.MagicMock()
        self.healer._stop_event.wait = mock.MagicMock(
            side_effect=lambda i: self.healer._stop_event.set()
        )
        self.healer._monitor_loop(1)
        self.healer.run_all_probes.assert_not_called()


class StatusTests(Base):
    def test_status_and_set_enabled(self):
        self.healer.trigger_heal("ghost")
        status = self.healer.get_status()
        self.assertTrue(status["enabled"])
        self.assertEqual(status["total_repairs"], 1)
        self.assertEqual(status["failed"], 1)
        self.assertEqual(len(status["recent_history"]), 1)
        self.assertEqual(
            set(status["probes"]),
            {"ollama", "flask_api", "memory_store", "disk_space"},
        )
        self.healer.set_enabled(False)
        self.assertFalse(self.healer.get_status()["enabled"])


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = ah._auto_healer
        ah._auto_healer = None
        self.addCleanup(setattr, ah, "_auto_healer", self._saved)

    def test_creates_once(self):
        sentinel = object()
        with mock.patch.object(ah, "AutoHealer", return_value=sentinel):
            self.assertIs(ah.get_auto_healer(), sentinel)
            self.assertIs(ah.get_auto_healer(), sentinel)


if __name__ == "__main__":
    unittest.main()
