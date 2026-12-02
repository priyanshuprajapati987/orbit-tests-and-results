"""Deep tests for orbit/orbit/core/system_info.py no-psutil path (Loop 56/5)."""
import builtins
import importlib.util
import unittest
from unittest import mock

from orbit.orbit.core import system_info as si


def _load_without_psutil():
    """Execute the module fresh while `psutil` import fails."""
    spec = importlib.util.spec_from_file_location("system_info_nopsutil_probe", si.__file__)
    mod = importlib.util.module_from_spec(spec)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "psutil" or name.startswith("psutil."):
            raise ImportError("psutil blocked for test")
        return real_import(name, *args, **kwargs)

    with mock.patch("builtins.__import__", side_effect=fake_import):
        spec.loader.exec_module(mod)
    return mod


class NoPsutilTests(unittest.TestCase):
    def test_flag_false(self):
        mod = _load_without_psutil()
        self.assertFalse(mod.HAS_PSUTIL)

    def test_get_info_without_psutil(self):
        mod = _load_without_psutil()
        info = mod.SystemInfo().get_info()
        self.assertIn("os", info)
        self.assertIn("paths", info)
        self.assertNotIn("cpu", info)
        self.assertNotIn("ram", info)
        self.assertNotIn("disk", info)

    def test_singleton_without_psutil(self):
        mod = _load_without_psutil()
        mod._info = None
        a = mod.get_system_info()
        b = mod.get_system_info()
        self.assertIs(a, b)
        self.assertIsInstance(a, mod.SystemInfo)


class RealModuleTests(unittest.TestCase):
    def test_real_module_has_psutil(self):
        self.assertTrue(si.HAS_PSUTIL)


if __name__ == "__main__":
    unittest.main()
