"""Deep tests for orbit/orbit/core/mesh.py (Loop 32/2)."""
import base64, unittest
from unittest import mock
from orbit.orbit.core import mesh as ms

class Tests(unittest.TestCase):
    def test_no_crypto_export(self):
        with mock.patch.object(ms, "_HAVE_CRYPTO", False):
            self.assertIsNone(ms.export_capsule("n", "code", "pass"))
    def test_no_passphrase(self):
        self.assertIsNone(ms.export_capsule("n", "code", ""))
    def test_export_import_roundtrip(self):
        cap = ms.export_capsule("skill", "print('hi')", "secret", {"v": 1})
        self.assertIsInstance(cap, str)
        r = ms.import_capsule(cap, "secret")
        self.assertEqual(r["ok"], True)
        self.assertEqual(r["name"], "skill")
        self.assertEqual(r["code"], "print('hi')")
        self.assertEqual(r["meta"], {"v": 1})
    def test_import_no_crypto(self):
        with mock.patch.object(ms, "_HAVE_CRYPTO", False):
            r = ms.import_capsule("x", "p")
        self.assertEqual(r, {"ok": False, "error": "cryptography unavailable"})
    def test_import_bad_passphrase(self):
        cap = ms.export_capsule("skill", "code", "secret")
        r = ms.import_capsule(cap, "wrong")
        self.assertFalse(r["ok"])
        self.assertIn("decrypt failed", r["error"])
    def test_import_bad_data(self):
        # non-dict payload
        import json, base64
        from cryptography.fernet import Fernet
        token = Fernet(ms._key("p")).encrypt(b'"just a string"')
        cap = base64.b64encode(token).decode("ascii")
        r = ms.import_capsule(cap, "p")
        self.assertEqual(r, {})
    def test_import_garbage(self):
        r = ms.import_capsule("notbase64!!!", "p")
        self.assertFalse(r["ok"])

if __name__ == "__main__":
    unittest.main()
