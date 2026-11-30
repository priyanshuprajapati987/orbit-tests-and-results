"""Deep tests for orbit/orbit/core/system_info.py (Loop 35/3)."""
import unittest
from unittest import mock
from orbit.orbit.core import system_info as si

class Tests(unittest.TestCase):
    def setUp(self): self.s = si.SystemInfo()
    def test_get_info_structure(self):
        info = self.s.get_info()
        self.assertIn("os", info)
        self.assertIn("paths", info)
        self.assertIn("system", info["os"])
        self.assertIn("home", info["paths"])
    def test_os_fields(self):
        info = self.s.get_info()
        osi = info["os"]
        self.assertIn("release", osi)
        self.assertIn("version", osi)
        self.assertIn("machine", osi)
        self.assertIn("processor", osi)
        self.assertIn("python", osi)
    def test_paths(self):
        info = self.s.get_info()
        p = info["paths"]
        self.assertIn("desktop", p)
        self.assertIn("downloads", p)
        self.assertIn("documents", p)
    def test_psutil_branch(self):
        # HAS_PSUTIL is True in this env; check cpu/ram/disk present
        if si.HAS_PSUTIL:
            info = self.s.get_info()
            self.assertIn("cpu", info)
            self.assertIn("ram", info)
            self.assertIn("disk", info)
            self.assertIn("boot_time", info)
    def test_disk_fallback(self):
        # mock psutil.disk_usage to fail for all anchors
        if not si.HAS_PSUTIL:
            self.skipTest("no psutil")
        with mock.patch("psutil.disk_usage", side_effect=OSError("no")):
            info = self.s.get_info()
        self.assertEqual(info["disk"], {"total_gb": 0, "used_gb": 0, "free_gb": 0})
    def test_app_root_exception(self):
        if not si.HAS_PSUTIL:
            self.skipTest("no psutil")
        with mock.patch("orbit.orbit.core.runtime_paths.app_root", side_effect=RuntimeError("boom")):
            info = self.s.get_info()
        self.assertIn("disk", info)
    def test_singleton(self):
        si._info = None
        a = si.get_system_info(); b = si.get_system_info()
        self.assertIs(a, b)
        si._info = None

if __name__ == "__main__":
    unittest.main()
