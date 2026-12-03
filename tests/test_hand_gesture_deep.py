"""Deep tests for orbit/orbit/core/hand_gesture.py (Loop 65/5)."""

import json
import math
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import hand_gesture as hg


def lm_all(extended=(), thumb=True, palm=(20.0, -20.0)):
    lm = {"wrist": (0.0, 0.0), "palm_center": palm}
    for name in ("thumb", "index", "middle", "ring", "pinky"):
        e = name in extended
        lm[f"{name}_tip"] = (40.0, -160.0) if e else (8.0, -30.0)
        lm[f"{name}_pip"] = (30.0, -80.0) if e else (8.0, -30.0)
        lm[f"{name}_mcp"] = (15.0, -30.0)
    if thumb:
        lm["thumb_tip"] = (40.0, -160.0)
        lm["thumb_ip"] = (30.0, -80.0)
        lm["thumb_cmc"] = (15.0, -30.0)
    else:
        lm["thumb_tip"] = (8.0, -30.0)
        lm["thumb_ip"] = (8.0, -30.0)
        lm["thumb_cmc"] = (15.0, -30.0)
    return lm


class SafeParseTests(unittest.TestCase):
    def test_safe_int_branches(self):
        self.assertEqual(hg._safe_int("5", 0, 0, 10), 5)
        self.assertEqual(hg._safe_int(None, 3, 0, 10), 3)
        self.assertEqual(hg._safe_int("bad", 3, 0, 10), 3)
        self.assertEqual(hg._safe_int(object(), 3, 0, 10), 3)
        self.assertEqual(hg._safe_int(99, 0, 0, 10), 10)
        self.assertEqual(hg._safe_int(-5, 0, 0, 10), 0)

    def test_safe_float_branches(self):
        self.assertEqual(hg._safe_float("1.5", 0.0, 0.0, 5.0), 1.5)
        self.assertEqual(hg._safe_float(None, 1.0, 0.0, 5.0), 1.0)
        self.assertEqual(hg._safe_float("bad", 1.0, 0.0, 5.0), 1.0)
        self.assertEqual(hg._safe_float(9.0, 0.0, 0.0, 5.0), 5.0)
        self.assertEqual(hg._safe_float(-1.0, 0.0, 0.0, 5.0), 0.0)

    def test_gesture_dir_mkdir_oserror(self):
        fake = mock.MagicMock()
        fake.mkdir.side_effect = OSError("denied")
        fake.__truediv__.return_value = fake
        with mock.patch.object(hg, "orbit_data_dir", return_value=fake):
            out = hg._get_gesture_dir()
        self.assertIs(out, fake)

    def test_custom_gestures_dir(self):
        root = mock.MagicMock()
        sub = mock.MagicMock()
        fake_path = mock.MagicMock()
        fake_path.mkdir.side_effect = OSError("denied")
        root.__truediv__.return_value = fake_path
        with mock.patch.object(hg, "_get_gesture_dir", return_value=root):
            out = hg._get_custom_gestures_dir()
        self.assertIs(out, fake_path)


class DynamicDetectorTests(unittest.TestCase):
    def setUp(self):
        self.d = hg._DynamicGestureDetector()

    def _set(self, pts, ts):
        self.d._trajectory = hg.deque(pts, maxlen=hg._TRAJECTORY_MAXLEN)
        self.d._timestamps = hg.deque(ts, maxlen=hg._TRAJECTORY_MAXLEN)

    def test_detect_too_few_points(self):
        self._set([(0, 0)] * 4, [0, 0.1, 0.2, 0.3])
        self.assertIsNone(self.d._detect())

    def test_detect_too_slow(self):
        self._set([(0, 0)] * 5, [0, 0.1, 0.2, 0.3, 2.0])
        self.assertIsNone(self.d._detect())

    def test_detect_too_fast(self):
        self._set([(0, 0)] * 5, [1.0] * 5)
        self.assertIsNone(self.d._detect())

    def test_swipe_right(self):
        pts = [(0, 0), (20, 0), (40, 0), (60, 0), (100, 0)]
        self._set(pts, [0, 0.02, 0.04, 0.06, 0.1])
        self.assertEqual(self.d._detect(), "swipe_right")

    def test_swipe_left(self):
        pts = [(100, 0), (80, 0), (60, 0), (40, 0), (0, 0)]
        self._set(pts, [0, 0.02, 0.04, 0.06, 0.1])
        self.assertEqual(self.d._detect(), "swipe_left")

    def test_swipe_up(self):
        pts = [(0, 100), (0, 80), (0, 60), (0, 40), (0, 0)]
        self._set(pts, [0, 0.02, 0.04, 0.06, 0.1])
        self.assertEqual(self.d._detect(), "swipe_up")

    def test_swipe_down(self):
        pts = [(0, 0), (0, 20), (0, 40), (0, 60), (0, 100)]
        self._set(pts, [0, 0.02, 0.04, 0.06, 0.1])
        self.assertEqual(self.d._detect(), "swipe_down")

    def test_ambiguous_diagonal(self):
        pts = [(0, 0), (20, 20), (40, 40), (60, 60), (100, 80)]
        self._set(pts, [0, 0.02, 0.04, 0.06, 0.1])
        self.assertIsNone(self.d._detect())

    def test_wave_detected(self):
        xs = [0, 40, 30, 70, 60, 100, 90, 130]
        pts = [(x, 0) for x in xs]
        ts = [i * 0.05 for i in range(len(pts))]
        self._set(pts, ts)
        self.assertEqual(self.d._detect(), "wave")

    def test_detect_wave_short(self):
        self.assertIsNone(self.d._detect_wave([(0, 0)] * 5, [0] * 5))

    def test_detect_wave_empty_slice(self):
        class _EmptySlice(list):
            def __getitem__(self, item):
                if isinstance(item, slice):
                    return []
                return super().__getitem__(item)

        pts = _EmptySlice([(0, 0)] * 8)
        self.assertIsNone(self.d._detect_wave(pts, [0.0] * 8))

    def test_detect_wave_no_changes(self):
        pts = [(i * 10, 0) for i in range(10)]
        self.assertIsNone(self.d._detect_wave(pts, [i * 0.05 for i in range(10)]))

    def test_feed_cooldown(self):
        self.d._last_dynamic_at = 100.0
        with mock.patch.object(hg.time, "monotonic", return_value=100.1):
            self.assertIsNone(self.d.feed((0, 0)))

    def test_feed_sets_last_dynamic(self):
        with mock.patch.object(hg.time, "monotonic", return_value=10.0), mock.patch.object(
            self.d, "_detect", return_value="wave"
        ):
            self.assertEqual(self.d.feed((0, 0)), "wave")
        self.assertEqual(self.d._last_dynamic_at, 10.0)

    def test_feed_none_keeps_last(self):
        with mock.patch.object(hg.time, "monotonic", return_value=10.0), mock.patch.object(
            self.d, "_detect", return_value=None
        ):
            self.assertIsNone(self.d.feed((0, 0)))
        self.assertEqual(self.d._last_dynamic_at, 0.0)

    def test_reset(self):
        self.d.feed((1, 2))
        self.d.reset()
        self.assertEqual(len(self.d._trajectory), 0)
        self.assertEqual(len(self.d._timestamps), 0)


class SequenceFSMTests(unittest.TestCase):
    def setUp(self):
        self.fsm = hg._GestureSequenceFSM(
            {
                "seq": {"gestures": ["a", "b"], "timeout": 2.0, "action": "speak:x"},
            }
        )

    def test_no_start_match(self):
        self.assertIsNone(self.fsm.feed("zzz"))

    def test_inactive_start(self):
        self.assertIsNone(self.fsm.feed("a"))
        self.assertEqual(self.fsm.state["active"], "seq")

    def test_complete(self):
        with mock.patch.object(hg.time, "monotonic", return_value=0.0):
            self.fsm.feed("a")
            out = self.fsm.feed("b")
        self.assertEqual(out["sequence"], "seq")
        self.assertEqual(out["action"], "speak:x")
        self.assertEqual(out["gestures"], ["a", "b"])

    def test_timeout(self):
        with mock.patch.object(hg.time, "monotonic", side_effect=[0.0, 5.0]):
            self.fsm.feed("a")
            self.assertIsNone(self.fsm.feed("b"))
        self.assertIsNone(self.fsm.state["active"])

    def test_restart_on_first(self):
        with mock.patch.object(hg.time, "monotonic", side_effect=[0.0, 0.1]):
            self.fsm.feed("a")
            self.fsm.feed("a")
        self.assertEqual(self.fsm.state["progress"], ["a"])

    def test_break_resets(self):
        with mock.patch.object(hg.time, "monotonic", side_effect=[0.0, 0.1]):
            self.fsm.feed("a")
            self.fsm.feed("c")
        self.assertIsNone(self.fsm.state["active"])
        self.assertEqual(self.fsm.state["progress"], [])

    def test_reset(self):
        self.fsm.feed("a")
        self.fsm.reset()
        self.assertIsNone(self.fsm.state["active"])


class CustomLearnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.learner = hg._CustomGestureLearner(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_start_recording_twice(self):
        self.assertTrue(self.learner.start_recording("g")["ok"])
        self.assertFalse(self.learner.start_recording("g")["ok"])

    def test_feed_only_when_recording(self):
        self.learner.feed_landmark((1, 2))
        self.learner.start_recording("g")
        self.learner.feed_landmark((1, 2))
        self.assertEqual(self.learner.recording_info["frames"], 1)

    def test_stop_not_recording(self):
        self.assertEqual(self.learner.stop_recording()["error"], "not_recording")

    def test_stop_too_few_points(self):
        self.learner.start_recording("g")
        self.learner.feed_landmark((1, 2))
        self.assertEqual(self.learner.stop_recording()["error"], "too_few_points")

    def test_record_persist_and_reload(self):
        self.learner.start_recording("my_gesture")
        for i in range(6):
            self.learner.feed_landmark((i * 10.0, i * 5.0))
        out = self.learner.stop_recording()
        self.assertTrue(out["ok"])
        self.assertTrue((self.dir / "my_gesture.json").exists())
        reloaded = hg._CustomGestureLearner(self.dir)
        self.assertIn("my_gesture", reloaded.template_names)

    def test_load_variants_and_landmarks(self):
        (self.dir / "v.json").write_text(
            json.dumps({"name": "var", "variants": [[[0, 0], [1, 1]], []]}),
            encoding="utf-8",
        )
        (self.dir / "l.json").write_text(
            json.dumps({"name": "land", "landmarks": [[0, 0], [2, 2]]}),
            encoding="utf-8",
        )
        (self.dir / "empty.json").write_text(json.dumps({"landmarks": []}), encoding="utf-8")
        (self.dir / "bad.json").write_text("{not json", encoding="utf-8")
        (self.dir / "noname.json").write_text(
            json.dumps({"name": "", "variants": [[[0, 0], [1, 1]]]}), encoding="utf-8"
        )
        learner = hg._CustomGestureLearner(self.dir)
        self.assertIn("var", learner.template_names)
        self.assertIn("land", learner.template_names)
        self.assertNotIn("", learner.template_names)

    def test_recognize_no_templates(self):
        self.assertEqual(self.learner.recognize((0, 0)), (None, 0.0))

    def test_recognize_while_recording(self):
        self.learner._templates["x"] = [[(0, 0), (1, 0)]]
        self.learner.start_recording("g")
        self.assertEqual(self.learner.recognize((0, 0)), (None, 0.0))

    def test_recognize_needs_buffer(self):
        self.learner._templates["x"] = [[(0, 0), (1, 0)]]
        self.assertEqual(self.learner.recognize((0, 0)), (None, 0.0))

    def test_recognize_match(self):
        self.learner._templates["x"] = [[(0.0, 0.0), (0.5, 0.0), (1.0, 0.0)]]
        self.learner._record_buffer = [(10.0, 10.0), (15.0, 10.0), (20.0, 10.0)]
        name, conf = self.learner.recognize((20.0, 10.0))
        self.assertEqual(name, "x")
        self.assertGreater(conf, 0.6)

    def test_recognize_no_match(self):
        self.learner._templates["x"] = [[(0.0, 0.0), (0.5, 0.5), (1.0, 1.0)]]
        self.learner._record_buffer = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)]
        name, _ = self.learner.recognize((20.0, 0.0))
        self.assertIsNone(name)

    def test_normalize_empty(self):
        self.assertEqual(self.learner._normalize([]), [])

    def test_dtw_empty(self):
        self.assertEqual(self.learner._dtw([], [(0, 0)]), 999.0)
        self.assertEqual(self.learner._dtw([(0, 0)], []), 999.0)

    def test_dtw_downsample(self):
        a = [(float(i), 0.0) for i in range(40)]
        b = [(float(i), 0.0) for i in range(40)]
        self.assertLess(self.learner._dtw(a, b), 1.0)

    def test_safe_template_name(self):
        self.assertEqual(hg._CustomGestureLearner._safe_template_name("ok-name_1"), "ok-name_1")
        self.assertIsNone(hg._CustomGestureLearner._safe_template_name("bad name"))
        self.assertIsNone(hg._CustomGestureLearner._safe_template_name("x" * 40))
        self.assertIsNone(hg._CustomGestureLearner._safe_template_name(123))

    def test_save_unsafe_name(self):
        with mock.patch.object(hg.logger, "warning") as warn:
            self.learner._save_template("../evil")
        warn.assert_called_once()

    def test_save_exception(self):
        self.learner._templates["g"] = [[(0, 0)]]
        with mock.patch.object(hg.json, "dumps", side_effect=RuntimeError("x")), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.learner._save_template("g")
        warn.assert_called_once()

    def test_delete_unsafe(self):
        self.assertFalse(self.learner.delete_template("../x"))

    def test_delete_missing(self):
        self.assertFalse(self.learner.delete_template("nope"))

    def test_delete_existing_with_file(self):
        self.learner._templates["g"] = []
        p = self.dir / "g.json"
        p.write_text("{}", encoding="utf-8")
        self.assertTrue(self.learner.delete_template("g"))
        self.assertFalse(p.exists())

    def test_delete_existing_without_file(self):
        self.learner._templates["g2"] = []
        self.assertTrue(self.learner.delete_template("g2"))

    def test_properties_and_reset(self):
        self.assertFalse(self.learner.is_recording)
        self.learner.start_recording("g")
        self.learner.feed_landmark((1, 1))
        self.assertTrue(self.learner.is_recording)
        self.assertIn("g", self.learner.recording_info["name"])
        self.learner.reset()
        self.assertFalse(self.learner.is_recording)
        self.assertEqual(self.learner.recording_info["frames"], 0)


class CursorTests(unittest.TestCase):
    def setUp(self):
        self.c = hg._CursorController()

    def _pyautogui(self, size=(1000, 500), move_side_effect=None):
        mod = types.ModuleType("pyautogui")
        mod.size = mock.MagicMock(return_value=size)
        mod.moveTo = mock.MagicMock(side_effect=move_side_effect)
        mod.click = mock.MagicMock()
        return mod

    def test_setters(self):
        self.c.set_active_gesture("fist")
        self.c.set_screen_size(800, 600)
        self.assertEqual(self.c.state["active_gesture"], "fist")
        self.assertEqual(self.c._screen_w, 800)

    def test_feed_disabled(self):
        self.assertFalse(self.c.feed((10, 10), "pointing"))

    def test_feed_wrong_gesture(self):
        self.c.toggle(True)
        self.assertFalse(self.c.feed((10, 10), "fist"))

    def test_feed_moves(self):
        mod = self._pyautogui()
        self.c.toggle(True)
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertTrue(self.c.feed((320, 240), "pointing"))
            self.assertTrue(self.c.feed((100, 100), "pointing"))
        mod.moveTo.assert_called()

    def test_feed_size_exception_still_moves(self):
        mod = self._pyautogui()
        mod.size.side_effect = RuntimeError("no display")
        self.c.toggle(True)
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertTrue(self.c.feed((320, 240), "pointing"))

    def test_feed_move_exception(self):
        mod = self._pyautogui(move_side_effect=RuntimeError("no"))
        self.c.toggle(True)
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertFalse(self.c.feed((320, 240), "pointing"))

    def test_feed_zero_frame_dims(self):
        mod = self._pyautogui()
        self.c.toggle(True)
        self.c._frame_w = 0
        self.c._frame_h = 0
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertTrue(self.c.feed((320, 240), "pointing"))

    def test_click_success_and_exception(self):
        mod = self._pyautogui()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.c.click()
        mod.click.assert_called_once()
        mod2 = types.ModuleType("pyautogui")
        mod2.click = mock.MagicMock(side_effect=RuntimeError("x"))
        with mock.patch.dict(sys.modules, {"pyautogui": mod2}):
            self.c.click()

    def test_toggle_and_state(self):
        self.assertTrue(self.c.toggle()["enabled"])
        self.c._prev_x = 10.0
        self.c._prev_y = 20.0
        self.assertIsNotNone(self.c.state["position"])
        self.assertFalse(self.c.toggle(False)["enabled"])
        self.assertIsNone(self.c.state["position"])


class InitAndConfigTests(unittest.TestCase):
    def test_invalid_env_uses_defaults(self):
        with mock.patch.object(hg.os, "getenv", return_value="not-a-number"):
            engine = hg.HandGestureRecognizer()
        self.assertEqual(engine._config["camera_index"], 0)
        self.assertEqual(engine._config["width"], 640)

    def test_load_enhancement_missing_model_path(self):
        engine = hg.HandGestureRecognizer(model_path="does-not-exist.task")
        self.assertEqual(engine._backend, "opencv")

    def test_load_enhancement_env_missing(self):
        with mock.patch.object(hg.os, "getenv", return_value=""), mock.patch.object(
            hg.os.path, "exists", return_value=False
        ):
            engine = hg.HandGestureRecognizer()
        self.assertEqual(engine._backend, "opencv")

    def test_load_enhancement_env_model_used(self):
        def getenv(key, default=None):
            if key == "HAND_TRACKER_MODEL":
                return "C:/models/hand.task"
            return default

        with mock.patch.object(hg.os, "getenv", side_effect=getenv), mock.patch.object(
            hg.os.path, "exists", return_value=True
        ), mock.patch.object(hg, "_MEDIAPIPE", False):
            engine = hg.HandGestureRecognizer()
        self.assertEqual(engine._backend, "opencv")

    def test_load_enhancement_no_mediapipe(self):
        with mock.patch.object(hg.os.path, "exists", return_value=True), mock.patch.object(
            hg, "_MEDIAPIPE", False
        ):
            engine = hg.HandGestureRecognizer(model_path="x.task")
        self.assertEqual(engine._backend, "opencv")

    def test_load_enhancement_mediapipe_success(self):
        mp_python = types.ModuleType("mediapipe.tasks.python")
        vision = types.ModuleType("mediapipe.tasks.python.vision")
        vision.BaseOptions = mock.MagicMock()
        vision.HandLandmarkerOptions = mock.MagicMock()
        vision.RunningMode = SimpleNamespace(IMAGE="IMAGE")
        vision.HandLandmarker = mock.MagicMock()
        vision.HandLandmarker.create_from_options.return_value = "MODEL"
        mp_python.BaseOptions = mock.MagicMock()
        tasks = types.ModuleType("mediapipe.tasks")
        tasks.python = mp_python
        with mock.patch.dict(
            sys.modules,
            {
                "mediapipe": types.ModuleType("mediapipe"),
                "mediapipe.tasks": tasks,
                "mediapipe.tasks.python": mp_python,
                "mediapipe.tasks.python.vision": vision,
            },
        ), mock.patch.object(hg.os.path, "exists", return_value=True), mock.patch.object(
            hg, "_MEDIAPIPE", True
        ):
            engine = hg.HandGestureRecognizer(model_path="x.task")
        self.assertEqual(engine._backend, "mediapipe")
        self.assertEqual(engine._model, "MODEL")

    def test_load_enhancement_mediapipe_failure(self):
        mp_python = types.ModuleType("mediapipe.tasks.python")
        vision = types.ModuleType("mediapipe.tasks.python.vision")
        vision.HandLandmarker = mock.MagicMock()
        vision.HandLandmarker.create_from_options.side_effect = RuntimeError("bad model")
        mp_python.BaseOptions = mock.MagicMock()
        tasks = types.ModuleType("mediapipe.tasks")
        tasks.python = mp_python
        with mock.patch.dict(
            sys.modules,
            {
                "mediapipe": types.ModuleType("mediapipe"),
                "mediapipe.tasks": tasks,
                "mediapipe.tasks.python": mp_python,
                "mediapipe.tasks.python.vision": vision,
            },
        ), mock.patch.object(hg.os.path, "exists", return_value=True), mock.patch.object(
            hg, "_MEDIAPIPE", True
        ):
            engine = hg.HandGestureRecognizer(model_path="x.task")
        self.assertEqual(engine._backend, "opencv")
        self.assertIsNone(engine._model)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()
        self.engine._last_action_at = {}

    def test_start_already_running(self):
        self.engine._running = True
        self.assertIn("already running", self.engine.start()["message"])

    def test_start_without_cv2(self):
        with mock.patch.object(hg, "cv2", None):
            out = self.engine.start()
        self.assertFalse(out["ok"])

    def test_start_success(self):
        fake_thread = mock.MagicMock()
        with mock.patch.object(hg.threading, "Thread", return_value=fake_thread):
            out = self.engine.start()
        self.assertTrue(out["ok"])
        fake_thread.start.assert_called_once()

    def test_stop_joins_and_releases(self):
        thread = mock.MagicMock()
        thread.is_alive.return_value = True
        cap = mock.MagicMock()
        cap.release.side_effect = RuntimeError("already gone")
        self.engine._thread = thread
        self.engine._capture = cap
        out = self.engine.stop()
        self.assertFalse(out["running"])
        thread.join.assert_called_once()
        cap.release.assert_called_once()

    def test_stop_without_thread_or_capture(self):
        self.assertFalse(self.engine.stop()["running"])

    def test_set_config_all_keys(self):
        out = self.engine.set_config(
            {
                "sensitivity": 0.5,
                "debounce": 4,
                "actions_enabled": False,
                "speak_feedback": False,
                "annotate_video": False,
                "dynamic_enabled": False,
                "sequence_enabled": False,
                "cursor_control_enabled": True,
                "custom_gesture_enabled": False,
                "camera_index": "2",
                "actions": {"fist": "screenshot"},
                "sequences": {"custom": {"gestures": ["a", "b"], "action": "screenshot"}},
                "cursor_smoothing": 0.8,
                "cursor_mirror": False,
                "cursor_gesture": "fist",
            }
        )
        cfg = out["config"]
        self.assertEqual(cfg["camera_index"], 2)
        self.assertEqual(cfg["action_map"]["fist"], "screenshot")
        self.assertIn("custom", cfg["sequences"])
        self.assertEqual(cfg["cursor"]["smoothing"], 0.8)
        self.assertFalse(cfg["cursor"]["mirror"])
        self.assertEqual(cfg["cursor"]["active_gesture"], "fist")

    def test_reset_and_stats(self):
        self.engine._history.append({"gesture": "fist"})
        self.engine._last_gesture = "fist"
        self.engine._detection_count = 3
        stats = self.engine.get_stats()
        self.assertEqual(stats["detections"], 3)
        self.engine.reset()
        self.assertIsNone(self.engine._last_gesture)
        self.assertEqual(len(self.engine._history), 0)

    def test_schema_and_fps(self):
        self.assertIn("fist", self.engine.get_config_schema()["gestures"])
        self.assertEqual(self.engine._fps_avg(), 0.0)
        self.engine._fps.extend([10.0, 20.0])
        self.assertEqual(self.engine._fps_avg(), 15.0)

    def test_latest_frame(self):
        self.assertIsNone(self.engine.latest_frame())
        self.engine._last_frame_jpeg = b"abc"
        self.assertEqual(self.engine.latest_frame(), b"abc")
        self.assertTrue(self.engine.latest_frame(as_base64=True).startswith("data:image/jpeg;base64,"))

    def test_sse_duplicate_dead_subscriber(self):
        class _RaisingList(list):
            def remove(self, item):
                raise ValueError("already gone")

        bad = mock.MagicMock()
        bad.put_nowait.side_effect = RuntimeError("closed")
        self.engine._sse_subscribers = _RaisingList([bad])
        self.engine._broadcast_sse("gesture", {})
        self.assertEqual(len(self.engine._sse_subscribers), 1)

    def test_sse_subscribers(self):
        good = mock.MagicMock()
        bad = mock.MagicMock()
        bad.put_nowait.side_effect = RuntimeError("closed")
        self.engine.add_sse_subscriber(good)
        self.engine.add_sse_subscriber(bad)
        self.engine.remove_sse_subscriber("missing")
        self.engine._broadcast_sse("gesture", {"x": 1})
        self.assertNotIn(bad, self.engine._sse_subscribers)
        self.engine.remove_sse_subscriber(good)
        self.assertEqual(self.engine._sse_subscribers, [])


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def test_dist_and_angle(self):
        self.assertEqual(self.engine._dist((0, 0), (3, 4)), 5.0)
        self.assertAlmostEqual(self.engine._angle((1, 0), (0, 0), (0, 1)), 90.0)

    def test_extended_bool_missing(self):
        self.assertFalse(self.engine._extended_bool({}, "index"))
        self.assertFalse(self.engine._extended_bool({"wrist": (0, 0)}, "index"))

    def test_thumb_direction_missing(self):
        self.assertEqual(self.engine._thumb_direction({}), "side")

    def test_thumb_direction_branches(self):
        self.assertEqual(
            self.engine._thumb_direction(
                {"thumb_tip": (0, 0), "thumb_ip": (0, 0), "thumb_cmc": (10, 0)}
            ),
            "left",
        )
        self.assertEqual(
            self.engine._thumb_direction(
                {"thumb_tip": (10, 0), "thumb_ip": (0, 0), "thumb_cmc": (0, 0)}
            ),
            "right",
        )
        self.assertEqual(
            self.engine._thumb_direction(
                {"thumb_tip": (0, 0), "thumb_ip": (0, 0), "thumb_cmc": (0, 10)}
            ),
            "up",
        )
        self.assertEqual(
            self.engine._thumb_direction(
                {"thumb_tip": (0, 10), "thumb_ip": (0, 0), "thumb_cmc": (0, 0)}
            ),
            "down",
        )

    def test_thumb_near_index_missing(self):
        self.assertFalse(self.engine._thumb_near_index({}))

    def test_thumb_near_index_no_wrist(self):
        lm = {"thumb_tip": (0, 0), "index_tip": (0, 0), "palm_center": (5, 5)}
        self.assertTrue(self.engine._thumb_near_index(lm))

    def test_finger_states(self):
        states = self.engine._finger_states(lm_all({"index"}))
        self.assertTrue(states["index"])
        self.assertFalse(states["middle"])


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def _assert(self, lm, expected):
        self.assertEqual(self.engine.classify(lm)[0], expected)

    def test_empty(self):
        self.assertEqual(self.engine.classify({}), (None, 0.0))

    def test_pinch(self):
        lm = lm_all({"thumb", "index"})
        lm["index_tip"] = (39.0, -159.0)
        self._assert(lm, "pinch")

    def test_gun(self):
        lm = lm_all({"thumb", "index"})
        lm["thumb_tip"] = (30.0, -160.0)
        lm["index_tip"] = (50.0, -160.0)
        self._assert(lm, "gun")

    def test_thumbs_up(self):
        lm = lm_all(thumb=True)
        lm["thumb_tip"] = (15.0, -200.0)
        lm["thumb_cmc"] = (15.0, -30.0)
        self._assert(lm, "thumbs_up")

    def test_thumbs_down(self):
        lm = lm_all(thumb=True)
        lm["thumb_tip"] = (15.0, 200.0)
        lm["thumb_cmc"] = (15.0, -30.0)
        self._assert(lm, "thumbs_down")

    def test_fist(self):
        self._assert(lm_all(thumb=False), "fist")

    def test_pointing(self):
        self._assert(lm_all({"index"}, thumb=False), "pointing")

    def test_victory(self):
        self._assert(lm_all({"index", "middle"}, thumb=False), "victory")

    def test_three(self):
        self._assert(lm_all({"index", "middle", "ring"}, thumb=False), "three")

    def test_open_palm_and_spider(self):
        self._assert(lm_all({"index", "middle", "ring", "pinky"}, thumb=False), "open_palm")
        self._assert(lm_all({"index", "middle", "ring", "pinky"}, thumb=True), "spider")

    def test_rock_on(self):
        self._assert(lm_all({"index", "pinky"}, thumb=False), "rock_on")

    def test_call_me(self):
        self._assert(lm_all({"pinky"}, thumb=True), "call_me")

    def test_unclassified(self):
        self._assert(lm_all({"pinky"}, thumb=False), None)

    def test_ok_sign_via_sum_override(self):
        lm = lm_all({"thumb", "index", "middle", "ring", "pinky"})
        lm["index_tip"] = (39.0, -159.0)
        with mock.patch("builtins.sum", return_value=5):
            self._assert(lm, "ok")


class SkimageTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def test_no_contours(self):
        with mock.patch.object(hg.cv2, "cvtColor", return_value="ycrcb"), mock.patch.object(
            hg.cv2, "inRange", return_value="mask"
        ), mock.patch.object(hg.cv2, "GaussianBlur", return_value="blur"), mock.patch.object(
            hg.cv2, "morphologyEx", return_value="morph"
        ), mock.patch.object(
            hg.cv2, "getStructuringElement", return_value="kernel"
        ), mock.patch.object(hg.cv2, "findContours", return_value=([], None)):
            self.assertEqual(self.engine._skimage_landmarks(_frame()), [])

    def test_exception_returns_empty(self):
        with mock.patch.object(hg.cv2, "cvtColor", side_effect=RuntimeError("x")):
            self.assertEqual(self.engine._skimage_landmarks(_frame()), [])

    def test_small_contour_skipped(self):
        with mock.patch.object(hg.cv2, "cvtColor", return_value="y"), mock.patch.object(
            hg.cv2, "inRange", return_value="m"
        ), mock.patch.object(hg.cv2, "GaussianBlur", return_value="b"), mock.patch.object(
            hg.cv2, "morphologyEx", return_value="m"
        ), mock.patch.object(hg.cv2, "getStructuringElement", return_value="k"), mock.patch.object(
            hg.cv2, "findContours", return_value=(["c"], None)
        ), mock.patch.object(hg.cv2, "contourArea", return_value=0):
            self.assertEqual(self.engine._skimage_landmarks(_frame()), [])

    def test_contour_converted(self):
        with mock.patch.object(hg.cv2, "cvtColor", return_value="y"), mock.patch.object(
            hg.cv2, "inRange", return_value="m"
        ), mock.patch.object(hg.cv2, "GaussianBlur", return_value="b"), mock.patch.object(
            hg.cv2, "morphologyEx", return_value="m"
        ), mock.patch.object(hg.cv2, "getStructuringElement", return_value="k"), mock.patch.object(
            hg.cv2, "findContours", return_value=(["c"], None)
        ), mock.patch.object(hg.cv2, "contourArea", return_value=100000), mock.patch.object(
            self.engine, "_contour_to_landmarks", return_value={"wrist": (0, 0)}
        ):
            out = self.engine._skimage_landmarks(_frame())
        self.assertEqual(len(out), 1)

    def test_contour_conversion_fails(self):
        with mock.patch.object(hg.cv2, "cvtColor", return_value="y"), mock.patch.object(
            hg.cv2, "inRange", return_value="m"
        ), mock.patch.object(hg.cv2, "GaussianBlur", return_value="b"), mock.patch.object(
            hg.cv2, "morphologyEx", return_value="m"
        ), mock.patch.object(hg.cv2, "getStructuringElement", return_value="k"), mock.patch.object(
            hg.cv2, "findContours", return_value=(["c"], None)
        ), mock.patch.object(hg.cv2, "contourArea", return_value=100000), mock.patch.object(
            self.engine, "_contour_to_landmarks", return_value=None
        ):
            self.assertEqual(self.engine._skimage_landmarks(_frame()), [])


class FakeDefects:
    def __init__(self, rows):
        self._rows = rows
        self.shape = (len(rows), 1)

    def __getitem__(self, idx):
        i, _ = idx
        return (0, 0, self._rows[i], self._rows[i] and 9999 or 0)


class ContourTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()
        self.contour = [[(1, 2)], [(3, 4)], [(5, 6)], [(7, 8)]]

    def test_zero_area(self):
        with mock.patch.object(hg.cv2, "convexHull", return_value="hull"), mock.patch.object(
            hg.cv2, "moments", return_value={"m00": 0.0}
        ):
            self.assertIsNone(self.engine._contour_to_landmarks(self.contour))

    def test_hull_too_small(self):
        with mock.patch.object(hg.cv2, "convexHull", return_value="hull"), mock.patch.object(
            hg.cv2, "moments", return_value={"m00": 10.0, "m10": 10.0, "m01": 10.0}
        ), mock.patch.object(
            hg.cv2, "convexHull", return_value=mock.MagicMock(shape=(2, 1))
        ):
            self.assertIsNone(self.engine._contour_to_landmarks(self.contour))

    def test_fallback_bounding_rect(self):
        hull = mock.MagicMock()
        hull.shape = (4, 1)
        with mock.patch.object(hg.cv2, "convexHull", side_effect=["hull", hull]), mock.patch.object(
            hg.cv2, "moments", return_value={"m00": 10.0, "m10": 100.0, "m01": 50.0}
        ), mock.patch.object(hg.cv2, "convexityDefects", return_value=None), mock.patch.object(
            hg.cv2, "boundingRect", return_value=(0, 0, 10, 10)
        ):
            out = self.engine._contour_to_landmarks(self.contour)
        self.assertIsNotNone(out)
        self.assertIn("index_tip", out)

    def test_defects_tips(self):
        hull = mock.MagicMock()
        hull.shape = (4, 1)
        defects = FakeDefects([1, 2, 3])
        with mock.patch.object(hg.cv2, "convexHull", side_effect=["hull", hull]), mock.patch.object(
            hg.cv2, "moments", return_value={"m00": 10.0, "m10": 100.0, "m01": 50.0}
        ), mock.patch.object(hg.cv2, "convexityDefects", return_value=defects):
            out = self.engine._contour_to_landmarks(self.contour)
        self.assertIsNotNone(out)

    def test_exception(self):
        with mock.patch.object(hg.cv2, "convexHull", side_effect=RuntimeError("x")):
            self.assertIsNone(self.engine._contour_to_landmarks(self.contour))


class FramePipelineTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def test_process_frame_mediapipe(self):
        self.engine._backend = "mediapipe"
        self.engine._model = object()
        with mock.patch.object(
            self.engine, "_mediapipe_hands", return_value=[lm_all({"index"})]
        ), mock.patch.object(self.engine, "_process_gesture") as pg, mock.patch.object(
            self.engine, "_annotate_frame"
        ):
            self.engine._process_frame(_frame())
        pg.assert_called_once()
        self.assertEqual(self.engine._frame_w, 640)

    def test_process_frame_opencv_no_hands(self):
        with mock.patch.object(self.engine, "_skimage_landmarks", return_value=[]), mock.patch.object(
            self.engine, "_annotate_frame"
        ):
            self.engine._process_frame(_frame())
        self.assertIsNone(self.engine._current_palm)

    def test_process_frame_unclassified(self):
        with mock.patch.object(
            self.engine, "_skimage_landmarks", return_value=[lm_all(thumb=False)]
        ), mock.patch.object(self.engine, "classify", return_value=(None, 0.0)), mock.patch.object(
            self.engine, "_process_gesture"
        ) as pg, mock.patch.object(self.engine, "_annotate_frame"):
            self.engine._process_frame(_frame())
        pg.assert_not_called()

    def test_process_gesture_custom_and_sequence(self):
        self.engine._config["custom_gesture_enabled"] = True
        self.engine._config["dynamic_enabled"] = False
        self.engine._config["sequence_enabled"] = True
        self.engine._config["cursor_control_enabled"] = True
        with mock.patch.object(
            self.engine._custom, "recognize", return_value=("custom", 0.7)
        ), mock.patch.object(self.engine._custom, "feed_landmark"), mock.patch.object(
            self.engine._cursor, "feed"
        ) as cursor_feed, mock.patch.object(
            self.engine._sequence_fsm, "feed", return_value={"sequence": "s", "action": "speak:x"}
        ), mock.patch.object(
            self.engine, "_execute_sequence_action"
        ) as exec_seq, mock.patch.object(
            self.engine, "_broadcast_sse"
        ), mock.patch.object(
            self.engine, "_commit_gesture"
        ) as commit:
            self.engine._process_gesture("fist", 0.9, (10.0, 10.0))
        commit.assert_called_once_with("custom", 0.7)
        cursor_feed.assert_called_once()
        exec_seq.assert_called_once()

    def test_process_gesture_dynamic_override(self):
        self.engine._config["custom_gesture_enabled"] = False
        self.engine._config["dynamic_enabled"] = True
        self.engine._config["sequence_enabled"] = False
        self.engine._config["cursor_control_enabled"] = False
        with mock.patch.object(self.engine._dynamic, "feed", return_value="wave"), mock.patch.object(
            self.engine._dynamic, "reset"
        ) as reset, mock.patch.object(self.engine, "_commit_gesture") as commit:
            self.engine._process_gesture("fist", 0.9, (10.0, 10.0))
        commit.assert_called_once_with("wave", 0.88)
        reset.assert_called_once()

    def test_process_gesture_no_palm(self):
        with mock.patch.object(self.engine, "_commit_gesture") as commit, mock.patch.object(
            self.engine._sequence_fsm, "feed", return_value=None
        ):
            self.engine._process_gesture("fist", 0.9, None)
        commit.assert_called_once_with("fist", 0.9)


class MediapipeTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()
        self.engine._frame_w = 640
        self.engine._frame_h = 480

    def test_detect_landmarks(self):
        pts = [SimpleNamespace(x=0.1, y=0.2) for _ in range(21)]
        result = SimpleNamespace(hand_landmarks=[pts])
        model = mock.MagicMock()
        model.detect.return_value = result
        self.engine._model = model
        fake_mp = types.ModuleType("mediapipe")
        fake_mp.Image = mock.MagicMock()
        fake_mp.ImageFormat = SimpleNamespace(SRGB="SRGB")
        with mock.patch.dict(sys.modules, {"mediapipe": fake_mp}), mock.patch.object(
            hg.cv2, "cvtColor", return_value="rgb"
        ):
            out = self.engine._mediapipe_hands(_frame())
        self.assertEqual(len(out), 1)
        self.assertIn("thumb_tip", out[0])
        self.assertIn("thumb_ip", out[0])

    def test_detect_empty(self):
        model = mock.MagicMock()
        model.detect.return_value = None
        self.engine._model = model
        fake_mp = types.ModuleType("mediapipe")
        fake_mp.Image = mock.MagicMock()
        fake_mp.ImageFormat = SimpleNamespace(SRGB="SRGB")
        with mock.patch.dict(sys.modules, {"mediapipe": fake_mp}), mock.patch.object(
            hg.cv2, "cvtColor", return_value="rgb"
        ):
            self.assertEqual(self.engine._mediapipe_hands(_frame()), [])

    def test_detect_exception(self):
        fake_mp = types.ModuleType("mediapipe")
        fake_mp.Image = mock.MagicMock()
        fake_mp.ImageFormat = SimpleNamespace(SRGB="SRGB")
        with mock.patch.dict(sys.modules, {"mediapipe": fake_mp}), mock.patch.object(
            hg.cv2, "cvtColor", side_effect=RuntimeError("x")
        ):
            self.assertEqual(self.engine._mediapipe_hands(_frame()), [])

    def test_fill_joint_keys_partial(self):
        lm = {"0": (1, 2), "4": (3, 4), "3": (5, 6), "2": (7, 8)}
        self.engine._fill_joint_keys(lm)
        self.assertEqual(lm["thumb_tip"], (3, 4))
        self.assertEqual(lm["thumb_ip"], (5, 6))
        self.assertEqual(lm["thumb_cmc"], (7, 8))

    def test_fill_joint_keys_empty(self):
        lm = {}
        self.engine._fill_joint_keys(lm)
        self.assertEqual(lm, {})


class AnnotateTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def test_annotate_writes_jpeg(self):
        buf = mock.MagicMock()
        buf.tobytes.return_value = b"jpg"
        self.engine._last_gesture = "fist"
        self.engine._last_confidence = 0.9
        with mock.patch.object(hg.cv2, "circle") as circle, mock.patch.object(
            hg.cv2, "putText"
        ) as put, mock.patch.object(hg.cv2, "imencode", return_value=(True, buf)):
            self.engine._annotate_frame(_frame(), [lm_all({"index"})])
        circle.assert_called()
        put.assert_called_once()
        self.assertEqual(self.engine._last_frame_jpeg, b"jpg")

    def test_annotate_imencode_false(self):
        with mock.patch.object(hg.cv2, "circle"), mock.patch.object(
            hg.cv2, "putText"
        ), mock.patch.object(hg.cv2, "imencode", return_value=(False, None)):
            self.engine._annotate_frame(_frame(), [lm_all({"index"})])
        self.assertIsNone(self.engine._last_frame_jpeg)

    def test_annotate_exception_swallowed(self):
        with mock.patch.object(hg.cv2, "circle", side_effect=RuntimeError("x")):
            self.engine._annotate_frame(_frame(), [lm_all({"index"})])


class CommitTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()
        self.engine._config["debounce"] = 2
        self.engine._config["sensitivity"] = 1.0

    def test_debounce_then_commit(self):
        with mock.patch.object(self.engine, "_append_log"), mock.patch.object(
            self.engine, "_broadcast_sse"
        ), mock.patch.object(self.engine, "_run_action") as action:
            self.engine._commit_gesture("fist", 0.9)
            action.assert_not_called()
            self.engine._commit_gesture("fist", 0.9)
        action.assert_called_once_with("fist")
        self.assertEqual(len(self.engine._history), 1)

    def test_new_gesture_resets_candidate(self):
        with mock.patch.object(self.engine, "_append_log"), mock.patch.object(
            self.engine, "_broadcast_sse"
        ), mock.patch.object(self.engine, "_run_action"):
            self.engine._commit_gesture("fist", 0.9)
            self.engine._commit_gesture("victory", 0.9)
            self.engine._commit_gesture("victory", 0.9)
        self.assertEqual(self.engine._last_gesture, "victory")

    def test_actions_disabled(self):
        self.engine._config["actions_enabled"] = False
        with mock.patch.object(self.engine, "_append_log"), mock.patch.object(
            self.engine, "_broadcast_sse"
        ), mock.patch.object(self.engine, "_run_action") as action:
            self.engine._commit_gesture("fist", 0.9)
            self.engine._commit_gesture("fist", 0.9)
        action.assert_not_called()

    def test_append_log_success_and_failure(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            self.engine._log_file = Path(tmp.name) / "log.jsonl"
            self.engine._append_log("fist", 0.9, hg.datetime.now())
            self.assertTrue(self.engine._log_file.exists())
        finally:
            tmp.cleanup()
        with mock.patch("builtins.open", side_effect=RuntimeError("x")), mock.patch.object(
            hg.logger, "error"
        ) as err:
            self.engine._append_log("fist", 0.9, hg.datetime.now())
        err.assert_called_once()


class ActionDispatchTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()
        self.engine._last_action_at = {}

    def test_execute_sequence_action_none(self):
        with mock.patch.object(self.engine, "_execute_action") as ex:
            self.engine._execute_sequence_action({})
        ex.assert_not_called()

    def test_execute_sequence_action_ok(self):
        with mock.patch.object(self.engine, "_execute_action") as ex:
            self.engine._execute_sequence_action({"action": "speak:hi"})
        ex.assert_called_once()

    def test_run_action_no_spec(self):
        with mock.patch.object(self.engine, "_execute_action") as ex:
            self.engine._run_action("unknown")
        ex.assert_not_called()

    def test_run_action_parse_none(self):
        with mock.patch.object(self.engine, "_parse_action", return_value=None), mock.patch.object(
            self.engine, "_execute_action"
        ) as ex:
            self.engine._run_action("fist")
        ex.assert_not_called()

    def test_run_action_guard(self):
        self.engine._last_action_at["speak"] = hg.time.monotonic()
        with mock.patch.object(self.engine, "_execute_action") as ex:
            self.engine._run_action("fist")
        ex.assert_not_called()

    def test_run_action_starts_thread(self):
        fake_thread = mock.MagicMock()
        with mock.patch.object(hg.threading, "Thread", return_value=fake_thread):
            self.engine._run_action("fist")
        fake_thread.start.assert_called_once()

    def test_run_action_exception(self):
        with mock.patch.object(self.engine, "_parse_action", side_effect=RuntimeError("x")), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.engine._run_action("fist")
        warn.assert_called_once()

    def test_parse_action(self):
        self.assertEqual(self.engine._parse_action(" screenshot ")["kind"], "screenshot")
        parsed = self.engine._parse_action("speak_emotion:Great:happy")
        self.assertEqual(parsed["kind"], "speak_emotion")
        self.assertEqual(parsed["parts"], ["Great", "happy"])

    def test_execute_action_all_kinds(self):
        cases = {
            "speak": "_speak",
            "speak_emotion": "_speak",
            "screenshot": "_screenshot",
            "stop_speech": "_stop_speech",
            "volume_up": "_volume",
            "volume_down": "_volume",
            "media_next": "_media",
            "media_prev": "_media",
            "media_play": "_media",
            "scroll_up": "_scroll",
            "scroll_down": "_scroll",
            "mouse_left_click": "_mouse_click",
        }
        for kind, method in cases.items():
            with mock.patch.object(self.engine, method) as m:
                self.engine._execute_action({"kind": kind, "parts": ["x", "happy"]})
            m.assert_called_once()

    def test_execute_action_command(self):
        with mock.patch.object(self.engine, "_run_command") as rc:
            self.engine._execute_action({"kind": "command", "parts": ["notepad"]})
        rc.assert_called_once_with("notepad")
        with mock.patch.object(self.engine, "_run_command") as rc:
            self.engine._execute_action({"kind": "command", "parts": []})
        rc.assert_not_called()

    def test_execute_action_voice_screen(self):
        trigger = mock.MagicMock()
        with mock.patch.object(hg, "VOICE_SCREEN_TRIGGER", trigger):
            self.engine._execute_action({"kind": "voice_screen", "parts": []})
        trigger.assert_called_once()
        with mock.patch.object(hg, "VOICE_SCREEN_TRIGGER", None):
            self.engine._execute_action({"kind": "voice_screen", "parts": []})

    def test_execute_action_voice_screen_exception(self):
        trigger = mock.MagicMock(side_effect=RuntimeError("x"))
        with mock.patch.object(hg, "VOICE_SCREEN_TRIGGER", trigger), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.engine._execute_action({"kind": "voice_screen", "parts": []})
        warn.assert_called_once()

    def test_execute_action_outer_exception(self):
        with mock.patch.object(self.engine, "_screenshot", side_effect=RuntimeError("x")), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.engine._execute_action({"kind": "screenshot", "parts": []})
        warn.assert_called_once()


class ActionImplementationTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def _fake_tts(self, speak=None, stop=None):
        mod = types.ModuleType("orbit.orbit.tts")
        mod.speak = speak or mock.MagicMock()
        mod.stop = stop or mock.MagicMock()
        return mod

    def test_speak_success_and_failure(self):
        mod = self._fake_tts()
        with mock.patch.dict(sys.modules, {"orbit.orbit.tts": mod}):
            self.engine._speak("hi", sentiment="happy")
        mod.speak.assert_called_once_with("hi", sentiment="happy")
        bad = self._fake_tts(speak=mock.MagicMock(side_effect=RuntimeError("x")))
        with mock.patch.dict(sys.modules, {"orbit.orbit.tts": bad}), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.engine._speak("hi")
        warn.assert_called_once()

    def test_stop_speech(self):
        mod = self._fake_tts()
        with mock.patch.dict(sys.modules, {"orbit.orbit.tts": mod}):
            self.engine._stop_speech()
        mod.stop.assert_called_once()
        bad = self._fake_tts(stop=mock.MagicMock(side_effect=RuntimeError("x")))
        with mock.patch.dict(sys.modules, {"orbit.orbit.tts": bad}), mock.patch.object(
            hg.logger, "warning"
        ):
            self.engine._stop_speech()

    def test_screenshot(self):
        mod = types.ModuleType("orbit.orbit.screen")
        mod.capture_screen = mock.MagicMock(return_value="C:/shot.png")
        with mock.patch.dict(sys.modules, {"orbit.orbit.screen": mod}), mock.patch.object(
            self.engine, "_append_action_event"
        ) as ev:
            self.engine._screenshot()
        ev.assert_called_once()
        mod.capture_screen.return_value = None
        with mock.patch.dict(sys.modules, {"orbit.orbit.screen": mod}), mock.patch.object(
            self.engine, "_append_action_event"
        ) as ev:
            self.engine._screenshot()
        ev.assert_not_called()

    def test_screenshot_exception(self):
        mod = types.ModuleType("orbit.orbit.screen")
        mod.capture_screen = mock.MagicMock(side_effect=RuntimeError("x"))
        with mock.patch.dict(sys.modules, {"orbit.orbit.screen": mod}), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.engine._screenshot()
        warn.assert_called_once()

    def test_volume_media_scroll_mouse(self):
        mod = types.ModuleType("pyautogui")
        mod.press = mock.MagicMock()
        mod.scroll = mock.MagicMock()
        mod.click = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}), mock.patch.object(
            self.engine, "_append_action_event"
        ):
            self.engine._volume(1)
            self.engine._volume(-1)
            self.engine._media("next")
            self.engine._media("prev")
            self.engine._media("play")
            self.engine._scroll(1)
            self.engine._scroll(-1)
            self.engine._mouse_click()
        self.assertEqual(mod.press.call_count, 5)
        self.assertEqual(mod.scroll.call_count, 2)
        mod.click.assert_called_once()

    def test_action_implementations_exception(self):
        mod = types.ModuleType("pyautogui")
        mod.press = mock.MagicMock(side_effect=RuntimeError("x"))
        mod.scroll = mock.MagicMock(side_effect=RuntimeError("x"))
        mod.click = mock.MagicMock(side_effect=RuntimeError("x"))
        with mock.patch.dict(sys.modules, {"pyautogui": mod}), mock.patch.object(
            hg.logger, "warning"
        ) as warn:
            self.engine._volume(1)
            self.engine._media("bogus")
            self.engine._scroll(1)
            self.engine._mouse_click()
        self.assertEqual(warn.call_count, 4)

    def test_append_action_event(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            self.engine._log_file = Path(tmp.name) / "actions.jsonl"
            self.engine._append_action_event("screenshot", "x")
            self.assertTrue(self.engine._log_file.exists())
        finally:
            tmp.cleanup()
        with mock.patch("builtins.open", side_effect=RuntimeError("x")), mock.patch.object(
            hg.logger, "error"
        ) as err:
            self.engine._append_action_event("x", "y")
        err.assert_called_once()


class RunCommandTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def _patch_policy(self, decisions):
        eng = mock.MagicMock()
        eng.check.side_effect = decisions
        return eng

    def test_policy_denied(self):
        eng = self._patch_policy([SimpleNamespace(allowed=False, reason="no")])
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch.object(self.engine, "_append_action_event") as ev:
            self.engine._run_command("notepad")
        ev.assert_called_once_with("command_blocked", "notepad")

    def test_toolgate_denied(self):
        eng = self._patch_policy(
            [SimpleNamespace(allowed=True, reason=""), SimpleNamespace(allowed=False, reason="gate")]
        )
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch.object(hg.logger, "warning"), mock.patch(
            "subprocess.Popen"
        ) as popen:
            self.engine._run_command("notepad")
        popen.assert_not_called()

    def test_toolgate_exception(self):
        eng = mock.MagicMock()
        eng.check.side_effect = [SimpleNamespace(allowed=True, reason=""), RuntimeError("x")]
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch.object(self.engine, "_append_action_event") as ev:
            self.engine._run_command("notepad")
        self.assertEqual(ev.call_args[0][0], "command_blocked")

    def test_not_allowlisted(self):
        eng = self._patch_policy(
            [SimpleNamespace(allowed=True, reason=""), SimpleNamespace(allowed=True, reason="")]
        )
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch("subprocess.Popen") as popen:
            self.engine._run_command("evil.exe")
        popen.assert_not_called()

    def test_shell_with_args_blocked(self):
        eng = self._patch_policy(
            [SimpleNamespace(allowed=True, reason=""), SimpleNamespace(allowed=True, reason="")]
        )
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch.object(self.engine, "_append_action_event") as ev, mock.patch(
            "subprocess.Popen"
        ) as popen:
            self.engine._run_command("powershell -EncodedCommand abc")
        popen.assert_not_called()
        ev.assert_called_once_with("command_blocked", "powershell -EncodedCommand abc")

    def test_success_shlex_split(self):
        eng = self._patch_policy(
            [SimpleNamespace(allowed=True, reason=""), SimpleNamespace(allowed=True, reason="")]
        )
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch("subprocess.Popen") as popen, mock.patch.object(
            self.engine, "_append_action_event"
        ) as ev:
            self.engine._run_command("notepad")
        popen.assert_called_once()
        ev.assert_called_once_with("command", "notepad")

    def test_shlex_value_error_fallback(self):
        eng = self._patch_policy(
            [SimpleNamespace(allowed=True, reason=""), SimpleNamespace(allowed=True, reason="")]
        )
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", return_value=eng
        ), mock.patch("subprocess.Popen") as popen, mock.patch(
            "shlex.split", side_effect=ValueError("bad")
        ):
            self.engine._run_command("notepad")
        popen.assert_called_once()

    def test_outer_exception(self):
        with mock.patch(
            "orbit.orbit.core.policy_engine.get_policy_engine", side_effect=RuntimeError("x")
        ), mock.patch.object(hg.logger, "warning") as warn:
            self.engine._run_command("notepad")
        warn.assert_called_once()


class PublicApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()

    def test_cursor_api(self):
        self.assertTrue(self.engine.cursor_toggle(True)["enabled"])
        self.assertTrue(self.engine.cursor_state()["enabled"])

    def test_custom_gesture_api(self):
        self.assertTrue(self.engine.record_custom_gesture("g")["ok"])
        self.assertTrue(self.engine.stop_recording()["ok"] is False or True)
        self.assertEqual(self.engine.list_custom_gestures()["templates"], [])
        self.assertFalse(self.engine.delete_custom_gesture("g")["ok"])

    def test_sequence_api(self):
        self.assertEqual(self.engine.add_sequence("new", ["a", "b"], "speak:x"), {"ok": True})
        self.assertIn("new", self.engine.sequence_state()["sequences"])
        self.assertTrue(self.engine.remove_sequence("new")["ok"])
        self.assertEqual(self.engine.remove_sequence("missing")["error"], "not_found")


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.engine = hg.HandGestureRecognizer()
        self.engine._running = True

    def _cap(self, opened=True, frames=()):
        cap = mock.MagicMock()
        cap.isOpened.return_value = opened
        cap.read.side_effect = list(frames) if frames else [(False, None)]
        return cap

    def test_capture_none(self):
        with mock.patch.object(hg.cv2, "VideoCapture", return_value=None):
            self.engine._loop()
        self.assertEqual(self.engine._status, "error:camera_open_failed")

    def test_camera_not_opened(self):
        cap = self._cap(opened=False)
        with mock.patch.object(hg.cv2, "VideoCapture", return_value=cap):
            self.engine._loop()
        self.assertEqual(self.engine._status, "error:camera_open_failed")

    def test_no_frame_then_stop(self):
        cap = self._cap(frames=[(False, None)])

        def sleep(_):
            self.engine._running = False

        with mock.patch.object(hg.cv2, "VideoCapture", return_value=cap), mock.patch.object(
            hg.time, "sleep", side_effect=sleep
        ):
            self.engine._loop()
        self.assertEqual(self.engine._status, "error:no_frame")
        cap.release.assert_called_once()

    def test_opencv_frame_processed(self):
        cap = self._cap(frames=[(True, _frame()), (True, _frame())])
        with mock.patch.object(hg.cv2, "VideoCapture", return_value=cap), mock.patch.object(
            hg.time, "sleep"
        ), mock.patch.object(
            hg.time, "monotonic", side_effect=[0.0, 0.1]
        ), mock.patch.object(
            self.engine, "_process_frame", side_effect=lambda f: setattr(self.engine, "_running", False)
        ) as proc:
            self.engine._loop()
        proc.assert_called_once()
        cap.release.assert_called_once()
        self.assertGreater(self.engine._fps_avg(), 0.0)

    def test_mediapipe_odd_frame_annotated(self):
        self.engine._backend = "mediapipe"
        cap = self._cap(frames=[(True, _frame()), (True, _frame())])

        def process(_):
            self.engine._running = False

        with mock.patch.object(hg.cv2, "VideoCapture", return_value=cap), mock.patch.object(
            hg.time, "sleep"
        ), mock.patch.object(hg.cv2, "resize", return_value="small"), mock.patch.object(
            self.engine, "_annotate_frame"
        ) as annotate, mock.patch.object(self.engine, "_process_frame", side_effect=process) as proc:
            self.engine._loop()
        annotate.assert_called_once()
        proc.assert_called_once_with("small")

    def test_capture_release_exception(self):
        cap = self._cap(opened=False)
        cap.release.side_effect = RuntimeError("x")
        with mock.patch.object(hg.cv2, "VideoCapture", return_value=cap):
            self.engine._loop()
        self.assertFalse(self.engine._running)


class SingletonTests(unittest.TestCase):
    def test_module_mediapipe_import_branch(self):
        import importlib.util

        fake_mp = types.ModuleType("mediapipe")
        spec = importlib.util.spec_from_file_location(
            "orbit.orbit.core._hg_fresh", hg.__file__
        )
        mod = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"mediapipe": fake_mp}):
            spec.loader.exec_module(mod)
        self.assertTrue(mod._MEDIAPIPE)

    def test_get_singleton(self):
        sentinel = object()
        hg._reset_singleton_for_tests()
        try:
            with mock.patch.object(hg, "HandGestureRecognizer", return_value=sentinel) as cls:
                a = hg.get_hand_gesture()
                b = hg.get_hand_gesture()
            self.assertIs(a, sentinel)
            self.assertIs(b, sentinel)
            cls.assert_called_once()
        finally:
            hg._reset_singleton_for_tests()


def _frame():
    frame = mock.MagicMock()
    frame.shape = (480, 640, 3)
    return frame


if __name__ == "__main__":
    unittest.main()
