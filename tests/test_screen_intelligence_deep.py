"""Deep tests for orbit/orbit/core/screen_intelligence.py (Loop 77/3)."""

import base64
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import screen_intelligence as si


def make_analysis(**kw):
    payload = {
        "timestamp": 1000.0,
        "activity": "coding",
        "focus_level": "deep",
        "details": "writing code",
        "energy_hint": "high",
        "should_interrupt": False,
    }
    payload.update(kw)
    return si.ScreenAnalysis(**payload)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(si, "DATA_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(mock.patch.stopall)

    def make(self):
        return si.ScreenIntelligence()


class DataModelTests(unittest.TestCase):
    def test_analysis_to_dict(self):
        data = make_analysis(screenshot_b64="abc").to_dict()
        self.assertEqual(data["activity"], "coding")
        self.assertEqual(data["screenshot_b64"], "abc")

    def test_activity_pattern_defaults(self):
        p = si.ActivityPattern(activity="coding")
        self.assertEqual(p.count, 0)
        self.assertEqual(p.avg_energy, "medium")
        self.assertEqual(p.best_hours, [])

    def test_enum_values(self):
        self.assertEqual(si.ActivityType.CODING.value, "coding")
        self.assertEqual(si.FocusLevel.DEEP.value, "deep")


class InitAndStatusTests(Base):
    def test_starts_empty(self):
        s = self.make()
        self.assertFalse(s._running)
        self.assertEqual(s._current_activity, "unknown")
        self.assertEqual(s._patterns, {})
        self.assertEqual(s.get_history(), [])

    def test_loads_existing_patterns(self):
        (self.dir / "patterns.json").write_text(
            json.dumps({"coding": {"activity": "coding", "count": 3}}), encoding="utf-8"
        )
        s = self.make()
        self.assertEqual(s._patterns["coding"].count, 3)

    def test_corrupt_patterns_ignored(self):
        (self.dir / "patterns.json").write_text("not json", encoding="utf-8")
        self.assertEqual(self.make()._patterns, {})

    def test_get_status(self):
        s = self.make()
        s._stats["captures"] = 2
        status = s.get_status()
        self.assertEqual(status["captures"], 2)
        self.assertFalse(status["running"])

    def test_get_current_context_without_history(self):
        ctx = self.make().get_current_context()
        self.assertEqual(ctx["activity"], "unknown")
        self.assertIsNone(ctx["last_capture"])

    def test_get_current_context_with_history(self):
        s = self.make()
        s._current_activity = "gaming"
        s._history.append(make_analysis(activity="gaming"))
        ctx = s.get_current_context()
        self.assertEqual(ctx["last_capture"]["activity"], "gaming")
        self.assertEqual(ctx["energy_hint"], "high")
        self.assertFalse(ctx["should_interrupt"])

    def test_get_patterns_and_stats(self):
        s = self.make()
        s._update_patterns(make_analysis())
        self.assertIn("coding", s.get_patterns())
        stats = s.get_stats()
        self.assertEqual(stats["patterns_known"], 1)
        self.assertIn("uptime_running", stats)

    def test_get_history_limit(self):
        s = self.make()
        for i in range(5):
            s._history.append(make_analysis(timestamp=float(i)))
        self.assertEqual(len(s.get_history(limit=2)), 2)

    def test_should_user_be_interrupted(self):
        s = self.make()
        s._current_activity = "browsing"
        decision = s.should_user_be_interrupted()
        self.assertTrue(decision["should_interrupt"])
        self.assertIn("light activity", decision["reason"])


class StartStopTests(Base):
    def test_start_spawns_thread(self):
        s = self.make()
        fake_thread = mock.Mock()
        with mock.patch.object(si.threading, "Thread", return_value=fake_thread) as thread_cls:
            result = s.start(interval=7)
        self.assertEqual(result, {"status": "started", "interval": 7})
        self.assertTrue(s._running)
        thread_cls.assert_called_once_with(target=s._capture_loop, args=(7,), daemon=True)
        fake_thread.start.assert_called_once()

    def test_start_twice(self):
        s = self.make()
        with mock.patch.object(si.threading, "Thread"):
            s.start(interval=7)
            self.assertEqual(s.start(interval=7), {"status": "already_running"})

    def test_stop_joins_thread(self):
        s = self.make()
        thread = mock.Mock()
        s._thread = thread
        self.assertEqual(s.stop(), {"status": "stopped"})
        self.assertFalse(s._running)
        thread.join.assert_called_once_with(timeout=5)

    def test_stop_without_thread(self):
        self.assertEqual(self.make().stop(), {"status": "stopped"})


class AnalyzeNowTests(Base):
    def test_uses_provided_screenshot(self):
        s = self.make()
        analysis = make_analysis()
        with mock.patch.object(s, "_analyze_screenshot", return_value=analysis) as analyze:
            result = s.analyze_now("b64data")
        analyze.assert_called_once_with("b64data")
        self.assertEqual(result["activity"], "coding")
        self.assertEqual(s._stats["analyses"], 1)
        self.assertEqual(len(s._history), 1)

    def test_captures_when_missing(self):
        s = self.make()
        with mock.patch.object(s, "_capture_screenshot", return_value="captured"), \
                mock.patch.object(s, "_analyze_screenshot", return_value=make_analysis()) as analyze:
            s.analyze_now()
        analyze.assert_called_once_with("captured")

    def test_no_screenshot_error(self):
        s = self.make()
        with mock.patch.object(s, "_capture_screenshot", return_value=""):
            self.assertEqual(s.analyze_now(), {"error": "no screenshot available"})

    def test_analysis_failure_error(self):
        s = self.make()
        with mock.patch.object(s, "_analyze_screenshot", return_value=None):
            self.assertEqual(s.analyze_now("x"), {"error": "analysis failed"})


class CaptureLoopTests(Base):
    def _run_one_iteration(self, s, analysis):
        s._running = True
        s._stats.clear()
        s._stats.update({"captures": 0, "analyses": 0, "interrupts_blocked": 0, "focus_sessions": 0})

        def fake_sleep(_interval):
            s._running = False

        with mock.patch.object(s, "_capture_screenshot", return_value="b64"), \
                mock.patch.object(s, "_analyze_screenshot", return_value=analysis), \
                mock.patch.object(si.time, "sleep", side_effect=fake_sleep):
            s._capture_loop(1)

    def test_success_iteration_updates_state(self):
        s = self.make()
        s._current_activity = "browsing"
        self._run_one_iteration(s, make_analysis(activity="coding", should_interrupt=False))
        self.assertEqual(s._current_activity, "coding")
        self.assertEqual(s._focus_level, "deep")
        self.assertEqual(s._stats["captures"], 1)
        self.assertEqual(s._stats["analyses"], 1)
        self.assertEqual(s._stats["interrupts_blocked"], 1)
        self.assertEqual(s._stats["focus_sessions"], 0)
        self.assertEqual(s._focus_start, 0)

    def test_interruptable_and_same_activity(self):
        s = self.make()
        s._current_activity = "coding"
        s._stats["focus_sessions"] = 0
        self._run_one_iteration(s, make_analysis(activity="coding", should_interrupt=True))
        self.assertEqual(s._stats["interrupts_blocked"], 0)
        self.assertEqual(s._stats["focus_sessions"], 0)

    def test_empty_capture_skips_analysis(self):
        s = self.make()
        s._running = True
        with mock.patch.object(s, "_capture_screenshot", return_value=""), \
                mock.patch.object(s, "_analyze_screenshot") as analyze, \
                mock.patch.object(si.time, "sleep", side_effect=lambda _i: setattr(s, "_running", False)):
            s._capture_loop(1)
        analyze.assert_not_called()

    def test_exception_logged_and_loop_continues(self):
        s = self.make()
        s._running = True
        with mock.patch.object(s, "_capture_screenshot", side_effect=RuntimeError("boom")), \
                mock.patch.object(si.time, "sleep", side_effect=lambda _i: setattr(s, "_running", False)), \
                mock.patch.object(si.logger, "error") as log:
            s._capture_loop(1)
        log.assert_called_once()


class CaptureScreenshotTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.make()

    def test_dict_result_existing_file(self):
        img = self.dir / "shot.jpg"
        img.write_bytes(b"IMAGE")
        with mock.patch("orbit.orbit.screen.capture_screen", return_value={"path": str(img)}):
            self.assertEqual(base64.b64decode(self.s._capture_screenshot()), b"IMAGE")

    def test_str_result_existing_file(self):
        img = self.dir / "shot2.jpg"
        img.write_bytes(b"IMAGE2")
        with mock.patch("orbit.orbit.screen.capture_screen", return_value=str(img)):
            self.assertEqual(base64.b64decode(self.s._capture_screenshot()), b"IMAGE2")

    def test_dict_result_missing_file_falls_back(self):
        fake_pyautogui = types.ModuleType("pyautogui")
        fake_pyautogui.screenshot = mock.Mock(side_effect=ImportError("no display"))
        with mock.patch("orbit.orbit.screen.capture_screen", return_value={"path": "/nope"}), \
                mock.patch.dict(sys.modules, {"pyautogui": fake_pyautogui}):
            self.assertEqual(self.s._capture_screenshot(), "")

    def test_capture_exception_falls_back_to_pyautogui(self):
        saved = {}

        class Img:
            def save(self, path, fmt, quality=70):
                Path(path).write_bytes(b"FALLBACK")
                saved["path"] = path

        fake_pyautogui = types.ModuleType("pyautogui")
        fake_pyautogui.screenshot = mock.Mock(return_value=Img())
        with mock.patch("orbit.orbit.screen.capture_screen", side_effect=RuntimeError("no")), \
                mock.patch.dict(sys.modules, {"pyautogui": fake_pyautogui}):
            result = self.s._capture_screenshot()
        self.assertEqual(base64.b64decode(result), b"FALLBACK")
        self.assertFalse(Path(saved["path"]).exists())

    def test_pyautogui_unlink_oserror_swallowed(self):
        class Img:
            def save(self, path, fmt, quality=70):
                Path(path).write_bytes(b"X")

        fake_pyautogui = types.ModuleType("pyautogui")
        fake_pyautogui.screenshot = mock.Mock(return_value=Img())
        with mock.patch("orbit.orbit.screen.capture_screen", side_effect=RuntimeError("no")), \
                mock.patch.dict(sys.modules, {"pyautogui": fake_pyautogui}), \
                mock.patch.object(si.os, "unlink", side_effect=OSError("busy")):
            self.assertEqual(base64.b64decode(self.s._capture_screenshot()), b"X")

    def test_pyautogui_missing_returns_empty(self):
        with mock.patch("orbit.orbit.screen.capture_screen", side_effect=RuntimeError("no")), \
                mock.patch.dict(sys.modules, {"pyautogui": None}):
            self.assertEqual(self.s._capture_screenshot(), "")


class AnalyzeScreenshotTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.make()

    def test_parses_embedded_json(self):
        response = 'Sure: {"activity": "gaming", "details": "fps", "energy_hint": "low", "should_interrupt": false}'
        with mock.patch("orbit.orbit.screen.vision_analyze", return_value=response):
            analysis = self.s._analyze_screenshot("B64" * 100)
        self.assertEqual(analysis.activity, "gaming")
        self.assertEqual(analysis.details, "fps")
        self.assertFalse(analysis.should_interrupt)
        self.assertTrue(analysis.screenshot_b64.endswith("..."))

    def test_non_string_response(self):
        response = {"activity": "reading"}
        with mock.patch("orbit.orbit.screen.vision_analyze", return_value=response):
            self.assertIsNone(self.s._analyze_screenshot("B"))

    def test_no_json_in_response_returns_none(self):
        with mock.patch("orbit.orbit.screen.vision_analyze", return_value="no json here"):
            self.assertIsNone(self.s._analyze_screenshot("B"))

    def test_empty_response_returns_none(self):
        with mock.patch("orbit.orbit.screen.vision_analyze", return_value=""):
            self.assertIsNone(self.s._analyze_screenshot("B"))

    def test_exception_returns_none(self):
        with mock.patch("orbit.orbit.screen.vision_analyze", side_effect=RuntimeError("model down")), \
                mock.patch.object(si.logger, "error") as log:
            self.assertIsNone(self.s._analyze_screenshot("B"))
        log.assert_called_once()

    def test_invalid_json_inside_braces_returns_none(self):
        with mock.patch("orbit.orbit.screen.vision_analyze", return_value="{not json}"):
            self.assertIsNone(self.s._analyze_screenshot("B"))


class FocusAndEnergyTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.make()

    def test_non_focused_activity_is_light(self):
        self.assertEqual(self.s._compute_focus_level("gaming"), "light")

    def test_no_focus_start_is_scattered(self):
        self.assertEqual(self.s._compute_focus_level("coding"), "scattered")

    def test_focus_thresholds(self):
        now = 10_000.0
        with mock.patch.object(si.time, "time", return_value=now):
            self.s._focus_start = now - 2000
            self.assertEqual(self.s._compute_focus_level("coding"), "deep")
            self.s._focus_start = now - 1000
            self.assertEqual(self.s._compute_focus_level("coding"), "focused")
            self.s._focus_start = now - 400
            self.assertEqual(self.s._compute_focus_level("coding"), "light")
            self.s._focus_start = now - 100
            self.assertEqual(self.s._compute_focus_level("coding"), "scattered")

    def test_focus_session_transitions(self):
        self.s._current_activity = "browsing"
        self.s._update_focus_session(make_analysis(activity="coding"))
        self.assertNotEqual(self.s._focus_start, 0)
        self.assertEqual(self.s._stats["focus_sessions"], 1)
        self.s._current_activity = "coding"
        self.s._update_focus_session(make_analysis(activity="browsing"))
        self.assertEqual(self.s._focus_start, 0)

    def test_focus_session_no_change(self):
        self.s._current_activity = "coding"
        self.s._focus_start = 123
        self.s._update_focus_session(make_analysis(activity="terminal"))
        self.assertEqual(self.s._focus_start, 123)
        self.assertEqual(self.s._stats["focus_sessions"], 0)

    def test_energy_levels(self):
        self.assertEqual(self.s._energy_from_activity("coding"), "high")
        self.assertEqual(self.s._energy_from_activity("reading"), "low")
        self.assertEqual(self.s._energy_from_activity("email"), "medium")

    def test_should_interrupt_rules(self):
        self.s._current_activity = "meeting"
        self.assertFalse(self.s._should_interrupt())
        self.s._current_activity = "browsing"
        self.s._focus_level = "deep"
        self.assertFalse(self.s._should_interrupt())
        self.s._focus_level = "light"
        self.assertTrue(self.s._should_interrupt())

    def test_interrupt_reasons(self):
        cases = [
            ("coding", "deep", "do not interrupt"),
            ("terminal", "light", "do not interrupt"),
            ("gaming", "light", "gaming"),
            ("meeting", "light", "meeting"),
            ("reading", "deep", "deep focus"),
            ("browsing", "light", "safe to interrupt"),
            ("email", "light", "safe to interrupt"),
            ("unknown", "light", "proceed with caution"),
        ]
        for activity, focus, expected in cases:
            self.s._current_activity = activity
            self.s._focus_level = focus
            self.assertIn(expected, self.s._interrupt_reason())


class PersistenceTests(Base):
    def setUp(self):
        super().setUp()
        self.s = self.make()

    def test_update_patterns_new_activity(self):
        with mock.patch.object(si.time, "strftime", return_value="09"):
            self.s._update_patterns(make_analysis(activity="design", timestamp=5.0))
        pattern = self.s._patterns["design"]
        self.assertEqual(pattern.count, 1)
        self.assertEqual(pattern.best_hours, [9])
        self.assertEqual(pattern.last_seen, 5.0)
        self.assertTrue((self.dir / "patterns.json").exists())

    def test_update_patterns_existing_hour_not_duplicated(self):
        self.s._patterns["coding"] = si.ActivityPattern(activity="coding", count=1, best_hours=[9])
        with mock.patch.object(si.time, "strftime", return_value="09"):
            self.s._update_patterns(make_analysis())
        self.assertEqual(self.s._patterns["coding"].best_hours, [9])

    def test_update_patterns_trims_best_hours(self):
        self.s._patterns["coding"] = si.ActivityPattern(
            activity="coding", count=1, best_hours=list(range(0, 9)) + list(range(10, 14))
        )
        with mock.patch.object(si.time, "strftime", return_value="09"):
            self.s._update_patterns(make_analysis())
        self.assertEqual(len(self.s._patterns["coding"].best_hours), 12)

    def test_save_patterns_failure_swallowed(self):
        with mock.patch.object(self.s, "_patterns", {1: object()}), \
                mock.patch.object(si.logger, "debug") as log:
            self.s._save_patterns()
        log.assert_called_once()

    def test_load_patterns_absent_file(self):
        s = self.make()
        self.assertEqual(s._patterns, {})


class SingletonTests(Base):
    def test_singleton_cached(self):
        with mock.patch.object(si, "_instance", None):
            first = si.get_screen_intelligence()
            second = si.get_screen_intelligence()
        self.assertIs(first, second)

    def test_singleton_created_once_under_lock(self):
        with mock.patch.object(si, "_instance", None), \
                mock.patch.object(si, "ScreenIntelligence") as cls:
            cls.return_value = "instance"
            self.assertEqual(si.get_screen_intelligence(), "instance")
            cls.assert_called_once()


if __name__ == "__main__":
    unittest.main()
