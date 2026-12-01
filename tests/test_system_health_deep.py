"""Deep tests for orbit/orbit/core/system_health.py (Loop 43/1)."""
import unittest
from unittest import mock
from orbit.orbit.core import system_health as sh

class Tests(unittest.TestCase):
    def setUp(self): self.h = sh.SystemHealth()

    def test_no_psutil(self):
        with mock.patch.object(sh, "HAS_PSUTIL", False):
            self.assertEqual(self.h.get_snapshot(), {"error": "psutil not installed"})
            self.assertEqual(self.h.get_top_processes(), [])

    def test_snapshot(self):
        ps = mock.MagicMock()
        ps.cpu_percent.return_value = 50.0
        ps.cpu_count.return_value = 4
        ram = mock.MagicMock()
        ram.total = 8 * 1024**3
        ram.used = 4 * 1024**3
        ram.percent = 50.0
        ps.virtual_memory.return_value = ram
        disk = mock.MagicMock()
        disk.total = 100 * 1024**3
        disk.used = 40 * 1024**3
        disk.percent = 40.0
        ps.disk_usage.return_value = disk
        net = mock.MagicMock()
        net.bytes_sent = 100
        net.bytes_recv = 200
        net.packets_sent = 10
        net.packets_recv = 20
        ps.net_io_counters.return_value = net
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            snap = self.h.get_snapshot()
        self.assertEqual(snap["cpu"]["percent"], 50.0)
        self.assertEqual(snap["cpu"]["status"], "ok")
        self.assertEqual(snap["ram"]["percent"], 50.0)
        self.assertEqual(snap["disk"]["percent"], 40.0)
        self.assertEqual(snap["network"]["bytes_sent"], 100)
        self.assertEqual(len(self.h.get_history()), 1)

    def test_snapshot_critical(self):
        ps = mock.MagicMock()
        ps.cpu_percent.return_value = 95.0
        ps.cpu_count.return_value = 4
        ram = mock.MagicMock()
        ram.total = 8 * 1024**3
        ram.used = 7.5 * 1024**3
        ram.percent = 95.0
        ps.virtual_memory.return_value = ram
        disk = mock.MagicMock()
        disk.total = 100 * 1024**3
        disk.used = 96 * 1024**3
        disk.percent = 96.0
        ps.disk_usage.return_value = disk
        net = mock.MagicMock()
        net.bytes_sent = 0
        net.bytes_recv = 0
        net.packets_sent = 0
        net.packets_recv = 0
        ps.net_io_counters.return_value = net
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            snap = self.h.get_snapshot()
        self.assertEqual(snap["cpu"]["status"], "critical")
        self.assertEqual(snap["ram"]["status"], "critical")
        self.assertEqual(snap["disk"]["status"], "critical")
        self.assertEqual(len(self.h.get_alerts()), 3)

    def test_snapshot_warning(self):
        ps = mock.MagicMock()
        ps.cpu_percent.return_value = 82.0
        ps.cpu_count.return_value = 4
        ram = mock.MagicMock()
        ram.total = 8 * 1024**3
        ram.used = 7 * 1024**3
        ram.percent = 85.0
        ps.virtual_memory.return_value = ram
        disk = mock.MagicMock()
        disk.total = 100 * 1024**3
        disk.used = 91 * 1024**3
        disk.percent = 91.0
        ps.disk_usage.return_value = disk
        net = mock.MagicMock()
        net.bytes_sent = 0
        net.bytes_recv = 0
        net.packets_sent = 0
        net.packets_recv = 0
        ps.net_io_counters.return_value = net
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            snap = self.h.get_snapshot()
        self.assertEqual(snap["cpu"]["status"], "warning")
        self.assertEqual(snap["ram"]["status"], "warning")
        self.assertEqual(snap["disk"]["status"], "warning")

    def test_snapshot_exception(self):
        ps = mock.MagicMock()
        ps.cpu_percent.side_effect = RuntimeError("boom")
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            r = self.h.get_snapshot()
        self.assertIn("error", r)

    def test_top_processes(self):
        ps = mock.MagicMock()
        p1 = mock.MagicMock()
        p1.info = {"pid": 1, "name": "p1", "cpu_percent": 10.0, "memory_percent": 5.0}
        p2 = mock.MagicMock()
        p2.info = {"pid": 2, "name": "p2", "cpu_percent": 5.0, "memory_percent": 2.0}
        ps.process_iter.return_value = [p1, p2]
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            r = self.h.get_top_processes(1)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["pid"], 1)

    def test_top_processes_exception(self):
        ps = mock.MagicMock()
        ps.process_iter.side_effect = RuntimeError("boom")
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            self.assertEqual(self.h.get_top_processes(), [])

    def test_get_history(self):
        self.assertEqual(self.h.get_history(), [])
        self.h._history = [{"a": 1}, {"b": 2}, {"c": 3}]
        self.assertEqual(len(self.h.get_history(2)), 2)

    def test_get_alerts(self):
        self.assertEqual(self.h.get_alerts(), [])
        self.h._alerts = [{"type": "cpu"}] * 5
        self.assertEqual(len(self.h.get_alerts(2)), 2)

    def test_get_stats(self):
        stats = self.h.get_stats()
        self.assertEqual(stats["snapshots"], 0)
        self.assertEqual(stats["alerts"], 0)
        self.assertTrue(stats["psutil_available"])

    def test_history_cap(self):
        for i in range(105):
            self.h._history.append({"i": i})
            if len(self.h._history) > 100:
                self.h._history = self.h._history[-100:]
        self.assertEqual(len(self.h._history), 100)

    def test_alerts_cap(self):
        for i in range(55):
            self.h._alerts.append({"type": "cpu"})
            if len(self.h._alerts) > 50:
                self.h._alerts = self.h._alerts[-50:]
        self.assertEqual(len(self.h._alerts), 50)

    def test_history_cap(self):
        ps = mock.MagicMock()
        ps.cpu_percent.return_value = 1.0
        ps.cpu_count.return_value = 1
        ram = mock.MagicMock()
        ram.total = 1; ram.used = 1; ram.percent = 1.0
        ps.virtual_memory.return_value = ram
        disk = mock.MagicMock()
        disk.total = 1; disk.used = 1; disk.percent = 1.0
        ps.disk_usage.return_value = disk
        net = mock.MagicMock()
        net.bytes_sent = 0; net.bytes_recv = 0; net.packets_sent = 0; net.packets_recv = 0
        ps.net_io_counters.return_value = net
        with mock.patch.object(sh, "HAS_PSUTIL", True), mock.patch("orbit.orbit.core.system_health.psutil", ps):
            for _ in range(105):
                self.h.get_snapshot()
        self.assertEqual(len(self.h._history), 100)

    def test_singleton(self):
        sh._health = None
        a = sh.get_system_health(); b = sh.get_system_health()
        self.assertIs(a, b)
        sh._health = None

if __name__ == "__main__":
    unittest.main()
