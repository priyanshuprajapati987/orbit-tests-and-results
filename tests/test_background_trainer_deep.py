"""Deep tests for orbit/orbit/core/background_trainer.py (Loop 47/4)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import background_trainer as bt


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.ld = self.d / "learning"
        self.ld.mkdir(parents=True, exist_ok=True)
        self.patches = [
            mock.patch.object(bt, "LEARNING_DIR", self.ld),
            mock.patch.object(bt, "DATA_DIR", self.d),
        ]
        for p in self.patches:
            p.start()
        self.t = bt.BackgroundTrainer()

    def tearDown(self):
        for p in self.patches:
            p.stop()


class LoadSaveTests(Base):
    def test_load_missing(self):
        self.assertEqual(self.t._interactions, [])

    def test_load_existing(self):
        (self.ld / "trainer_data.json").write_text(
            json.dumps({"interactions": [{"q": 1}], "corrections": [{"c": 1}], "patterns": {"hi": 2}}),
            encoding="utf-8",
        )
        t2 = bt.BackgroundTrainer()
        self.assertEqual(t2._interactions, [{"q": 1}])
        self.assertEqual(t2._corrections, [{"c": 1}])
        self.assertEqual(t2._patterns, {"hi": 2})

    def test_load_corrupt(self):
        (self.ld / "trainer_data.json").write_text("{bad", encoding="utf-8")
        t2 = bt.BackgroundTrainer()
        self.assertEqual(t2._interactions, [])

    def test_save(self):
        self.t._interactions = [{"a": 1}]
        self.t._corrections = [{"b": 2}]
        self.t._patterns = {"x": 1}
        self.t._save()
        data = json.loads((self.ld / "trainer_data.json").read_text(encoding="utf-8"))
        self.assertEqual(data["patterns"], {"x": 1})

    def test_save_failure_logs(self):
        with mock.patch.object(bt, "LEARNING_DIR", Path("Z:/no/such/dir")), \
                mock.patch.object(bt.logger, "error") as err:
            self.t._save()
        err.assert_called_once()


class RecordTests(Base):
    def test_record_interaction(self):
        self.t.record_interaction("hello world an testing", "resp")
        self.assertEqual(len(self.t._interactions), 1)
        self.assertIn("hello", self.t._patterns)
        self.assertIn("testing", self.t._patterns)
        self.assertNotIn("an", self.t._patterns)

    def test_record_interaction_truncates(self):
        self.t.record_interaction("a" * 500, "b" * 500)
        self.assertEqual(len(self.t._interactions[0]["query"]), 200)
        self.assertEqual(len(self.t._interactions[0]["response"]), 200)

    def test_record_interaction_autosave(self):
        with mock.patch.object(self.t, "_save") as sv:
            for i in range(10):
                self.t.record_interaction(f"query number {i}", "r")
        sv.assert_called_once()

    def test_record_correction(self):
        with mock.patch.object(self.t, "_save") as sv:
            self.t.record_correction("q", "wrong", "right")
        sv.assert_called_once()
        self.assertEqual(self.t._corrections[0]["correct"], "right")


class StatsTests(Base):
    def test_common_queries(self):
        self.t._patterns = {"a": 1, "b": 5, "c": 3}
        self.assertEqual(self.t.get_common_queries(2), ["b", "c"])

    def test_stats(self):
        self.t._patterns = {"a": 1}
        self.t.record_interaction("query here", "r")
        with mock.patch.object(self.t, "_save"):
            self.t.record_correction("q", "w", "c")
        s = self.t.get_learning_stats()
        self.assertEqual(s["total_corrections"], 1)
        self.assertGreaterEqual(s["unique_words"], 1)


class BackgroundTests(Base):
    def test_start_stop(self):
        with mock.patch.object(bt.threading, "Thread") as th:
            self.t.start_background()
            self.t.start_background()
        self.assertTrue(self.t._running)
        th.assert_called_once()
        self.t.stop_background()
        self.assertFalse(self.t._running)

    def test_loop_calls_analyze_once(self):
        self.t._running = True

        def fake_sleep(_):
            self.t._running = False

        with mock.patch.object(bt.time, "sleep", side_effect=fake_sleep), \
                mock.patch.object(self.t, "_analyze_patterns") as an:
            self.t._background_loop()
        an.assert_called_once()

    def test_loop_exception_swallowed(self):
        self.t._running = True

        def fake_sleep(_):
            self.t._running = False
            raise RuntimeError("boom")

        with mock.patch.object(bt.time, "sleep", side_effect=fake_sleep):
            self.t._background_loop()

    def test_analyze_too_few(self):
        with mock.patch.object(self.t, "_save") as sv:
            self.t._analyze_patterns()
        sv.assert_not_called()

    def test_analyze_updates_patterns(self):
        self.t._interactions = [{"query": "python python python"} for _ in range(5)]
        with mock.patch.object(self.t, "_save") as sv:
            self.t._analyze_patterns()
        sv.assert_called_once()
        self.assertGreaterEqual(self.t._patterns["python"], 3)

    def test_singleton(self):
        with mock.patch.object(bt, "_trainer", None):
            a = bt.get_trainer()
            b = bt.get_trainer()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
