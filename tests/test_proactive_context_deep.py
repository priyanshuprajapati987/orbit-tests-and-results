"""Deep tests for orbit/orbit/core/proactive_context.py (Loop 64/5)."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import proactive_context as pc


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(
            pc, "__file__", str(self.dir / "pkg" / "core" / "proactive_context.py")
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ctx = pc.ProactiveContext()

    def data_path(self):
        return self.dir / "orbit_data" / "smart_memory" / "proactive.json"


class TimeSuggestionTests(Base):
    def slot_for(self, hour):
        fake = mock.MagicMock()
        fake.now.return_value.hour = hour
        fake.fromtimestamp.return_value.hour = hour
        with mock.patch("datetime.datetime", fake):
            return self.ctx._get_time_suggestions()

    def test_each_slot_returns_default(self):
        expected = {
            6: "briefing",
            10: "goals",
            13: "habits",
            15: "ideas",
            18: "mood",
            21: "goals",
            2: "codereview",
        }
        for hour, action in expected.items():
            with self.subTest(hour=hour):
                out = self.slot_for(hour)
                self.assertEqual(out[0]["type"], "time")
                self.assertEqual(out[0]["action"], action)

    def test_personalized_action_used(self):
        self.ctx._recent_actions.append(
            {"action": "deploy", "query": "deploy the app now", "timestamp": 100.0}
        )
        fake = mock.MagicMock()
        fake.now.return_value.hour = 10
        fake.fromtimestamp.return_value.hour = 10
        with mock.patch("datetime.datetime", fake):
            out = self.ctx._get_time_suggestions()
        self.assertEqual(out[0]["action"], "deploy")
        self.assertIn("Continue:", out[0]["text"])

    def test_zero_timestamp_skipped(self):
        self.ctx._recent_actions.append({"action": "x", "query": "q", "timestamp": 0})
        self.assertEqual(self.slot_for(10)[0]["action"], "goals")

    def test_personalized_deduped_by_action(self):
        self.ctx._recent_actions.append({"action": "dep", "query": "a", "timestamp": 1.0})
        self.ctx._recent_actions.append({"action": "dep", "query": "b", "timestamp": 1.0})
        self.ctx._recent_actions.append({"action": "other", "query": "d", "timestamp": 1.0})
        fake = mock.MagicMock()
        fake.now.return_value.hour = 10
        fake.fromtimestamp.return_value.hour = 10
        with mock.patch("datetime.datetime", fake):
            out = self.ctx._get_time_suggestions()
        actions = [s["action"] for s in out]
        self.assertEqual(actions, ["dep", "other"])


class RecordTests(Base):
    def test_record_action_creates_recurring(self):
        self.ctx.record_action("deploy", "deploy the website")
        self.assertEqual(self.ctx._recurring_tasks["deploy website"]["count"], 1)
        self.ctx.record_action("deploy", "deploy the website")
        self.assertEqual(self.ctx._recurring_tasks["deploy website"]["count"], 2)

    def test_record_action_empty_topic_not_tracked(self):
        self.ctx.record_action("x", "the a an")
        self.assertEqual(self.ctx._recurring_tasks, {})
        self.assertEqual(len(self.ctx._recent_actions), 1)

    def test_sequence_clears_after_gap(self):
        self.ctx._current_sequence = ["old"]
        self.ctx._last_action_time = time.time() - 2000
        self.ctx.record_action_sequence("new")
        self.assertEqual(self.ctx._current_sequence, ["new"])

    def test_sequence_trims_to_five(self):
        for i in range(7):
            self.ctx.record_action_sequence(f"a{i}")
        self.assertEqual(len(self.ctx._current_sequence), 5)

    def test_sequences_trim_to_thirty(self):
        self.ctx._current_sequence = ["a", "b"]
        self.ctx._last_action_time = time.time()
        self.ctx._action_sequences = [["x", "y"]] * 50
        self.ctx.record_action_sequence("c")
        self.assertEqual(len(self.ctx._action_sequences), 30)


class PatternTests(Base):
    def test_detect_requires_five_sequences(self):
        self.ctx._action_sequences = [["a", "b"]] * 4
        self.assertEqual(self.ctx.detect_patterns(), [])

    def test_detect_finds_frequent_pairs(self):
        self.ctx._action_sequences = [["a", "b"]] * 10
        patterns = self.ctx.detect_patterns()
        self.assertTrue(patterns)
        self.assertEqual(patterns[0]["after"], "a")
        self.assertEqual(patterns[0]["suggest"], "b")
        self.assertEqual(patterns[0]["confidence"], 1.0)

    def test_learn_pattern_new_then_repeat(self):
        self.ctx.learn_pattern("deploy server", "deploy")
        self.assertEqual(len(self.ctx._user_patterns), 1)
        p = self.ctx._user_patterns[0]
        self.assertEqual(p.confidence, 0.4)
        self.ctx.learn_pattern("deploy server now", "deploy")
        self.assertEqual(p.occurrences, 2)
        self.assertAlmostEqual(p.confidence, 0.45)

    def test_learn_pattern_confidence_capped(self):
        self.ctx._user_patterns.append(pc.UserPattern("deploy", "d", 0.94, 1))
        self.ctx.learn_pattern("deploy", "d")
        self.assertEqual(self.ctx._user_patterns[0].confidence, 0.95)

    def test_pattern_suggestions_match(self):
        self.ctx._user_patterns.append(pc.UserPattern("deploy server", "deploy", 0.9, 3))
        out = self.ctx._get_pattern_suggestions("deploy server now")
        self.assertEqual(out[0]["action"], "deploy")
        self.assertIn("seen 3x", out[0]["reason"])

    def test_pattern_suggestions_low_confidence_ignored(self):
        self.ctx._user_patterns.append(pc.UserPattern("deploy server", "deploy", 0.5, 3))
        self.assertEqual(self.ctx._get_pattern_suggestions("deploy server"), [])

    def test_recurring_suggestions(self):
        self.ctx._recurring_tasks = {
            "deploy": {"count": 4, "action": "deploy", "last_seen": 0}
        }
        out = self.ctx._get_recurring_suggestions()
        self.assertEqual(out[0]["text"], "Recurring: deploy")
        self.assertIn("Done 4 times", out[0]["reason"])

    def test_recurring_suggestions_below_threshold(self):
        self.ctx._recurring_tasks = {"x": {"count": 2, "action": "a", "last_seen": 0}}
        self.assertEqual(self.ctx._get_recurring_suggestions(), [])


class ContextSuggestionTests(Base):
    def test_empty_history(self):
        self.assertEqual(self.ctx._get_context_suggestions([]), [])

    def test_keywords_detected(self):
        out = self.ctx._get_context_suggestions(
            [{"content": "there was an error and I need to save and search"}]
        )
        actions = [s["action"] for s in out]
        self.assertEqual(len(out), 2)
        self.assertTrue(set(actions).issubset({"debug", "memorystore", "knowledge"}))

    def test_only_last_five_messages(self):
        history = [{"content": "error"}] * 6 + [{"content": "nothing"}] * 5
        self.assertEqual(self.ctx._get_context_suggestions(history), [])


class TopicExtractTests(Base):
    def test_filters_stopwords(self):
        self.assertEqual(self.ctx._extract_simple_topic("I want to deploy the app"), "want deploy")

    def test_only_stopwords_returns_empty(self):
        self.assertEqual(self.ctx._extract_simple_topic("a an the is to"), "")

    def test_default_time_suggestions_empty(self):
        self.assertEqual(self.ctx._default_time_suggestions(), [])


class GetSuggestionsTests(Base):
    def test_returns_time_suggestions(self):
        fake = mock.MagicMock()
        fake.now.return_value.hour = 10
        fake.fromtimestamp.return_value.hour = 10
        with mock.patch("datetime.datetime", fake):
            out = self.ctx.get_suggestions()
        self.assertTrue(out)
        self.assertLessEqual(len(out), 5)
        self.assertEqual(out[0]["type"], "time")

    def test_includes_pattern_and_context(self):
        self.ctx._action_sequences = [["a", "b"]] * 10
        out = self.ctx.get_suggestions(history=[{"content": "search error"}])
        types = {s.get("type") for s in out}
        self.assertIn("pattern", types)
        self.assertIn("time", types)
        non_pattern = [s for s in out if s.get("type") != "pattern"]
        self.assertTrue(non_pattern)
        self.assertTrue(all("action" in s for s in non_pattern))

    def test_deduplicates_by_action(self):
        fake = mock.MagicMock()
        fake.now.return_value.hour = 10
        fake.fromtimestamp.return_value.hour = 10
        self.ctx._recurring_tasks = {
            "goals": {"count": 5, "action": "goals", "last_seen": 0}
        }
        with mock.patch("datetime.datetime", fake):
            out = self.ctx.get_suggestions()
        actions = [s["action"] for s in out]
        self.assertEqual(actions.count("goals"), 1)


class PersistenceTests(Base):
    def test_save_writes_file(self):
        self.ctx.record_action("deploy", "deploy site")
        path = self.data_path()
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("recurring", data)

    def test_save_failure_logged(self):
        with mock.patch.object(pc.json, "dumps", side_effect=RuntimeError("x")):
            self.ctx.record_action("a", "deploy site")

    def test_load_existing_data(self):
        path = self.data_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "patterns": [{"pattern": "deploy", "action": "d", "confidence": 0.7, "occurrences": 2}],
                    "recurring": {"deploy": {"count": 3, "action": "d", "last_seen": 0}},
                    "action_sequences": [["a", "b"]],
                }
            ),
            encoding="utf-8",
        )
        ctx = pc.ProactiveContext()
        self.assertEqual(len(ctx._user_patterns), 1)
        self.assertEqual(ctx._recurring_tasks["deploy"]["count"], 3)
        self.assertEqual(ctx._action_sequences, [["a", "b"]])

    def test_load_corrupt_ignored(self):
        path = self.data_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{bad", encoding="utf-8")
        ctx = pc.ProactiveContext()
        self.assertEqual(ctx._user_patterns, [])


class StatsAndSingletonTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(
            pc, "__file__", str(self.dir / "pkg" / "core" / "proactive_context.py")
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_get_stats(self):
        ctx = pc.ProactiveContext()
        ctx._user_patterns.append(pc.UserPattern("p", "a"))
        ctx._recurring_tasks["t"] = {"count": 1}
        ctx.record_action_sequence("a")
        ctx.record_action_sequence("b")
        stats = ctx.get_stats()
        self.assertEqual(stats["patterns_learned"], 1)
        self.assertEqual(stats["recurring_tasks"], 1)
        self.assertGreaterEqual(stats["action_sequences"], 1)

    def test_singleton(self):
        saved = pc._proactive
        pc._proactive = None
        self.addCleanup(setattr, pc, "_proactive", saved)
        sentinel = object()
        with mock.patch.object(pc, "ProactiveContext", return_value=sentinel):
            self.assertIs(pc.get_proactive_context(), sentinel)
            self.assertIs(pc.get_proactive_context(), sentinel)


if __name__ == "__main__":
    unittest.main()
