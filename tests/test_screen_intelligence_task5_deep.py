"""Deep tests for Task 5 Desktop Proactivity — screen_intelligence.py consent/pause.

Covers:
  * consent unset/True/False gating of capture loop
  * pause/resume stops capture
  * get_status reports consent/pause/running
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import screen_intelligence as si


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.patcher = mock.patch.object(si, "DATA_DIR", self.dir)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        mock.patch.stopall()

    def make(self):
        return si.ScreenIntelligence()


class TestConsent(Base):
    def test_consent_defaults_unset(self):
        s = self.make()
        self.assertIsNone(s.has_consent())

    def test_consent_screen_toggle(self):
        s = self.make()
        s.consent_screen(True)
        self.assertTrue(s.has_consent())
        s.consent_screen(False)
        self.assertFalse(s.has_consent())

    def test_get_status_reports_consent(self):
        s = self.make()
        st = s.get_status()
        self.assertIn("consent", st)
        self.assertIn("paused", st)
        s.consent_screen(True)
        st = s.get_status()
        self.assertTrue(st["consent"])


class TestPause(Base):
    def test_pause_resume(self):
        s = self.make()
        s.pause()
        self.assertTrue(s.is_paused())
        s.resume()
        self.assertFalse(s.is_paused())

    def test_capture_loop_blocked_when_consent_false(self):
        s = self.make()
        s.consent_screen(False)
        s._running = True
        with mock.patch.object(s, "_capture_screenshot") as cap, \
                mock.patch.object(si.time, "sleep", side_effect=lambda *a: setattr(s, "_running", False)):
            s._capture_loop(1)
        cap.assert_not_called()

    def test_capture_loop_proceeds_when_consent_unset(self):
        s = self.make()  # consent None -> backward compat proceed
        s._running = True
        analysis = si.ScreenAnalysis(
            timestamp=1.0, activity="coding", focus_level="deep",
            details="x", energy_hint="high", should_interrupt=False,
        )
        with mock.patch.object(s, "_capture_screenshot", return_value="b64"), \
                mock.patch.object(s, "_analyze_screenshot", return_value=analysis), \
                mock.patch.object(si.time, "sleep", side_effect=lambda *a: setattr(s, "_running", False)):
            s._capture_loop(1)
        self.assertEqual(s._stats["captures"], 1)

    def test_capture_loop_blocked_when_paused(self):
        s = self.make()
        s.consent_screen(True)
        s.pause()
        s._running = True
        with mock.patch.object(s, "_capture_screenshot") as cap, \
                mock.patch.object(si.time, "sleep", side_effect=lambda *a: setattr(s, "_running", False)):
            s._capture_loop(1)
        cap.assert_not_called()
