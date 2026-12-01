"""Deep tests for orbit/orbit/core/password_generator.py (Loop 42/2)."""
import math, unittest
from orbit.orbit.core import password_generator as pg

class Tests(unittest.TestCase):
    def setUp(self): self.g = pg.PasswordGenerator()
    def test_bad_length(self):
        self.assertEqual(self.g.generate("abc"), {"error": "length must be an integer 8..256"})
        self.assertEqual(self.g.generate(7), {"error": "length must be 8..256"})
        self.assertEqual(self.g.generate(257), {"error": "length must be 8..256"})
    def test_no_chars(self):
        r = self.g.generate(10, use_upper=False, use_lower=False, use_digits=False, use_symbols=False)
        self.assertEqual(r, {"error": "No characters available"})
    def test_exclude(self):
        # exclude all lowercase
        r = self.g.generate(8, use_upper=False, use_lower=True, use_digits=False, use_symbols=False, exclude="abcdefghijklmnopqrstuvwxyz")
        self.assertEqual(r, {"error": "No characters available"})
    def test_generate(self):
        r = self.g.generate(12)
        self.assertEqual(len(r["password"]), 12)
        self.assertEqual(r["length"], 12)
        self.assertIn(r["strength"], ["weak", "medium", "strong", "very strong"])
        self.assertGreater(r["entropy_bits"], 0)
    def test_strength_weak(self):
        # small pool -> weak
        r = self.g.generate(8, use_upper=False, use_lower=True, use_digits=False, use_symbols=False)
        self.assertEqual(r["strength"], "weak")
    def test_strength_very_strong(self):
        r = self.g.generate(32)
        self.assertEqual(r["strength"], "very strong")
    def test_passphrase_bad(self):
        self.assertEqual(self.g.generate_passphrase("abc"), {"error": "words must be an integer 3..12"})
        self.assertEqual(self.g.generate_passphrase(2), {"error": "words must be 3..12"})
        self.assertEqual(self.g.generate_passphrase(13), {"error": "words must be 3..12"})
    def test_passphrase(self):
        r = self.g.generate_passphrase(4)
        self.assertEqual(r["words"], 4)
        self.assertEqual(r["strength"], "strong")
        self.assertEqual(len(r["passphrase"].split("-")), 4)
    def test_singleton(self):
        pg._pw = None
        a = pg.get_password_generator(); b = pg.get_password_generator()
        self.assertIs(a, b)
        pg._pw = None

if __name__ == "__main__":
    unittest.main()
