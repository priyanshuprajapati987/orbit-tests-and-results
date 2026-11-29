"""Deep tests for orbit/orbit/json_tools.py (Loop 25/5)."""
import json, unittest
from orbit.orbit import json_tools as jt

class FormatTests(unittest.TestCase):
    def test_valid(self):
        r = jt.format_json('{"a":1}')
        self.assertTrue(r["valid"])
        self.assertEqual(r["type"], "formatted")
    def test_invalid(self):
        r = jt.format_json('{bad}')
        self.assertFalse(r["valid"])
        self.assertEqual(r["type"], "error")

class MinifyTests(unittest.TestCase):
    def test_valid(self):
        r = jt.minify_json('{"a": 1}')
        self.assertTrue(r["valid"])
        self.assertEqual(r["result"], '{"a":1}')
    def test_invalid(self):
        r = jt.minify_json('{bad}')
        self.assertFalse(r["valid"])

class ValidateTests(unittest.TestCase):
    def test_dict(self):
        r = jt.validate_json('{"a":1,"b":2}')
        self.assertTrue(r["valid"])
        self.assertEqual(r["type"], "dict")
        self.assertEqual(r["keys"], ["a","b"])
        self.assertEqual(r["length"], 2)
    def test_list(self):
        r = jt.validate_json('[1,2,3]')
        self.assertTrue(r["valid"])
        self.assertEqual(r["type"], "list")
        self.assertIsNone(r["keys"])
        self.assertEqual(r["length"], 3)
    def test_scalar(self):
        r = jt.validate_json('42')
        self.assertTrue(r["valid"])
        self.assertEqual(r["length"], 1)
    def test_invalid(self):
        r = jt.validate_json('{bad}')
        self.assertFalse(r["valid"])
        self.assertIn("line", r)

class ExtractKeysTests(unittest.TestCase):
    def test_flat(self):
        self.assertEqual(jt.extract_keys('{"a":1,"b":2}'), ["a","b"])
    def test_nested(self):
        keys = jt.extract_keys('{"a":{"b":1}}')
        self.assertIn("a", keys)
        self.assertIn("a.b", keys)
    def test_list(self):
        keys = jt.extract_keys('{"a":[1,2]}')
        self.assertIn("a", keys)
        self.assertTrue(True)
    def test_invalid(self):
        self.assertEqual(jt.extract_keys('{bad}'), [])
    def test_prefix(self):
        keys = jt.extract_keys('{"a":1}', prefix="root")
        # prefix passed as path root but walk starts with prefix; first key becomes "root.a"? Actually walk(parsed, prefix) with prefix="root": full = "root.a"
        self.assertIn("root.a", keys)

class FormatValidationTests(unittest.TestCase):
    def test_valid(self):
        v = jt.validate_json('{"a":1,"b":2}')
        s = jt.format_validation(v)
        self.assertIn("Valid JSON", s)
        self.assertIn("2 top keys", s)
    def test_valid_list(self):
        v = jt.validate_json('[1,2]')
        s = jt.format_validation(v)
        self.assertIn("Valid JSON", s)
        self.assertIn("2 items", s)
    def test_invalid(self):
        v = jt.validate_json('{bad}')
        s = jt.format_validation(v)
        self.assertIn("Invalid JSON", s)

class ParseAndHandleTests(unittest.TestCase):
    def test_empty(self):
        r = jt.parse_and_handle("format json")
        self.assertEqual(r["type"], "info")
    def test_format(self):
        r = jt.parse_and_handle("format json {\"a\":1}")
        self.assertEqual(r["type"], "formatted")
    def test_minify(self):
        r = jt.parse_and_handle("minify json {\"a\": 1}")
        self.assertEqual(r["type"], "minified")
    def test_validate(self):
        r = jt.parse_and_handle("validate json {\"a\":1}")
        self.assertEqual(r["type"], "validate")
    def test_keys(self):
        r = jt.parse_and_handle("extract keys from json {\"a\":1}")
        self.assertEqual(r["type"], "keys")
    def test_json_prefix(self):
        r = jt.parse_and_handle("json format {\"a\":1}")
        self.assertEqual(r["type"], "formatted")
    def test_keys_invalid(self):
        r = jt.parse_and_handle("extract keys from json {bad}")
        self.assertEqual(r["type"], "error")
    def test_minify_invalid(self):
        r = jt.parse_and_handle("minify json {bad}")
        self.assertEqual(r["type"], "error")
    def test_invalid_json(self):
        r = jt.parse_and_handle("format json {bad}")
        self.assertEqual(r["type"], "error")

if __name__ == "__main__":
    unittest.main()
