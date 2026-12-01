"""Deep tests for orbit/orbit/core/screen_recorder.py (Loop 39/2)."""
import time, unittest
from unittest import mock
from orbit.orbit.core import screen_recorder as sr

class Tests(unittest.TestCase):
    def setUp(self): self.r = sr.ScreenRecorder()

    def test_no_deps(self):
        with mock.patch.object(sr, "HAS_PYAUTOGUI", False):
            self.assertEqual(self.r.start(), {"error": "pyautogui + Pillow required"})
        with mock.patch.object(sr, "HAS_PIL", False):
            self.assertEqual(self.r.start(), {"error": "pyautogui + Pillow required"})

    def test_start_already(self):
        self.r._recording = True
        self.assertEqual(self.r.start(), {"error": "already recording"})

    def test_start_bad_fps(self):
        with mock.patch.object(sr, "HAS_PYAUTOGUI", True), mock.patch.object(sr, "HAS_PIL", True):
            self.assertEqual(self.r.start("abc"), {"error": "fps must be an integer 1..30"})

    def test_start_success(self):
        with mock.patch.object(sr, "HAS_PYAUTOGUI", True), mock.patch.object(sr, "HAS_PIL", True), mock.patch("threading.Thread") as T:
            r = self.r.start(5)
        self.assertEqual(r, {"status": "recording", "fps": 5, "max_frames": sr.ScreenRecorder.MAX_FRAMES})
        T.assert_called_once()

    def test_start_clamp(self):
        with mock.patch.object(sr, "HAS_PYAUTOGUI", True), mock.patch.object(sr, "HAS_PIL", True), mock.patch("threading.Thread"):
            r = self.r.start(100)
        self.assertEqual(r["fps"], 30)
        self.r._recording = False
        with mock.patch.object(sr, "HAS_PYAUTOGUI", True), mock.patch.object(sr, "HAS_PIL", True), mock.patch("threading.Thread"):
            r = self.r.start(0)
        self.assertEqual(r["fps"], 1)

    def test_stop_not_recording(self):
        self.assertEqual(self.r.stop(), {"error": "not recording"})

    def test_stop_no_frames(self):
        self.r._recording = True
        self.r._thread = None
        r = self.r.stop()
        self.assertEqual(r, {"error": "no frames captured"})

    def test_stop_success(self):
        img = mock.MagicMock()
        img.convert.return_value = img
        img.save = mock.MagicMock()
        self.r._recording = True
        self.r._frames = [img, img]
        self.r._thread = None
        with mock.patch("time.time", return_value=1000.0), mock.patch("os.makedirs", create=True):
            r = self.r.stop()
        self.assertEqual(r["status"], "saved")
        self.assertEqual(r["frames"], 2)
        self.assertIn("path", r)
        self.assertEqual(self.r._frames, [])

    def test_stop_exception(self):
        img = mock.MagicMock()
        img.convert.side_effect = RuntimeError("boom")
        self.r._recording = True
        self.r._frames = [img]
        self.r._thread = None
        r = self.r.stop()
        self.assertEqual(r, {"error": "boom"})

    def test_get_status(self):
        self.r._recording = True
        self.r._frames = [1, 2]
        self.assertEqual(self.r.get_status(), {"recording": True, "frames": 2})

    def test_record_loop(self):
        img = mock.MagicMock()
        pyautogui = mock.MagicMock()
        pyautogui.screenshot.return_value = img
        with mock.patch.object(sr, "pyautogui", pyautogui, create=True), mock.patch("time.sleep"):
            self.r._recording = True
            self.r._frames = []
            # run loop: capture 2 frames then stop
            def sleep_side(_):
                if len(self.r._frames) >= 2:
                    self.r._recording = False
            with mock.patch("time.sleep", side_effect=sleep_side):
                self.r._record_loop(5)
            self.assertEqual(len(self.r._frames), 2)
            self.assertFalse(self.r._recording)

    def test_record_loop_exception(self):
        pyautogui = mock.MagicMock()
        pyautogui.screenshot.side_effect = RuntimeError("boom")
        with mock.patch.object(sr, "pyautogui", pyautogui, create=True), mock.patch("time.sleep", side_effect=lambda _: setattr(self.r, "_recording", False)):
            self.r._recording = True
            self.r._frames = []
            self.r._record_loop(5)
        self.assertEqual(self.r._frames, [])
        self.assertFalse(self.r._recording)

    def test_record_loop_max_frames(self):
        img = mock.MagicMock()
        pyautogui = mock.MagicMock()
        pyautogui.screenshot.return_value = img
        self.r.MAX_FRAMES = 2
        with mock.patch.object(sr, "pyautogui", pyautogui, create=True), mock.patch("time.sleep"):
            self.r._recording = True
            self.r._frames = []
            self.r._record_loop(5)
        self.assertEqual(len(self.r._frames), 2)
        self.assertFalse(self.r._recording)

    def test_singleton(self):
        sr._recorder = None
        a = sr.get_recorder(); b = sr.get_recorder()
        self.assertIs(a, b)
        sr._recorder = None

if __name__ == "__main__":
    unittest.main()
