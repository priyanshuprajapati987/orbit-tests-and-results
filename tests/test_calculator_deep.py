"""Deep tests for orbit/orbit/core/calculator.py (Loop 36/4)."""
import unittest
from orbit.orbit.core import calculator as calc

class Tests(unittest.TestCase):
    def setUp(self): self.c = calc.Calculator()
    def test_empty(self):
        self.assertEqual(self.c.calculate(""), {"error": "empty expression"})
        self.assertEqual(self.c.calculate("   "), {"error": "empty expression"})
    def test_basic(self):
        self.assertEqual(self.c.calculate("2 + 3 * 4"), {"expression": "2 + 3 * 4", "result": 14})
    def test_division(self):
        self.assertEqual(self.c.calculate("10 / 2"), {"expression": "10 / 2", "result": 5.0})
    def test_floor_div(self):
        self.assertEqual(self.c.calculate("10 // 3"), {"expression": "10 // 3", "result": 3})
    def test_mod(self):
        self.assertEqual(self.c.calculate("10 % 3"), {"expression": "10 % 3", "result": 1})
    def test_pow(self):
        self.assertEqual(self.c.calculate("2 ** 3"), {"expression": "2 ** 3", "result": 8})
    def test_unary(self):
        self.assertEqual(self.c.calculate("-5 + 3"), {"expression": "-5 + 3", "result": -2})
        self.assertEqual(self.c.calculate("+5"), {"expression": "+5", "result": 5})
    def test_zero_division(self):
        self.assertEqual(self.c.calculate("1 / 0"), {"error": "division by zero"})
    def test_unsupported_op(self):
        r = self.c.calculate("1 & 2")
        self.assertIn("error", r)
    def test_unsupported_constant(self):
        r = self.c.calculate("'abc'")
        self.assertIn("error", r)
    def test_unsupported_expr(self):
        r = self.c.calculate("x = 5")
        self.assertIn("error", r)
    def test_percentage(self):
        self.assertEqual(self.c.percentage(200, 10), {"value": 200, "percent": 10, "result": 20.0})
    def test_unit_convert_known(self):
        r = self.c.unit_convert(10, "km", "mile")
        self.assertAlmostEqual(r["result"], 6.2137, places=4)
    def test_unit_convert_temp(self):
        r = self.c.unit_convert(0, "c", "f")
        self.assertEqual(r["result"], 32.0)
    def test_unit_convert_unknown(self):
        r = self.c.unit_convert(10, "foo", "bar")
        self.assertIn("error", r)
    def test_expression_node(self):
        import ast
        tree = ast.parse("2 + 3", mode="eval")
        self.assertEqual(self.c._eval(tree), 5)
    def test_unary_unsupported(self):
        r = self.c.calculate("~5")
        self.assertIn("error", r)
    def test_unsupported_expr_name(self):
        r = self.c.calculate("x")
        self.assertIn("error", r)

    def test_singleton(self):
        calc._calc = None
        a = calc.get_calculator(); b = calc.get_calculator()
        self.assertIs(a, b)
        calc._calc = None

if __name__ == "__main__":
    unittest.main()
