"""Deep tests for orbit/orbit/tools/smart_browser.py (Loop 77/2)."""

import base64
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.tools import smart_browser as sb


class FakeMouse:
    def __init__(self):
        self.calls = []

    def wheel(self, x, y):
        self.calls.append((x, y))


class FakePage:
    def __init__(self):
        self.url = "https://example.com"
        self.closed = False
        self.goto_calls = []
        self.mouse = FakeMouse()
        self._selectors = {}
        self._links = []
        self._buttons = []
        self._inputs = []
        self._results = []

    def goto(self, url, timeout=None, wait_until=None):
        self.goto_calls.append((url, timeout, wait_until))
        self.url = url

    def title(self):
        return "Example Title"

    def inner_text(self, selector):
        return "Body text " * 20

    def query_selector_all(self, selector):
        if selector.startswith("a[href]"):
            return self._links
        if selector.startswith("button"):
            return self._buttons
        if selector.startswith("input"):
            return self._inputs
        return []

    def query_selector(self, selector):
        return self._selectors.get(selector)

    def screenshot(self, path=None, full_page=False):
        assert path is not None
        Path(path).write_bytes(b"PNGDATA")

    def click(self, selector, timeout=None):
        el = self._selectors.get(selector)
        if el is None:
            raise RuntimeError("not found")
        el.click(timeout=timeout)

    def fill(self, selector, text, timeout=None):
        el = self._selectors.get(selector)
        if el is None:
            raise RuntimeError("not found")
        el.fill(text, timeout=timeout)

    def close(self):
        self.closed = True


class FakeElement:
    def __init__(self, text="", href=None, placeholder=None, name=None):
        self.text = text
        self.href = href
        self.placeholder = placeholder
        self.name = name
        self.clicked = 0
        self.filled = None
        self.click_error = None
        self.fill_error = None

    def inner_text(self):
        return self.text

    def get_attribute(self, attr):
        if attr == "href":
            return self.href
        if attr == "placeholder":
            return self.placeholder
        if attr == "name":
            return self.name
        return None

    def click(self, timeout=None):
        if self.click_error:
            raise self.click_error
        self.clicked += 1

    def fill(self, text, timeout=None):
        if self.fill_error:
            raise self.fill_error
        self.filled = text


class FakeBrowser:
    def __init__(self):
        self.closed = False
        self.contexts = []

    def new_context(self, viewport=None):
        ctx = FakeContext()
        self.contexts.append(ctx)
        return ctx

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


class FakePlaywright:
    def __init__(self, outcomes=None):
        self.stopped = False
        self.chromium = mock.Mock()
        self.launch_calls = []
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


class Base(unittest.TestCase):
    def setUp(self):
        self.bot = sb.SmartBrowser()
        self.bot._page = FakePage()
        launcher = mock.patch.object(
            sb,
            "sync_playwright",
            return_value=mock.Mock(start=lambda: FakePlaywright()),
            create=True,
        )
        self.sync_playwright = launcher.start()
        self.addCleanup(launcher.stop)

    def patch_available(self, value=True):
        patcher = mock.patch.object(sb, "_PLAYWRIGHT_AVAILABLE", value)
        patcher.start()
        self.addCleanup(patcher.stop)


class InitTests(Base):
    def test_defaults(self):
        self.assertEqual(self.bot.name, "smart_browser")
        self.assertTrue(self.bot.headless)
        self.assertEqual(self.bot._history, [])
        self.assertEqual(self.bot._task_log, [])
        self.assertIsNone(self.bot._pw)

    def test_is_available_reflects_module_flag(self):
        self.patch_available(False)
        self.assertFalse(self.bot.is_available())


class EnsureTests(Base):
    def setUp(self):
        super().setUp()
        self.bot._page = None

    def test_not_available_raises(self):
        self.patch_available(False)
        with self.assertRaises(RuntimeError):
            self.bot._ensure()

    def test_launches_on_first_attempt(self):
        self.patch_available(True)
        browser = FakeBrowser()
        pw = FakePlaywright([browser])
        self.bot._pw = pw
        self.bot._ensure()
        self.assertIs(self.bot._browser, browser)
        self.assertIsNotNone(self.bot._context)
        self.assertIsNotNone(self.bot._page)

    def test_retries_with_executable_path(self):
        self.patch_available(True)
        pw = FakePlaywright([RuntimeError("no chromium"), FakeBrowser()])
        self.bot._pw = pw
        self.bot._ensure()
        self.assertEqual(len(pw.launch_calls), 2)
        self.assertIn("executable_path", pw.launch_calls[1])

    def test_fallback_headless_false(self):
        self.patch_available(True)
        fallback_browser = FakeBrowser()
        pw = FakePlaywright([RuntimeError("a"), RuntimeError("b"), fallback_browser])
        self.bot._pw = pw
        self.bot._ensure()
        self.assertIs(self.bot._browser, fallback_browser)
        self.assertFalse(pw.launch_calls[-1]["headless"])

    def test_all_attempts_fail_stops_playwright(self):
        self.patch_available(True)
        pw = FakePlaywright([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])
        self.bot._pw = pw
        with self.assertRaises(RuntimeError):
            self.bot._ensure()
        self.assertTrue(pw.stopped)
        self.assertIsNone(self.bot._pw)

    def test_reuses_existing_objects(self):
        self.patch_available(True)
        pw = FakePlaywright()
        self.bot._pw = pw
        browser = FakeBrowser()
        ctx = FakeContext()
        page = FakePage()
        self.bot._browser = browser
        self.bot._context = ctx
        self.bot._page = page
        self.bot._ensure()
        pw.chromium.launch.assert_not_called()


class PlanStepsTests(Base):
    def test_navigate_with_scheme(self):
        steps = self.bot._plan_steps("go to https://a.example.com/x")
        self.assertEqual(steps[0], {"action": "navigate", "url": "https://a.example.com/x"})

    def test_navigate_bare_domain_gets_https(self):
        steps = self.bot._plan_steps("navigate example.com/page")
        self.assertEqual(steps[0]["url"], "https://example.com/page")

    def test_blank_page_defaults_to_google(self):
        bot = sb.SmartBrowser()
        bot._page = FakePage()
        bot._page.url = "about:blank"
        steps = bot._plan_steps("do nothing")
        self.assertEqual(steps[0], {"action": "navigate", "url": "https://www.google.com"})

    def test_search_step(self):
        steps = self.bot._plan_steps("search for python asyncio")
        self.assertIn({"action": "search", "query": "python asyncio"}, steps)

    def test_click_step(self):
        steps = self.bot._plan_steps('click "Submit"')
        self.assertEqual(steps[0]["action"], "click")
        self.assertEqual(steps[0]["description"], "submit")

    def test_type_step(self):
        steps = self.bot._plan_steps('type "hello" in "Search"')
        self.assertIn({"action": "type", "text": "hello", "field": "search"}, steps)

    def test_screenshot_step(self):
        self.assertIn({"action": "screenshot"}, self.bot._plan_steps("take a screenshot"))

    def test_extract_step(self):
        self.assertIn({"action": "extract"}, self.bot._plan_steps("read the page"))

    def test_scroll_direction(self):
        self.assertIn({"action": "scroll", "direction": "down"}, self.bot._plan_steps("scroll down"))
        self.assertIn({"action": "scroll", "direction": "up"}, self.bot._plan_steps("scroll up"))

    def test_empty_goal_extracts(self):
        self.assertEqual(self.bot._plan_steps("just sit there"), [{"action": "extract"}])


class ExecuteStepTests(Base):
    def test_dispatch(self):
        with mock.patch.multiple(
            self.bot,
            navigate=mock.Mock(return_value="nav"),
            search_google=mock.Mock(return_value="search"),
            smart_click=mock.Mock(return_value="click"),
            smart_type=mock.Mock(return_value="type"),
            screenshot=mock.Mock(return_value="shot"),
            get_content=mock.Mock(return_value="content"),
            scroll=mock.Mock(return_value="scroll"),
        ):
            self.assertEqual(self.bot._execute_step({"action": "navigate", "url": "u"}), "nav")
            self.assertEqual(self.bot._execute_step({"action": "search", "query": "q"}), "search")
            self.assertEqual(self.bot._execute_step({"action": "click", "description": "d"}), "click")
            self.assertEqual(self.bot._execute_step({"action": "type", "field": "f", "text": "t"}), "type")
            self.assertEqual(self.bot._execute_step({"action": "screenshot"}), "shot")
            self.assertEqual(self.bot._execute_step({"action": "extract"}), "content")
            self.assertEqual(self.bot._execute_step({"action": "scroll", "direction": "up"}), "scroll")

    def test_unknown_action(self):
        self.assertEqual(
            self.bot._execute_step({"action": "dance"})["error"],
            "Unknown action: dance",
        )


class SelfHealTests(Base):
    def test_click_heals_on_later_selector(self):
        first = FakeElement()
        first.click_error = RuntimeError("detached")
        second = FakeElement()
        self.bot._page._selectors = {
            f"text={self.bot.name}": None,
            "text=demo": first,
            '[aria-label*="demo" i]': second,
        }
        result = self.bot._self_heal({"action": "click", "description": "demo"}, "boom")
        self.assertTrue(result["success"])
        self.assertEqual(result["selector"], '[aria-label*="demo" i]')

    def test_click_never_heals(self):
        with mock.patch.object(self.bot, "_suggest_selectors", return_value=["#x"]), \
                mock.patch.object(self.bot._page, "click", side_effect=RuntimeError("no")):
            self.assertIsNone(self.bot._self_heal({"action": "click", "description": "x"}, "e"))

    def test_type_heals(self):
        el = FakeElement()
        self.bot._page._selectors = {"text=email": el}
        result = self.bot._self_heal(
            {"action": "type", "field": "email", "text": "a@b.c"}, "boom"
        )
        self.assertTrue(result["success"])
        self.assertEqual(el.filled, "a@b.c")

    def test_type_never_heals(self):
        with mock.patch.object(self.bot, "_suggest_selectors", return_value=["#y"]), \
                mock.patch.object(self.bot._page, "fill", side_effect=RuntimeError("no")):
            self.assertIsNone(self.bot._self_heal({"action": "type", "field": "y", "text": "t"}, "e"))

    def test_other_action_returns_none(self):
        self.assertIsNone(self.bot._self_heal({"action": "scroll"}, "e"))


class SuggestSelectorsTests(Base):
    def test_multiple_strategies(self):
        selectors = self.bot._suggest_selectors("Login Button")
        self.assertIn("text=Login Button", selectors)
        self.assertIn('[aria-label*="Login Button" i]', selectors)
        self.assertIn('[class*="login"]', selectors)

    def test_empty_description(self):
        self.assertEqual(self.bot._suggest_selectors("")[0], "text=")


class NavigateTests(Base):
    def test_ssrf_assert_safe_blocks(self):
        with mock.patch("orbit.orbit.core.safe_http.assert_safe", side_effect=ValueError("private ip")):
            result = self.bot.navigate("http://169.254.169.254")
        self.assertIn("SSRF blocked", result["error"])

    def test_success_records_history(self):
        self.patch_available(True)
        self.bot._page.url = "https://site.test/"
        with mock.patch("orbit.orbit.core.safe_http.assert_safe"), \
                mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard:
            guard.return_value.validate_outbound.return_value = None
            result = self.bot.navigate("https://site.test")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(self.bot._history[-1], {"action": "navigate", "url": "https://site.test"})

    def test_history_capped(self):
        self.patch_available(True)
        self.bot._history = [{"i": i} for i in range(200)]
        with mock.patch("orbit.orbit.core.safe_http.assert_safe"), \
                mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard:
            guard.return_value.validate_outbound.return_value = None
            self.bot.navigate("https://site.test")
        self.assertEqual(len(self.bot._history), 200)
        self.assertEqual(self.bot._history[-1]["url"], "https://site.test")

    def test_redirect_resolved_to_private_closes_page(self):
        self.patch_available(True)
        with mock.patch("orbit.orbit.core.safe_http.assert_safe"), \
                mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard:
            guard.return_value.validate_outbound.return_value = "private range"
            result = self.bot.navigate("https://site.test")
        self.assertIn("SSRF blocked after redirect", result["error"])
        self.assertTrue(self.bot._page.closed)

    def test_redirect_close_failure_swallowed(self):
        self.patch_available(True)
        with mock.patch("orbit.orbit.core.safe_http.assert_safe"), \
                mock.patch("orbit.orbit.core.ssrf_guard.get_ssrf_guard") as guard, \
                mock.patch.object(self.bot._page, "close", side_effect=RuntimeError("x")):
            guard.return_value.validate_outbound.return_value = "private"
            result = self.bot.navigate("https://site.test")
        self.assertIn("SSRF blocked after redirect", result["error"])

    def test_goto_exception_reported(self):
        self.patch_available(True)
        with mock.patch("orbit.orbit.core.safe_http.assert_safe"), \
                mock.patch.object(self.bot._page, "goto", side_effect=RuntimeError("timeout")):
            result = self.bot.navigate("https://site.test")
        self.assertEqual(result["error"], "timeout")


class GetContentTests(Base):
    def test_extracts_links_buttons_inputs(self):
        self.patch_available(True)
        self.bot._page._links = [FakeElement(text="Home", href="/home"), FakeElement(text="", href="/x")]
        self.bot._page._buttons = [FakeElement(text="Go"), FakeElement(text="")]
        self.bot._page._inputs = [FakeElement(placeholder="Email", name="email")]
        result = self.bot.get_content()
        self.assertEqual(result["title"], "Example Title")
        self.assertEqual(result["links"], [{"text": "Home", "url": "/home"}])
        self.assertEqual(result["buttons"], ["Go"])
        self.assertEqual(result["inputs"], [{"placeholder": "Email", "name": "email"}])
        self.assertLessEqual(len(result["text"]), 8000)

    def test_exception_reported(self):
        self.patch_available(True)
        with mock.patch.object(self.bot._page, "title", side_effect=RuntimeError("dead")):
            self.assertEqual(self.bot.get_content()["error"], "dead")


class SearchGoogleTests(Base):
    def test_parses_results(self):
        self.patch_available(True)
        title_el = FakeElement(text="Result 1")
        link_el = FakeElement(href="https://r1.test")
        snippet_el = FakeElement(text="snippet")
        item = mock.Mock()
        item.query_selector.side_effect = lambda sel: {
            "h3": title_el,
            "a": link_el,
            "div[data-sncf], span.aCOpRe": snippet_el,
        }[sel]
        empty = mock.Mock()
        empty.query_selector.return_value = None
        self.bot._page._results = [item, empty]
        self.bot._page.query_selector_all = lambda sel: self.bot._page._results
        result = self.bot.search_google("orbit ai")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["results"][0]["title"], "Result 1")
        self.assertEqual(result["results"][1], {"title": "", "url": "", "snippet": ""})
        self.assertIn("q=orbit%20ai", self.bot._page.goto_calls[0][0])

    def test_exception_reported(self):
        self.patch_available(True)
        with mock.patch.object(self.bot._page, "goto", side_effect=RuntimeError("no net")):
            self.assertEqual(self.bot.search_google("x")["error"], "no net")


class SmartClickTests(Base):
    def test_clicks_first_match(self):
        self.patch_available(True)
        el = FakeElement()
        self.bot._page._selectors = {'button:has-text("Save")': el}
        result = self.bot.smart_click("Save")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(el.clicked, 1)

    def test_all_selectors_fail(self):
        self.patch_available(True)
        bad = FakeElement()
        bad.click_error = RuntimeError("detached")
        self.bot._page._selectors = {'text=Ghost': bad}
        with mock.patch.object(self.bot, "_suggest_selectors", return_value=["text=Ghost"]):
            result = self.bot.smart_click("Ghost")
        self.assertIn("Could not find element", result["error"])

    def test_exception_reported(self):
        self.patch_available(True)
        with mock.patch.object(self.bot, "_suggest_selectors", side_effect=RuntimeError("dead")):
            self.assertEqual(self.bot.smart_click("x")["error"], "dead")


class SmartTypeTests(Base):
    def test_fills_first_match(self):
        self.patch_available(True)
        el = FakeElement()
        self.bot._page._selectors = {'[placeholder*="Email" i]': el}
        result = self.bot.smart_type("Email", "a@b.c")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(el.filled, "a@b.c")

    def test_all_selectors_fail(self):
        self.patch_available(True)
        bad = FakeElement()
        bad.fill_error = RuntimeError("readonly")
        self.bot._page._selectors = {"text=Zip": bad}
        with mock.patch.object(self.bot, "_suggest_selectors", return_value=["text=Zip"]):
            result = self.bot.smart_type("Zip", "123")
        self.assertIn("Could not find field", result["error"])

    def test_exception_reported(self):
        self.patch_available(True)
        with mock.patch.object(self.bot, "_suggest_selectors", side_effect=RuntimeError("dead")):
            self.assertEqual(self.bot.smart_type("x", "y")["error"], "dead")


class ScreenshotScrollTests(Base):
    def test_screenshot_returns_base64(self):
        self.patch_available(True)
        result = self.bot.screenshot()
        self.assertEqual(base64.b64decode(result["screenshot_base64"]), b"PNGDATA")
        self.assertEqual(result["format"], "png")

    def test_screenshot_exception(self):
        self.patch_available(True)
        with mock.patch.object(self.bot._page, "screenshot", side_effect=RuntimeError("gpu")):
            self.assertEqual(self.bot.screenshot()["error"], "gpu")

    def test_scroll_down_and_up(self):
        self.patch_available(True)
        self.assertEqual(self.bot.scroll("down")["scrolled"], "down")
        self.assertEqual(self.bot.scroll("up")["scrolled"], "up")
        self.assertEqual(self.bot._page.mouse.calls, [(0, 500), (0, -500)])

    def test_scroll_exception(self):
        self.patch_available(True)
        with mock.patch.object(self.bot._page.mouse, "wheel", side_effect=RuntimeError("no")):
            self.assertEqual(self.bot.scroll("down")["error"], "no")


class ExtractPageTests(Base):
    def test_navigation_error_passthrough(self):
        with mock.patch.object(self.bot, "navigate", return_value={"error": "blocked"}):
            self.assertEqual(self.bot.extract_page("http://x")["error"], "blocked")

    def test_extracts_after_navigation(self):
        with mock.patch.object(self.bot, "navigate", return_value={"status": "ok"}), \
                mock.patch.object(self.bot, "get_content", return_value={"title": "T"}):
            self.assertEqual(self.bot.extract_page("https://x")["title"], "T")


class ExecuteTaskTests(Base):
    def test_success_flow(self):
        with mock.patch.object(self.bot, "_ensure"), \
                mock.patch.object(self.bot, "_plan_steps", return_value=[{"action": "extract"}]), \
                mock.patch.object(self.bot, "_execute_step", return_value={"status": "ok"}):
            result = self.bot.execute_task("read page")
        self.assertTrue(result["success"])
        self.assertEqual(result["steps_planned"], 1)
        self.assertEqual(self.bot._task_log[-1]["goal"], "read page")

    def test_error_triggers_self_heal(self):
        with mock.patch.object(self.bot, "_ensure"), \
                mock.patch.object(self.bot, "_plan_steps", return_value=[{"action": "click"}]), \
                mock.patch.object(self.bot, "_execute_step", return_value={"error": "nope"}), \
                mock.patch.object(self.bot, "_self_heal", return_value={"success": True}) as heal:
            result = self.bot.execute_task("click it")
        heal.assert_called_once()
        self.assertEqual(result["steps_executed"], 2)

    def test_step_exception_captured(self):
        with mock.patch.object(self.bot, "_ensure"), \
                mock.patch.object(self.bot, "_plan_steps", return_value=[{"action": "extract"}]), \
                mock.patch.object(self.bot, "_execute_step", side_effect=RuntimeError("kaboom")):
            result = self.bot.execute_task("read")
        self.assertFalse(result["success"])
        self.assertIn("kaboom", result["results"][0]["error"])

    def test_task_log_trimmed(self):
        self.bot._task_log = [{"i": i} for i in range(100)]
        with mock.patch.object(self.bot, "_ensure"), \
                mock.patch.object(self.bot, "_plan_steps", return_value=[]), \
                mock.patch.object(self.bot, "_execute_step", return_value={"status": "ok"}):
            self.bot.execute_task("noop")
        self.assertEqual(len(self.bot._task_log), 50)


class CloseHistoryTests(Base):
    def test_close_releases_everything(self):
        page = FakePage()
        ctx = FakeContext()
        browser = FakeBrowser()
        pw = FakePlaywright()
        self.bot._page = page
        self.bot._context = ctx
        self.bot._browser = browser
        self.bot._pw = pw
        self.bot.close()
        self.assertTrue(page.closed)
        self.assertTrue(ctx.closed)
        self.assertTrue(browser.closed)
        self.assertTrue(pw.stopped)
        self.assertIsNone(self.bot._page)
        self.assertIsNone(self.bot._context)
        self.assertIsNone(self.bot._browser)
        self.assertIsNone(self.bot._pw)

    def test_close_failure_swallowed(self):
        ctx = FakeContext()
        ctx.close = mock.Mock(side_effect=RuntimeError("stuck"))
        self.bot._context = ctx
        self.bot.close()
        self.assertIsNone(self.bot._context)

    def test_get_task_history_last_20(self):
        self.bot._task_log = [{"i": i} for i in range(30)]
        self.assertEqual(len(self.bot.get_task_history()), 20)
        self.assertEqual(self.bot.get_task_history()[-1], {"i": 29})

    def test_context_manager(self):
        with mock.patch.object(self.bot, "close") as close:
            with self.bot as entered:
                self.assertIs(entered, self.bot)
        close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
