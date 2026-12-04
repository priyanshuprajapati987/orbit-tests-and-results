"""Gap coverage tests for orbit/orbit/tunnel.py (Loop 66/6)."""

import sys
import types
import unittest
from unittest import mock

from orbit.orbit import tunnel as tn


class FakeConn:
    def __init__(self, recv_chunks=None):
        self.sent = []
        self._recv = list(recv_chunks or [])

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, n):
        return self._recv.pop(0) if self._recv else b""

    def close(self):
        pass

    def settimeout(self, t):
        pass

    def setsockopt(self, *a, **k):
        pass


class TunnelGapCoverageTests(unittest.TestCase):
    def test_verify_tunnel_token_exception_returns_false(self):
        class Bad:
            def split(self, *a, **k):
                raise RuntimeError("boom")

        self.assertFalse(tn._verify_tunnel_token(Bad()))  # type: ignore[arg-type]

    def test_handle_client_close_exception_logged(self):
        class BadClose(FakeConn):
            def close(self):
                raise RuntimeError("close boom")

        c = BadClose([b'{"cmd":"auth","args":{"token":"bad"}}\n'])
        with self.assertLogs("orbit.orbit.tunnel", level="ERROR") as cm:
            tn._handle_client(c, ("9.9.9.9", 1))
        self.assertTrue(any("close failed" in m.lower() for m in cm.output))

    def test_notes_and_focus_exception_handlers(self):
        bad_notes = types.SimpleNamespace(get_all=mock.Mock(side_effect=RuntimeError("nlist")))
        with mock.patch.dict(sys.modules, {"orbit.orbit.notes": bad_notes}):
            r = tn._process_request({"cmd": "notes_list", "args": {}}, ("1.2.3.4", 1))
        self.assertEqual(r["status"], "error")
        self.assertIn("nlist", r["msg"])

        bad_notes2 = types.SimpleNamespace(add=mock.Mock(side_effect=RuntimeError("nadd")))
        with mock.patch.dict(sys.modules, {"orbit.orbit.notes": bad_notes2}):
            r = tn._process_request({"cmd": "notes_add", "args": {"title": "t", "body": "b"}}, ("1.2.3.4", 1))
        self.assertEqual(r["status"], "error")
        self.assertIn("nadd", r["msg"])

        bad_focus = types.SimpleNamespace(stop=mock.Mock(side_effect=RuntimeError("fstop")))
        with mock.patch.dict(sys.modules, {"orbit.orbit.focus_timer": bad_focus}):
            r = tn._process_request({"cmd": "focus_stop", "args": {}}, ("1.2.3.4", 1))
        self.assertEqual(r["status"], "error")
        self.assertIn("fstop", r["msg"])


if __name__ == "__main__":
    unittest.main()
