"""Deep tests for orbit/orbit/core/screen_control.py (Loop 45/4)."""
import os, tempfile, time, unittest
from unittest import mock
from unittest import mock
from orbit.orbit.core import screen_control as sc

class Tests(unittest.TestCase):
    def setUp(self): self.c = sc.ScreenController()

    def test_no_pyautogui(self):
        with mock.patch.object(sc, "HAS_PYAUTOGUI", False):
            self.assertEqual(self.c.is_available(), False)
            self.assertEqual(self.c.click(), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.double_click(), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.type_text("hi"), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.hotkey("ctrl", "c"), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.scroll(), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.move(1, 2), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.drag(1, 2), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.screenshot(), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.get_screen_size(), {"error": "pyautogui not installed"})
            self.assertEqual(self.c.get_mouse_position(), {"error": "pyautogui not installed"})

    def test_click(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.click(10, 20, button="right")
        self.assertEqual(r, {"status": "clicked", "x": 10, "y": 20, "button": "right"})
        pag.click.assert_called_once_with(10, 20, button="right")
        self.assertEqual(self.c.get_status()["action_count"], 1)
    def test_click_no_coords(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.click()
        self.assertEqual(r, {"status": "clicked", "x": None, "y": None, "button": "left"})
        pag.click.assert_called_once_with(button="left")
    def test_click_exception(self):
        pag = mock.MagicMock()
        pag.click.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.click(1, 2)
        self.assertEqual(r, {"error": "boom"})

    def test_double_click(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.double_click(1, 2)
        self.assertEqual(r, {"status": "double_clicked", "x": 1, "y": 2})
        pag.doubleClick.assert_called_once_with(1, 2)
    def test_double_click_no_coords(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.double_click()
        pag.doubleClick.assert_called_once_with()
    def test_double_click_exception(self):
        pag = mock.MagicMock()
        pag.doubleClick.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.double_click(1, 2)
        self.assertEqual(r, {"error": "boom"})

    def test_right_click(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.right_click(1, 2)
        self.assertEqual(r["button"], "right")

    def test_type_text(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.type_text("hello", interval=0.01)
        self.assertEqual(r, {"status": "typed", "length": 5})
        pag.typewrite.assert_called_once_with("hello", interval=0.01)
    def test_type_text_exception(self):
        pag = mock.MagicMock()
        pag.typewrite.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.type_text("hi")
        self.assertEqual(r, {"error": "boom"})

    def test_hotkey(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.hotkey("ctrl", "c")
        self.assertEqual(r, {"status": "hotkey", "keys": ["ctrl", "c"]})
        pag.hotkey.assert_called_once_with("ctrl", "c")
    def test_hotkey_exception(self):
        pag = mock.MagicMock()
        pag.hotkey.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.hotkey("ctrl")
        self.assertEqual(r, {"error": "boom"})

    def test_scroll(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.scroll(5)
        self.assertEqual(r, {"status": "scrolled", "clicks": 5})
        pag.scroll.assert_called_once_with(5)
    def test_scroll_exception(self):
        pag = mock.MagicMock()
        pag.scroll.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.scroll(5)
        self.assertEqual(r, {"error": "boom"})

    def test_move(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.move(10, 20)
        self.assertEqual(r, {"status": "moved", "x": 10, "y": 20})
        pag.moveTo.assert_called_once_with(10, 20)
    def test_move_exception(self):
        pag = mock.MagicMock()
        pag.moveTo.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.move(1, 2)
        self.assertEqual(r, {"error": "boom"})

    def test_drag(self):
        pag = mock.MagicMock()
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.drag(10, 20, duration=0.5)
        self.assertEqual(r, {"status": "dragged", "x": 10, "y": 20})
        pag.drag.assert_called_once_with(10, 20, duration=0.5)
    def test_drag_exception(self):
        pag = mock.MagicMock()
        pag.drag.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.drag(1, 2)
        self.assertEqual(r, {"error": "boom"})

    def test_screenshot(self):
        pag = mock.MagicMock()
        img = mock.MagicMock()
        img.size = (100, 100)
        pag.screenshot.return_value = img
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag), mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=__import__("pathlib").Path(tempfile.mkdtemp() if False else "D:/jarves/sc_test")), mock.patch("time.time", return_value=1000.0):
            import os as _os
            _os.makedirs("D:/jarves/sc_test/screenshots", exist_ok=True)
            r = self.c.screenshot()
        self.assertEqual(r["status"], "screenshot")
        self.assertIn("path", r)
        self.assertEqual(r["size"], (100, 100))
        img.save.assert_called_once()

    def test_screenshot_exception(self):
        pag = mock.MagicMock()
        pag.screenshot.side_effect = RuntimeError("boom")
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.screenshot()
        self.assertEqual(r, {"error": "boom"})

    def test_get_screen_size(self):
        pag = mock.MagicMock()
        size = mock.MagicMock()
        size.width = 1920
        size.height = 1080
        pag.size.return_value = size
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.get_screen_size()
        self.assertEqual(r, {"width": 1920, "height": 1080})

    def test_get_mouse_position(self):
        pag = mock.MagicMock()
        pos = mock.MagicMock()
        pos.x = 100
        pos.y = 200
        pag.position.return_value = pos
        with mock.patch.object(sc, "HAS_PYAUTOGUI", True), mock.patch("orbit.orbit.core.screen_control.pyautogui", pag):
            r = self.c.get_mouse_position()
        self.assertEqual(r, {"x": 100, "y": 200})

    def test_get_status(self):
        self.c._record("click", "1,2")
        st = self.c.get_status()
        self.assertTrue(st["available"])
        self.assertEqual(st["action_count"], 1)
        self.assertEqual(st["last_action"]["action"], "click")

    def test_singleton(self):
        sc._controller = None
        a = sc.get_screen_controller(); b = sc.get_screen_controller()
        self.assertIs(a, b)
        sc._controller = None

if __name__ == "__main__":
    unittest.main()
