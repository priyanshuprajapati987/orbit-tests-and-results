"""Deep tests for orbit/orbit/core/request_guard.py list-item errors (Loop 54/4)."""
import unittest

from orbit.orbit.core import request_guard as rg


class ListItemErrorTests(unittest.TestCase):
    def setUp(self):
        self.g = rg.RequestGuard(max_body_bytes=100)

    def test_list_item_error_after_valid_item(self):
        # First item is fine, second is too long -> the per-item `return err`
        # (line 73) fires instead of the list-length short circuit.
        obj = ["ok", "a" * (rg.MAX_STRING_LENGTH + 1)]
        self.assertIn("too long", self.g.validate_json_depth(obj))

    def test_list_item_nested_error(self):
        obj = [1, {"deep": "b" * (rg.MAX_STRING_LENGTH + 1)}]
        self.assertIn("too long", self.g.validate_json_depth(obj))

    def test_list_of_dicts_ok(self):
        self.assertIsNone(self.g.validate_json_depth([{"a": 1}, ["b", 2]]))

    def test_dict_item_error_after_valid_item(self):
        obj = {"a": 1, "b": "c" * (rg.MAX_STRING_LENGTH + 1)}
        self.assertIn("too long", self.g.validate_json_depth(obj))

    def test_list_nesting_depth_propagates(self):
        obj = [1]
        for _ in range(12):
            obj = [obj]
        self.assertIn("nesting too deep", self.g.validate_json_depth(obj))


if __name__ == "__main__":
    unittest.main()
