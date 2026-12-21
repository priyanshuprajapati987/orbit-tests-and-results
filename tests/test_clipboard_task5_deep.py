"""Deep tests for Task 5 Desktop Proactivity — clipboard_manager.py consent/pause.

Covers:
  * consent unset/True/False gating of monitor loop
  * pause/resume stops monitoring
  * get_stats reports consent/pause
"""

from __future__ import annotations

import unittest
from unittest import mock

from orbit.orbit.core import clipboard_manager as cm


class Base(unittest.TestCase):
    def setUp(self):
        self.c = cm.ClipboardManager(max_history=3)


class TestConsent(Base):
    def test_consent_defaults_unset(self):
        self.assertIsNone(self.c.has_consent())

    def test_consent_clipboard_toggle(self):
        self.c.consent_clipboard(True)
        self.assertTrue(self.c.has_consent())
        self.c.consent_clipboard(False)
        self.assertFalse(self.c.has_consent())

    def test_get_stats_reports_consent(self):
        st = self.c.get_stats()
        self.assertIn("consent", st)
        self.assertIn("paused", st)
        self.c.consent_clipboard(True)
        st = self.c.get_stats()
        self.assertTrue(st["consent"])


class TestPause(Base):
    def test_pause_resume(self):
        self.c.pause()
        self.assertTrue(self.c.is_paused())
        self.c.resume()
        self.assertFalse(self.c.is_paused())

    def test_monitor_loop_blocked_when_consent_false(self):
        self.c.consent_clipboard(False)
        self.c._running = True
        with mock.patch("orbit.orbit.core.clipboard_manager.pyperclip") as pp, \
                mock.patch.object(cm.time, "sleep", side_effect=lambda *a: setattr(self.c, "_running", False)):
            self.c._monitor_loop()
        pp.paste.assert_not_called()

    def test_monitor_loop_proceeds_when_consent_unset(self):
        # consent None -> backward compat proceed
        self.c._running = True
        pp = mock.MagicMock()
        pp.paste.return_value = "clip content"
        with mock.patch("orbit.orbit.core.clipboard_manager.pyperclip", pp, create=True), \
                mock.patch.object(cm.time, "sleep", side_effect=lambda *a: setattr(self.c, "_running", False)):
            self.c._monitor_loop()
        pp.paste.assert_called_once()

    def test_monitor_loop_blocked_when_paused(self):
        self.c.consent_clipboard(True)
        self.c.pause()
        self.c._running = True
        with mock.patch("orbit.orbit.core.clipboard_manager.pyperclip") as pp, \
                mock.patch.object(cm.time, "sleep", side_effect=lambda *a: setattr(self.c, "_running", False)):
            self.c._monitor_loop()
        pp.paste.assert_not_called()
