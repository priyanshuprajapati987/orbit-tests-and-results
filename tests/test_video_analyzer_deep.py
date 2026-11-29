"""Deep tests for orbit/orbit/core/video_analyzer.py (Loop 28/3)."""
import unittest
from unittest import mock
from orbit.orbit.core import video_analyzer as va

class Tests(unittest.TestCase):
    def test_no_cv2(self):
        # force ImportError for cv2
        with mock.patch("builtins.__import__", side_effect=lambda name, *a, **k: (_ for _ in ()).throw(ImportError("no")) if name == "cv2" else __import__(name, *a, **k)):
            a = va.VideoAnalyzer()
            self.assertEqual(a.analyze("x.mp4"), {"error": "opencv not installed", "frames": 0})
    def test_success(self):
        cv2 = mock.MagicMock()
        cap = mock.MagicMock()
        cap.get.side_effect = [30.0, 900]
        cv2.VideoCapture.return_value = cap
        cv2.CAP_PROP_FPS = 5
        cv2.CAP_PROP_FRAME_COUNT = 7
        with mock.patch.dict("sys.modules", {"cv2": cv2}):
            a = va.VideoAnalyzer()
            r = a.analyze("x.mp4")
        self.assertEqual(r["fps"], 30.0)
        self.assertEqual(r["frames"], 900)
        self.assertEqual(r["duration_sec"], 30.0)
        cap.release.assert_called_once()
    def test_exception(self):
        cv2 = mock.MagicMock()
        cv2.VideoCapture.side_effect = RuntimeError("boom")
        with mock.patch.dict("sys.modules", {"cv2": cv2}):
            a = va.VideoAnalyzer()
            r = a.analyze("x.mp4")
        self.assertEqual(r, {"error": "boom"})
    def test_fps_zero(self):
        cv2 = mock.MagicMock()
        cap = mock.MagicMock()
        cap.get.side_effect = [0.0, 100]
        cv2.VideoCapture.return_value = cap
        with mock.patch.dict("sys.modules", {"cv2": cv2}):
            a = va.VideoAnalyzer()
            r = a.analyze("x.mp4")
        self.assertEqual(r["duration_sec"], 0)
    def test_singleton(self):
        va._analyzer = None
        a = va.get_video_analyzer(); b = va.get_video_analyzer()
        self.assertIs(a, b)
        va._analyzer = None

if __name__ == "__main__":
    unittest.main()
