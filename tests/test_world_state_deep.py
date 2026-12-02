"""Deep tests for orbit/orbit/core/world_state.py (Loop 49/4)."""
import sys
import time
import unittest
from datetime import datetime
from unittest import mock

from orbit.orbit.core import world_state as ws


class WorldStateDataTests(unittest.TestCase):
    def test_to_dict_and_brief(self):
        s = ws.WorldState(
            timestamp="t", local_time="l", utc_time="u", day_of_week="Mon",
            hour=9, time_of_day="morning", os_info="Win", python_version="3.12",
            cpu_percent=10.5, memory_percent=20.0, disk_free_gb=50.0,
            ollama_online=True, internet_online=False, active_agents=["COD"],
            kill_switch_active=False, suggestions=["s1"], snapshot_latency_ms=1.2345,
        )
        d = s.to_dict()
        self.assertEqual(d["time"]["period"], "morning")
        self.assertEqual(d["system"]["cpu_percent"], 10.5)
        self.assertEqual(d["network"]["ollama_online"], True)
        self.assertEqual(d["agents"]["active"], ["COD"])
        self.assertEqual(d["snapshot_latency_ms"], 1.2)
        self.assertIn("Mon morning", s.brief())

    def test_brief_kill_switch(self):
        s = ws.WorldState(day_of_week="Tue", time_of_day="night", kill_switch_active=True)
        self.assertIn("KILL SWITCH ACTIVE", s.brief())


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.m = ws.WorldStateManager()

    def _fake_snapshot_deps(self, cpu=10.0, mem=20.0, disk_gb=5.0):
        fake_psutil = mock.MagicMock()
        fake_psutil.cpu_percent.return_value = cpu
        fake_psutil.virtual_memory.return_value = mock.MagicMock(percent=mem)
        fake_psutil.disk_usage.return_value = mock.MagicMock(free=disk_gb * 1024 ** 3)
        return fake_psutil

    def test_snapshot_cached(self):
        fake_psutil = self._fake_snapshot_deps()
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}), \
                mock.patch.object(self.m, "_check_ollama", return_value=True), \
                mock.patch.object(self.m, "_check_internet", return_value=True):
            s1 = self.m.snapshot(force=True)
            s2 = self.m.snapshot()
        self.assertIs(s1, s2)
        self.assertEqual(self.m._snapshot_count, 1)

    def test_snapshot_force(self):
        fake_psutil = self._fake_snapshot_deps()
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}), \
                mock.patch.object(self.m, "_check_ollama", return_value=False), \
                mock.patch.object(self.m, "_check_internet", return_value=False):
            s1 = self.m.snapshot(force=True)
            s2 = self.m.snapshot(force=True)
        self.assertIsNot(s1, s2)
        self.assertEqual(self.m._snapshot_count, 2)

    def test_time_of_day_branches(self):
        fake_psutil = self._fake_snapshot_deps()
        cases = [(6, "morning"), (13, "afternoon"), (18, "evening"), (23, "night"), (2, "night")]
        for hour, expected in cases:
            dt = datetime(2026, 1, 1, hour, 0, 0)
            with mock.patch.object(ws, "datetime") as mdt, \
                    mock.patch.dict(sys.modules, {"psutil": fake_psutil}), \
                    mock.patch.object(self.m, "_check_ollama", return_value=False), \
                    mock.patch.object(self.m, "_check_internet", return_value=False):
                mdt.now.return_value = dt
                mdt.side_effect = lambda *a, **kw: datetime(*a, **kw)
                s = self.m.snapshot(force=True)
            self.assertEqual(s.time_of_day, expected, hour)

    def test_psutil_exception(self):
        bad_psutil = mock.MagicMock()
        bad_psutil.cpu_percent.side_effect = RuntimeError("boom")
        with mock.patch.dict(sys.modules, {"psutil": bad_psutil}), \
                mock.patch.object(self.m, "_check_ollama", return_value=False), \
                mock.patch.object(self.m, "_check_internet", return_value=False):
            s = self.m.snapshot(force=True)
        self.assertEqual(s.cpu_percent, 0.0)

    def test_kill_switch_and_agents_and_suggestions(self):
        fake_psutil = self._fake_snapshot_deps()
        ks = mock.MagicMock()
        ks.is_active.return_value = True
        ks_mod = mock.MagicMock()
        ks_mod.get_kill_switch.return_value = ks

        ident = mock.MagicMock(code="COD", last_active=True, actions_count=5)
        ident2 = mock.MagicMock(code="IDLE", last_active=None, actions_count=0)
        id_mod = mock.MagicMock()
        id_mod.get_identity_manager.return_value.get_all.return_value = [ident, ident2]

        pc_mod = mock.MagicMock()
        pc_mod.get_suggestions.return_value = ["a", "b", "c", "d"]

        with mock.patch.dict(sys.modules, {
            "psutil": fake_psutil,
            "orbit.orbit.core.kill_switch": ks_mod,
            "orbit.orbit.core.agent_identity": id_mod,
            "orbit.orbit.core.proactive_context": pc_mod,
        }), mock.patch.object(self.m, "_check_ollama", return_value=True), \
                mock.patch.object(self.m, "_check_internet", return_value=True):
            s = self.m.snapshot(force=True)
        self.assertTrue(s.kill_switch_active)
        self.assertEqual(s.active_agents, ["COD"])
        self.assertEqual(s.suggestions, ["a", "b", "c"])

    def test_optional_imports_fail(self):
        fake_psutil = self._fake_snapshot_deps()
        with mock.patch.dict(sys.modules, {
            "psutil": fake_psutil,
            "orbit.orbit.core.kill_switch": None,
            "orbit.orbit.core.agent_identity": None,
            "orbit.orbit.core.proactive_context": None,
        }), mock.patch.object(self.m, "_check_ollama", return_value=False), \
                mock.patch.object(self.m, "_check_internet", return_value=False):
            s = self.m.snapshot(force=True)
        self.assertFalse(s.kill_switch_active)
        self.assertEqual(s.active_agents, [])

    def test_suggestions_non_list(self):
        fake_psutil = self._fake_snapshot_deps()
        pc_mod = mock.MagicMock()
        pc_mod.get_suggestions.return_value = "not a list"
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil, "orbit.orbit.core.proactive_context": pc_mod}), \
                mock.patch.object(self.m, "_check_ollama", return_value=False), \
                mock.patch.object(self.m, "_check_internet", return_value=False):
            s = self.m.snapshot(force=True)
        self.assertEqual(s.suggestions, [])

    def test_get_stats(self):
        self.assertIsNone(self.m.get_stats()["last_snapshot"])
        fake_psutil = self._fake_snapshot_deps()
        with mock.patch.dict(sys.modules, {"psutil": fake_psutil}), \
                mock.patch.object(self.m, "_check_ollama", return_value=False), \
                mock.patch.object(self.m, "_check_internet", return_value=False):
            self.m.snapshot(force=True)
        st = self.m.get_stats()
        self.assertEqual(st["snapshots_taken"], 1)
        self.assertIsNotNone(st["last_snapshot"])


class NetworkCheckTests(unittest.TestCase):
    def test_ollama_ok(self):
        resp = mock.MagicMock(status=200)
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        with mock.patch("urllib.request.urlopen", return_value=resp):
            self.assertTrue(ws.WorldStateManager._check_ollama())

    def test_ollama_fail(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertFalse(ws.WorldStateManager._check_ollama())

    def test_internet_ok(self):
        resp = mock.MagicMock(status=204)
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        with mock.patch("urllib.request.urlopen", return_value=resp):
            self.assertTrue(ws.WorldStateManager._check_internet())

    def test_internet_fail(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertFalse(ws.WorldStateManager._check_internet())


class SingletonTests(unittest.TestCase):
    def test_get_world_state(self):
        fake_mgr = mock.MagicMock()
        fake_mgr.snapshot.return_value = ws.WorldState()
        with mock.patch.object(ws, "_manager", None):
            with mock.patch.object(ws, "WorldStateManager", return_value=fake_mgr):
                s = ws.get_world_state()
                self.assertIsInstance(s, ws.WorldState)
                # second call uses cached manager
                ws.get_world_state()
        fake_mgr.snapshot.assert_called()

    def test_get_world_state_manager(self):
        with mock.patch.object(ws, "_manager", None):
            a = ws.get_world_state_manager()
            b = ws.get_world_state_manager()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
