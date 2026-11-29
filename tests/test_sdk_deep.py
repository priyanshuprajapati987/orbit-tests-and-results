"""Deep tests for orbit/orbit/sdk.py (Loop 27/4)."""
import unittest
from unittest import mock
from orbit.orbit import sdk as sk

class OrbitClientTests(unittest.TestCase):
    def test_init(self):
        c = sk.OrbitClient("http://x/", api_key="k")
        self.assertEqual(c.base_url, "http://x")
        self.assertEqual(c.headers, {"X-API-Key": "k"})
    def test_init_no_key(self):
        c = sk.OrbitClient()
        self.assertEqual(c.headers, {})
    def test_health(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"ok": True}
        with mock.patch("requests.get", return_value=resp) as g:
            c = sk.OrbitClient("http://x")
            r = c.health()
        self.assertEqual(r, {"ok": True})
        g.assert_called_once_with("http://x/api/health", headers={})
    def test_chat(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"reply": "hi"}
        with mock.patch("requests.post", return_value=resp) as p:
            c = sk.OrbitClient("http://x")
            r = c.chat("hello", session_id="s1")
        self.assertEqual(r, {"reply": "hi"})
        p.assert_called_once_with("http://x/api/chat", json={"message":"hello","session_id":"s1"}, headers={})
    def test_chat_no_session(self):
        resp = mock.MagicMock()
        resp.json.return_value = {}
        with mock.patch("requests.post", return_value=resp) as p:
            c = sk.OrbitClient("http://x")
            c.chat("hi")
        p.assert_called_once_with("http://x/api/chat", json={"message":"hi"}, headers={})
    def test_docs(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"docs": []}
        with mock.patch("requests.get", return_value=resp) as g:
            c = sk.OrbitClient("http://x")
            r = c.docs()
        self.assertEqual(r, {"docs": []})
        g.assert_called_once_with("http://x/api/docs", headers={})

if __name__ == "__main__":
    unittest.main()
