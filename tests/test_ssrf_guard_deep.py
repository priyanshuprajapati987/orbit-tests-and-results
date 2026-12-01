"""Deep tests for orbit/orbit/core/ssrf_guard.py (Loop 44/2)."""
import socket, unittest
from unittest import mock
from orbit.orbit.core import ssrf_guard as sg

class Tests(unittest.TestCase):
    def setUp(self): self.g = sg.SSRFGuard()

    def test_non_http_scheme(self):
        self.assertFalse(self.g.is_safe_url("ftp://example.com"))
        self.assertFalse(self.g.is_safe_url("file:///etc/passwd"))

    def test_no_hostname(self):
        self.assertFalse(self.g.is_safe_url("http://"))

    def test_allowlist_exact(self):
        self.assertTrue(self.g.is_safe_url("https://openai.com/v1"))
        self.assertTrue(self.g.is_safe_url("https://api.openai.com/v1"))

    def test_allowlist_suffix(self):
        self.assertTrue(self.g.is_safe_url("https://sub.openai.com/x"))

    def test_localhost_allowed_port(self):
        self.assertTrue(self.g.is_safe_url("http://localhost:5000/api"))
        self.assertTrue(self.g.is_safe_url("http://127.0.0.1:11434/api"))

    def test_localhost_blocked_port(self):
        self.assertFalse(self.g.is_safe_url("http://localhost:9999/api"))
        self.assertFalse(self.g.is_safe_url("http://127.0.0.1:9999/api"))

    def test_blocked_private_ip(self):
        # mock DNS resolution to return private IP
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("192.168.1.1", 0))]):
            self.assertFalse(self.g.is_safe_url("http://evil.com/x"))

    def test_blocked_loopback_resolved(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 0))]):
            self.assertFalse(self.g.is_safe_url("http://evil.com/x"))

    def test_safe_public_ip(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]):
            self.assertTrue(self.g.is_safe_url("http://example.com/x"))

    def test_dns_failure(self):
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror("boom")):
            self.assertFalse(self.g.is_safe_url("http://evil.com/x"))

    def test_urlparse_exception(self):
        with mock.patch("orbit.orbit.core.ssrf_guard.urlparse", side_effect=Exception("boom")):
            self.assertFalse(self.g.is_safe_url("http://x"))

    def test_validate_outbound(self):
        with mock.patch.object(self.g, "is_safe_url", return_value=True):
            self.assertIsNone(self.g.validate_outbound("http://x"))
        with mock.patch.object(self.g, "is_safe_url", return_value=False):
            self.assertIn("SSRF blocked", self.g.validate_outbound("http://x"))

    def test_stats(self):
        self.g.is_safe_url("https://openai.com/x")
        stats = self.g.get_stats()
        self.assertGreaterEqual(stats["checked"], 1)

    def test_singleton(self):
        sg._singleton = None
        a = sg.get_ssrf_guard(); b = sg.get_ssrf_guard()
        self.assertIs(a, b)
        sg._singleton = None

if __name__ == "__main__":
    unittest.main()
