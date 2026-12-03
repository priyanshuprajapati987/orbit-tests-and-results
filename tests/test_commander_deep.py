"""Deep tests for orbit/orbit/core/commander.py (Loop 65/3)."""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import commander as cm


class RunActionTests(unittest.TestCase):
    def test_success_returns_stdout(self):
        res = mock.MagicMock(returncode=0, stdout="out", stderr="")
        with mock.patch("subprocess.run", return_value=res):
            ok, detail = cm._run_action(["x"])
        self.assertTrue(ok)
        self.assertEqual(detail, "out")

    def test_nonzero_with_stderr(self):
        res = mock.MagicMock(returncode=2, stdout="", stderr="  boom  ")
        with mock.patch("subprocess.run", return_value=res):
            ok, detail = cm._run_action(["x"])
        self.assertFalse(ok)
        self.assertEqual(detail, "boom")

    def test_nonzero_without_output_uses_exit_code(self):
        res = mock.MagicMock(returncode=7, stdout="", stderr="")
        with mock.patch("subprocess.run", return_value=res):
            ok, detail = cm._run_action(["x"])
        self.assertFalse(ok)
        self.assertEqual(detail, "exit code 7")

    def test_spawn_failure_returns_exception(self):
        with mock.patch("subprocess.run", side_effect=OSError("missing")):
            ok, detail = cm._run_action(["x"])
        self.assertFalse(ok)
        self.assertIn("missing", detail)


class ParseCommandTests(unittest.TestCase):
    def test_agent_delegation_variants(self):
        for text in (
            "agent: search weather",
            "queen do the thing",
            "ask bob to help",
            "task summarize",
            "do this now",
            "handle this later",
        ):
            intent = cm.parse_command(text)
            self.assertEqual(intent.action, "delegate_to_agent", text)
            self.assertEqual(intent.category, "agent")
            self.assertEqual(intent.confidence, 0.9)

    def test_multi_step(self):
        intent = cm.parse_command("open chrome then search weather")
        self.assertEqual(intent.action, "multi_step")
        self.assertEqual(intent.category, "multi")
        self.assertGreaterEqual(len(intent.params["steps"]), 2)

    def test_split_multi_step_filters_empty(self):
        self.assertEqual(cm._split_multi_step("  then  "), [])

    def test_open_app_known_alias(self):
        intent = cm.parse_command("open google chrome")
        self.assertEqual(intent.action, "open_app")
        self.assertEqual(intent.target, "chrome")
        self.assertEqual(intent.confidence, 0.95)

    def test_open_app_unknown_ref(self):
        intent = cm.parse_command("launch mycustomapp")
        self.assertEqual(intent.target, "mycustomapp")
        self.assertEqual(intent.confidence, 0.7)

    def test_open_http_not_app(self):
        intent = cm.parse_command("open http://example.com")
        # URL handling wins after app regex is skipped
        self.assertEqual(intent.action, "open_url")

    def test_close_app(self):
        intent = cm.parse_command("kill firefox")
        self.assertEqual(intent.action, "close_app")
        self.assertEqual(intent.target, "firefox")

    def test_close_app_unknown(self):
        intent = cm.parse_command("quit zzz")
        self.assertEqual(intent.confidence, 0.7)

    def test_screenshot_phrases(self):
        for text in ("screenshot", "take screenshot", "screen capture", "capture screen"):
            self.assertEqual(cm.parse_command(text).action, "take_screenshot", text)

    def test_volume_with_percent(self):
        intent = cm.parse_command("set volume up 40%")
        self.assertEqual(intent.action, "volume_up")
        self.assertEqual(intent.params["percent"], 40)

    def test_volume_down_and_mute(self):
        self.assertEqual(cm.parse_command("volume down").action, "volume_down")
        self.assertEqual(cm.parse_command("mute the volume").action, "volume_mute")
        self.assertEqual(cm.parse_command("volume max").action, "volume_max")

    def test_brightness_with_percent(self):
        intent = cm.parse_command("brightness up 80%")
        self.assertEqual(intent.action, "brightness_up")
        self.assertEqual(intent.params["percent"], 80)

    def test_brightness_dim_and_max(self):
        self.assertEqual(cm.parse_command("make screen dim").action, "brightness_down")
        self.assertEqual(cm.parse_command("brightness max").action, "brightness_max")
        self.assertEqual(cm.parse_command("brightness min").action, "brightness_min")

    def test_system_power(self):
        self.assertEqual(cm.parse_command("lock screen").action, "lock_screen")
        self.assertEqual(cm.parse_command("shutdown").action, "shutdown")
        self.assertEqual(cm.parse_command("restart").action, "restart")
        self.assertEqual(cm.parse_command("sleep").action, "sleep")
        self.assertEqual(cm.parse_command("hibernate").action, "hibernate")
        self.assertEqual(cm.parse_command("log off").action, "logoff")

    def test_power_keyword_word_boundary(self):
        # "blocked" must not trigger "lock"
        self.assertNotEqual(cm.parse_command("blocked").action, "lock_screen")

    def test_clipboard_copy_context(self):
        self.assertEqual(cm.parse_command("copy this").action, "clipboard_copy")

    def test_clipboard_paste(self):
        self.assertEqual(cm.parse_command("paste").action, "clipboard_paste")

    def test_clear_clipboard_phrase(self):
        # Parser has no bare "clear clipboard" route; dispatch still handles the action.
        self.assertEqual(cm.parse_command("clear clipboard").action, "unknown")

    def test_url_detection(self):
        intent = cm.parse_command("visit https://example.com/a?b=1")
        self.assertEqual(intent.action, "open_url")
        self.assertEqual(intent.target, "https://example.com/a?b=1")

    def test_web_search_extracts_query(self):
        intent = cm.parse_command("search for cats")
        self.assertEqual(intent.action, "web_search")
        self.assertIn("cats", intent.target)

    def test_go_to_opens_url(self):
        intent = cm.parse_command("go to example.com")
        self.assertEqual(intent.action, "open_url")

    def test_file_operations(self):
        intent = cm.parse_command('create file "report.txt"')
        self.assertEqual(intent.action, "file_create")
        self.assertEqual(intent.target, "report.txt")
        self.assertEqual(cm.parse_command("list files").action, "file_list")
        self.assertEqual(cm.parse_command("read file notes").action, "file_read")
        self.assertEqual(cm.parse_command("find file x").action, "file_search")

    def test_keyboard_type_quoted(self):
        intent = cm.parse_command("type 'hello world'")
        self.assertEqual(intent.action, "keyboard_type")
        self.assertEqual(intent.target, "hello world")

    def test_keyboard_type_bare_word(self):
        intent = cm.parse_command("type hello")
        self.assertEqual(intent.target, "hello")
        self.assertEqual(intent.confidence, 0.8)

    def test_keyboard_press(self):
        intent = cm.parse_command("press enter")
        self.assertEqual(intent.action, "keyboard_press")
        self.assertEqual(intent.target, "enter")

    def test_mouse_click(self):
        intent = cm.parse_command("click 100,200")
        self.assertEqual(intent.action, "mouse_click")
        self.assertEqual(intent.target, "100,200")

    def test_mouse_scroll(self):
        self.assertEqual(cm.parse_command("scroll down").action, "mouse_scroll")

    def test_info_queries(self):
        self.assertEqual(cm.parse_command("system info").action, "system_info")
        self.assertEqual(cm.parse_command("weather").action, "get_weather")
        self.assertEqual(cm.parse_command("what time").action, "get_time")
        self.assertEqual(cm.parse_command("date").action, "get_date")

    def test_unknown_fallback(self):
        intent = cm.parse_command("xyzzy nonsense")
        self.assertEqual(intent.action, "unknown")
        self.assertEqual(intent.confidence, 0.0)


class CommanderBase(unittest.TestCase):
    def setUp(self):
        self.cmd = cm.Commander()


class ExecuteTests(CommanderBase):
    def test_unknown_returns_failure(self):
        out = self.cmd.execute("nonsense xyz")
        self.assertFalse(out.success)
        self.assertEqual(out.action, "unknown")
        self.assertIn("don't understand", out.message)

    def test_dispatch_exception_caught(self):
        with mock.patch.object(self.cmd, "_dispatch", side_effect=RuntimeError("kaboom")):
            out = self.cmd.execute("open chrome")
        self.assertFalse(out.success)
        self.assertIn("kaboom", out.message)

    def test_history_records_and_trims(self):
        self.cmd._max_history = 1
        self.cmd.execute("date")
        self.cmd.execute("time")
        self.assertEqual(len(self.cmd._history), 1)
        self.assertEqual(self.cmd._history[0]["action"], "get_time")

    def test_dispatch_unknown_action(self):
        out = self.cmd._dispatch(cm.CommandIntent(action="mystery"))
        self.assertFalse(out.success)
        self.assertIn("Unknown action", out.message)


class MultiStepTests(CommanderBase):
    def test_success(self):
        with mock.patch.object(cm, "parse_command", wraps=cm.parse_command):
            out = self.cmd._execute_multi_step(["date", "time"])
        self.assertTrue(out.success)
        self.assertEqual(len(out.data["steps"]), 2)

    def test_unknown_step_marks_failure(self):
        out = self.cmd._execute_multi_step(["date", "gibberish zzz"])
        self.assertFalse(out.success)
        self.assertEqual(out.data["steps"][1]["message"], "Unknown command")

    def test_step_exception_and_non_success(self):
        step_ok = cm.CommandResult(success=False, message="nope", latency_ms=1.0)
        with mock.patch.object(
            self.cmd, "_dispatch", side_effect=[step_ok, RuntimeError("boom")]
        ):
            out = self.cmd._execute_multi_step(["date", "time"])
        self.assertFalse(out.success)
        self.assertEqual(out.data["steps"][1]["message"], "boom")


class DelegateTests(CommanderBase):
    def _patch_queen(self, queen):
        mod = types.ModuleType("orbit.orbit.agents.queen")
        mod.QueenAgent = queen
        return mock.patch.dict(sys.modules, {"orbit.orbit.agents.queen": mod})

    def test_result_with_text(self):
        queen = mock.MagicMock()
        queen.return_value.execute.return_value = types.SimpleNamespace(text="done!")
        with self._patch_queen(queen):
            out = self.cmd._delegate_to_agent("task")
        self.assertTrue(out.success)
        self.assertEqual(out.message, "done!")

    def test_result_without_text(self):
        queen = mock.MagicMock()
        queen.return_value.execute.return_value = ""
        with self._patch_queen(queen):
            out = self.cmd._delegate_to_agent("task")
        self.assertEqual(out.message, "Task delegated")

    def test_result_object_stringified(self):
        queen = mock.MagicMock()
        queen.return_value.execute.return_value = 42
        with self._patch_queen(queen):
            out = self.cmd._delegate_to_agent("task")
        self.assertEqual(out.message, "42")

    def test_exception(self):
        mod = types.ModuleType("orbit.orbit.agents.queen")
        mod.QueenAgent = mock.MagicMock(side_effect=RuntimeError("no agent"))
        with mock.patch.dict(sys.modules, {"orbit.orbit.agents.queen": mod}):
            out = self.cmd._delegate_to_agent("task")
        self.assertFalse(out.success)
        self.assertIn("no agent", out.message)


class AppTests(CommanderBase):
    def _patch_desktop(self, tool_cls):
        mod = types.ModuleType("orbit.orbit.tools.desktop")
        mod.DesktopAutomationTool = tool_cls
        return mock.patch.dict(sys.modules, {"orbit.orbit.tools.desktop": mod})

    def test_tool_success(self):
        tool = mock.MagicMock()
        tool.return_value.open_app.return_value = "opened"
        with self._patch_desktop(tool):
            out = self.cmd._open_app("chrome")
        self.assertTrue(out.success)
        self.assertIn("Opened", out.message)

    def test_tool_error_falls_to_startfile(self):
        tool = mock.MagicMock()
        tool.return_value.open_app.return_value = "error happened"
        with self._patch_desktop(tool), mock.patch.object(cm.os, "startfile", create=True) as start:
            out = self.cmd._open_app("notepad")
        self.assertTrue(out.success)
        start.assert_called_once_with("notepad")

    def test_tool_raises_falls_back(self):
        tool = mock.MagicMock(side_effect=ImportError("missing"))
        with self._patch_desktop(tool), mock.patch.object(cm.os, "startfile", create=True):
            out = self.cmd._open_app("notepad")
        self.assertTrue(out.success)

    def test_http_uses_webbrowser(self):
        tool = mock.MagicMock(side_effect=ImportError("missing"))
        with self._patch_desktop(tool), mock.patch.object(cm.webbrowser, "open") as opener:
            out = self.cmd._open_app("https://x.com")
        self.assertTrue(out.success)
        opener.assert_called_once_with("https://x.com")

    def test_invalid_name_rejected(self):
        tool = mock.MagicMock(side_effect=ImportError("missing"))
        with self._patch_desktop(tool):
            out = self.cmd._open_app("bad;rm -rf")
        self.assertFalse(out.success)
        self.assertIn("Invalid app name", out.message)

    def test_startfile_exception(self):
        tool = mock.MagicMock(side_effect=ImportError("missing"))
        with self._patch_desktop(tool), mock.patch.object(
            cm.os, "startfile", side_effect=OSError("no"), create=True
        ):
            out = self.cmd._open_app("notepad")
        self.assertFalse(out.success)
        self.assertIn("Can't open", out.message)

    def test_close_app_invalid_name(self):
        out = self.cmd._close_app("bad|name")
        self.assertFalse(out.success)

    def test_close_app_success(self):
        with mock.patch("subprocess.run", return_value=mock.MagicMock(returncode=0)):
            out = self.cmd._close_app("firefox")
        self.assertTrue(out.success)

    def test_close_app_not_running(self):
        with mock.patch("subprocess.run", return_value=mock.MagicMock(returncode=1)):
            out = self.cmd._close_app("firefox")
        self.assertFalse(out.success)

    def test_close_app_exception(self):
        with mock.patch("subprocess.run", side_effect=OSError("x")):
            out = self.cmd._close_app("firefox")
        self.assertFalse(out.success)


class ScreenshotTests(CommanderBase):
    def _patch_screen(self, fn):
        mod = types.ModuleType("orbit.orbit.screen")
        mod.capture_screen = fn
        return mock.patch.dict(sys.modules, {"orbit.orbit.screen": mod})

    def test_capture_screen_success(self):
        with self._patch_screen(lambda: "/tmp/shot.png"):
            out = self.cmd._screenshot()
        self.assertTrue(out.success)
        self.assertEqual(out.data["path"], "/tmp/shot.png")

    def test_capture_screen_raises_then_ps_fallback_writes(self):
        def fn():
            raise RuntimeError("no")

        def fake_run(cmd, **kw):
            return True, "ok"

        with self._patch_screen(fn), mock.patch.object(cm, "_run_action", side_effect=fake_run), mock.patch.object(
            Path, "exists", return_value=True
        ), mock.patch.object(Path, "mkdir"):
            out = self.cmd._screenshot()
        self.assertTrue(out.success)

    def test_fallback_no_file(self):
        def fn():
            raise RuntimeError("no")

        with self._patch_screen(fn), mock.patch.object(
            cm, "_run_action", return_value=(True, "ok")
        ), mock.patch.object(Path, "exists", return_value=False), mock.patch.object(Path, "mkdir"):
            out = self.cmd._screenshot()
        self.assertFalse(out.success)
        self.assertIn("Screenshot failed", out.message)

    def test_fallback_empty_detail_uses_not_written_message(self):
        def fn():
            raise RuntimeError("no")

        with self._patch_screen(fn), mock.patch.object(
            cm, "_run_action", return_value=(False, "")
        ), mock.patch.object(Path, "mkdir"):
            out = self.cmd._screenshot()
        self.assertFalse(out.success)
        self.assertIn("not written", out.message)

    def test_fallback_exception(self):
        def fn():
            raise RuntimeError("no")

        with self._patch_screen(fn), mock.patch.object(
            cm, "_run_action", side_effect=RuntimeError("ps fail")
        ), mock.patch.object(Path, "mkdir"):
            out = self.cmd._screenshot()
        self.assertFalse(out.success)
        self.assertIn("ps fail", out.message)


class VolumeBrightnessPowerTests(CommanderBase):
    def test_volume_all_actions_success(self):
        with mock.patch.object(cm, "_run_action", return_value=(True, "")):
            for action in ("volume_up", "volume_down", "volume_mute", "volume_max"):
                out = self.cmd._volume(action)
                self.assertTrue(out.success, action)

    def test_volume_failure(self):
        with mock.patch.object(cm, "_run_action", return_value=(False, "dead")):
            out = self.cmd._volume("volume_up")
        self.assertFalse(out.success)
        self.assertIn("dead", out.message)

    def test_volume_unknown(self):
        out = self.cmd._volume("volume_bogus")
        self.assertFalse(out.success)
        self.assertIn("Unknown volume", out.message)

    def test_volume_down_mute_max_failure(self):
        with mock.patch.object(cm, "_run_action", return_value=(False, "dead")):
            self.assertFalse(self.cmd._volume("volume_down").success)
            self.assertFalse(self.cmd._volume("volume_mute").success)
            self.assertFalse(self.cmd._volume("volume_max").success)

    def test_volume_exception(self):
        with mock.patch.object(cm, "_run_action", side_effect=RuntimeError("x")):
            out = self.cmd._volume("volume_up")
        self.assertFalse(out.success)

    def test_brightness_up_down(self):
        with mock.patch.object(cm, "_run_action", return_value=(True, "")):
            self.assertTrue(self.cmd._brightness("brightness_up").success)
            self.assertTrue(self.cmd._brightness("brightness_down").success)

    def test_brightness_failure(self):
        with mock.patch.object(cm, "_run_action", return_value=(False, "x")):
            self.assertFalse(self.cmd._brightness("brightness_up").success)
            self.assertFalse(self.cmd._brightness("brightness_down").success)

    def test_brightness_unknown_and_exception(self):
        self.assertFalse(self.cmd._brightness("brightness_zzz").success)
        with mock.patch.object(cm, "_run_action", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._brightness("brightness_up").success)

    def test_system_power_all(self):
        with mock.patch.object(cm, "_run_action", return_value=(True, "")):
            for action in ("lock_screen", "shutdown", "restart", "sleep", "hibernate"):
                self.assertTrue(self.cmd._system_power(action).success, action)

    def test_system_power_failure(self):
        with mock.patch.object(cm, "_run_action", return_value=(False, "x")):
            self.assertFalse(self.cmd._system_power("shutdown").success)

    def test_system_power_unknown_and_exception(self):
        self.assertFalse(self.cmd._system_power("logoff").success)
        with mock.patch.object(cm, "_run_action", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._system_power("shutdown").success)


class ClipboardTests(CommanderBase):
    def test_copy_success(self):
        with mock.patch.object(cm, "_run_action", return_value=(True, "  text ")):
            out = self.cmd._clipboard_copy()
        self.assertTrue(out.success)

    def test_copy_failure(self):
        with mock.patch.object(cm, "_run_action", return_value=(False, "x")):
            self.assertFalse(self.cmd._clipboard_copy().success)

    def test_copy_exception(self):
        with mock.patch.object(cm, "_run_action", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._clipboard_copy().success)

    def test_paste_success(self):
        with mock.patch.object(cm, "_run_action", return_value=(True, " data ")):
            out = self.cmd._clipboard_paste()
        self.assertEqual(out.data["text"], "data")

    def test_paste_failure_and_exception(self):
        with mock.patch.object(cm, "_run_action", return_value=(False, "x")):
            self.assertFalse(self.cmd._clipboard_paste().success)
        with mock.patch.object(cm, "_run_action", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._clipboard_paste().success)

    def test_clear_success_failure_exception(self):
        with mock.patch.object(cm, "_run_action", return_value=(True, "")):
            self.assertTrue(self.cmd._clipboard_clear().success)
        with mock.patch.object(cm, "_run_action", return_value=(False, "x")):
            self.assertFalse(self.cmd._clipboard_clear().success)
        with mock.patch.object(cm, "_run_action", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._clipboard_clear().success)


class FileOperationTests(CommanderBase):
    def _patch_files(self, tool_cls):
        mod = types.ModuleType("orbit.orbit.tools.file_tools")
        mod.FileTools = tool_cls
        return mock.patch.dict(sys.modules, {"orbit.orbit.tools.file_tools": mod})

    def test_create(self):
        tool = mock.MagicMock()
        tool.return_value.write.return_value = {"ok": True}
        with self._patch_files(tool):
            out = self.cmd._file_operation("file_create", "f.txt", {})
        self.assertTrue(out.success)
        self.assertIn("Created file", out.message)

    def test_list_default_dir(self):
        tool = mock.MagicMock()
        tool.return_value.list_dir.return_value = ["a"]
        with self._patch_files(tool):
            out = self.cmd._file_operation("file_list", "", {})
        tool.return_value.list_dir.assert_called_once_with(".")
        self.assertTrue(out.success)

    def test_read_and_search(self):
        tool = mock.MagicMock()
        with self._patch_files(tool):
            self.assertTrue(self.cmd._file_operation("file_read", "f", {}).success)
            self.assertTrue(self.cmd._file_operation("file_search", "q", {}).success)

    def test_exception(self):
        tool = mock.MagicMock(side_effect=ImportError("missing"))
        with self._patch_files(tool):
            out = self.cmd._file_operation("file_create", "f", {})
        self.assertFalse(out.success)

    def test_needs_target(self):
        tool = mock.MagicMock()
        with self._patch_files(tool):
            out = self.cmd._file_operation("file_move", "f", {})
        self.assertFalse(out.success)
        self.assertIn("needs a target", out.message)


class BrowserInputTests(CommanderBase):
    def test_open_url_adds_scheme(self):
        with mock.patch.object(cm.webbrowser, "open") as opener:
            self.assertTrue(self.cmd._open_url("example.com").success)
        opener.assert_called_once_with("https://example.com")

    def test_open_url_exception(self):
        with mock.patch.object(cm.webbrowser, "open", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._open_url("https://x").success)

    def test_web_search(self):
        with mock.patch.object(cm.webbrowser, "open") as opener:
            self.assertTrue(self.cmd._web_search("two words").success)
        self.assertIn("two+words", opener.call_args[0][0])

    def test_web_search_exception(self):
        with mock.patch.object(cm.webbrowser, "open", side_effect=RuntimeError("x")):
            self.assertFalse(self.cmd._web_search("q").success)


class InputTests(CommanderBase):
    def _patch_pyautogui(self, **attrs):
        mod = mock.MagicMock()
        for k, v in attrs.items():
            setattr(mod, k, v)
        return mock.patch.dict(sys.modules, {"pyautogui": mod})

    def test_keyboard_type_success(self):
        with self._patch_pyautogui() as _:
            self.assertTrue(self.cmd._keyboard_type("hi").success)

    def test_keyboard_type_exception(self):
        mod = mock.MagicMock()
        mod.typewrite.side_effect = RuntimeError("x")
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertFalse(self.cmd._keyboard_type("hi").success)

    def test_keyboard_press_mapped(self):
        mod = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertTrue(self.cmd._keyboard_press("ENTER").success)
        mod.press.assert_called_once_with("enter")

    def test_keyboard_press_unmapped(self):
        mod = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.cmd._keyboard_press("f5")
        mod.press.assert_called_once_with("f5")

    def test_keyboard_press_exception(self):
        mod = mock.MagicMock()
        mod.press.side_effect = RuntimeError("x")
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertFalse(self.cmd._keyboard_press("enter").success)

    def test_mouse_click_coordinates(self):
        mod = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            out = self.cmd._mouse_click("at 10, 20")
        self.assertTrue(out.success)
        mod.click.assert_called_once_with(10, 20)

    def test_mouse_click_center(self):
        mod = mock.MagicMock()
        mod.size.return_value = (100, 50)
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            out = self.cmd._mouse_click("center")
        self.assertTrue(out.success)
        mod.click.assert_called_once_with(50, 25)

    def test_mouse_click_no_coords(self):
        mod = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            out = self.cmd._mouse_click("somewhere")
        self.assertFalse(out.success)

    def test_mouse_click_exception(self):
        mod = mock.MagicMock()
        mod.click.side_effect = RuntimeError("x")
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertFalse(self.cmd._mouse_click("1,2").success)

    def test_mouse_scroll_up_down(self):
        mod = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertTrue(self.cmd._mouse_scroll("up").success)
            self.assertTrue(self.cmd._mouse_scroll("down").success)
        mod.scroll.assert_any_call(3)
        mod.scroll.assert_any_call(-3)

    def test_mouse_scroll_exception(self):
        mod = mock.MagicMock()
        mod.scroll.side_effect = RuntimeError("x")
        with mock.patch.dict(sys.modules, {"pyautogui": mod}):
            self.assertFalse(self.cmd._mouse_scroll("up").success)


class InfoTests(CommanderBase):
    def test_system_info_success(self):
        psutil = mock.MagicMock()
        psutil.cpu_percent.return_value = 5.0
        psutil.virtual_memory.return_value = types.SimpleNamespace(total=8 * 1024**3, used=4 * 1024**3)
        psutil.disk_usage.return_value = types.SimpleNamespace(free=100 * 1024**3)
        with mock.patch.dict(sys.modules, {"psutil": psutil}):
            out = self.cmd._system_info()
        self.assertTrue(out.success)
        self.assertEqual(out.data["cpu_percent"], 5.0)

    def test_system_info_exception(self):
        with mock.patch.dict(sys.modules, {"psutil": None}):
            out = self.cmd._system_info()
        self.assertFalse(out.success)

    def test_weather_success(self):
        mod = types.ModuleType("orbit.orbit.weather_service")
        mod.get_current_weather = lambda: {"temp": 20}
        with mock.patch.dict(sys.modules, {"orbit.orbit.weather_service": mod}):
            out = self.cmd._get_weather()
        self.assertTrue(out.success)

    def test_weather_unavailable_and_exception(self):
        mod = types.ModuleType("orbit.orbit.weather_service")
        mod.get_current_weather = lambda: None
        with mock.patch.dict(sys.modules, {"orbit.orbit.weather_service": mod}):
            self.assertFalse(self.cmd._get_weather().success)
        bad = types.ModuleType("orbit.orbit.weather_service")

        def boom():
            raise RuntimeError("x")

        bad.get_current_weather = boom
        with mock.patch.dict(sys.modules, {"orbit.orbit.weather_service": bad}):
            self.assertFalse(self.cmd._get_weather().success)

    def test_time_and_date(self):
        self.assertTrue(self.cmd._get_time().success)
        self.assertTrue(self.cmd._get_date().success)


class DispatchRoutingTests(CommanderBase):
    def _intent(self, action, target="", **params):
        return cm.CommandIntent(action=action, target=target, params=params)

    def _dispatch_mocked(self, action, handler, **kw):
        with mock.patch.object(self.cmd, handler, return_value=cm.CommandResult(success=True)) as m:
            out = self.cmd._dispatch(self._intent(action, **kw))
        return out, m

    def test_multi_step_routes(self):
        out, m = self._dispatch_mocked("multi_step", "_execute_multi_step", steps=["a"])
        self.assertTrue(out.success)
        m.assert_called_once_with(["a"])

    def test_delegate_routes(self):
        out, m = self._dispatch_mocked("delegate_to_agent", "_delegate_to_agent", target="do it")
        self.assertTrue(out.success)
        m.assert_called_once_with("do it")

    def test_app_routes(self):
        _, m = self._dispatch_mocked("open_app", "_open_app", target="chrome")
        m.assert_called_once_with("chrome")
        _, m = self._dispatch_mocked("close_app", "_close_app", target="chrome")
        m.assert_called_once_with("chrome")

    def test_system_routes(self):
        _, m = self._dispatch_mocked("take_screenshot", "_screenshot")
        m.assert_called_once()
        _, m = self._dispatch_mocked("volume_up", "_volume", percent=10)
        m.assert_called_once_with("volume_up", 10)
        _, m = self._dispatch_mocked("brightness_down", "_brightness", percent=20)
        m.assert_called_once_with("brightness_down", 20)
        _, m = self._dispatch_mocked("shutdown", "_system_power")
        m.assert_called_once_with("shutdown")

    def test_clipboard_routes(self):
        for action, handler in (
            ("clipboard_copy", "_clipboard_copy"),
            ("clipboard_paste", "_clipboard_paste"),
            ("clipboard_clear", "_clipboard_clear"),
        ):
            _, m = self._dispatch_mocked(action, handler)
            m.assert_called_once()

    def test_file_routes(self):
        intent = self._intent("file_create", target="f", extra=1)
        with mock.patch.object(self.cmd, "_file_operation", return_value=cm.CommandResult(success=True)) as m:
            self.cmd._dispatch(intent)
        m.assert_called_once_with("file_create", "f", {"extra": 1})

    def test_browser_routes(self):
        _, m = self._dispatch_mocked("open_url", "_open_url", target="https://x")
        m.assert_called_once_with("https://x")
        _, m = self._dispatch_mocked("web_search", "_web_search", target="cats")
        m.assert_called_once_with("cats")

    def test_input_routes(self):
        pairs = (
            ("keyboard_type", "_keyboard_type"),
            ("keyboard_press", "_keyboard_press"),
            ("mouse_click", "_mouse_click"),
            ("mouse_scroll", "_mouse_scroll"),
        )
        for action, handler in pairs:
            _, m = self._dispatch_mocked(action, handler, target="x")
            m.assert_called_once_with("x")

    def test_info_routes(self):
        for action, handler in (
            ("system_info", "_system_info"),
            ("get_weather", "_get_weather"),
            ("get_time", "_get_time"),
            ("get_date", "_get_date"),
        ):
            _, m = self._dispatch_mocked(action, handler)
            m.assert_called_once()


class StatusSingletonTests(CommanderBase):
    def test_get_status_empty(self):
        status = self.cmd.get_status()
        self.assertEqual(status["total_commands"], 0)
        self.assertEqual(status["success_rate"], 0.0)
        self.assertIn("open/close app", status["supported_intents"])

    def test_get_status_with_history(self):
        self.cmd._history = [{"success": True}, {"success": False}]
        status = self.cmd.get_status()
        self.assertEqual(status["success_rate"], 50.0)

    def test_get_history_limit(self):
        self.cmd._history = [1, 2, 3]
        self.assertEqual(self.cmd.get_history(2), [2, 3])

    def test_get_commander_singleton(self):
        with mock.patch.object(cm, "_commander", None):
            first = cm.get_commander()
            second = cm.get_commander()
        self.assertIs(first, second)
        self.assertIsInstance(first, cm.Commander)


if __name__ == "__main__":
    unittest.main()
