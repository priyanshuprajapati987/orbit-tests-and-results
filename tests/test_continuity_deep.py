"""Deep tests for orbit/orbit/core/continuity.py (Loop 33/3)."""
import base64, unittest
from unittest import mock
from orbit.orbit.core import continuity as cn

class Tests(unittest.TestCase):
    def test_gather_smart_memory(self):
        import sys, types
        fake = types.ModuleType("orbit.orbit.core.smart_memory")
        sm = types.SimpleNamespace()
        sm._data = {"k": "v"}
        fake.get_smart_memory = lambda: sm
        sys.modules["orbit.orbit.core.smart_memory"] = fake
        sys.modules["orbit.orbit.core"].smart_memory = fake
        try:
            d = cn._gather()
            self.assertIn("smart_memory", d)
        finally:
            del sys.modules["orbit.orbit.core.smart_memory"]
            del sys.modules["orbit.orbit.core"].smart_memory

    def test_gather_personalization(self):
        import sys, types
        fake = types.ModuleType("orbit.orbit.core.personalization")
        fake.build_personalization_context = lambda: {"k": "v"}
        sys.modules["orbit.orbit.core.personalization"] = fake
        sys.modules["orbit.orbit.core"].personalization = fake
        try:
            d = cn._gather()
            self.assertIn("personalization", d)
        finally:
            del sys.modules["orbit.orbit.core.personalization"]
            del sys.modules["orbit.orbit.core"].personalization

    def test_gather_companion(self):
        import sys, types
        fake = types.ModuleType("orbit.orbit.core.companion_memory")
        cm = types.SimpleNamespace()
        cm.timeline = lambda n: [{"text": "t"}]
        fake.get_companion_memory = lambda: cm
        sys.modules["orbit.orbit.core.companion_memory"] = fake
        sys.modules["orbit.orbit.core"].companion_memory = fake
        try:
            d = cn._gather()
            self.assertIn("companion_memory", d)
        finally:
            del sys.modules["orbit.orbit.core.companion_memory"]
            del sys.modules["orbit.orbit.core"].companion_memory

    def test_gather_empty(self):
        # all imports fail
        with mock.patch("builtins.__import__", side_effect=ImportError("no")):
            d = cn._gather()
        self.assertEqual(d, {})

    def test_export_no_crypto(self):
        with mock.patch.object(cn, "_HAVE_CRYPTO", False):
            self.assertIsNone(cn.export_package("pass"))

    def test_export_no_passphrase(self):
        self.assertIsNone(cn.export_package(""))

    def test_export_import_roundtrip(self):
        pkg = cn.export_package("secret")
        self.assertIsInstance(pkg, str)
        r = cn.import_package(pkg, "secret")
        self.assertTrue(r["ok"])
        self.assertIn("data", r)

    def test_import_no_crypto(self):
        with mock.patch.object(cn, "_HAVE_CRYPTO", False):
            r = cn.import_package("x", "p")
        self.assertEqual(r, {"ok": False, "error": "cryptography unavailable"})

    def test_import_bad_passphrase(self):
        pkg = cn.export_package("secret")
        r = cn.import_package(pkg, "wrong")
        self.assertFalse(r["ok"])
        self.assertIn("decrypt failed", r["error"])

    def test_import_garbage(self):
        r = cn.import_package("notbase64!!!", "p")
        self.assertFalse(r["ok"])

if __name__ == "__main__":
    unittest.main()
