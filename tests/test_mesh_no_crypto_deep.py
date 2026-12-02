"""Deep tests for orbit/orbit/core/mesh.py no-crypto import path (Loop 54/5)."""
import builtins
import importlib.util
import unittest
from unittest import mock

from orbit.orbit.core import mesh as ms


def _load_without_crypto():
    """Execute mesh.py in a fresh module object while cryptography import fails."""
    spec = importlib.util.spec_from_file_location("mesh_no_crypto_probe", ms.__file__)
    mod = importlib.util.module_from_spec(spec)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "cryptography" or name.startswith("cryptography."):
            raise ImportError("cryptography blocked for test")
        return real_import(name, *args, **kwargs)

    with mock.patch("builtins.__import__", side_effect=fake_import):
        spec.loader.exec_module(mod)
    return mod


class NoCryptoTests(unittest.TestCase):
    def test_import_sets_flag_false(self):
        mod = _load_without_crypto()
        self.assertFalse(mod._HAVE_CRYPTO)

    def test_export_returns_none(self):
        mod = _load_without_crypto()
        self.assertIsNone(mod.export_capsule("n", "code", "pass"))
        self.assertIsNone(mod.export_capsule("n", "code", "pass", {"v": 1}))

    def test_import_reports_unavailable(self):
        mod = _load_without_crypto()
        self.assertEqual(mod.import_capsule("x", "p"),
                         {"ok": False, "error": "cryptography unavailable"})


class WithCryptoTests(unittest.TestCase):
    def test_real_module_still_has_crypto(self):
        self.assertTrue(ms._HAVE_CRYPTO)


if __name__ == "__main__":
    unittest.main()
