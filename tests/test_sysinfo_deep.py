"""Deep tests for orbit/orbit/sysinfo.py (Loop 42/1)."""
import unittest
from unittest import mock
from orbit.orbit import sysinfo as si

class GetInfoTests(unittest.TestCase):
    def _psutil(self):
        ps = mock.MagicMock()
        ps.cpu_count.side_effect = lambda logical=None: 4 if logical else 2
        ps.cpu_percent.return_value = 10.0
        ps.cpu_freq.return_value = mock.MagicMock(_asdict=lambda: {"current": 2400.0})
        mem = mock.MagicMock()
        mem._asdict.return_value = {"total": 8 * 1024**3, "available": 4 * 1024**3, "used": 4 * 1024**3, "percent": 50.0}
        ps.virtual_memory.return_value = mem
        disk = mock.MagicMock()
        disk._asdict.return_value = {"total": 100 * 1024**3, "used": 40 * 1024**3, "free": 60 * 1024**3, "percent": 40.0}
        ps.disk_usage.return_value = disk
        ps.boot_time.return_value = 0.0
        ps.net_io_counters.return_value = mock.MagicMock(bytes_sent=1024**2, bytes_recv=2 * 1024**2)
        return ps

    def test_get_info(self):
        ps = self._psutil()
        with mock.patch("orbit.orbit.sysinfo.psutil", ps), mock.patch("platform.system", return_value="Windows"), mock.patch("platform.version", return_value="10"), mock.patch("platform.release", return_value="10"), mock.patch("platform.machine", return_value="x86"), mock.patch("platform.processor", return_value="Intel"), mock.patch("platform.node", return_value="host"), mock.patch("platform.python_version", return_value="3.12"), mock.patch("datetime.datetime") as dt:
            dt.now.return_value = __import__("datetime").datetime(2020, 1, 2)
            dt.fromtimestamp.return_value = __import__("datetime").datetime(2020, 1, 1)
            info = si.get_info()
        self.assertEqual(info["os"], "Windows")
        self.assertEqual(info["cpu"]["cores_physical"], 2)
        self.assertEqual(info["cpu"]["cores_logical"], 4)
        self.assertEqual(info["memory"]["total_gb"], 8.0)
        self.assertEqual(info["disk"]["total_gb"], 100.0)
        self.assertIn("uptime_days", info)
        self.assertIn("network", info)

    def test_boot_time_exception(self):
        ps = self._psutil()
        ps.boot_time.side_effect = Exception("boom")
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            info = si.get_info()
        self.assertNotIn("uptime_days", info)

    def test_net_io_exception(self):
        ps = self._psutil()
        ps.net_io_counters.side_effect = Exception("boom")
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            info = si.get_info()
        self.assertNotIn("network", info)

    def test_cpu_freq_none(self):
        ps = self._psutil()
        ps.cpu_freq.return_value = None
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            info = si.get_info()
        self.assertEqual(info["cpu"]["frequency_mhz"], {})

class BatteryTests(unittest.TestCase):
    def test_no_battery(self):
        ps = mock.MagicMock()
        ps.sensors_battery.return_value = None
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            self.assertIsNone(si.get_battery())
    def test_battery(self):
        ps = mock.MagicMock()
        batt = mock.MagicMock()
        batt.percent = 80
        batt.power_plugged = True
        batt.secsleft = 3600
        ps.sensors_battery.return_value = batt
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            r = si.get_battery()
        self.assertEqual(r["percent"], 80)
        self.assertTrue(r["plugged"])
        self.assertEqual(r["remaining_minutes"], 60)
    def test_battery_secsleft_minus1(self):
        ps = mock.MagicMock()
        batt = mock.MagicMock()
        batt.percent = 50
        batt.power_plugged = False
        batt.secsleft = -1
        ps.sensors_battery.return_value = batt
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            r = si.get_battery()
        self.assertIsNone(r["remaining_minutes"])
    def test_battery_exception(self):
        ps = mock.MagicMock()
        ps.sensors_battery.side_effect = Exception("boom")
        with mock.patch("orbit.orbit.sysinfo.psutil", ps):
            self.assertIsNone(si.get_battery())

class FormatTests(unittest.TestCase):
    def test_format_info(self):
        info = {
            "os": "Windows", "os_release": "10", "hostname": "host",
            "cpu": {"cores_physical": 2, "cores_logical": 4, "frequency_mhz": {"current": 2400.0}, "usage_percent": 10.0},
            "memory": {"used_gb": 4.0, "total_gb": 8.0, "percent": 50.0},
            "disk": {"used_gb": 40.0, "total_gb": 100.0, "percent": 40.0},
            "uptime_days": 5.0,
            "network": {"bytes_sent_mb": 1.0, "bytes_recv_mb": 2.0},
            "python_version": "3.12",
        }
        with mock.patch("orbit.orbit.sysinfo.get_info", return_value=info), mock.patch("orbit.orbit.sysinfo.get_battery", return_value={"percent": 80, "plugged": True, "remaining_minutes": 60}):
            r = si.format_info()
        self.assertIn("System Information:", r)
        self.assertIn("Battery:", r)
    def test_format_battery_no(self):
        with mock.patch("orbit.orbit.sysinfo.get_battery", return_value=None):
            self.assertEqual(si.format_battery(), "🔋 Battery info available nahi hai.")
    def test_format_battery(self):
        with mock.patch("orbit.orbit.sysinfo.get_battery", return_value={"percent": 50, "plugged": False, "remaining_minutes": 30}):
            r = si.format_battery()
        self.assertIn("50%", r)
        self.assertIn("On battery", r)
    def test_format_cpu(self):
        info = {"cpu": {"cores_physical": 2, "cores_logical": 4, "frequency_mhz": {"current": 2400.0}, "usage_percent": 10.0}, "processor": "Intel"}
        with mock.patch("orbit.orbit.sysinfo.get_info", return_value=info):
            r = si.format_cpu()
        self.assertIn("CPU:", r)

class ParseTextTests(unittest.TestCase):
    def test_battery(self):
        with mock.patch("orbit.orbit.sysinfo.format_battery", return_value="b"):
            self.assertEqual(si.parse_text("battery status"), {"type": "battery", "result": "b"})
    def test_cpu(self):
        with mock.patch("orbit.orbit.sysinfo.format_cpu", return_value="c"):
            self.assertEqual(si.parse_text("cpu info"), {"type": "cpu", "result": "c"})
    def test_memory(self):
        with mock.patch("orbit.orbit.sysinfo.get_info", return_value={"memory": {"a": 1}}):
            r = si.parse_text("memory")
        self.assertEqual(r["type"], "memory")
    def test_disk(self):
        with mock.patch("orbit.orbit.sysinfo.get_info", return_value={"disk": {"a": 1}}):
            r = si.parse_text("disk")
        self.assertEqual(r["type"], "disk")
    def test_info(self):
        with mock.patch("orbit.orbit.sysinfo.format_info", return_value="i"):
            self.assertEqual(si.parse_text("hello"), {"type": "info", "result": "i"})

if __name__ == "__main__":
    unittest.main()
