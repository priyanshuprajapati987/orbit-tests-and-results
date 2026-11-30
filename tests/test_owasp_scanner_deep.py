"""Deep tests for orbit/orbit/core/owasp_scanner.py (Loop 31/3)."""
import unittest
from orbit.orbit.core import owasp_scanner as os_

class Tests(unittest.TestCase):
    def setUp(self): self.s = os_.OWASPSecurityScanner()
    def test_clean(self):
        self.assertEqual(self.s.scan("x = 1"), [])
        self.assertEqual(self.s.score("x = 1"), 1.0)
    def test_eval(self):
        r = self.s.scan("eval('1+1')")
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["line"], 1)
    def test_multiple(self):
        code = "eval('x')\nexec('y')\nos.system('ls')\npassword = 'secret'"
        r = self.s.scan(code)
        self.assertGreaterEqual(len(r), 4)
    def test_score(self):
        code = "eval('x')\neval('y')"
        self.assertEqual(self.s.score(code), 0.8)
    def test_score_floor(self):
        code = "\n".join(["eval('x')"] * 15)
        self.assertEqual(self.s.score(code), 0.0)
    def test_singleton(self):
        os_._scanner = None
        a = os_.get_owasp_scanner(); b = os_.get_owasp_scanner()
        self.assertIs(a, b)
        os_._scanner = None

if __name__ == "__main__":
    unittest.main()
