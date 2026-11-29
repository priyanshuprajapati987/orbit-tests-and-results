"""Deep tests for orbit/orbit/core/wellness.py (Loop 28/5)."""
import time, unittest
from unittest import mock
from orbit.orbit.core import wellness as wl

class Tests(unittest.TestCase):
    def test_no_fused(self):
        with mock.patch("builtins.__import__", side_effect=ImportError("no")):
            r = wl.status()
        self.assertEqual(r["ambient"], "")
        self.assertIn("session_minutes", r)
        self.assertIn("suggestion", r)
    def test_session_long(self):
        with mock.patch("orbit.orbit.core.wellness.time.time", return_value=wl._START + 3100):
            r = wl.status()
        self.assertGreaterEqual(r["session_minutes"], 50)
        self.assertIn("break", r["suggestion"])
    def test_idle(self):
        # fused_senses doesn't exist, so ambient stays ""; to test idle branch, patch the import
        # Instead, monkeypatch _START and time, and inject fused_senses module
        import sys, types
        fs = types.ModuleType("orbit.orbit.core.fused_senses")
        fusion = mock.MagicMock()
        fusion.fuse.return_value = {"summary": "user idle away"}
        fs.get_ambient_fusion = lambda: fusion
        sys.modules["orbit.orbit.core.fused_senses"] = fs
        try:
            with mock.patch("orbit.orbit.core.wellness.time.time", return_value=wl._START + 60):
                r = wl.status()
            self.assertIn("idle", r["suggestion"].lower()) or self.assertIn("summarize", r["suggestion"].lower())
        finally:
            del sys.modules["orbit.orbit.core.fused_senses"]
    def test_screen(self):
        import sys, types
        fs = types.ModuleType("orbit.orbit.core.fused_senses")
        fusion = mock.MagicMock()
        fusion.fuse.return_value = {"summary": "screen active"}
        fs.get_ambient_fusion = lambda: fusion
        sys.modules["orbit.orbit.core.fused_senses"] = fs
        try:
            with mock.patch("orbit.orbit.core.wellness.time.time", return_value=wl._START + 60):
                r = wl.status()
            self.assertIn("blink", r["suggestion"].lower())
        finally:
            del sys.modules["orbit.orbit.core.fused_senses"]
    def test_keep_going(self):
        r = wl.status()
        # ambient empty, session short -> "Keep going."
        self.assertEqual(r["suggestion"], "Keep going.")

if __name__ == "__main__":
    unittest.main()
