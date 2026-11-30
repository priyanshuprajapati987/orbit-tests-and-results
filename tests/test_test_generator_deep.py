"""Deep tests for orbit/orbit/core/test_generator.py (Loop 30/5)."""
import unittest
from orbit.orbit.core import test_generator as tg

class Tests(unittest.TestCase):
    def setUp(self): self.g = tg.TestGenerator()
    def test_syntax_error(self):
        self.assertTrue(self.g.generate("def foo(", "m").startswith("# Syntax error:"))
    def test_function(self):
        src = "def add(a, b):\n    return a + b\n"
        r = self.g.generate(src, "mymod")
        self.assertIn("def test_add():", r)
        self.assertIn("mymod.add()", r)
    def test_class(self):
        src = "class Foo:\n    pass\n"
        r = self.g.generate(src, "mymod")
        self.assertIn("class TestFoo:", r)
        self.assertIn("obj = mymod.Foo()", r)
    def test_empty(self):
        r = self.g.generate("", "m")
        self.assertIn("import pytest", r)
    def test_singleton(self):
        tg._gen = None
        a = tg.get_test_generator(); b = tg.get_test_generator()
        self.assertIs(a, b)
        tg._gen = None

if __name__ == "__main__":
    unittest.main()
