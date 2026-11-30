"""Deep tests for orbit/orbit/core/macro_learner.py (Loop 35/1)."""
import json, os, tempfile, unittest
from unittest import mock
from pathlib import Path
from orbit.orbit.core import macro_learner as ml

class Tests(unittest.TestCase):
    def _tmp(self):
        d = tempfile.mkdtemp()
        return os.path.join(d, "macros.json")

    def test_load_missing(self):
        m = ml.MacroLearner(store_path=self._tmp())
        self.assertEqual(m.list_macros(), [])

    def test_load_existing(self):
        p = self._tmp()
        Path(p).write_text(json.dumps({"m1": [{"action": "open"}]}), encoding="utf-8")
        m = ml.MacroLearner(store_path=p)
        self.assertEqual(m.list_macros(), ["m1"])

    def test_load_corrupt(self):
        p = self._tmp()
        Path(p).write_text("{bad", encoding="utf-8")
        m = ml.MacroLearner(store_path=p)
        self.assertEqual(m.list_macros(), [])

    def test_load_non_dict(self):
        p = self._tmp()
        Path(p).write_text(json.dumps([1, 2]), encoding="utf-8")
        m = ml.MacroLearner(store_path=p)
        self.assertEqual(m.list_macros(), [])

    def test_record(self):
        p = self._tmp()
        m = ml.MacroLearner(store_path=p)
        r = m.record("m1", [{"action": "open"}, {"action": "run"}])
        self.assertEqual(r, {"ok": True, "name": "m1", "steps": 2})
        self.assertTrue(os.path.exists(p))
        self.assertEqual(m.list_macros(), ["m1"])

    def test_record_default_name(self):
        p = self._tmp()
        m = ml.MacroLearner(store_path=p)
        r = m.record("", [{"action": "open"}])
        self.assertEqual(r["name"], "macro_0")

    def test_replay_missing(self):
        m = ml.MacroLearner(store_path=self._tmp())
        r = m.replay_plan("nope")
        self.assertEqual(r, {"ok": False, "error": "no such macro"})

    def test_replay_plan(self):
        p = self._tmp()
        m = ml.MacroLearner(store_path=p)
        m.record("m1", [{"action": "open"}, {"action": "run"}, {"action": "delete"}])
        r = m.replay_plan("m1")
        self.assertTrue(r["ok"])
        self.assertEqual(r["name"], "m1")
        self.assertEqual(len(r["plan"]), 3)
        self.assertEqual(r["risky_steps"], 2)

    def test_reset(self):
        p = self._tmp()
        m = ml.MacroLearner(store_path=p)
        m.record("m1", [{"action": "open"}])
        m.reset()
        self.assertEqual(m.list_macros(), [])
        # persisted
        m2 = ml.MacroLearner(store_path=p)
        self.assertEqual(m2.list_macros(), [])

    def test_save_failure(self):
        p = self._tmp()
        m = ml.MacroLearner(store_path=p)
        with mock.patch("builtins.open", side_effect=OSError("boom")), mock.patch.object(ml, "logger") as lg:
            m._save()
        lg.debug.assert_called()

    def test_singleton(self):
        ml._store = None
        a = ml.get_macro_learner(); b = ml.get_macro_learner()
        self.assertIs(a, b)
        ml._store = None

if __name__ == "__main__":
    unittest.main()
