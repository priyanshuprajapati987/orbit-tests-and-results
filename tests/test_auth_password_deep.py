"""Deep tests for orbit/orbit/core/auth/password.py (Loop 69)."""

import unittest
from unittest import mock

from orbit.orbit.core.auth import password as pw


class ConstantTests(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(pw._ITERATIONS, 600_000)
        self.assertEqual(pw._SALT_BYTES, 16)


class HashPasswordTests(unittest.TestCase):
    def setUp(self):
        self._p = mock.patch.object(pw, "_ITERATIONS", 1000)
        self._p.start()
        self.addCleanup(mock.patch.stopall)

    def test_hash_format_and_roundtrip(self):
        stored = pw.hash_password("correcthorse")
        scheme, iters, salt_hex, hash_hex = stored.split("$")
        self.assertEqual(scheme, "pbkdf2")
        self.assertEqual(iters, "1000")
        self.assertEqual(len(salt_hex), pw._SALT_BYTES * 2)
        self.assertTrue(pw.verify_password("correcthorse", stored))

    def test_wrong_password_fails(self):
        stored = pw.hash_password("correcthorse")
        self.assertFalse(pw.verify_password("wronghorse", stored))

    def test_each_hash_uses_fresh_salt(self):
        self.assertNotEqual(pw.hash_password("correcthorse"), pw.hash_password("correcthorse"))

    def test_non_string_rejected(self):
        with self.assertRaises(ValueError):
            pw.hash_password(12345678)

    def test_short_rejected(self):
        with self.assertRaises(ValueError):
            pw.hash_password("short")

    def test_too_long_rejected(self):
        with self.assertRaises(ValueError):
            pw.hash_password("x" * 513)

    def test_max_length_allowed(self):
        self.assertTrue(pw.hash_password("x" * 512).startswith("pbkdf2$"))


class VerifyPasswordTests(unittest.TestCase):
    def setUp(self):
        self._p = mock.patch.object(pw, "_ITERATIONS", 1000)
        self._p.start()
        self.addCleanup(mock.patch.stopall)
        self.stored = pw.hash_password("correcthorse")

    def test_missing_stored(self):
        self.assertFalse(pw.verify_password("correcthorse", None))
        self.assertFalse(pw.verify_password("correcthorse", ""))

    def test_wrong_scheme(self):
        self.assertFalse(pw.verify_password("correcthorse", "bcrypt$1$aa$bb"))

    def test_malformed_fields(self):
        self.assertFalse(pw.verify_password("correcthorse", "pbkdf2$only-two"))

    def test_bad_salt_hex(self):
        self.assertFalse(pw.verify_password("correcthorse", "pbkdf2$1000$zzzz$abcd"))

    def test_bad_iteration_value(self):
        self.assertFalse(pw.verify_password("correcthorse", "pbkdf2$notanint$aa$bb"))

    def test_none_password_returns_false(self):
        self.assertFalse(pw.verify_password(None, self.stored))

    def test_empty_password_does_not_match(self):
        self.assertFalse(pw.verify_password("", self.stored))


if __name__ == "__main__":
    unittest.main()
