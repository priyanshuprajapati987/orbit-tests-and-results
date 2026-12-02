"""Deep tests for orbit/orbit/launcher/jarves_desktop-launch.py (Loop 50/3).

The filename contains a dash, so the module is loaded by path (importlib).
"""
import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

DASH_PATH = Path(__file__).resolve().parent.parent / "orbit" / "orbit" / "launcher" / "jarves_desktop-launch.py"


def load_dash_module():
    spec = importlib.util.spec_from_file_location("orbit_dash_launch", DASH_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_config_module():
    m = mock.MagicMock()
    m.AVAILABLE_MODELS = ["a", "b", "c"]
    m.OLLAMA_URL = "http://localhost:11434"
    m.get_platform_config.return_value = {"platform": "desktop"}
    return m


class DashLauncherTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_dash_module()

    def test_module_sets_desktop_platform(self):
        from orbit.orbit.core import pform

        self.assertTrue(hasattr(pform, "PLATFORM_DESKTOP"))

    def test_test_orbit_core_success(self):
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"orbit.core.config": fake_config_module()}), \
                contextlib.redirect_stdout(buf):
            self.assertTrue(self.mod.test_orbit_core())
        out = buf.getvalue()
        self.assertIn("PASS ORBIT CORE", out)
        self.assertIn("Models available: 3", out)

    def test_test_orbit_core_failure(self):
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"orbit.core.config": None}), \
                contextlib.redirect_stdout(buf):
            self.assertFalse(self.mod.test_orbit_core())
        self.assertIn("FAIL ORBIT CORE", buf.getvalue())

    def test_test_router_success(self):
        fake_router = mock.MagicMock()
        fake_router.get_status.return_value = {"platform": "desktop", "provider": "ollama"}
        fake_mod = mock.MagicMock()
        fake_mod.get_router.return_value = fake_router
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"orbit.core.llm.router": fake_mod}), \
                contextlib.redirect_stdout(buf):
            self.assertTrue(self.mod.test_router())
        out = buf.getvalue()
        self.assertIn("PASS ROUTER", out)
        self.assertIn("Provider: ollama", out)

    def test_test_router_failure(self):
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"orbit.core.llm.router": None}), \
                contextlib.redirect_stdout(buf):
            self.assertFalse(self.mod.test_router())
        self.assertIn("FAIL ROUTER", buf.getvalue())

    def test_desktop_gui_prefs_missing(self):
        buf = io.StringIO()
        with mock.patch.object(Path, "exists", return_value=False), \
                contextlib.redirect_stdout(buf):
            self.assertTrue(self.mod.test_desktop_gui())
        self.assertIn("TESTING GUI", buf.getvalue())

    def test_desktop_gui_prefs_loaded(self):
        buf = io.StringIO()
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch("builtins.open", mock.mock_open(read_data='{"theme": "dark"}')), \
                contextlib.redirect_stdout(buf):
            self.assertTrue(self.mod.test_desktop_gui())
        self.assertIn("PASS GUI: Preferences loaded", buf.getvalue())

    def test_desktop_gui_bad_json(self):
        buf = io.StringIO()
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch("builtins.open", mock.mock_open(read_data="{bad")), \
                contextlib.redirect_stdout(buf):
            self.assertFalse(self.mod.test_desktop_gui())
        self.assertIn("FAIL GUI", buf.getvalue())

    def test_main_all_pass(self):
        buf = io.StringIO()
        with mock.patch.object(self.mod, "test_orbit_core", return_value=True), \
                mock.patch.object(self.mod, "test_router", return_value=True), \
                mock.patch.object(self.mod, "test_desktop_gui", return_value=True), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(self.mod.main(), 0)
        self.assertIn("ALL PASSED", buf.getvalue())

    def test_main_some_fail(self):
        buf = io.StringIO()
        with mock.patch.object(self.mod, "test_orbit_core", return_value=True), \
                mock.patch.object(self.mod, "test_router", return_value=False), \
                mock.patch.object(self.mod, "test_desktop_gui", return_value=True), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(self.mod.main(), 1)
        self.assertIn("SOME FAILED", buf.getvalue())

    def test_main_guard(self):
        code = compile(DASH_PATH.read_text(encoding="utf-8"), str(DASH_PATH), "exec")
        glb = {"__name__": "__main__", "__file__": str(DASH_PATH)}
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {
            "orbit.core.pform": mock.MagicMock(PLATFORM_DESKTOP="desktop", set_platform=mock.MagicMock()),
            "orbit.core.config": fake_config_module(),
            "orbit.core.llm.router": mock.MagicMock(),
        }), mock.patch.object(Path, "exists", return_value=False), \
                contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                exec(code, glb)
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("ORBIT Desktop Test Launcher", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
