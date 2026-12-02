"""Deep tests for orbit/orbit/core/screenshot_annotator.py no-PIL path (Loop 56/4)."""
import builtins
import importlib.util
import unittest
from unittest import mock

from orbit.orbit.core import screenshot_annotator as sa


def _load_without_pil():
    """Execute the module fresh while `PIL` import fails."""
    spec = importlib.util.spec_from_file_location("screenshot_annotator_nopil_probe", sa.__file__)
    mod = importlib.util.module_from_spec(spec)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("PIL blocked for test")
        return real_import(name, *args, **kwargs)

    with mock.patch("builtins.__import__", side_effect=fake_import):
        spec.loader.exec_module(mod)
    return mod


class NoPilTests(unittest.TestCase):
    def test_flag_false(self):
        mod = _load_without_pil()
        self.assertFalse(mod.HAS_PIL)

    def test_annotate_returns_error(self):
        mod = _load_without_pil()
        annotator = mod.ScreenshotAnnotator()
        self.assertEqual(annotator.annotate("shot.png", []), {"error": "Pillow not installed"})

    def test_singleton_without_pil(self):
        mod = _load_without_pil()
        mod._annotator = None
        a = mod.get_annotator()
        b = mod.get_annotator()
        self.assertIs(a, b)
        self.assertIsInstance(a, mod.ScreenshotAnnotator)


class RealModuleTests(unittest.TestCase):
    def test_real_module_has_pil(self):
        self.assertTrue(sa.HAS_PIL)


if __name__ == "__main__":
    unittest.main()
