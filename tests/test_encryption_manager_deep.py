"""Deep tests for orbit/orbit/core/encryption_manager.py (Loop 62/5)."""

import base64
import hashlib
import hmac
import unittest
import warnings
from unittest import mock

from orbit.orbit.core import encryption_manager as em


class HashTests(unittest.TestCase):
    def setUp(self):
        self.m = em.EncryptionManager()

    def test_sha256_without_salt(self):
        self.assertEqual(self.m.hash_sha256("abc"), hashlib.sha256(b"abc").hexdigest())

    def test_sha256_with_salt(self):
        expected = hashlib.sha256(b"saltabc").hexdigest()
        self.assertEqual(self.m.hash_sha256("abc", "salt"), expected)

    def test_sha512_without_salt(self):
        self.assertEqual(self.m.hash_sha512("abc"), hashlib.sha512(b"abc").hexdigest())

    def test_sha512_with_salt(self):
        expected = hashlib.sha512(b"saltabc").hexdigest()
        self.assertEqual(self.m.hash_sha512("abc", salt="salt"), expected)

    def test_md5_warns(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            digest = self.m.hash_md5("abc")
        self.assertEqual(digest, hashlib.md5(b"abc").hexdigest())
        self.assertTrue(any(issubclass(w.category, DeprecationWarning) for w in caught))

    def test_verify_sha256(self):
        digest = self.m.hash_sha256("abc")
        self.assertTrue(self.m.verify_hash("abc", digest))
        self.assertFalse(self.m.verify_hash("xyz", digest))

    def test_verify_sha256_with_salt(self):
        digest = self.m.hash_sha256("abc", "s")
        self.assertTrue(self.m.verify_hash("abc", digest, salt="s"))

    def test_verify_sha512(self):
        digest = self.m.hash_sha512("abc")
        self.assertTrue(self.m.verify_hash("abc", digest, algorithm="sha512"))

    def test_verify_md5(self):
        digest = hashlib.md5(b"abc").hexdigest()
        self.assertTrue(self.m.verify_hash("abc", digest, algorithm="md5"))

    def test_verify_unknown_algorithm(self):
        self.assertFalse(self.m.verify_hash("abc", "whatever", algorithm="sha1"))


class HmacTests(unittest.TestCase):
    def setUp(self):
        self.m = em.EncryptionManager()

    def test_create_hmac_sha256(self):
        expected = hmac.HMAC(b"key", b"data", hashlib.sha256).hexdigest()
        self.assertEqual(self.m.create_hmac("data", "key"), expected)

    def test_create_hmac_sha512(self):
        expected = hmac.HMAC(b"key", b"data", hashlib.sha512).hexdigest()
        self.assertEqual(self.m.create_hmac("data", "key", algorithm="sha512"), expected)

    def test_verify_hmac(self):
        sig = self.m.create_hmac("data", "key")
        self.assertTrue(self.m.verify_hmac("data", "key", sig))
        self.assertFalse(self.m.verify_hmac("data", "other", sig))

    def test_verify_hmac_sha512(self):
        sig = self.m.create_hmac("data", "key", "sha512")
        self.assertTrue(self.m.verify_hmac("data", "key", sig, "sha512"))

    def test_secure_compare(self):
        self.assertTrue(self.m.secure_compare("a", "a"))
        self.assertFalse(self.m.secure_compare("a", "b"))


class KeyTests(unittest.TestCase):
    def setUp(self):
        self.m = em.EncryptionManager()

    def test_generate_key_length(self):
        self.assertEqual(len(self.m.generate_key()), 64)
        self.assertEqual(len(self.m.generate_key(16)), 32)

    def test_generate_salt(self):
        self.assertEqual(len(self.m.generate_salt()), 32)
        self.assertEqual(len(self.m.generate_salt(8)), 16)

    def test_generate_api_key(self):
        key = self.m.generate_api_key()
        self.assertTrue(key.startswith("orbit_"))
        self.assertEqual(len(key), len("orbit_") + 48)
        self.assertTrue(self.m.generate_api_key(prefix="x").startswith("x_"))

    def test_generate_password_default(self):
        password = self.m.generate_password()
        self.assertEqual(len(password), 16)

    def test_generate_password_custom(self):
        self.assertEqual(len(self.m.generate_password(8)), 8)

    def test_generate_password_without_special(self):
        password = self.m.generate_password(32, include_special=False)
        self.assertEqual(len(password), 32)
        self.assertTrue(password.isalnum())

    def test_mask_sensitive_short(self):
        self.assertEqual(self.m.mask_sensitive("ab"), "**")

    def test_mask_sensitive_long(self):
        self.assertEqual(self.m.mask_sensitive("abcdefgh", visible_chars=3), "abc*****")


class CipherTests(unittest.TestCase):
    def setUp(self):
        self.m = em.EncryptionManager()

    def test_roundtrip(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            encrypted = self.m.simple_encrypt("hello world", "key")
        self.assertTrue(any(issubclass(w.category, DeprecationWarning) for w in caught))
        self.assertEqual(self.m.simple_decrypt(encrypted, "key"), "hello world")

    def test_decrypt_bad_base64_returns_empty(self):
        with mock.patch.object(em.base64, "b64decode", side_effect=Exception("bad")):
            self.assertEqual(self.m.simple_decrypt("whatever", "key"), "")

    def test_decrypt_invalid_utf8_returns_empty(self):
        key_hash = hashlib.sha256(b"key").digest()
        raw = bytes(b ^ key_hash[i % len(key_hash)] for i, b in enumerate(b"\xff\xfe\xfd"))
        payload = base64.b64encode(raw).decode()
        self.assertEqual(self.m.simple_decrypt(payload, "key"), "")


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(em, "_encryption_manager", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_singleton(self):
        self.assertIs(em.get_encryption_manager(), em.get_encryption_manager())

    def test_wrappers(self):
        self.assertEqual(len(em.generate_key(4)), 8)
        self.assertEqual(em.hash_sha256("abc"), hashlib.sha256(b"abc").hexdigest())
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            encrypted = em.simple_encrypt("data", "k")
        self.assertEqual(em.simple_decrypt(encrypted, "k"), "data")
        self.assertTrue(em.generate_api_key().startswith("orbit_"))
        self.assertEqual(len(em.generate_password(5)), 5)


if __name__ == "__main__":
    unittest.main()
