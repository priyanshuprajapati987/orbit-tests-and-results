"""Deep tests for orbit/orbit/password_gen.py (Loop 46/5)."""
import re
import string
import unittest
from unittest import mock

from orbit.orbit import password_gen as pg


class GenerateTests(unittest.TestCase):
    def test_defaults(self):
        import itertools
        cyc = itertools.cycle("aA1!bB2@")
        with mock.patch.object(pg.secrets, "choice", side_effect=lambda seq: next(cyc)):
            r = pg.generate()
        self.assertEqual(len(r), 1)
        item = r[0]
        self.assertEqual(len(item["password"]), pg.DEFAULT_LENGTH)
        self.assertEqual(item["length"], pg.DEFAULT_LENGTH)
        self.assertTrue(item["has_upper"])
        self.assertTrue(item["has_lower"])
        self.assertTrue(item["has_digit"])
        self.assertTrue(item["has_symbol"])
        self.assertIsInstance(item["entropy"], float)

    def test_length_clamped_low(self):
        r = pg.generate(length=1)
        self.assertEqual(r[0]["length"], pg.MIN_LENGTH)

    def test_length_clamped_high(self):
        r = pg.generate(length=999)
        self.assertEqual(r[0]["length"], pg.MAX_LENGTH)

    def test_count_clamped_low(self):
        r = pg.generate(length=8, count=0)
        self.assertEqual(len(r), 1)

    def test_count_clamped_high(self):
        r = pg.generate(length=8, count=100)
        self.assertEqual(len(r), 50)

    def test_no_charset_fallback(self):
        r = pg.generate(length=32, use_upper=False, use_lower=False,
                        use_digits=False, use_symbols=False)
        pw = r[0]["password"]
        self.assertEqual(len(pw), 32)
        allowed = set(string.ascii_lowercase + string.digits)
        self.assertTrue(set(pw).issubset(allowed))
        self.assertFalse(r[0]["has_upper"])
        self.assertFalse(r[0]["has_symbol"])

    def test_exclude_similar(self):
        # Force every char to be drawn from the similar set so stripping is visible
        with mock.patch.object(pg.secrets, "choice", side_effect=lambda seq: seq[0]):
            r = pg.generate(length=8, exclude_similar=True)
        pw = r[0]["password"]
        for c in "il1Lo0O":
            self.assertNotIn(c, pw)

    def test_only_upper(self):
        r = pg.generate(length=10, use_lower=False, use_digits=False, use_symbols=False)
        self.assertTrue(r[0]["has_upper"])
        self.assertFalse(r[0]["has_lower"])

    def test_entropy_formula(self):
        r = pg.generate(length=12, use_upper=False, use_lower=False,
                        use_digits=True, use_symbols=False)
        chars_len = len(string.digits)
        expected = round(12 * (chars_len.bit_length() / 2), 1)
        self.assertEqual(r[0]["entropy"], expected)


class GeneratePinTests(unittest.TestCase):
    def test_default(self):
        pin = pg.generate_pin()
        self.assertEqual(len(pin), 6)
        self.assertTrue(pin.isdigit())

    def test_clamp_low(self):
        self.assertEqual(len(pg.generate_pin(1)), 3)

    def test_clamp_high(self):
        self.assertEqual(len(pg.generate_pin(50)), 20)

    def test_custom(self):
        self.assertEqual(len(pg.generate_pin(10)), 10)


class StrengthTests(unittest.TestCase):
    def test_very_weak(self):
        r = pg.strength("")
        self.assertEqual(r["label"], "Very Weak")
        self.assertEqual(r["length"], 0)
        self.assertLess(r["score"], 20)

    def test_weak(self):
        r = pg.strength("abcdefg")
        self.assertEqual(r["label"], "Weak")

    def test_medium(self):
        r = pg.strength("aaaaa8888")
        self.assertEqual(r["label"], "Medium")

    def test_strong(self):
        r = pg.strength("Abcdefg1")
        self.assertEqual(r["label"], "Strong")

    def test_very_strong(self):
        r = pg.strength("Abcdefgh1234!@#$XYZ")
        self.assertEqual(r["label"], "Very Strong")
        self.assertEqual(r["score"], 100)

    def test_score_capped(self):
        r = pg.strength("aB3!" * 10)
        self.assertLessEqual(r["score"], 100)

    def test_all_unique_bonus(self):
        r = pg.strength("abcdefgh")
        # 8 distinct chars -> bonus applies
        self.assertGreaterEqual(r["score"], 10)


class FormatTests(unittest.TestCase):
    def test_format_password(self):
        out = pg.format_password({"password": "abc123", "length": 6, "entropy": 12.5})
        self.assertIn("abc123", out)
        self.assertIn("6 chars", out)
        self.assertIn("12.5", out)

    def test_format_strength(self):
        out = pg.format_strength({"score": 50, "label": "Medium", "length": 10})
        self.assertIn("Medium", out)
        self.assertIn("50/100", out)
        self.assertIn("█", out)
        self.assertIn("░", out)

    def test_format_result(self):
        self.assertEqual(pg.format_result({"result": "hello"}), "hello")


class ParseTextTests(unittest.TestCase):
    def test_pin_with_digits(self):
        r = pg.parse_text("generate a pin 4")
        self.assertEqual(r["type"], "pin")
        m = re.search(r"`(\d+)`", r["result"])
        self.assertEqual(len(m.group(1)), 4)
        self.assertIn("4 digits", r["result"])

    def test_pin_no_digits(self):
        r = pg.parse_text("give me a pin")
        self.assertEqual(r["type"], "pin")
        self.assertIn("6 digits", r["result"])

    def test_strength_keyword(self):
        r = pg.parse_text("password strength Abcdefgh1234!@#$")
        self.assertEqual(r["type"], "strength")
        self.assertIn("Password Check", r["result"])
        self.assertIn("*" * len("Abcdefgh1234!@#$"), r["result"])

    def test_strength_no_text_falls_through(self):
        # "check password" strips to empty -> falls through to password generation
        r = pg.parse_text("check password")
        self.assertEqual(r["type"], "password")

    def test_password_with_length(self):
        r = pg.parse_text("generate password 24 characters")
        self.assertEqual(r["type"], "password")
        m = re.search(r"`([^`]+)`", r["result"])
        self.assertEqual(len(m.group(1)), 24)

    def test_password_no_symbol_no_upper_no_number(self):
        r = pg.parse_text("password 20 chars no symbol no upper no number")
        self.assertEqual(r["type"], "password")
        pw = re.search(r"`([^`]+)`", r["result"]).group(1)
        self.assertEqual(len(pw), 20)
        self.assertFalse(any(c.isupper() for c in pw))
        self.assertFalse(any(c.isdigit() for c in pw))
        self.assertFalse(any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in pw))

    def test_password_no_capital_no_special(self):
        r = pg.parse_text("password 16 characters no capital no special")
        self.assertEqual(r["type"], "password")
        pw = re.search(r"`([^`]+)`", r["result"]).group(1)
        self.assertTrue(pw.islower() or pw.isalnum())
        self.assertFalse(any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in pw))

    def test_multiple_passwords_listing(self):
        with mock.patch.object(pg, "generate", return_value=[
            {"password": "Aa1!", "length": 4, "has_upper": True, "has_lower": True,
             "has_digit": True, "has_symbol": True, "entropy": 10.0},
            {"password": "Bb2@", "length": 4, "has_upper": True, "has_lower": True,
             "has_digit": True, "has_symbol": True, "entropy": 10.0},
        ]):
            r = pg.parse_text("password 4 chars")
        self.assertEqual(r["type"], "password")
        self.assertIn("2 Passwords", r["result"])
        self.assertIn("Aa1!", r["result"])
        self.assertIn("Bb2@", r["result"])

    def test_case_insensitive(self):
        r = pg.parse_text("GENERATE PIN 8")
        self.assertEqual(r["type"], "pin")
        self.assertIn("8 digits", r["result"])


if __name__ == "__main__":
    unittest.main()
