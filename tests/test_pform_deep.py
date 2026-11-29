"""Deep tests for orbit/orbit/core/pform.py (Loop 27/3)."""
import unittest
from orbit.orbit.core import pform as pf

class Tests(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(pf.PLATFORM_DESKTOP, "desktop")
        self.assertEqual(pf.PLATFORM_SERVER, "server")
        self.assertEqual(pf.PLATFORM_MOBILE, "mobile")
    def test_default(self):
        pf._current_platform = pf.PLATFORM_DESKTOP
        self.assertEqual(pf.get_platform(), "desktop")
        self.assertTrue(pf.is_desktop())
    def test_set(self):
        pf.set_platform("SERVER")
        self.assertEqual(pf.get_platform(), "server")
        self.assertFalse(pf.is_desktop())
        pf.set_platform("desktop")

if __name__ == "__main__":
    unittest.main()
