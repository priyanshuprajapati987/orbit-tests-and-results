"""Deep tests for orbit/orbit/core/secret_redactor.py (Loop 45/3)."""
import unittest
from orbit.orbit.core import secret_redactor as sr

class RedactTextTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(sr.redact_text(""), "")
        self.assertEqual(sr.redact_text(None), None)
        self.assertEqual(sr.redact_text(123), 123)
    def test_sk(self):
        self.assertIn("[REDACTED]", sr.redact_text("key sk-abcdefghijklmnopqrstuvwxyz"))
    def test_api_key(self):
        self.assertIn("[REDACTED]", sr.redact_text('api_key="supersecretvalue12345"'))
    def test_bearer(self):
        self.assertIn("[REDACTED]", sr.redact_text("Bearer abcdefghijklmnopqrstuvwxyz"))
    def test_password(self):
        self.assertIn("[REDACTED]", sr.redact_text("password = mysecretpass"))
    def test_email(self):
        self.assertIn("[REDACTED]", sr.redact_text("contact a@b.com"))
    def test_clean(self):
        self.assertEqual(sr.redact_text("hello world"), "hello world")
    def test_jwt(self):
        self.assertIn("[REDACTED]", sr.redact_text("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"))
    def test_aws(self):
        self.assertIn("[REDACTED]", sr.redact_text("AKIAIOSFODNN7EXAMPLE"))
    def test_github_pat(self):
        self.assertIn("[REDACTED]", sr.redact_text("ghp_" + "a" * 36))
    def test_stripe(self):
        self.assertIn("[REDACTED]", sr.redact_text("sk_live_" + "a" * 24))
    def test_slack(self):
        self.assertIn("[REDACTED]", sr.redact_text("xoxb-1234567890-abcdefghij"))
    def test_private_key(self):
        self.assertIn("[REDACTED]", sr.redact_text("-----BEGIN RSA PRIVATE KEY-----"))
    def test_orbit_session(self):
        self.assertIn("[REDACTED]", sr.redact_text("_orbit_session=abc123def456ghi789"))
    def test_orbit_token(self):
        self.assertIn("[REDACTED]", sr.redact_text("orbit_abcdefghijklmnopqrstuvwxyz"))

class RedactValueTests(unittest.TestCase):
    def test_str(self):
        self.assertIn("[REDACTED]", sr.redact_value("sk-" + "a" * 20))
    def test_dict_header_key(self):
        r = sr.redact_value({"authorization": "Bearer token", "name": "ok"})
        self.assertEqual(r["authorization"], "[REDACTED]")
        self.assertEqual(r["name"], "ok")
    def test_dict_nested(self):
        r = sr.redact_value({"a": {"authorization": "secret"}})
        self.assertEqual(r["a"]["authorization"], "[REDACTED]")
    def test_list(self):
        r = sr.redact_value(["sk-" + "a" * 20, "clean"])
        self.assertIn("[REDACTED]", r[0])
        self.assertEqual(r[1], "clean")
    def test_tuple(self):
        r = sr.redact_value(("sk-" + "a" * 20,))
        self.assertIn("[REDACTED]", r[0])
    def test_other(self):
        self.assertEqual(sr.redact_value(42), 42)

class RedactLoggingTests(unittest.TestCase):
    def test(self):
        r = sr.redact_logging({"authorization": "secret", "msg": "hi sk-" + "a" * 20})
        self.assertEqual(r["authorization"], "[REDACTED]")
        self.assertIn("[REDACTED]", r["msg"])

class SecretRedactorTests(unittest.TestCase):
    def setUp(self):
        sr.SecretRedactor._instance = None
    def test_get_instance(self):
        a = sr.SecretRedactor.get_instance()
        b = sr.SecretRedactor.get_instance()
        self.assertIs(a, b)
    def test_redact(self):
        r = sr.SecretRedactor.get_instance()
        r.reset()
        out = r.redact("sk-" + "a" * 20)
        self.assertIn("[REDACTED]", out)
        self.assertEqual(r.stats()["redacted_items"], 1)
        # no change -> no increment
        r.redact("hello")
        self.assertEqual(r.stats()["redacted_items"], 1)
    def test_redact_dict(self):
        r = sr.SecretRedactor.get_instance()
        out = r.redact_dict({"authorization": "secret"})
        self.assertEqual(out["authorization"], "[REDACTED]")
    def test_stats(self):
        r = sr.SecretRedactor.get_instance()
        self.assertIn("patterns", r.stats())
        self.assertGreater(r.stats()["patterns"], 0)
    def test_reset(self):
        r = sr.SecretRedactor.get_instance()
        r.redact("sk-" + "a" * 20)
        r.reset()
        self.assertEqual(r.stats()["redacted_items"], 0)
    def test_get_redactor(self):
        self.assertIsInstance(sr.get_redactor(), sr.SecretRedactor)

if __name__ == "__main__":
    unittest.main()
