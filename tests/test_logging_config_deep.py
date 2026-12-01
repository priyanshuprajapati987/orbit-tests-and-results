"""Deep tests for orbit/orbit/logging_config.py (Loop 46/1)."""
import logging, os, tempfile, unittest
from unittest import mock
from orbit.orbit import logging_config as lc

class LogInjectionFilterTests(unittest.TestCase):
    def test_filter_str(self):
        f = lc.LogInjectionFilter()
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "hi\r\nworld\ttab", (), None)
        self.assertTrue(f.filter(rec))
        self.assertEqual(rec.msg, "hi world tab")
    def test_filter_args(self):
        f = lc.LogInjectionFilter()
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "msg %s", ("a\nb", 5), None)
        self.assertTrue(f.filter(rec))
        self.assertEqual(rec.args, ("a b", 5))
    def test_filter_args_exception(self):
        f = lc.LogInjectionFilter()
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "msg", None, None)
        rec.args = 42
        self.assertTrue(f.filter(rec))

    def test_filter_args_exception2(self):
        f = lc.LogInjectionFilter()
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "msg", None, None)
        rec.args = "not a tuple"
        self.assertTrue(f.filter(rec))
    def test_filter_non_str_msg(self):
        f = lc.LogInjectionFilter()
        rec = logging.LogRecord("n", logging.INFO, "f", 1, 42, (), None)
        self.assertTrue(f.filter(rec))
        self.assertEqual(rec.msg, 42)

class JSONFormatterTests(unittest.TestCase):
    def test_format(self):
        fmt = lc.JSONFormatter()
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "hello", (), None)
        out = fmt.format(rec)
        import json
        data = json.loads(out)
        self.assertEqual(data["level"], "INFO")
        self.assertEqual(data["logger"], "n")
        self.assertEqual(data["message"], "hello")
        self.assertIn("timestamp", data)
        self.assertIn("module", data)
        self.assertIn("function", data)
        self.assertIn("line", data)
    def test_format_with_exception(self):
        try:
            1 / 0
        except Exception:
            rec = logging.LogRecord("n", logging.ERROR, "f", 1, "boom", (), __import__("sys").exc_info())
        fmt = lc.JSONFormatter()
        out = fmt.format(rec)
        import json
        data = json.loads(out)
        self.assertIn("exception", data)
    def test_format_with_extra(self):
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "hi", (), None)
        rec.extra_data = {"x": 1}
        fmt = lc.JSONFormatter()
        out = fmt.format(rec)
        import json
        data = json.loads(out)
        self.assertEqual(data["extra"], {"x": 1})
    def test_redact_fail(self):
        fmt = lc.JSONFormatter()
        with mock.patch.object(fmt, "_redact", side_effect=Exception("boom")):
            # _redact is called; if it raises, format fails. Instead test _redact itself
            pass
        # Test _redact import failure
        with mock.patch("builtins.__import__", side_effect=ImportError("no")):
            self.assertEqual(fmt._redact("hi"), "hi")

class ColoredFormatterTests(unittest.TestCase):
    def test_format(self):
        fmt = lc.ColoredFormatter("%(levelname)s %(message)s")
        rec = logging.LogRecord("n", logging.INFO, "f", 1, "hi", (), None)
        out = fmt.format(rec)
        self.assertIn("INFO", out)
        self.assertIn("hi", out)

class SetupLoggingTests(unittest.TestCase):
    def test_setup(self):
        with mock.patch("logging.basicConfig") as bc, mock.patch("logging.getLogger") as gl:
            gl.return_value = mock.MagicMock()
            lc.setup_logging(level=logging.DEBUG, log_file=None, json_format=False)
        bc.assert_called_once()
    def test_setup_json(self):
        with mock.patch("logging.basicConfig") as bc, mock.patch("logging.getLogger") as gl:
            gl.return_value = mock.MagicMock()
            lc.setup_logging(json_format=True)
        bc.assert_called_once()
    def test_setup_with_file(self):
        d = tempfile.mkdtemp()
        with mock.patch("logging.basicConfig") as bc, mock.patch("logging.getLogger") as gl, mock.patch.object(lc, "app_root", return_value=__import__("pathlib").Path(d)):
            gl.return_value = mock.MagicMock()
            lc.setup_logging(log_file="test.log")
        bc.assert_called_once()

class GetLoggerTests(unittest.TestCase):
    def test(self):
        lg = lc.get_logger("foo")
        self.assertIsInstance(lg, logging.Logger)

class LoggerMixinTests(unittest.TestCase):
    def test(self):
        class Foo(lc.LoggerMixin):
            pass
        f = Foo()
        self.assertIsInstance(f.logger, logging.Logger)
        # call methods (they log; no crash)
        f.log_debug("d", x=1)
        f.log_info("i")
        f.log_warning("w")
        f.log_error("e")
        try:
            raise ValueError("x")
        except Exception:
            f.log_exception("ex")

if __name__ == "__main__":
    unittest.main()
