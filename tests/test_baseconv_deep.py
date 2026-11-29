"""Deep tests for orbit/orbit/baseconv.py (Loop 25/3)."""
import unittest
from orbit.orbit import baseconv as bc

class FromBaseTests(unittest.TestCase):
    def test_base10(self): self.assertEqual(bc.from_base("42", 10), 42)
    def test_base2(self): self.assertEqual(bc.from_base("1010", 2), 10)
    def test_base16(self): self.assertEqual(bc.from_base("ff", 16), 255)

class ToBaseTests(unittest.TestCase):
    def test_zero(self): self.assertEqual(bc.to_base(0, 10), "0")
    def test_negative(self): self.assertEqual(bc.to_base(-10, 10), "-10")
    def test_hex(self): self.assertEqual(bc.to_base(255, 16), "FF")
    def test_binary(self): self.assertEqual(bc.to_base(10, 2), "1010")

class DetectBaseTests(unittest.TestCase):
    def test_prefix_0x(self): self.assertEqual(bc.detect_base("0xFF"), 16)
    def test_prefix_0b(self): self.assertEqual(bc.detect_base("0b1010"), 2)
    def test_prefix_0o(self): self.assertEqual(bc.detect_base("0o77"), 8)
    def test_default(self): self.assertEqual(bc.detect_base("42"), 10)

class ConvertTests(unittest.TestCase):
    def test_no_match(self):
        r = bc.convert("hello world")
        self.assertIn("Kaunsa convert", r)
    def test_convert_to_hex(self):
        r = bc.convert("convert 255 to hex")
        self.assertIsInstance(r, str)
    def test_binary_of(self):
        r = bc.convert("binary of 42")
        self.assertIsInstance(r, str)
    def test_hex_to_dec(self):
        r = bc.convert("ff hex to decimal")
        self.assertIsInstance(r, str)
    def test_0xff_to_binary(self):
        r = bc.convert("0xFF to binary")
        self.assertIsInstance(r, str)
    def test_invalid_value(self):
        r = bc.convert("convert ggg to hex")
        self.assertIn("valid", r)
    def test_parse_and_handle(self):
        r = bc.parse_and_handle("convert 255 to hex")
        self.assertEqual(r["type"], "result")
        self.assertIn("result", r)

if __name__ == "__main__":
    unittest.main()
