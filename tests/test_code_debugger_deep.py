"""Deep tests for orbit/orbit/core/code_debugger.py (Loop 68)."""

import unittest
from unittest import mock

from orbit.orbit.core import code_debugger as cd


class AnalyzeErrorTests(unittest.TestCase):
    def setUp(self):
        self.dbg = cd.CodeDebugger()

    def _analyze(self, text):
        return self.dbg.analyze_error(text)

    def test_missing_variable(self):
        result = self._analyze("NameError: name 'foo' is not defined")
        self.assertEqual(result["error_type"], "missing_variable")
        self.assertIn("foo", result["explanation"])
        self.assertEqual(result["confidence"], 0.8)
        self.assertEqual(len(result["fixes"]), 3)

    def test_type_error(self):
        result = self._analyze("TypeError: unsupported operand")
        self.assertEqual(result["error_type"], "type_error")
        self.assertIn("unsupported operand", result["explanation"])

    def test_syntax_error(self):
        result = self._analyze("SyntaxError: invalid syntax")
        self.assertEqual(result["error_type"], "syntax_error")

    def test_import_error(self):
        result = self._analyze("ImportError: cannot import name x")
        self.assertEqual(result["error_type"], "import_error")

    def test_module_not_found(self):
        result = self._analyze("ModuleNotFoundError: No module named 'foo'")
        self.assertEqual(result["error_type"], "module_not_found")

    def test_index_error(self):
        result = self._analyze("IndexError: list index out of range")
        self.assertEqual(result["error_type"], "index_error")

    def test_key_error(self):
        result = self._analyze("KeyError: 'missing'")
        self.assertEqual(result["error_type"], "key_error")

    def test_file_not_found(self):
        result = self._analyze("FileNotFoundError: [Errno 2]")
        self.assertEqual(result["error_type"], "file_not_found")

    def test_attribute_error(self):
        result = self._analyze("AttributeError: 'NoneType' object has no attribute 'x'")
        self.assertEqual(result["error_type"], "attribute_error")

    def test_value_error(self):
        result = self._analyze("ValueError: bad literal")
        self.assertEqual(result["error_type"], "value_error")

    def test_connection_error(self):
        result = self._analyze("ConnectionError: refused")
        self.assertEqual(result["error_type"], "connection_error")

    def test_connection_via_requests_exceptions(self):
        result = self._analyze("requests.exceptions.Timeout occurred")
        self.assertEqual(result["error_type"], "connection_error")

    def test_timeout_error(self):
        result = self._analyze("TimeoutError: timed out")
        self.assertEqual(result["error_type"], "connection_error")

    def test_encoding_error(self):
        result = self._analyze("UnicodeDecodeError: 'utf-8' can't decode")
        self.assertEqual(result["error_type"], "encoding_error")

    def test_recursion_error(self):
        result = self._analyze("RecursionError: maximum recursion depth exceeded")
        self.assertEqual(result["error_type"], "recursion_error")

    def test_memory_error(self):
        result = self._analyze("MemoryError")
        self.assertEqual(result["error_type"], "memory_error")

    def test_unknown_error(self):
        result = self._analyze("something completely different")
        self.assertEqual(result["error_type"], "unknown")
        self.assertEqual(result["confidence"], 0.3)
        self.assertEqual(result["fixes"], ["Check the full stack trace for details"])

    def test_unknown_error_truncated_to_200(self):
        text = "x" * 500
        result = self._analyze(text)
        self.assertEqual(len(result["explanation"]), len("Error: ") + 200)

    def test_raw_error_truncated_to_500(self):
        result = self._analyze("ValueError: " + "z" * 900)
        self.assertEqual(result["error_type"], "value_error")
        self.assertEqual(len(result["raw_error"]), 500)

    def test_case_insensitive(self):
        result = self._analyze("typeerror: mixed case")
        self.assertEqual(result["error_type"], "type_error")


class GetFixFallbackTests(unittest.TestCase):
    def test_unknown_type_fallback(self):
        dbg = cd.CodeDebugger()
        result = dbg._get_fix("mystery", mock.Mock(), "some error text")
        self.assertEqual(result["error_type"], "mystery")
        self.assertEqual(result["explanation"], "some error text")
        self.assertEqual(result["fixes"], ["Check the error details"])
        self.assertEqual(result["confidence"], 0.3)


class ExplainCodeTests(unittest.TestCase):
    def setUp(self):
        self.dbg = cd.CodeDebugger()

    def test_rich_code(self):
        code = (
            "import os\n"
            "class A:\n"
            "    def run(self):\n"
            "        if True:\n"
            "            for i in range(3):\n"
            "                pass\n"
        )
        info = self.dbg.explain_code(code)
        self.assertEqual(info["lines"], 6)
        self.assertTrue(info["has_functions"])
        self.assertTrue(info["has_classes"])
        self.assertTrue(info["has_imports"])
        self.assertTrue(info["has_loops"])
        self.assertTrue(info["has_conditions"])

    def test_minimal_code(self):
        info = self.dbg.explain_code("x = 1")
        self.assertEqual(info["lines"], 1)
        self.assertFalse(info["has_functions"])
        self.assertFalse(info["has_classes"])
        self.assertFalse(info["has_imports"])
        self.assertFalse(info["has_loops"])
        self.assertFalse(info["has_conditions"])

    def test_while_and_else(self):
        info = self.dbg.explain_code("while True:\n    pass\nelse:\n    pass")
        self.assertTrue(info["has_loops"])
        self.assertTrue(info["has_conditions"])

    def test_strips_blank_lines(self):
        info = self.dbg.explain_code("\n\nx = 1\n\n")
        self.assertEqual(info["lines"], 1)


class StatsAndSingletonTests(unittest.TestCase):
    def test_get_stats_default(self):
        self.assertEqual(cd.CodeDebugger().get_stats(), {"fixes_applied": 0})

    def test_get_debugger_singleton(self):
        orig = cd._debugger
        cd._debugger = None
        try:
            first = cd.get_debugger()
            second = cd.get_debugger()
        finally:
            cd._debugger = orig
        self.assertIs(first, second)
        self.assertIsInstance(first, cd.CodeDebugger)


if __name__ == "__main__":
    unittest.main()
