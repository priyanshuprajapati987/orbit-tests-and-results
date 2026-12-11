"""Deep tests for orbit/orbit/tools/browser_tool.py (Loop 77/6)."""

import base64
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.tools import browser_tool as bt


class FakeMouse:
    def __init__(self):
        self.calls = []

    def wheel(self, x, y):
        self.calls.append((x, y))


class FakeKeyboard:
    def __init__(self):
        self.pressed = []

    def press(self, key):
        self.pressed.append(key)


class FakePage:
    def __init__(self):
        self.url = "https://example.com"
        self.mouse = FakeMouse()
        self.keyboard = FakeKeyboard()
        self.goto_calls = []
        self.closed = False
        self.typed = []
        self.filled = []
        self.waited = []
        self.evaluated = []
        self._items = []
        self.fail_title = False

    def goto(self, url, timeout=None, wait_until=None):
        self.goto_calls.append((url, timeout, wait_until))
        self.url = url

    def title(self):
        if self.fail_title:
            raise RuntimeError("no title")
        return "Example Title"

    def inner_text(self, selector):
        return "body text " * 1000

    def query_selector_all(self, selector):
        return self._items

    def screenshot(self, path=None, full_page=False):
        Path(path).write_bytes(b"PNGDATA")

    def click(self, selector, timeout=None):
        self.clicked = selector

    def fill(self, selector, text):
        self.filled.append((selector, text))

    def type(self, selector, text, delay=None):
        self.typed.append((selector, text, delay))

    def wait_for_selector(self, selector, timeout=None):
        self.waited.append((selector, timeout))

    def evaluate(self, script):
        self.evaluated.append(script)
        return {"ok": True}

    def close(self):
        self.closed = True


class FakeContext:
    def __init__(self):
        self.pages = []
        self.closed = False

    def new_page(self):
        page = FakePage()
        self.pages.append(page)
        return page

    def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self):
        self.contexts = []
        self.closed = False

    def new_context(self, viewport=None):
        ctx = FakeContext()
        self.contexts.append(ctx)
        return ctx

    def close(self):
        self.closed = True


class FakePlaywright:
    def __init__(self, outcomes=None):
        self.stopped = False
        self.launch_calls = []
        self.chromium = mock.Mock()
        self.chromium.launch.side_effect = self._launch
        self._outcomes = list(outcomes or [FakeBrowser()])

    def _launch(self, **kwargs):
        self.launch_calls.append(kwargs)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def stop(self):
        self.stopped = True


def decision(allowed=True, reason="ok"):
    d = mock.Mock()
    d.allowed = allowed
    d.reason = reason
    d.to_dict.return_value = {"allowed": allowed, "reason": reason}
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.bot = bt.BrowserTool()
        self.bot._page = FakePage()
        launcher = mock.patch.object(
            bt,
            "sync_playwright",
            return_value=mock.Mock(start=lambda: FakePlaywright()),
            create=True,
        )
        self.sync_playwright = launcher.start()
        self.addCleanup(launcher.stop)
        self.addCleanup(mock.patch.stopall)

    def patch_available(self, value=True):
        patcher = mock.patch.object(bt, "_PLAYWRIGHT_AVAILABLE", value)
        patcher.start()

    def gate(self, allowed=True, reason="ok"):
        patcher = mock.patch(
            "orbit.orbit.core.policy_engine.check_tool", return_value=decision(allowed, reason)
        )
        self.check_tool = patcher.start()
        return self.check_tool


class InitGateTests(Base):
    def test_defaults(self):
        self.assertEqual(self.bot.name, "browser")
        self.assertTrue(self.bot.headless)
        self.assertIsNone(self.bot._browser)
        self.assertEqual(self.bot._retry_count, 0)

    def test_is_available(self):
        self.patch_available(False)
        self.assertFalse(self.bot.is_available())

    def test_gate_allows(self):
        self.gate(True)
        self.assertIsNone(self.bot._gate("click"))

    def test_gate_denies(self):
        check = self.gate(False, "blocked by policy")
        result = self.bot._gate("click")
        self.assertFalse(result["success"])
        self.assertIn("Access denied", result["error"])
        self.assertEqual(result["policy"], {"allowed": False, "reason": "blocked by policy"})
        check.assert_called_once_with("browser", "click")


class RetryTests(Base):
    def test_success_first_attempt(self):
        func = mock.Mock(return_value="ok")
        self.assertEqual(self.bot._retry(func), "ok")
        func.assert_called_once()

    def test_transient_error_retried(self):
        func = mock.Mock(side_effect=[RuntimeError("timeout"), "ok"])
        with mock.patch.object(bt.time, "sleep") as sleep:
            self.assertEqual(self.bot._retry(func), "ok")
        sleep.assert_called_once_with(bt.RETRY_DELAY_MS / 1000)

    def test_non_transient_raises_immediately(self):
        func = mock.Mock(side_effect=ValueError("bad selector"))
        with self.assertRaises(ValueError):
            self.bot._retry(func)
        func.assert_called_once()

    def test_disconnected_resets_and_reconnects(self):
        func = mock.Mock(side_effect=[RuntimeError("page disconnected"), "ok"])
        with mock.patch.object(bt.time, "sleep"), \
                mock.patch.object(self.bot, "_ensure") as ensure:
            self.assertEqual(self.bot._retry(func), "ok")
        ensure.assert_called_once()
        self.assertIsNone(self.bot._context)

    def test_crash_reconnect_failure_logged(self):
        func = mock.Mock(side_effect=[RuntimeError("browser crash"), "ok"])
        with mock.patch.object(bt.time, "sleep"), \
                mock.patch.object(self.bot, "_ensure", side_effect=RuntimeError("no")), \
                mock.patch.object(bt.logger, "warning") as warn:
            self.assertEqual(self.bot._retry(func), "ok")
        self.assertTrue(any("reconnect failed" in str(c.args[0]) for c in warn.call_args_list))

    def test_exhausted_raises_last_error(self):
        func = mock.Mock(side_effect=RuntimeError("timeout"))
        with mock.patch.object(bt.time, "sleep"):
            with self.assertRaises(RuntimeError) as ctx:
                self.bot._retry(func)
        self.assertIn("timeout", str(ctx.exception))
        self.assertEqual(func.call_count, bt.MAX_RETRIES)


class EnsureTests(Base):
    def setUp(self):
        super().setUp()
        self.bot._page = None

    def test_not_available_raises(self):
        self.patch_available(False)
        with self.assertRaises(RuntimeError):
            self.bot._ensure()

    def test_launch_first_attempt(self):
        self.patch_available(True)
        browser = FakeBrowser()
        pw = FakePlaywright([browser])
        self.bot._playwright = pw
        self.bot._ensure()
        self.assertIs(self.bot._browser, browser)
        self.assertIsNotNone(self.bot._context)
        self.assertIsNotNone(self.bot._page)
        self.assertIn("--no-sandbox", pw.launch_calls[0]["args"])

    def test_fallback_uses_env_chrome_path(self):
        self.patch_available(True)
        pw = FakePlaywright([RuntimeError("missing"), FakeBrowser()])
        self.bot._playwright = pw
        with mock.patch.dict("os.environ", {"ORBIT_CHROME_PATH": "/opt/chrome"}):
            self.bot._ensure()
        self.assertEqual(pw.launch_calls[1]["executable_path"], "/opt/chrome")

    def test_fallback_uses_which(self):
        self.patch_available(True)
        pw = FakePlaywright([RuntimeError("missing"), FakeBrowser()])
        self.bot._playwright = pw
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(bt.shutil, "which", side_effect=lambda name: "/usr/bin/chromium" if name == "chromium" else None):
            self.bot._ensure()
        self.assertEqual(pw.launch_calls[1]["executable_path"], "/usr/bin/chromium")

    def test_no_fallback_browser_found(self):
        self.patch_available(True)
        pw = FakePlaywright([RuntimeError("missing"), RuntimeError("still missing")])
        self.bot._playwright = pw
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(bt.shutil, "which", return_value=None):
            with self.assertRaises(RuntimeError):
                self.bot._ensure()
        self.assertTrue(pw.stopped)
        self.assertIsNone(self.bot._playwright)

    def test_all_launch_attempts_fail(self):
        self.patch_available(True)
        pw = FakePlaywright([RuntimeError("a"), RuntimeError("b")])
        self.bot._playwright = pw
        with mock.patch.object(bt.logger, "warning") as warn:
            with self.assertRaises(RuntimeError):
                self.bot._ensure()
        warn.assert_called()

    def test_context_creation_failure_closes_and_raises(self):
        self.patch_available(True)
        browser = mock.Mock()
        browser.new_context.side_effect = RuntimeError("no display")
        pw = FakePlaywright([browser])
        self.bot._playwright = pw
        with mock.patch.object(self.bot, "close") as close:
            with self.assertRaises(RuntimeError):
                self.bot._ensure()
        close.assert_called_once()


class NavigateTests(Base):
    def test_ssrf_blocked(self):
        with mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard:
            guard.return_value.validate_outbound.return_value = "private ip"
            self.assertEqual(self.bot.navigate("http://169.254.169.254"), {"error": "private ip"})

    def test_success(self):
        self.patch_available(True)
        self.bot._retry_count = 4
        with mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard:
            guard.return_value.validate_outbound.return_value = None
            result = self.bot.navigate("https://ok.test")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["url"], "https://ok.test")
        self.assertEqual(result["title"], "Example Title")
        self.assertIsNone(self.bot._last_error)
        self.assertEqual(self.bot._retry_count, 0)

    def test_exception_increments_retry_count(self):
        self.patch_available(True)
        with mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard, \
                mock.patch.object(self.bot, "_retry", side_effect=RuntimeError("nav failed")):
            guard.return_value.validate_outbound.return_value = None
            result = self.bot.navigate("https://ok.test")
        self.assertEqual(result["error"], "nav failed")
        self.assertEqual(result["retry_count"], 1)
        self.assertEqual(self.bot._last_error, "nav failed")


class ContentScreenshotTests(Base):
    def test_get_content(self):
        self.patch_available(True)
        links = [mock.Mock(get_attribute=lambda attr, i=i: f"/l{i}") for i in range(30)]
        self.bot._page.query_selector_all = lambda sel: links
        result = self.bot.get_content()
        self.assertEqual(result["title"], "Example Title")
        self.assertEqual(len(result["links"]), 20)
        self.assertLessEqual(len(result["text"]), 5000)

    def test_get_content_exception(self):
        self.patch_available(True)
        self.bot._page.fail_title = True
        self.assertEqual(self.bot.get_content()["error"], "no title")

    def test_screenshot_success(self):
        self.patch_available(True)
        result = self.bot.screenshot(full_page=True)
        self.assertEqual(base64.b64decode(result["screenshot_base64"]), b"PNGDATA")
        self.assertEqual(result["format"], "png")

    def test_screenshot_exception(self):
        self.patch_available(True)
        with mock.patch.object(self.bot, "_retry", side_effect=RuntimeError("gpu")):
            self.assertEqual(self.bot.screenshot()["error"], "gpu")


class InteractionTests(Base):
    def test_click_denied(self):
        self.gate(False, "no")
        self.assertFalse(self.bot.click("#x")["success"])

    def test_click_success(self):
        self.patch_available(True)
        self.gate(True)
        result = self.bot.click("#x", timeout=100)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(self.bot._page.clicked, "#x")

    def test_click_exception(self):
        self.patch_available(True)
        self.gate(True)
        with mock.patch.object(self.bot, "_retry", side_effect=RuntimeError("gone")):
            self.assertEqual(self.bot.click("#x")["error"], "gone")

    def test_type_clears_and_types(self):
        self.patch_available(True)
        self.gate(True)
        result = self.bot.type_text("#f", "hello")
        self.assertEqual(result["filled"], "#f")
        self.assertEqual(self.bot._page.filled, [("#f", "")])
        self.assertEqual(self.bot._page.typed, [("#f", "hello", 30)])

    def test_type_without_clear(self):
        self.patch_available(True)
        self.gate(True)
        self.bot.type_text("#f", "hello", clear=False)
        self.assertEqual(self.bot._page.filled, [])

    def test_type_denied(self):
        self.gate(False, "no")
        self.assertFalse(self.bot.type_text("#f", "x")["success"])

    def test_type_exception(self):
        self.patch_available(True)
        self.gate(True)
        with mock.patch.object(self.bot._page, "type", side_effect=RuntimeError("readonly")):
            self.assertEqual(self.bot.type_text("#f", "x")["error"], "readonly")

    def test_press_key(self):
        self.patch_available(True)
        self.gate(True)
        self.assertEqual(self.bot.press_key("Enter")["key"], "Enter")
        self.assertEqual(self.bot._page.keyboard.pressed, ["Enter"])

    def test_press_key_denied(self):
        self.gate(False, "no")
        self.assertFalse(self.bot.press_key("Enter")["success"])

    def test_press_key_exception(self):
        self.patch_available(True)
        self.gate(True)
        with mock.patch.object(self.bot._page.keyboard, "press", side_effect=RuntimeError("dead")):
            self.assertEqual(self.bot.press_key("Enter")["error"], "dead")

    def test_wait_for(self):
        self.patch_available(True)
        self.gate(True)
        self.assertEqual(self.bot.wait_for("#ready", timeout=50)["found"], "#ready")
        self.assertEqual(self.bot._page.waited, [("#ready", 50)])

    def test_wait_for_denied(self):
        self.gate(False, "no")
        self.assertFalse(self.bot.wait_for("#ready")["success"])

    def test_wait_for_exception(self):
        self.patch_available(True)
        self.gate(True)
        with mock.patch.object(self.bot._page, "wait_for_selector", side_effect=RuntimeError("timeout")):
            self.assertEqual(self.bot.wait_for("#ready")["error"], "timeout")

    def test_scroll_down_and_up(self):
        self.patch_available(True)
        self.gate(True)
        self.assertEqual(self.bot.scroll("down", amount=2)["amount"], 1000)
        self.assertEqual(self.bot.scroll("up", amount=1)["amount"], 500)
        self.assertEqual(self.bot._page.mouse.calls, [(0, 1000), (0, -500)])

    def test_scroll_denied(self):
        self.gate(False, "no")
        self.assertFalse(self.bot.scroll()["success"])

    def test_scroll_exception(self):
        self.patch_available(True)
        self.gate(True)
        with mock.patch.object(self.bot._page.mouse, "wheel", side_effect=RuntimeError("dead")):
            self.assertEqual(self.bot.scroll()["error"], "dead")

    def test_evaluate(self):
        self.patch_available(True)
        self.gate(True)
        result = self.bot.evaluate("1+1")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["result"], "{'ok': True}")

    def test_evaluate_denied(self):
        self.gate(False, "no")
        self.assertFalse(self.bot.evaluate("1+1")["success"])

    def test_evaluate_exception(self):
        self.patch_available(True)
        self.gate(True)
        with mock.patch.object(self.bot._page, "evaluate", side_effect=RuntimeError("dead")):
            self.assertEqual(self.bot.evaluate("1+1")["error"], "dead")


class SearchExtractTests(Base):
    def test_search_google_parses_results(self):
        self.patch_available(True)
        title_el = mock.Mock()
        title_el.inner_text.return_value = "Result"
        link_el = mock.Mock()
        link_el.get_attribute.return_value = "https://r.test"
        snippet_el = mock.Mock()
        snippet_el.inner_text.return_value = "snippet"
        item = mock.Mock()
        item.query_selector.side_effect = lambda sel: {
            "h3": title_el,
            "a": link_el,
            "div[data-sncf], span.aCOpRe": snippet_el,
        }[sel]
        empty = mock.Mock()
        empty.query_selector.return_value = None
        self.bot._page._items = [item, empty]
        result = self.bot.search_google("orbit ai")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["results"][0]["title"], "Result")
        self.assertEqual(result["results"][1], {"title": "", "url": "", "snippet": ""})
        self.assertIn("q=orbit+ai", self.bot._page.goto_calls[0][0])

    def test_search_google_exception(self):
        self.patch_available(True)
        with mock.patch.object(self.bot._page, "goto", side_effect=RuntimeError("no net")):
            self.assertEqual(self.bot.search_google("x")["error"], "no net")

    def test_extract_page_navigation_error(self):
        with mock.patch.object(self.bot, "navigate", return_value={"error": "blocked"}):
            self.assertEqual(self.bot.extract_page("https://x")["error"], "blocked")

    def test_extract_page_success(self):
        with mock.patch.object(self.bot, "navigate", return_value={"status": "ok"}), \
                mock.patch.object(self.bot, "get_content", return_value={"title": "T"}), \
                mock.patch.object(self.bot, "screenshot", return_value={"screenshot_base64": "B" * 150}):
            result = self.bot.extract_page("https://x")
        self.assertEqual(result["title"], "T")
        self.assertEqual(result["screenshot"], "B" * 100)


class LifecycleTests(Base):
    def test_close_releases_everything(self):
        page = FakePage()
        ctx = FakeContext()
        browser = FakeBrowser()
        pw = FakePlaywright()
        self.bot._page = page
        self.bot._context = ctx
        self.bot._browser = browser
        self.bot._playwright = pw
        self.bot.close()
        self.assertTrue(page.closed)
        self.assertTrue(ctx.closed)
        self.assertTrue(browser.closed)
        self.assertTrue(pw.stopped)
        self.assertIsNone(self.bot._page)
        self.assertIsNone(self.bot._browser)

    def test_close_failure_swallowed(self):
        ctx = FakeContext()
        ctx.close = mock.Mock(side_effect=RuntimeError("stuck"))
        self.bot._context = ctx
        with mock.patch.object(bt.logger, "exception") as log:
            self.bot.close()
        log.assert_called_once()
        self.assertIsNone(self.bot._context)

    def test_get_status(self):
        self.bot._last_error = "boom"
        self.bot._retry_count = 2
        status = self.bot.get_status()
        self.assertEqual(status["current_url"], "https://example.com")
        self.assertEqual(status["last_error"], "boom")
        self.assertEqual(status["retry_count"], 2)
        self.assertTrue(status["page_loaded"])

    def test_get_status_without_page(self):
        self.bot._page = None
        self.assertIsNone(self.bot.get_status()["current_url"])

    def test_context_manager(self):
        with mock.patch.object(self.bot, "close") as close:
            with self.bot as entered:
                self.assertIs(entered, self.bot)
        close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
