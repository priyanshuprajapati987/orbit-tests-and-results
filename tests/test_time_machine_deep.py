"""Deep tests for orbit/orbit/core/time_machine.py (Loop 36/1)."""
import json, os, tempfile, time, unittest
from unittest import mock
from orbit.orbit.core import time_machine as tm

class Tests(unittest.TestCase):
    def _tmp(self):
        return os.path.join(tempfile.mkdtemp(), "tm.json")

    def test_load_missing(self):
        t = tm.TimeMachine(store_path=self._tmp())
        self.assertEqual(t.log(), [])

    def test_load_existing(self):
        p = self._tmp()
        import os as _os
        _os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump([{"ts": 1.0, "user": "u", "orbit": "o"}], f)
        t = tm.TimeMachine(store_path=p)
        self.assertEqual(len(t.log()), 1)

    def test_load_corrupt(self):
        p = self._tmp()
        import os as _os
        _os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("{bad")
        t = tm.TimeMachine(store_path=p)
        self.assertEqual(t.log(), [])

    def test_load_non_list(self):
        p = self._tmp()
        import os as _os
        _os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump({"a": 1}, f)
        t = tm.TimeMachine(store_path=p)
        self.assertEqual(t.log(), [])

    def test_record(self):
        p = self._tmp()
        t = tm.TimeMachine(store_path=p)
        t.record("hi", "hello")
        logs = t.log()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["user"], "hi")
        self.assertEqual(logs[0]["orbit"], "hello")

    def test_log_n(self):
        p = self._tmp()
        t = tm.TimeMachine(store_path=p)
        for i in range(5):
            t.record(f"u{i}", f"o{i}")
        self.assertEqual(len(t.log(2)), 2)
        self.assertEqual(t.log(2)[0]["user"], "u3")

    def test_restore(self):
        p = self._tmp()
        t = tm.TimeMachine(store_path=p)
        t.record("hi", "hello")
        snap = t.restore(0)
        self.assertEqual(snap["user"], "hi")
        self.assertIsNone(t.restore(5))
        self.assertIsNone(t.restore(-1))

    def test_reset(self):
        p = self._tmp()
        t = tm.TimeMachine(store_path=p)
        t.record("hi", "hello")
        t.reset()
        self.assertEqual(t.log(), [])

    def test_cap_500(self):
        p = self._tmp()
        t = tm.TimeMachine(store_path=p)
        for i in range(510):
            t.record(f"u{i}", f"o{i}")
        self.assertEqual(len(t.log(1000)), 500)

    def test_save_failure(self):
        p = self._tmp()
        t = tm.TimeMachine(store_path=p)
        with mock.patch('builtins.open', side_effect=OSError('boom')):
            t._save()
        # no crash

    def test_singleton(self):
        tm._store = None
        a = tm.get_time_machine(); b = tm.get_time_machine()
        self.assertIs(a, b)
        tm._store = None

if __name__ == "__main__":
    unittest.main()
