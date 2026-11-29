"""Deep tests for orbit/orbit/core/color_picker.py (Loop 24/4)."""
import unittest
from unittest import mock
from orbit.orbit.core import color_picker as cp

class GetPyautoguiTests(unittest.TestCase):
    def test_success_import(self):
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None
        pag = cp._get_pyautogui()
        self.assertIsNotNone(pag)
        self.assertTrue(cp.HAS_PYAUTOGUI)
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None

    def test_import_failure(self):
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None
        real_import = __import__
        def fake(name, *a, **k):
            if name == "pyautogui":
                raise ImportError("no")
            return real_import(name, *a, **k)
        with mock.patch("builtins.__import__", side_effect=fake):
            pag = cp._get_pyautogui()
        self.assertIsNone(pag)
        self.assertFalse(cp.HAS_PYAUTOGUI)
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None

class GetPixelColorTests(unittest.TestCase):
    def test_no_pyautogui(self):
        cp.HAS_PYAUTOGUI = False
        cp._pyautogui = None
        c = cp.ColorPicker()
        self.assertEqual(c.get_pixel_color(0,0), {"error": "pyautogui not installed"})
    def test_success(self):
        pag = mock.MagicMock()
        img = mock.MagicMock()
        img.getpixel.return_value = (255, 128, 0)
        pag.screenshot.return_value = img
        cp._pyautogui = pag
        cp.HAS_PYAUTOGUI = True
        c = cp.ColorPicker()
        r = c.get_pixel_color(10, 20)
        self.assertEqual(r["rgb"], {"r":255,"g":128,"b":0})
        self.assertEqual(r["hex"], "#ff8000")
        self.assertEqual(r["position"], {"x":10,"y":20})
        self.assertIn("hsl", r)
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None
    def test_exception(self):
        pag = mock.MagicMock()
        pag.screenshot.side_effect = RuntimeError("boom")
        cp._pyautogui = pag
        cp.HAS_PYAUTOGUI = True
        c = cp.ColorPicker()
        self.assertEqual(c.get_pixel_color(0,0), {"error": "boom"})
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None

class GetMouseColorTests(unittest.TestCase):
    def test_no_pyautogui(self):
        cp.HAS_PYAUTOGUI = False
        cp._pyautogui = None
        c = cp.ColorPicker()
        self.assertEqual(c.get_mouse_color(), {"error": "pyautogui not installed"})
    def test_success(self):
        pag = mock.MagicMock()
        pos = mock.MagicMock()
        pos.x = 5; pos.y = 6
        pag.position.return_value = pos
        img = mock.MagicMock()
        img.getpixel.return_value = (0,0,0)
        pag.screenshot.return_value = img
        cp._pyautogui = pag
        cp.HAS_PYAUTOGUI = True
        c = cp.ColorPicker()
        r = c.get_mouse_color()
        self.assertEqual(r["position"], {"x":5,"y":6})
        cp._pyautogui = None
        cp.HAS_PYAUTOGUI = None

class RgbToHslTests(unittest.TestCase):
    def test_black(self):
        c = cp.ColorPicker()
        self.assertEqual(c._rgb_to_hsl(0,0,0), {"h":0,"s":0,"l":0})
    def test_white(self):
        c = cp.ColorPicker()
        self.assertEqual(c._rgb_to_hsl(255,255,255), {"h":0,"s":0,"l":100})
    def test_red(self):
        c = cp.ColorPicker()
        r = c._rgb_to_hsl(255,0,0)
        self.assertEqual(r["h"], 0)
        self.assertEqual(r["s"], 100)
        self.assertEqual(r["l"], 50)
    def test_green(self):
        c = cp.ColorPicker()
        r = c._rgb_to_hsl(0,255,0)
        self.assertEqual(r["h"], 120)
    def test_blue(self):
        c = cp.ColorPicker()
        r = c._rgb_to_hsl(0,0,255)
        self.assertEqual(r["h"], 240)

class HexToRgbTests(unittest.TestCase):
    def test_valid(self):
        c = cp.ColorPicker()
        self.assertEqual(c.hex_to_rgb("#ff8000"), {"r":255,"g":128,"b":0})
    def test_no_hash(self):
        c = cp.ColorPicker()
        self.assertEqual(c.hex_to_rgb("ff8000"), {"r":255,"g":128,"b":0})
    def test_invalid(self):
        c = cp.ColorPicker()
        self.assertEqual(c.hex_to_rgb("zzz"), {"error":"Invalid hex color"})

class RgbToHexTests(unittest.TestCase):
    def test(self):
        c = cp.ColorPicker()
        self.assertEqual(c.rgb_to_hex(255,128,0), "#ff8000")

class SingletonTests(unittest.TestCase):
    def test(self):
        cp._color = None
        a = cp.get_color_picker(); b = cp.get_color_picker()
        self.assertIs(a,b)
        cp._color = None

if __name__ == "__main__":
    unittest.main()
