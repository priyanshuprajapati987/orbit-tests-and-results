"""Deep tests for orbit/orbit/screen_sharing.py (Loop 38/5)."""
import threading, time, unittest
from unittest import mock
from orbit.orbit import screen_sharing as ss

class StateTests(unittest.TestCase):
    def setUp(self):
        ss.stop()
        # reset globals
        ss._sharing.clear()
    def test_set_on_frame(self):
        cb = lambda d: None
        ss.set_on_frame(cb)
        self.assertIs(ss._on_frame, cb)
        ss.set_on_frame(None)
    def test_start_already_active(self):
        ss._sharing.set()
        self.assertFalse(ss.start())
        ss._sharing.clear()
    def test_start_success(self):
        with mock.patch("threading.Thread") as T:
            self.assertTrue(ss.start(quality=80, fps=5))
        self.assertEqual(ss._quality, 80)
        self.assertEqual(ss._fps, 5)
        self.assertTrue(ss._sharing.is_set())
        ss._sharing.clear()
    def test_stop(self):
        ss._sharing.set()
        self.assertTrue(ss.stop())
        self.assertFalse(ss._sharing.is_set())
    def test_is_active(self):
        ss._sharing.clear()
        self.assertFalse(ss.is_active())
        ss._sharing.set()
        self.assertTrue(ss.is_active())
        ss._sharing.clear()

class CaptureFrameTests(unittest.TestCase):
    def test_mss_success(self):
        mss_mod = mock.MagicMock()
        sct = mock.MagicMock()
        sct.monitors = [None, {"left": 0, "top": 0, "width": 10, "height": 10}]
        screenshot = mock.MagicMock()
        screenshot.size = (10, 10)
        screenshot.rgb = b"\x00" * 300
        sct.grab.return_value = screenshot
        mss_mod.mss.return_value = sct
        img = mock.MagicMock()
        buf = mock.MagicMock()
        buf.getvalue.return_value = b"JPEGDATA"
        img.save = lambda b, format=None, quality=None, optimize=None: b.write(b"JPEGDATA") if hasattr(b, "write") else None
        PIL = mock.MagicMock()
        PIL.Image.frombytes.return_value = img
        with mock.patch.dict("sys.modules", {"mss": mss_mod, "PIL": PIL, "PIL.Image": PIL.Image}), \
             mock.patch("io.BytesIO", return_value=buf):
            # ensure buf.getvalue returns bytes
            buf.getvalue.return_value = b"JPEGDATA"
            r = ss._capture_frame()
        self.assertEqual(r, __import__("base64").b64encode(b"JPEGDATA").decode("utf-8"))

    def test_mss_fail_fallback_pyautogui(self):
        # mss raises
        mss_mod = mock.MagicMock()
        mss_mod.mss.side_effect = RuntimeError("no mss")
        img = mock.MagicMock()
        buf = mock.MagicMock()
        buf.getvalue.return_value = b"FALLBACK"
        img.save = lambda b, format=None, quality=None, optimize=None: None
        pyautogui = mock.MagicMock()
        pyautogui.screenshot.return_value = img
        PIL = mock.MagicMock()
        PIL.Image = mock.MagicMock()
        with mock.patch.dict("sys.modules", {"mss": mss_mod, "pyautogui": pyautogui, "PIL": PIL, "PIL.Image": PIL.Image}), \
             mock.patch("io.BytesIO", return_value=buf):
            buf.getvalue.return_value = b"FALLBACK"
            # make PIL.Image.frombytes not needed; pyautogui path uses img.save
            r = ss._capture_frame()
        self.assertEqual(r, __import__("base64").b64encode(b"FALLBACK").decode("utf-8"))

    def test_all_fail(self):
        with mock.patch.dict("sys.modules", {"mss": None, "pyautogui": None, "PIL": None, "PIL.Image": None}):
            # force imports to fail
            r = ss._capture_frame()
        self.assertIsNone(r)

class GetMssTests(unittest.TestCase):
    def test_cached(self):
        ss._mss = "cached"
        self.assertEqual(ss._get_mss(), "cached")
        ss._mss = None

class CaptureLoopTests(unittest.TestCase):
    def test_loop_runs_once(self):
        ss._sharing.set()
        frames = []
        ss.set_on_frame(lambda d: frames.append(d))
        ss._quality = 60
        ss._fps = 2
        # mock _capture_frame to return a frame then stop
        def capture():
            ss._sharing.clear()
            return "frameb64"
        with mock.patch("orbit.orbit.screen_sharing._capture_frame", side_effect=capture), \
             mock.patch("time.sleep"):
            ss._capture_loop()
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["cmd"], "screen_frame")
        ss.set_on_frame(None)

    def test_loop_no_frame(self):
        ss._sharing.set()
        def capture():
            ss._sharing.clear()
            return None
        with mock.patch("orbit.orbit.screen_sharing._capture_frame", side_effect=capture), \
             mock.patch("time.sleep"):
            ss._capture_loop()  # no crash
        ss._sharing.clear()

    def test_loop_callback_exception(self):
        ss._sharing.set()
        ss.set_on_frame(lambda d: (_ for _ in ()).throw(RuntimeError("cb")))
        def capture():
            ss._sharing.clear()
            return "frameb64"
        with mock.patch("orbit.orbit.screen_sharing._capture_frame", side_effect=capture), \
             mock.patch("time.sleep"), \
             mock.patch.object(ss, "logger") as lg:
            ss._capture_loop()
        lg.exception.assert_called()
        ss.set_on_frame(None)
        ss._sharing.clear()

    def test_loop_mss_close(self):
        ss._sharing.set()
        ss._mss = mock.MagicMock()
        def capture():
            ss._sharing.clear()
            return None
        with mock.patch("orbit.orbit.screen_sharing._capture_frame", side_effect=capture), \
             mock.patch("time.sleep"):
            ss._capture_loop()
        self.assertIsNone(ss._mss)
        ss._sharing.clear()

if __name__ == "__main__":
    unittest.main()
