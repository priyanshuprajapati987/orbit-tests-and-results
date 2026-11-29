"""Deep tests for orbit/orbit/colorconv.py (Loop 25/4)."""
import unittest
from orbit.orbit import colorconv as cc

class ClampTests(unittest.TestCase):
    def test(self):
        self.assertEqual(cc._clamp(10), 10)
        self.assertEqual(cc._clamp(300), 255)
        self.assertEqual(cc._clamp(-5), 0)

class HexToRgbTests(unittest.TestCase):
    def test_6(self):
        self.assertEqual(cc.hex_to_rgb("#ff8000"), {"r":255,"g":128,"b":0,"hex":"#FF8000"})
    def test_3(self):
        self.assertEqual(cc.hex_to_rgb("#f80"), {"r":255,"g":136,"b":0,"hex":"#FF8800"})
    def test_no_hash(self):
        self.assertEqual(cc.hex_to_rgb("ff8000")["r"], 255)
    def test_bad(self):
        self.assertIsNone(cc.hex_to_rgb("#zzzzzz"))
    def test_wrong_len(self):
        self.assertIsNone(cc.hex_to_rgb("#ff"))

class RgbToHexTests(unittest.TestCase):
    def test(self):
        self.assertEqual(cc.rgb_to_hex(255,128,0), "#FF8000")
    def test_clamp(self):
        self.assertEqual(cc.rgb_to_hex(300, -1, 0), "#FF0000")

class RgbToHslTests(unittest.TestCase):
    def test_gray(self):
        r = cc.rgb_to_hsl(128,128,128)
        self.assertEqual(r["s"], 0)
    def test_red(self):
        r = cc.rgb_to_hsl(255,0,0)
        self.assertEqual(r["h"], 0.0)
        self.assertEqual(r["s"], 100.0)

class HslToRgbTests(unittest.TestCase):
    def test_red(self):
        r, g, b = cc.hsl_to_rgb(0, 100, 50)
        self.assertEqual((r,g,b), (255,0,0))
    def test_black(self):
        r, g, b = cc.hsl_to_rgb(0, 0, 0)
        self.assertEqual((r,g,b), (0,0,0))

class ConvertTests(unittest.TestCase):
    def test_no_input(self):
        r = cc.convert("hello")
        self.assertIn("Kaunsa color", r)
    def test_hex(self):
        r = cc.convert("#ff0000")
        self.assertIn("RGB", r)
    def test_hex_to_hsl(self):
        r = cc.convert("#ff0000 to hsl")
        self.assertIn("HSL", r)
    def test_rgb(self):
        r = cc.convert("255 0 0")
        self.assertIn("RGB", r)
    def test_rgb_comma(self):
        r = cc.convert("255, 0, 0")
        self.assertIn("RGB", r)
    def test_invalid_hex(self):
        r = cc.convert("#zzzzzz")
        self.assertIn("Kaunsa", r)
    def test_hsl(self):
        r = cc.convert("hsl(0, 100, 50)")
        self.assertTrue(isinstance(r, str))
    def test_parse_and_handle(self):
        r = cc.parse_and_handle("#ff0000")
        self.assertEqual(r["type"], "result")
    def test_hsl_convert(self):
        r = cc.convert("hsl 0 100 50")
        self.assertTrue(isinstance(r, str))
    def test_hsl_parens(self):
        r = cc.convert("hsl(120, 50, 50)")
        self.assertTrue(isinstance(r, str))

if __name__ == "__main__":
    unittest.main()
