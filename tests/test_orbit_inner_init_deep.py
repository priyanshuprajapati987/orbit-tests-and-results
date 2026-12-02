"""Deep tests for orbit/orbit/__init__.py dotenv fallback (Loop 55/4)."""
import builtins
import importlib
import unittest
from unittest import mock

import orbit.orbit as pkg


def _reload_without_dotenv():
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "dotenv" or name.startswith("dotenv."):
            raise ImportError("dotenv blocked for test")
        return real_import(name, *args, **kwargs)

    with mock.patch("builtins.__import__", side_effect=fake_import):
        return importlib.reload(pkg)


class PackageInitTests(unittest.TestCase):
    def tearDown(self):
        # Restore the normal import behaviour for later tests in the session.
        importlib.reload(pkg)

    def test_metadata(self):
        self.assertEqual(pkg.__version__, "3.7.0")
        self.assertEqual(pkg.__codename__, "Demons Army")

    def test_dotenv_import_error_is_swallowed(self):
        mod = _reload_without_dotenv()
        self.assertEqual(mod.__version__, "3.7.0")

    def test_normal_reload_works(self):
        mod = importlib.reload(pkg)
        self.assertEqual(mod.__codename__, "Demons Army")


if __name__ == "__main__":
    unittest.main()
