"""Deep tests for orbit/orbit/core/code_refactorer.py (Loop 30/4)."""
import unittest
from orbit.orbit.core import code_refactorer as cr

class Tests(unittest.TestCase):
    def setUp(self): self.r = cr.CodeRefactorer()
    def test_syntax_error(self):
        r = self.r.suggest("def foo(")
        self.assertEqual(r, [{"type": "error", "msg": r[0]["msg"]}])
        self.assertEqual(r[0]["type"], "error")
    def test_long_function(self):
        code = "def f():\n" + "    pass\n" * 55
        r = self.r.suggest(code)
        self.assertTrue(any(s["type"] == "long_function" for s in r))
    def test_too_many_params(self):
        code = "def f(a, b, c, d, e, f, g):\n    pass\n"
        r = self.r.suggest(code)
        self.assertTrue(any(s["type"] == "too_many_params" for s in r))
    def test_line_too_long(self):
        code = "x = " + "a" * 130 + "\n"
        r = self.r.suggest(code)
        self.assertTrue(any(s["type"] == "line_too_long" for s in r))
    def test_empty(self):
        self.assertEqual(self.r.suggest(""), [])
    def test_singleton(self):
        cr._refactorer = None
        a = cr.get_code_refactorer(); b = cr.get_code_refactorer()
        self.assertIs(a, b)
        cr._refactorer = None

if __name__ == "__main__":
    unittest.main()
