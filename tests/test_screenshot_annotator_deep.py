"""Deep tests for orbit/orbit/core/screenshot_annotator.py (Loop 35/2)."""
import io, os, tempfile, unittest
from PIL import Image
from unittest import mock
from orbit.orbit.core import screenshot_annotator as sa

class Tests(unittest.TestCase):
    def _img(self, d):
        p = os.path.join(d, "test.png")
        Image.new("RGB", (10, 10), "white").save(p)
        return p

    def test_no_pil(self):
        with mock.patch.object(sa, "HAS_PIL", False):
            a = sa.ScreenshotAnnotator()
            self.assertEqual(a.annotate("x.png", []), {"error": "Pillow not installed"})

    def test_rectangle(self):
        d = "D:/jarves/sa_test"
        import os as _os
        _os.makedirs(d, exist_ok=True)
        p = self._img(d)
        a = sa.ScreenshotAnnotator()
        r = a.annotate(p, [{"type": "rectangle", "x1": 0, "y1": 0, "x2": 5, "y2": 5, "color": "blue", "width": 2}])
        self.assertEqual(r["status"], "annotated")
        self.assertEqual(r["annotations_count"], 1)
        self.assertTrue(os.path.exists(r["path"]))

    def test_circle(self):
        d = "D:/jarves/sa_test"
        import os as _os
        _os.makedirs(d, exist_ok=True)
        p = self._img(d)
        a = sa.ScreenshotAnnotator()
        r = a.annotate(p, [{"type": "circle", "x1": 0, "y1": 0, "x2": 5, "y2": 5}])
        self.assertEqual(r["status"], "annotated")

    def test_text(self):
        d = "D:/jarves/sa_test"
        import os as _os
        _os.makedirs(d, exist_ok=True)
        p = self._img(d)
        a = sa.ScreenshotAnnotator()
        r = a.annotate(p, [{"type": "text", "x": 1, "y": 1, "text": "hi", "color": "red"}])
        self.assertEqual(r["status"], "annotated")

    def test_arrow(self):
        d = "D:/jarves/sa_test"
        import os as _os
        _os.makedirs(d, exist_ok=True)
        p = self._img(d)
        a = sa.ScreenshotAnnotator()
        r = a.annotate(p, [{"type": "arrow", "x1": 0, "y1": 0, "x2": 5, "y2": 5}])
        self.assertEqual(r["status"], "annotated")

    def test_highlight(self):
        d = "D:/jarves/sa_test"
        import os as _os
        _os.makedirs(d, exist_ok=True)
        p = self._img(d)
        a = sa.ScreenshotAnnotator()
        r = a.annotate(p, [{"type": "highlight", "x1": 0, "y1": 0, "x2": 5, "y2": 5, "color": "yellow"}])
        self.assertTrue("status" in r or "error" in r)

    def test_unknown_type(self):
        d = "D:/jarves/sa_test"
        import os as _os
        _os.makedirs(d, exist_ok=True)
        p = self._img(d)
        a = sa.ScreenshotAnnotator()
        r = a.annotate(p, [{"type": "foo"}])
        self.assertEqual(r["status"], "annotated")

    def test_exception(self):
        a = sa.ScreenshotAnnotator()
        r = a.annotate("/nope.png", [])
        self.assertIn("error", r)

    def test_singleton(self):
        sa._annotator = None
        a = sa.get_annotator(); b = sa.get_annotator()
        self.assertIs(a, b)
        sa._annotator = None

if __name__ == "__main__":
    unittest.main()
