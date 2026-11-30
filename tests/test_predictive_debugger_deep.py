"""Deep tests for orbit/orbit/core/predictive_debugger.py (Loop 33/4)."""
import unittest
from orbit.orbit.core import predictive_debugger as pd

class Tests(unittest.TestCase):
    def setUp(self): self.d = pd.PredictiveDebugger()
    def test_syntax_error(self):
        r = self.d.analyze("def foo(")
        self.assertEqual(r[0]["type"], "syntax")
        self.assertEqual(r[0]["severity"], "high")
    def test_eval(self):
        r = self.d.analyze("eval('x')")
        self.assertTrue(any(i["type"] == "security" for i in r))
    def test_exec(self):
        r = self.d.analyze("exec('x')")
        self.assertTrue(any(i["type"] == "security" for i in r))
    def test_wildcard(self):
        r = self.d.analyze("from os import *")
        self.assertTrue(any(i["type"] == "style" for i in r))
    def test_bare_except(self):
        r = self.d.analyze("try:\n    pass\nexcept:\n    pass")
        self.assertTrue(any(i["type"] == "quality" for i in r))
    def test_todo(self):
        r = self.d.analyze("# TODO: fix")
        self.assertTrue(any(i["type"] == "todo" for i in r))
    def test_too_many_params(self):
        code = "def f(a,b,c,d,e,f,g,h):\n    pass\n"
        r = self.d.analyze(code)
        self.assertTrue(any(i["type"] == "complexity" for i in r))
    def test_clean(self):
        self.assertEqual(self.d.analyze("x = 1"), [])
    def test_score_clean(self):
        self.assertEqual(self.d.score("x = 1"), 1.0)
    def test_score_with_issues(self):
        self.assertLess(self.d.score("eval('x')"), 1.0)
    def test_score_floor(self):
        code = "\n".join(["eval('x')"] * 5)
        self.assertEqual(self.d.score(code), 0.0)  # 5*0.3=1.5 -> max(0, -0.5)=0
    def test_ast_exception(self):
        from unittest import mock
        with mock.patch("ast.walk", side_effect=RuntimeError("boom")):
            r = self.d.analyze("def f():\n    pass\n")
        self.assertTrue(isinstance(r, list))

    def test_singleton(self):
        pd._debugger = None
        a = pd.get_predictive_debugger(); b = pd.get_predictive_debugger()
        self.assertIs(a, b)
        pd._debugger = None

if __name__ == "__main__":
    unittest.main()
