"""Deep tests for orbit/orbit/core/doc_generator.py (Loop 31/1)."""
import unittest
from orbit.orbit.core import doc_generator as dg

class Tests(unittest.TestCase):
    def setUp(self): self.g = dg.DocGenerator()
    def test_syntax_error(self):
        self.assertTrue(self.g.generate("def foo(", "m").startswith("# Error:"))
    def test_function(self):
        src = 'def add(a, b):\n    """Adds."""\n    return a+b\n'
        r = self.g.generate(src, "mymod")
        self.assertIn("## Functions", r)
        self.assertIn("### `add(a, b)`", r)
        self.assertIn("Adds.", r)
    def test_class(self):
        src = 'class Foo:\n    """A class."""\n    pass\n'
        r = self.g.generate(src, "mymod")
        self.assertIn("## Classes", r)
        self.assertIn("### `Foo`", r)
        self.assertIn("A class.", r)
    def test_no_doc(self):
        src = "def f():\n    pass\n"
        r = self.g.generate(src, "m")
        self.assertIn("No description.", r)
    def test_empty(self):
        r = self.g.generate("", "m")
        self.assertIn("# m", r)
    def test_singleton(self):
        dg._gen = None
        a = dg.get_doc_generator(); b = dg.get_doc_generator()
        self.assertIs(a, b)
        dg._gen = None

if __name__ == "__main__":
    unittest.main()
