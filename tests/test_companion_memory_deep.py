"""Deep tests for orbit/orbit/core/companion_memory.py (Loop 36/3)."""
import json, os, tempfile, time, unittest
from unittest import mock
from orbit.orbit.core import companion_memory as cm

class Tests(unittest.TestCase):
    def _tmp(self):
        return os.path.join(tempfile.mkdtemp(), "cm.json")

    def test_load_missing(self):
        m = cm.CompanionMemory(store_path=self._tmp())
        self.assertEqual(m.timeline(), [])

    def test_load_existing(self):
        p = self._tmp()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump([{"ts": 1.0, "kind": "moment", "text": "hi"}], f)
        m = cm.CompanionMemory(store_path=p)
        self.assertEqual(len(m.timeline()), 1)

    def test_load_corrupt(self):
        p = self._tmp()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("{bad")
        m = cm.CompanionMemory(store_path=p)
        self.assertEqual(m.timeline(), [])

    def test_load_non_list(self):
        p = self._tmp()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump({"a": 1}, f)
        m = cm.CompanionMemory(store_path=p)
        self.assertEqual(m.timeline(), [])

    def test_add_event(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        ev = m.add_event("hello", "moment")
        self.assertEqual(ev["text"], "hello")
        self.assertEqual(ev["kind"], "moment")
        self.assertIn("ts", ev)
        self.assertEqual(len(m.timeline()), 1)

    def test_add_event_empty(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        self.assertEqual(m.add_event(""), {})
        self.assertEqual(m.add_event("   "), {})
        self.assertEqual(m.timeline(), [])

    def test_timeline_n(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        for i in range(5):
            m.add_event(f"e{i}")
        self.assertEqual(len(m.timeline(2)), 2)

    def test_summarize_empty(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        self.assertEqual(m.summarize(), "No companion memories yet.")

    def test_summarize(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        m.add_event("hi", "moment")
        s = m.summarize()
        self.assertIn("Recent life thread:", s)
        self.assertIn("(moment) hi", s)

    def test_reset(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        m.add_event("hi")
        m.reset()
        self.assertEqual(m.timeline(), [])

    def test_save_failure(self):
        p = self._tmp()
        m = cm.CompanionMemory(store_path=p)
        with mock.patch("builtins.open", side_effect=OSError("boom")):
            m._save()
        # no crash

    def test_singleton(self):
        cm._store = None
        a = cm.get_companion_memory(); b = cm.get_companion_memory()
        self.assertIs(a, b)
        cm._store = None

if __name__ == "__main__":
    unittest.main()
