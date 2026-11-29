"""Deep tests for orbit/orbit/core/runtime_mode.py (Loop 27/5)."""
import os, unittest
from unittest import mock
from orbit.orbit.core import runtime_mode as rm

class RuntimeModeTests(unittest.TestCase):
    def test_default_local(self):
        with mock.patch.dict(os.environ, {"ORBIT_CLOUD": "0"}):
            # re-evaluate default by constructing
            r = rm.RuntimeMode()
            self.assertEqual(r.get(), "local")
    def test_get_set(self):
        r = rm.RuntimeMode("auto")
        self.assertEqual(r.get(), "auto")
        self.assertEqual(r.set("local"), "local")
        self.assertEqual(r.get(), "local")
    def test_set_invalid(self):
        r = rm.RuntimeMode("local")
        with self.assertRaises(ValueError):
            r.set("cloud")
    def test_force_offline(self):
        r = rm.RuntimeMode("local")
        self.assertTrue(r.force_offline())
        r.set("auto")
        self.assertFalse(r.force_offline())
    def test_set_strips(self):
        r = rm.RuntimeMode("local")
        self.assertEqual(r.set("  AUTO  "), "auto")

class SingletonTests(unittest.TestCase):
    def test_get(self):
        self.assertIs(rm.get_runtime_mode(), rm._instance)

if __name__ == "__main__":
    unittest.main()
