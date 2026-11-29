"""Deep tests for orbit/orbit/core/tenant_context.py (Loop 27/1)."""
import unittest
from orbit.orbit.core import tenant_context as tc

class Tests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(tc.get_tenant(), "default")
    def test_set_get(self):
        tc.set_tenant("acme")
        self.assertEqual(tc.get_tenant(), "acme")
        tc.set_tenant("default")
    def test_scoped_path(self):
        tc.set_tenant("t1")
        self.assertEqual(tc.tenant_scoped_path("/data"), "/data/t1")
        tc.set_tenant("default")
    def test_scoped_path_explicit(self):
        self.assertEqual(tc.tenant_scoped_path("/data", "t2"), "/data/t2")

if __name__ == "__main__":
    unittest.main()
