"""Deep tests for orbit/orbit/core/qr_generator.py (Loop 34/2)."""
import unittest
from unittest import mock
from orbit.orbit.core import qr_generator as qg

class Tests(unittest.TestCase):
    def setUp(self): self.q = qg.QRGenerator()
    def test_empty(self):
        self.assertEqual(self.q.generate(""), {"error": "text required"})
        self.assertEqual(self.q.generate_svg(""), {"error": "text required"})
    def test_too_long(self):
        long = "a" * 4297
        self.assertEqual(self.q.generate(long), {"error": "text too long (max 4296 chars)"})
        self.assertEqual(self.q.generate_svg(long), {"error": "text too long (max 4296 chars)"})
    def test_generate_success(self):
        r = self.q.generate("hello")
        self.assertEqual(r["status"], "generated")
        self.assertEqual(r["text"], "hello")
        self.assertTrue(r["image_base64"].startswith("data:image/png;base64,"))
        self.assertTrue(isinstance(r["size"], tuple))
    def test_generate_svg_success(self):
        r = self.q.generate_svg("hello")
        self.assertEqual(r["status"], "generated")
        self.assertEqual(r["text"], "hello")
        self.assertIn("svg", r)
        self.assertTrue(isinstance(r["svg"], str))
    def test_generate_exception(self):
        with mock.patch("qrcode.QRCode", side_effect=RuntimeError("boom")):
            r = self.q.generate("hi")
        self.assertEqual(r, {"error": "boom"})
    def test_generate_svg_exception(self):
        with mock.patch("qrcode.QRCode", side_effect=RuntimeError("boom")):
            r = self.q.generate_svg("hi")
        self.assertEqual(r, {"error": "boom"})
    def test_singleton(self):
        qg._qr = None
        a = qg.get_qr_generator(); b = qg.get_qr_generator()
        self.assertIs(a, b)
        qg._qr = None

if __name__ == "__main__":
    unittest.main()
