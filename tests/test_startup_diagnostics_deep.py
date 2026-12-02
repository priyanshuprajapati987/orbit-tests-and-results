"""Deep tests for orbit/orbit/core/startup_diagnostics.py (Loop 48/3)."""
import builtins
import contextlib
import io
import sys
import unittest
from unittest import mock

from orbit.orbit.core import startup_diagnostics as sd


class DiagnosticTests(unittest.TestCase):
    def test_to_dict(self):
        d = sd.Diagnostic("x", "ok", "msg")
        self.assertEqual(d.to_dict(), {"name": "x", "verdict": "ok", "message": "msg"})

    def test_invalid_verdict_normalized(self):
        self.assertEqual(sd.Diagnostic("x", "bogus").verdict, "warn")


class PythonCheckTests(unittest.TestCase):
    def test_ok(self):
        d = sd.check_python()
        self.assertEqual(d.verdict, "ok")

    def test_fail(self):
        with mock.patch.object(sys, "version_info", (3, 9, 0)):
            d = sd.check_python()
        self.assertEqual(d.verdict, "fail")
        self.assertIn(">=3.10 required", d.message)


class DependencyCheckTests(unittest.TestCase):
    def _import_patcher(self, missing):
        real = builtins.__import__

        def fake(name, *a, **kw):
            if name in missing:
                raise ImportError(name)
            return real(name, *a, **kw)

        return mock.patch("builtins.__import__", side_effect=fake)

    def test_missing_critical(self):
        with self._import_patcher({"flask"}):
            d = sd.check_dependencies()
        self.assertEqual(d.verdict, "fail")
        self.assertIn("flask", d.message)

    def test_missing_optional(self):
        with self._import_patcher({"qdrant_client"}):
            d = sd.check_dependencies()
        self.assertEqual(d.verdict, "ok")
        self.assertIn("optional missing", d.message)

    def test_all_present(self):
        d = sd.check_dependencies()
        self.assertEqual(d.verdict, "ok")
        self.assertIn("installed", d.message)


class ConfigKeysTests(unittest.TestCase):
    def test_import_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.config": None}):
            d = sd.check_config_keys()
        self.assertEqual(d.verdict, "fail")
        self.assertIn("config import failed", d.message)

    def test_two_or_more(self):
        with mock.patch.dict("os.environ", {"OPENROUTER_API_KEY": "k1", "GROQ_API_KEY": "k2"}):
            d = sd.check_config_keys()
        self.assertEqual(d.verdict, "ok")
        self.assertIn("OPENROUTER", d.message)

    def test_one_present(self):
        env = {"OPENROUTER_API_KEY": "", "GEMINI_API_KEY": "", "GROQ_API_KEY": "k",
               "PORTKEY_API_KEY": "", "ORBIT_API_KEY": ""}
        with mock.patch.dict("os.environ", env, clear=False):
            d = sd.check_config_keys()
        self.assertEqual(d.verdict, "warn")
        self.assertIn("GROQ", d.message)

    def test_none_present(self):
        env = {"OPENROUTER_API_KEY": "", "GEMINI_API_KEY": "", "GROQ_API_KEY": "",
               "PORTKEY_API_KEY": "", "ORBIT_API_KEY": ""}
        with mock.patch.dict("os.environ", env, clear=False):
            d = sd.check_config_keys()
        self.assertEqual(d.verdict, "warn")
        self.assertIn("offline mode", d.message)


class ProbeTests(unittest.TestCase):
    def test_empty_url(self):
        self.assertFalse(sd._probe(""))

    def test_no_host(self):
        self.assertFalse(sd._probe("http://"))

    def test_success(self):
        with mock.patch("socket.create_connection") as cc:
            self.assertTrue(sd._probe("https://example.com", timeout=0.1))
        cc.assert_called_once_with(("example.com", 443), timeout=0.1)

    def test_default_port_http(self):
        with mock.patch("socket.create_connection") as cc:
            self.assertTrue(sd._probe("http://example.com"))
        cc.assert_called_once_with(("example.com", 80), timeout=1.5)

    def test_exception(self):
        with mock.patch("socket.create_connection", side_effect=OSError("down")):
            self.assertFalse(sd._probe("http://example.com"))


class ProviderCheckTests(unittest.TestCase):
    def test_config_unavailable(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.config": None}):
            d = sd.check_providers()
        self.assertEqual(d.verdict, "warn")
        self.assertIn("config unavailable", d.message)

    def test_reachable(self):
        with mock.patch.object(sd, "_probe", return_value=True):
            d = sd.check_providers()
        self.assertEqual(d.verdict, "ok")
        self.assertIn("ollama", d.message)

    def test_down(self):
        with mock.patch.object(sd, "_probe", return_value=False):
            d = sd.check_providers()
        self.assertEqual(d.verdict, "warn")
        self.assertIn("down", d.message)


class DiskCheckTests(unittest.TestCase):
    def test_ok(self):
        with mock.patch("shutil.disk_usage", return_value=(100, 50, 10 * 1024 ** 3)):
            d = sd.check_disk()
        self.assertEqual(d.verdict, "ok")

    def test_low_space(self):
        with mock.patch("shutil.disk_usage", return_value=(100, 99, 1024 ** 2)):
            d = sd.check_disk(min_free_gb=2.0)
        self.assertEqual(d.verdict, "warn")
        self.assertIn("GB free", d.message)

    def test_exception(self):
        with mock.patch("shutil.disk_usage", side_effect=OSError("nope")):
            d = sd.check_disk()
        self.assertEqual(d.verdict, "warn")
        self.assertIn("unavailable", d.message)


class RunDiagnosticsTests(unittest.TestCase):
    def test_all_ok_sorted_and_status(self):
        checks = [
            lambda: sd.Diagnostic("a", "ok"),
            lambda: sd.Diagnostic("b", "warn"),
            lambda: sd.Diagnostic("c", "fail"),
        ]
        with mock.patch.object(sd, "_CHECKS", checks):
            r = sd.run_diagnostics(timeout=5)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual([c["verdict"] for c in r["checks"]], ["ok", "warn", "fail"])

    def test_degraded(self):
        checks = [lambda: sd.Diagnostic("a", "ok"), lambda: sd.Diagnostic("b", "warn")]
        with mock.patch.object(sd, "_CHECKS", checks):
            r = sd.run_diagnostics(timeout=5)
        self.assertEqual(r["status"], "DEGRADED")

    def test_ok_status(self):
        checks = [lambda: sd.Diagnostic("a", "ok")]
        with mock.patch.object(sd, "_CHECKS", checks):
            r = sd.run_diagnostics(timeout=5)
        self.assertEqual(r["status"], "OK")

    def test_check_exception_becomes_fail(self):
        def check_boom():
            raise RuntimeError("kaboom")
        with mock.patch.object(sd, "_CHECKS", [check_boom]):
            r = sd.run_diagnostics(timeout=5)
        self.assertEqual(r["checks"][0]["name"], "boom")
        self.assertEqual(r["checks"][0]["verdict"], "fail")
        self.assertEqual(r["checks"][0]["message"], "kaboom")

    def test_timeout_marks_fail(self):
        import time as _t

        def check_slow():
            _t.sleep(1.0)
            return sd.Diagnostic("slow", "ok")

        with mock.patch.object(sd, "_CHECKS", [check_slow]):
            r = sd.run_diagnostics(timeout=0.02)
        self.assertEqual(r["checks"][0]["verdict"], "fail")
        self.assertIn("timed out", r["checks"][0]["message"])

    def test_break_when_deadline_passed(self):
        import time as _t

        def check_slow():
            _t.sleep(0.3)
            return sd.Diagnostic("slow", "ok")

        with mock.patch.object(sd, "_CHECKS", [check_slow, check_slow]), \
                mock.patch.object(_t, "monotonic", side_effect=[0.0, 100.0, 100.0, 100.0, 100.0]):
            r = sd.run_diagnostics(timeout=0.01)
        self.assertTrue(all(c["verdict"] == "fail" for c in r["checks"]))


class ReportTests(unittest.TestCase):
    def test_print_report(self):
        report = {
            "timestamp": "now",
            "status": "OK",
            "checks": [
                {"name": "python", "verdict": "ok", "message": "3.12"},
                {"name": "weird", "verdict": "other", "message": "?"},
            ],
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sd.print_report(report)
        out = buf.getvalue()
        self.assertIn("[OK]", out)
        self.assertIn("ORBIT: OK", out)

    def test_main_ok(self):
        with mock.patch.object(sd, "run_diagnostics", return_value={"status": "OK", "checks": []}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sd.main(), 0)

    def test_main_fail(self):
        with mock.patch.object(sd, "run_diagnostics", return_value={"status": "FAIL", "checks": []}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sd.main(), 1)

    def test_module_main_guard(self):
        import runpy
        saved = sys.modules.pop("orbit.orbit.core.startup_diagnostics", None)
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as cm:
                    runpy.run_module("orbit.orbit.core.startup_diagnostics", run_name="__main__")
        finally:
            if saved is not None:
                sys.modules["orbit.orbit.core.startup_diagnostics"] = saved
        self.assertIn(cm.exception.code, (0, 1))
        self.assertIn("ORBIT Startup Diagnostics", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
