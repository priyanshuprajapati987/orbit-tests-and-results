"""Deep tests for orbit/config.py re-export shim dotenv fallback (Loop 55/5)."""
import builtins
import importlib
import unittest
from unittest import mock

import orbit.config as shim


def _reload_without_dotenv():
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "dotenv" or name.startswith("dotenv."):
            raise ImportError("dotenv blocked for test")
        return real_import(name, *args, **kwargs)

    with mock.patch("builtins.__import__", side_effect=fake_import):
        return importlib.reload(shim)


class ShimTests(unittest.TestCase):
    def tearDown(self):
        importlib.reload(shim)

    def test_reexports_canonical_names(self):
        for name in ("AVAILABLE_MODELS", "DEFAULT_OLLAMA_MODEL", "OLLAMA_URL",
                     "ORBIT_API_AUTH_ENABLED", "GROQ_MODELS", "TTS_VOICE"):
            self.assertTrue(hasattr(shim, name), name)

    def test_dotenv_import_error_is_swallowed(self):
        mod = _reload_without_dotenv()
        self.assertTrue(hasattr(mod, "AVAILABLE_MODELS"))

    def test_normal_reload_works(self):
        mod = importlib.reload(shim)
        self.assertTrue(hasattr(mod, "OLLAMA_URL"))


if __name__ == "__main__":
    unittest.main()
