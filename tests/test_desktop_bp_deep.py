"""Deep tests for orbit/orbit/tools/desktop_bp.py (Loop 51/1)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.tools import desktop_bp as dbp


class Base(unittest.TestCase):
    def setUp(self):
        self.tool = mock.MagicMock()
        self.p = mock.patch.object(dbp, "_tool", self.tool)
        self.p.start()
        self.app = Flask(__name__)
        self.app.register_blueprint(dbp.desktop_bp)
        self.client = self.app.test_client()

    def tearDown(self):
        self.p.stop()


class StatusTests(Base):
    def test_status(self):
        self.tool.is_available.return_value = True
        self.tool.os = "Windows"
        r = self.client.get("/api/desktop/status")
        self.assertEqual(r.get_json(), {"available": True, "os": "Windows"})


class MouseTests(Base):
    def test_move_defaults(self):
        self.tool.mouse_move.return_value = {"ok": True}
        r = self.client.post("/api/desktop/mouse/move", json={})
        self.assertEqual(r.get_json(), {"ok": True})
        self.tool.mouse_move.assert_called_once_with(0, 0, 0.3)

    def test_move_values_coerced(self):
        self.client.post("/api/desktop/mouse/move", json={"x": "10", "y": "20", "duration": "1.5"})
        self.tool.mouse_move.assert_called_once_with(10, 20, 1.5)

    def test_click(self):
        self.tool.mouse_click.return_value = {"ok": True}
        self.client.post("/api/desktop/mouse/click", json={"x": 5, "y": 6, "button": "right"})
        self.tool.mouse_click.assert_called_once_with(x=5, y=6, button="right")

    def test_click_defaults(self):
        self.client.post("/api/desktop/mouse/click", json={})
        self.tool.mouse_click.assert_called_once_with(x=None, y=None, button="left")

    def test_double_click(self):
        self.client.post("/api/desktop/mouse/double-click", json={"x": 1, "y": 2})
        self.tool.mouse_double_click.assert_called_once_with(x=1, y=2)

    def test_right_click(self):
        self.client.post("/api/desktop/mouse/right-click", json={"x": 3, "y": 4})
        self.tool.mouse_right_click.assert_called_once_with(x=3, y=4)

    def test_drag_defaults(self):
        self.client.post("/api/desktop/mouse/drag", json={})
        self.tool.mouse_drag.assert_called_once_with(0, 0, 0, 0, 0.5, "left")

    def test_drag_values(self):
        self.client.post("/api/desktop/mouse/drag", json={
            "start_x": "1", "start_y": "2", "end_x": "3", "end_y": "4",
            "duration": "0.9", "button": "right",
        })
        self.tool.mouse_drag.assert_called_once_with(1, 2, 3, 4, 0.9, "right")

    def test_scroll_defaults(self):
        self.client.post("/api/desktop/mouse/scroll", json={})
        self.tool.mouse_scroll.assert_called_once_with(3, x=None, y=None)

    def test_scroll_values(self):
        self.client.post("/api/desktop/mouse/scroll", json={"clicks": "5", "x": 1, "y": 2})
        self.tool.mouse_scroll.assert_called_once_with(5, x=1, y=2)

    def test_position(self):
        self.tool.mouse_position.return_value = {"x": 1, "y": 2}
        r = self.client.get("/api/desktop/mouse/position")
        self.assertEqual(r.get_json(), {"x": 1, "y": 2})


class KeyboardTests(Base):
    def test_type_default(self):
        self.client.post("/api/desktop/keyboard/type", json={})
        self.tool.type_unicode.assert_called_once_with("")

    def test_type_text(self):
        self.client.post("/api/desktop/keyboard/type", json={"text": "hi"})
        self.tool.type_unicode.assert_called_once_with("hi")

    def test_press_default(self):
        self.client.post("/api/desktop/keyboard/press", json={})
        self.tool.press_key.assert_called_once_with("enter")

    def test_press_key(self):
        self.client.post("/api/desktop/keyboard/press", json={"key": "tab"})
        self.tool.press_key.assert_called_once_with("tab")

    def test_hotkey(self):
        self.client.post("/api/desktop/keyboard/hotkey", json={"keys": ["ctrl", "c"]})
        self.tool.hotkey.assert_called_once_with("ctrl", "c")

    def test_hotkey_default_empty(self):
        self.client.post("/api/desktop/keyboard/hotkey", json={})
        self.tool.hotkey.assert_called_once_with()


class ClipboardScreenTests(Base):
    def test_clipboard_get(self):
        self.tool.get_clipboard.return_value = {"text": "x"}
        self.assertEqual(self.client.get("/api/desktop/clipboard").get_json(), {"text": "x"})

    def test_clipboard_set(self):
        self.client.post("/api/desktop/clipboard", json={"text": "hello"})
        self.tool.set_clipboard.assert_called_once_with("hello")

    def test_clipboard_set_default(self):
        self.client.post("/api/desktop/clipboard", json={})
        self.tool.set_clipboard.assert_called_once_with("")

    def test_screen_size(self):
        self.tool.screen_size.return_value = {"w": 1920}
        self.assertEqual(self.client.get("/api/desktop/screen/size").get_json(), {"w": 1920})

    def test_screenshot_json_region(self):
        self.client.post("/api/desktop/screen/screenshot", json={"region": [0, 0, 10, 10]})
        self.tool.screenshot.assert_called_once_with(region=[0, 0, 10, 10])

    def test_screenshot_non_json(self):
        self.client.post("/api/desktop/screen/screenshot", data="x", content_type="text/plain")
        self.tool.screenshot.assert_called_once_with(region=None)

    def test_pixel_color(self):
        self.client.post("/api/desktop/screen/pixel", json={"x": "3", "y": "4"})
        self.tool.pixel_color.assert_called_once_with(3, 4)

    def test_pixel_color_defaults(self):
        self.client.post("/api/desktop/screen/pixel", json={})
        self.tool.pixel_color.assert_called_once_with(0, 0)


class WindowTests(Base):
    def test_list(self):
        self.tool.list_windows.return_value = [{"pid": 1}]
        self.assertEqual(self.client.get("/api/desktop/windows").get_json(), [{"pid": 1}])

    def test_focus(self):
        self.client.post("/api/desktop/windows/focus", json={"pid": "9"})
        self.tool.focus_window.assert_called_once_with(9)

    def test_minimize(self):
        self.client.post("/api/desktop/windows/minimize", json={"pid": 9})
        self.tool.minimize_window.assert_called_once_with(9)

    def test_maximize(self):
        self.client.post("/api/desktop/windows/maximize", json={"pid": 9})
        self.tool.maximize_window.assert_called_once_with(9)

    def test_close(self):
        self.client.post("/api/desktop/windows/close", json={"pid": 9})
        self.tool.close_window.assert_called_once_with(9)

    def test_move_defaults(self):
        self.client.post("/api/desktop/windows/move", json={})
        self.tool.move_window.assert_called_once_with(0, 0, 0, 800, 600)

    def test_move_values(self):
        self.client.post("/api/desktop/windows/move", json={
            "pid": "1", "x": "2", "y": "3", "width": "4", "height": "5",
        })
        self.tool.move_window.assert_called_once_with(1, 2, 3, 4, 5)


class AppTests(Base):
    def test_open_app(self):
        self.client.post("/api/desktop/apps/open", json={"name": "notepad", "path": "C:/x"})
        self.tool.open_app.assert_called_once_with("notepad", path="C:/x")

    def test_open_app_defaults(self):
        self.client.post("/api/desktop/apps/open", json={})
        self.tool.open_app.assert_called_once_with("", path=None)

    def test_open_url(self):
        self.client.post("/api/desktop/apps/open-url", json={"url": "http://x"})
        self.tool.open_url.assert_called_once_with("http://x")

    def test_running(self):
        self.tool.list_running_apps.return_value = ["a"]
        self.assertEqual(self.client.get("/api/desktop/apps/running").get_json(), ["a"])

    def test_natural(self):
        self.client.post("/api/desktop/natural", json={"text": "open chrome"})
        self.tool.handle_natural.assert_called_once_with("open chrome")

    def test_natural_default(self):
        self.client.post("/api/desktop/natural", json={})
        self.tool.handle_natural.assert_called_once_with("")


if __name__ == "__main__":
    unittest.main()
