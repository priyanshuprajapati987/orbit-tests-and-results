"""Deep coverage tests for orbit/orbit/core/watchdog.py (Loop 67/5)."""

import json
import os
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import orbit.orbit.core.watchdog as wd


class ProcessLockManagerTests(unittest.TestCase):
    def _mgr(self, tmp_path: Path):
        return wd.ProcessLockManager(lock_dir=tmp_path / "locks")

    def test_acquire_release_and_get_incidents(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=False):
                self.assertTrue(mgr.acquire("r1", component="c1"))
                # lock file written
                lf = Path(td) / "locks" / "r1.json"
                self.assertTrue(lf.exists())
                # release
                self.assertTrue(mgr.release("r1"))
                self.assertFalse(mgr.release("r1"))
                # incidents accessor
                self.assertIsInstance(mgr.get_incidents(), list)

    def test_acquire_existing_alive_lock_returns_false(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            mgr._locks["r1"] = {"pid": 123, "acquired_at": time.time(), "component": "c"}
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=True):
                self.assertFalse(mgr.acquire("r1", component="c2"))

    def test_acquire_reclaims_dead_in_memory_lock(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            mgr._locks["r1"] = {"pid": 111, "acquired_at": time.time(), "component": "old"}
            # first call (existing lock pid) -> False (dead), second call not used; file check also dead
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=False), \
                    mock.patch.object(wd, "os") as mos:
                mos.getpid.return_value = 999
                mos.name = os.name
                # keep path operations working by using real Path; only getpid patched
                # easier: don't patch os module globally
            # redo cleanly
            mgr2 = self._mgr(Path(td) / "b")
            mgr2._locks["r1"] = {"pid": 111, "acquired_at": time.time(), "component": "old"}
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=False):
                with mock.patch("orbit.orbit.core.watchdog.os.getpid", return_value=999):
                    ok = mgr2.acquire("r1", component="new")
            self.assertTrue(ok)
            self.assertEqual(mgr2._locks["r1"]["pid"], 999)
            self.assertTrue(any("Corpse lock detected" in i["event"] for i in mgr2._incidents))

    def test_acquire_lock_file_alive_returns_false(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            lf = Path(td) / "locks" / "r1.json"
            lf.parent.mkdir(parents=True, exist_ok=True)
            lf.write_text(json.dumps({"pid": 222, "acquired_at": 1, "component": "x"}), encoding="utf-8")
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=True):
                self.assertFalse(mgr.acquire("r1"))

    def test_acquire_lock_file_dead_reclaims_and_corrupt_file(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            lf = Path(td) / "locks" / "r1.json"
            lf.parent.mkdir(parents=True, exist_ok=True)
            lf.write_text(json.dumps({"pid": 222, "acquired_at": 1, "component": "x"}), encoding="utf-8")
            # first call checks in-memory (none) then file check: dead -> reclaim
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", side_effect=[False]), \
                    mock.patch("orbit.orbit.core.watchdog.os.getpid", return_value=333):
                self.assertTrue(mgr.acquire("r1"))
            self.assertTrue(any("lock file" in i["event"].lower() for i in mgr._incidents))

            # corrupt lock file branch
            mgr2 = self._mgr(Path(td) / "c")
            lf2 = Path(td) / "c" / "locks" / "r2.json"
            lf2.parent.mkdir(parents=True, exist_ok=True)
            lf2.write_text("{bad", encoding="utf-8")
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=False), \
                    mock.patch("orbit.orbit.core.watchdog.os.getpid", return_value=444):
                self.assertTrue(mgr2.acquire("r2"))
            # corrupt file was replaced with new valid lock
            self.assertTrue(lf2.exists())

    def test_acquire_write_error_logs_but_keeps_lock(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=False), \
                    mock.patch("orbit.orbit.core.watchdog.os.getpid", return_value=555), \
                    mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                    mock.patch.object(wd, "logger") as lg:
                ok = mgr.acquire("r1")
            self.assertTrue(ok)
            lg.error.assert_called()

    def test_is_locked_reclaim_get_all_locks(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            mgr._locks["a"] = {"pid": 1, "acquired_at": time.time() - 5, "component": "ca"}
            mgr._locks["b"] = {"pid": 2, "acquired_at": time.time() - 1, "component": "cb"}

            def alive(pid):
                return pid == 1

            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", side_effect=alive):
                self.assertTrue(mgr.is_locked("a"))
                self.assertFalse(mgr.is_locked("b"))
                self.assertFalse(mgr.is_locked("missing"))
                reclaimed = mgr.reclaim_dead_locks()
            self.assertEqual(reclaimed, ["b"])
            with mock.patch.object(wd.ProcessLockManager, "_is_process_alive", return_value=True):
                all_locks = mgr.get_all_locks()
            self.assertIn("a", all_locks)
            self.assertTrue(all_locks["a"]["alive"])

    def test_log_incident_trims(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            mgr = self._mgr(Path(td))
            for i in range(120):
                mgr._log_incident("c", f"e{i}", "a")
            self.assertLessEqual(len(mgr._incidents), 100)
            self.assertEqual(len(mgr.get_incidents(limit=10)), 10)

    def test_is_process_alive_branches(self):
        # pid <= 0
        self.assertFalse(wd.ProcessLockManager._is_process_alive(0))
        self.assertFalse(wd.ProcessLockManager._is_process_alive(-1))

        # unix-like path
        with mock.patch.object(wd.os, "name", "posix"):
            with mock.patch.object(wd.os, "kill", return_value=None):
                self.assertTrue(wd.ProcessLockManager._is_process_alive(123))
            with mock.patch.object(wd.os, "kill", side_effect=ProcessLookupError()):
                self.assertFalse(wd.ProcessLockManager._is_process_alive(123))
            with mock.patch.object(wd.os, "kill", side_effect=PermissionError()):
                self.assertTrue(wd.ProcessLockManager._is_process_alive(123))
            with mock.patch.object(wd.os, "kill", side_effect=OSError()):
                self.assertFalse(wd.ProcessLockManager._is_process_alive(123))

        # windows path
        fake_kernel32 = mock.Mock()
        fake_kernel32.OpenProcess.return_value = 12345
        fake_ctypes = mock.Mock()
        fake_ctypes.windll.kernel32 = fake_kernel32
        with mock.patch.object(wd.os, "name", "nt"), mock.patch.dict("sys.modules", {"ctypes": fake_ctypes}):
            self.assertTrue(wd.ProcessLockManager._is_process_alive(55))
            fake_kernel32.CloseHandle.assert_called()
        fake_kernel32.OpenProcess.return_value = 0
        with mock.patch.object(wd.os, "name", "nt"), mock.patch.dict("sys.modules", {"ctypes": fake_ctypes}):
            self.assertFalse(wd.ProcessLockManager._is_process_alive(55))


class WatchdogTests(unittest.TestCase):
    def _wd(self):
        w = wd.Watchdog()
        w._lock_manager = mock.Mock()
        return w

    def test_start_stop_monitor_loop(self):
        w = self._wd()
        real_thread = threading.Thread

        class FakeThread:
            def __init__(self, target=None, daemon=None):
                self.target = target
                self.daemon = daemon
                self.started = False
                self.joined = False

            def start(self):
                self.started = True

            def join(self, timeout=None):
                self.joined = True

        with mock.patch("orbit.orbit.core.watchdog.threading.Thread", FakeThread):
            w.start()
            self.assertTrue(w._running)
            t = w._thread
            self.assertTrue(t.started)
            # second start no-op
            w.start()
            w.stop()
            self.assertFalse(w._running)
            self.assertTrue(t.joined)

        # monitor loop runs once then stops
        w2 = self._wd()
        w2._running = True
        calls = {"n": 0}

        def run_checks():
            calls["n"] += 1
            w2._running = False

        w2._run_checks = run_checks
        with mock.patch("orbit.orbit.core.watchdog.time.sleep"):
            w2._monitor_loop()
        self.assertEqual(calls["n"], 1)

        # monitor loop exception path
        w3 = self._wd()
        w3._running = True

        def boom():
            w3._running = False
            raise RuntimeError("x")

        w3._run_checks = boom
        with mock.patch("orbit.orbit.core.watchdog.time.sleep"), mock.patch.object(wd, "logger") as lg:
            w3._monitor_loop()
        lg.error.assert_called()

    def test_run_checks_and_reclaim(self):
        w = self._wd()
        w._check_agents = mock.Mock()
        w._check_ollama = mock.Mock()
        w._check_qdrant = mock.Mock()
        w._check_budget = mock.Mock()
        w._reclaim_dead_locks = mock.Mock()
        w._run_checks()
        w._check_agents.assert_called_once()
        w._reclaim_dead_locks.assert_called_once()

        # reclaim logs incidents
        w2 = self._wd()
        w2._lock_manager.reclaim_dead_locks.return_value = ["a", "b"]
        w2._log_incident = mock.Mock()
        w2._reclaim_dead_locks()
        self.assertEqual(w2._log_incident.call_count, 2)

        # reclaim error
        w3 = self._wd()
        w3._lock_manager.reclaim_dead_locks.side_effect = RuntimeError("boom")
        with mock.patch.object(wd, "logger") as lg:
            w3._reclaim_dead_locks()
        lg.error.assert_called()

    def test_check_agents(self):
        w = self._wd()
        fake_dashboard = {"unhealthy_agents": ["A1", "A2"]}
        fake_hs = mock.Mock()
        fake_hs.get_agent_dashboard.return_value = fake_dashboard
        with mock.patch("orbit.orbit.core.health_check.get_health_system", return_value=fake_hs):
            w._check_agents()  # count 1
            w._check_agents()  # count 2
            w._check_agents()  # count 3 -> incident
        self.assertTrue(any("agent:A1" == i["component"] for i in w._incidents))

        # exception path
        with mock.patch("orbit.orbit.core.health_check.get_health_system", side_effect=RuntimeError("x")), \
                mock.patch.object(wd, "logger") as lg:
            w._check_agents()
        lg.exception.assert_called()

    def test_check_ollama(self):
        w = self._wd()
        fake_requests = mock.Mock()
        fake_resp = mock.Mock(status_code=200)
        fake_requests.get.return_value = fake_resp
        with mock.patch.dict("sys.modules", {"requests": fake_requests}), \
                mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x", create=True):
            w._mode["llm"] = "fallback_openrouter"
            w._check_ollama()
        self.assertEqual(w._mode["llm"], "normal")

        # unreachable status
        w2 = self._wd()
        fake_requests2 = mock.Mock()
        fake_requests2.get.return_value = mock.Mock(status_code=500)
        with mock.patch.dict("sys.modules", {"requests": fake_requests2}), \
                mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x", create=True):
            w2._check_ollama()
        self.assertEqual(w2._mode["llm"], "fallback_openrouter")

        # connection exception
        w3 = self._wd()
        fake_requests3 = mock.Mock()
        fake_requests3.get.side_effect = RuntimeError("down")
        with mock.patch.dict("sys.modules", {"requests": fake_requests3}), \
                mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x", create=True):
            w3._check_ollama()
        self.assertEqual(w3._mode["llm"], "fallback_openrouter")

    def test_check_qdrant(self):
        w = self._wd()
        fake_client = mock.Mock()
        fake_mod = mock.Mock()
        fake_mod.QdrantClient.return_value = fake_client
        with mock.patch.dict("sys.modules", {"qdrant_client": fake_mod}):
            w._mode["memory"] = "fallback_json"
            w._check_qdrant()
        self.assertEqual(w._mode["memory"], "normal")
        fake_client.close.assert_called()

        # close() exception is swallowed
        w1b = self._wd()
        fake_client2 = mock.Mock()
        fake_client2.close.side_effect = RuntimeError("close boom")
        fake_mod1b = mock.Mock()
        fake_mod1b.QdrantClient.return_value = fake_client2
        with mock.patch.dict("sys.modules", {"qdrant_client": fake_mod1b}):
            w1b._check_qdrant()
        self.assertEqual(w1b._mode["memory"], "normal")

        # failure path
        w2 = self._wd()
        fake_mod2 = mock.Mock()
        fake_mod2.QdrantClient.side_effect = RuntimeError("no qdrant")
        with mock.patch.dict("sys.modules", {"qdrant_client": fake_mod2}):
            w2._check_qdrant()
        self.assertEqual(w2._mode["memory"], "fallback_json")

    def test_check_budget_and_logging(self):
        w = self._wd()
        fake_hs = mock.Mock()
        fake_hs.get_agent_dashboard.return_value = {"cost": {"total_usd": 99}}
        with mock.patch("orbit.orbit.core.health_check.get_health_system", return_value=fake_hs):
            w._check_budget()
        self.assertEqual(w._mode["budget"], "free_only")

        fake_hs.get_agent_dashboard.return_value = {"cost": {"total_usd": 1}}
        with mock.patch("orbit.orbit.core.health_check.get_health_system", return_value=fake_hs):
            w._check_budget()
        self.assertEqual(w._mode["budget"], "normal")

        # exception
        with mock.patch("orbit.orbit.core.health_check.get_health_system", side_effect=RuntimeError("x")), \
                mock.patch.object(wd, "logger") as lg:
            w._check_budget()
        lg.exception.assert_called()

    def test_lock_proxy_methods_and_status(self):
        w = self._wd()
        w._lock_manager.acquire.return_value = True
        w._lock_manager.release.return_value = True
        w._lock_manager.is_locked.return_value = False
        w._lock_manager.get_all_locks.return_value = {"a": {}}
        w._lock_manager._lock = threading.Lock()
        w._lock_manager._locks = {"a": {"pid": 1, "acquired_at": time.time() - 2, "component": "c"}}
        w._lock_manager._is_process_alive.return_value = True

        self.assertTrue(w.acquire_lock("a", "c"))
        self.assertTrue(w.release_lock("a"))
        self.assertFalse(w.is_locked("a"))
        self.assertEqual(w.get_all_locks(), {"a": {}})
        st = w.get_lock_status("a")
        self.assertTrue(st["alive"])
        self.assertIsNone(w.get_lock_status("missing"))

    def test_incidents_save_status_and_singleton(self):
        w = self._wd()
        w._lock_manager.get_all_locks.return_value = {}
        with mock.patch.object(wd, "DATA_DIR", Path.cwd() / ".pytest_tmp" / "wd_data"):
            wd.DATA_DIR.mkdir(parents=True, exist_ok=True)
            w._log_incident("c", "e", "a")
            w._log_incident("c2", "e2", "a2", resolved=True)
            # trim
            with w._lock:
                w._incidents = [{"i": i} for i in range(600)]
            w._log_incident("c3", "e3", "a3")
            self.assertLessEqual(len(w._incidents), 501)
            incidents = w.get_incidents(limit=5)
            self.assertEqual(len(incidents), 5)
            status = w.get_status()
            self.assertIn("running", status)

            # save failure
            with mock.patch.object(Path, "write_text", side_effect=OSError("boom")), mock.patch.object(wd, "logger") as lg:
                res = w._save_incidents()
            self.assertFalse(res)
            lg.error.assert_called()

        with mock.patch.object(wd, "_instance", None):
            with mock.patch.object(wd, "Watchdog", return_value=w) as ctor:
                a = wd.get_watchdog()
                b = wd.get_watchdog()
            self.assertIs(a, w)
            self.assertIs(b, w)
            ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
