"""Deep tests for orbit/orbit/core/smart_memory.py (Loop 66/2)."""

import json
import time
import unittest
from pathlib import Path
from unittest import mock
import tempfile

from orbit.orbit.core import smart_memory as sm


class SmartMemoryDeepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        self.patcher = mock.patch.object(sm, "_get_data_dir", return_value=self.data_dir)
        self.patcher.start()
        sm._memory = None

    def tearDown(self):
        self.patcher.stop()
        sm._memory = None
        self.tmp.cleanup()

    def _mem(self):
        return sm.SmartMemory()

    def test_set_preference_new_same_and_different(self):
        m = self._mem()
        m.set_preference("tone", "short", confidence=0.6)
        self.assertEqual(m._preferences["tone"].evidence, 1)
        self.assertAlmostEqual(m._preferences["tone"].confidence, 0.6)
        # same value boosts confidence and evidence
        m.set_preference("tone", "short", confidence=0.6)
        self.assertEqual(m._preferences["tone"].evidence, 2)
        self.assertAlmostEqual(m._preferences["tone"].confidence, 0.7)
        # different value lowers confidence and resets evidence
        m.set_preference("tone", "detailed", confidence=0.7)
        self.assertEqual(m._preferences["tone"].value, "detailed")
        self.assertEqual(m._preferences["tone"].evidence, 1)
        self.assertAlmostEqual(m._preferences["tone"].confidence, 0.5)

    def test_get_preference_missing_and_low_confidence(self):
        m = self._mem()
        self.assertIsNone(m.get_preference("missing"))
        m._preferences["x"] = sm.UserPreference(key="x", value="v", confidence=0.2)
        self.assertIsNone(m.get_preference("x"))
        m._preferences["x"].confidence = 0.9
        self.assertEqual(m.get_preference("x"), "v")

    def test_learn_preference_trims_query_lengths_and_failure_penalty(self):
        m = self._mem()
        # prefill >100 lengths to trigger trim
        m._query_lengths = list(range(101))
        # topic from "python debug issue" => "python debug issue" (3 meaningful words)
        m._preferences["agent_for_python debug issue"] = sm.UserPreference(
            key="agent_for_python debug issue", value="COD", confidence=0.8, evidence=1, last_updated=0
        )
        with mock.patch.object(m, "set_preference") as sp, mock.patch.object(m, "infer_expertise") as ie:
            # 3 words => response_style "concise" also calls set_preference
            m.learn_preference("python debug issue", "COD", success=False)
        # response_style was set, but topic success-preference was NOT set
        self.assertTrue(any(c.args == ("response_style", "concise") for c in sp.call_args_list))
        self.assertFalse(any(str(c.args[0]).startswith("agent_for_") for c in sp.call_args_list))
        ie.assert_called_once()
        self.assertEqual(len(m._query_lengths), 50)
        pref = m._preferences["agent_for_python debug issue"]
        self.assertAlmostEqual(pref.confidence, 0.65)
        self.assertEqual(pref.evidence, 2)
        self.assertGreater(pref.last_updated, 0)

    def test_learn_preference_success_and_response_style(self):
        m = self._mem()
        with mock.patch.object(m, "set_preference") as sp:
            m.learn_preference("python code", "COD", success=True)
        # topic preference + no style pref (2 words is <=3 => concise)
        keys = [c.args[0] for c in sp.call_args_list]
        self.assertIn("agent_for_python code", keys)
        self.assertIn("response_style", keys)
        # detailed branch
        with mock.patch.object(m, "set_preference") as sp2:
            m.learn_preference("please explain in detail " + "word " * 20, "RES", success=True)
        self.assertTrue(any(c.args == ("response_style", "detailed") for c in sp2.call_args_list))

    def test_record_agent_usage_success_fail_and_trim(self):
        m = self._mem()
        m._query_lengths = list(range(101))
        m.record_agent_usage("COD", "python debug", success=True, latency_ms=100)
        # after first call: 101 + 1 = 102, trimmed to last 50
        self.assertEqual(len(m._query_lengths), 50)
        m._query_lengths = list(range(101))  # force trim path on second call too
        m.record_agent_usage("COD", "python debug", success=False, latency_ms=300)
        key = "COD:python debug"
        p = m._agent_patterns[key]
        self.assertEqual(p.success_count, 1)
        self.assertEqual(p.fail_count, 1)
        self.assertAlmostEqual(p.avg_latency_ms, 200.0)
        self.assertIn(m._get_time_slot(), m._time_patterns)
        self.assertEqual(len(m._query_lengths), 50)

    def test_get_best_and_worst_agent_for_topic(self):
        m = self._mem()
        # not enough samples
        m._agent_patterns["A:python debug"] = sm.AgentPattern("A", "python debug", success_count=1, fail_count=1)
        self.assertIsNone(m.get_best_agent_for_topic("python debug"))
        self.assertIsNone(m.get_worst_agent_for_topic("python debug"))
        # enough samples
        m._agent_patterns["B:python debug"] = sm.AgentPattern("B", "python debug", success_count=9, fail_count=1)
        m._agent_patterns["C:python debug"] = sm.AgentPattern("C", "python debug", success_count=1, fail_count=9)
        self.assertEqual(m.get_best_agent_for_topic("python debug"), "B")
        self.assertEqual(m.get_worst_agent_for_topic("python debug"), "C")
        # long topic truncation: both query and stored pattern truncated to 50
        long_topic = "python debug " + ("x" * 80)
        truncated = long_topic[:50]
        m._agent_patterns["D:" + truncated] = sm.AgentPattern("D", truncated, success_count=10, fail_count=0)
        m._agent_patterns["E:" + truncated] = sm.AgentPattern("E", truncated, success_count=0, fail_count=10)
        self.assertEqual(m.get_best_agent_for_topic(long_topic), "D")
        self.assertEqual(m.get_worst_agent_for_topic(long_topic), "E")
        # worst but not bad enough (make E not-bad so C becomes candidate but >=0.4)
        m._agent_patterns["E:" + truncated].success_count = 5
        m._agent_patterns["E:" + truncated].fail_count = 5
        m._agent_patterns["C:python debug"].success_count = 5
        m._agent_patterns["C:python debug"].fail_count = 5
        self.assertIsNone(m.get_worst_agent_for_topic("python debug"))

    def test_get_agent_success_rate(self):
        m = self._mem()
        m._agent_patterns["A:python"] = sm.AgentPattern("A", "python", success_count=3, fail_count=1)
        m._agent_patterns["A:java"] = sm.AgentPattern("A", "java", success_count=1, fail_count=1)
        m._agent_patterns["B:python"] = sm.AgentPattern("B", "python", success_count=1, fail_count=0)
        self.assertAlmostEqual(m.get_agent_success_rate("A"), 0.625)
        self.assertAlmostEqual(m.get_agent_success_rate("A", "python"), 0.75)
        self.assertEqual(m.get_agent_success_rate("Z"), 0.5)

    def test_get_agent_performance_stats(self):
        m = self._mem()
        m._agent_patterns["A:python"] = sm.AgentPattern("A", "python", success_count=8, fail_count=2)
        m._agent_patterns["A:java"] = sm.AgentPattern("A", "java", success_count=1, fail_count=5)
        m._agent_patterns["B:rust"] = sm.AgentPattern("B", "rust", success_count=1, fail_count=0)  # total <3 excluded from topic rates
        stats = m.get_agent_performance_stats()
        self.assertEqual(stats["A"]["total_calls"], 16)
        self.assertAlmostEqual(stats["A"]["success_rate"], 9 / 16)
        self.assertEqual(stats["A"]["best_topic"], "python")
        self.assertEqual(stats["A"]["worst_topic"], "java")
        self.assertEqual(stats["B"]["worst_topic"], "")

    def test_get_preferred_topic(self):
        m = self._mem()
        self.assertIsNone(m.get_preferred_topic())
        m._topic_frequency = {"general": 10, "hello": 9, "python": 2, "rust": 5}
        self.assertEqual(m.get_preferred_topic(), "rust")
        m._topic_frequency = {"general": 10}
        self.assertIsNone(m.get_preferred_topic())

    def test_get_time_based_agent(self):
        m = self._mem()
        self.assertIsNone(m.get_time_based_agent())
        slot = m._get_time_slot()
        m._time_patterns[slot] = {"COD": 2, "RES": 5}
        self.assertEqual(m.get_time_based_agent(), "RES")

    def test_record_and_get_correction(self):
        m = self._mem()
        for i in range(105):
            m.record_correction(f"python q{i}", "A", "B")
        self.assertEqual(len(m._corrections), 100)
        # matching topic: extract_topic("python q1") -> "python" which appears in "python q104"
        self.assertEqual(m.get_correction_pattern("python q1"), "B")
        # no match
        self.assertIsNone(m.get_correction_pattern("zzzz zzz zzzz"))

    def test_build_personalization_context(self):
        m = self._mem()
        self.assertIsNone(m.build_personalization_context("python"))
        # preferences
        m._preferences["agent_for_query_abc"] = sm.UserPreference("agent_for_query_abc", "X", confidence=0.9)
        m._preferences["style"] = sm.UserPreference("style", "concise", confidence=0.8)
        m._preferences["low"] = sm.UserPreference("low", "x", confidence=0.1)
        # corrections/frequent topics/agent rates/time
        m.record_correction("python fix", "A", "COD")
        m._topic_frequency = {"python": 5, "rust": 4, "go": 3}
        # patterns must contain the extracted topic ("python fix") as substring? No - reverse:
        # get_best/worst checks if topic.lower() in pattern.task_pattern.lower().
        # So make task_pattern contain "python fix".
        m._agent_patterns["COD:python fix"] = sm.AgentPattern("COD", "python fix", success_count=9, fail_count=1)
        m._agent_patterns["BAD:python fix"] = sm.AgentPattern("BAD", "python fix", success_count=1, fail_count=9)
        slot = m._get_time_slot()
        m._time_patterns[slot] = {"COD": 3}
        ctx = m.build_personalization_context("python fix")
        self.assertIn("[User memory]", ctx)
        self.assertIn("User preference (style): concise", ctx)
        self.assertNotIn("agent_for_query_abc", ctx)
        self.assertIn("corrected to: COD", ctx)
        self.assertIn("Recent topics:", ctx)
        self.assertIn("Best agent for 'python fix': COD", ctx)
        self.assertIn("Avoid agent for 'python fix': BAD", ctx)
        self.assertIn("Usually used at this time: COD", ctx)

    def test_record_topic_and_frequent_topics(self):
        m = self._mem()
        m.record_topic("python async bug")
        m.record_topic("python async bug")
        m.record_topic("rust ownership")
        self.assertEqual(m._topic_frequency["python async bug"], 2)
        top = m.get_frequent_topics(1)
        self.assertEqual(top[0][0], "python async bug")
        # empty/stopword-only topic
        m.record_topic("the and")
        self.assertNotIn("", m._topic_frequency)

    def test_extract_topic(self):
        m = self._mem()
        self.assertEqual(m._extract_topic("tell me about python async await"), "python async await"[:len("python async await")])
        # only stop words/short -> fallback slice
        out = m._extract_topic("a an to")
        self.assertEqual(out, "a an to"[:30])

    def test_infer_expertise(self):
        m = self._mem()
        self.assertEqual(m.infer_expertise(), "intermediate")
        m._query_lengths = [1, 1, 1, 1, 1]
        self.assertEqual(m.infer_expertise(), "beginner")
        m._query_lengths = [30] * 10
        self.assertEqual(m.infer_expertise(), "expert")
        m._query_lengths = [10] * 10
        self.assertEqual(m.infer_expertise(), "intermediate")

    def test_get_time_slot(self):
        m = self._mem()
        fake_dt = mock.MagicMock()
        with mock.patch("datetime.datetime") as dt:
            dt.now.return_value.hour = 7
            self.assertEqual(m._get_time_slot(), "morning")
            dt.now.return_value.hour = 13
            self.assertEqual(m._get_time_slot(), "afternoon")
            dt.now.return_value.hour = 19
            self.assertEqual(m._get_time_slot(), "evening")
            dt.now.return_value.hour = 23
            self.assertEqual(m._get_time_slot(), "night")

    def test_decay_confidence(self):
        m = self._mem()
        now = time.time()
        m._preferences["fresh"] = sm.UserPreference("fresh", "v", confidence=0.9, last_updated=now)
        m._preferences["old"] = sm.UserPreference("old", "v", confidence=0.9, last_updated=now - 3 * 86400)
        m._preferences["zero"] = sm.UserPreference("zero", "v", confidence=0.5, last_updated=0)
        m._preferences["dead"] = sm.UserPreference("dead", "v", confidence=0.09, last_updated=now - 8 * 86400)
        with mock.patch.object(sm.time, "time", return_value=now):
            m.decay_confidence(decay_rate=0.02)
        self.assertAlmostEqual(m._preferences["fresh"].confidence, 0.9)
        self.assertLess(m._preferences["old"].confidence, 0.9)
        self.assertAlmostEqual(m._preferences["zero"].confidence, 0.5)
        self.assertNotIn("dead", m._preferences)

    def test_save_and_load_round_trip(self):
        m = self._mem()
        m._preferences["p"] = sm.UserPreference("p", "v", confidence=0.7, evidence=2, last_updated=123.0)
        m._corrections.append(sm.Correction("q", "A", "B", timestamp=1.0))
        m._topic_frequency["python"] = 3
        m._time_patterns["morning"]["COD"] = 2
        m._query_lengths = [1, 2, 3]
        m._agent_patterns["COD:python"] = sm.AgentPattern("COD", "python", success_count=2, fail_count=1, avg_latency_ms=12.5)
        m._expertise_level = "expert"
        m._save()
        self.assertTrue((self.data_dir / "memory.json").exists())

        m2 = self._mem()
        self.assertEqual(m2._preferences["p"].value, "v")
        self.assertEqual(m2._corrections[0].correct_agent, "B")
        self.assertEqual(m2._topic_frequency["python"], 3)
        self.assertEqual(m2._time_patterns["morning"]["COD"], 2)
        self.assertEqual(m2._query_lengths, [1, 2, 3])
        self.assertEqual(m2._expertise_level, "expert")

    def test_save_exception_logs(self):
        m = self._mem()
        with mock.patch.object(sm, "atomic_write_text", side_effect=RuntimeError("boom")), mock.patch.object(
            sm.logger, "error"
        ) as err:
            m._save()
        err.assert_called_once()

    def test_load_missing_and_bad_json(self):
        m = self._mem()
        # missing file is fine
        m._load()
        self.assertEqual(m._preferences, {})
        # bad json triggers swallow
        (self.data_dir / "memory.json").write_text("{bad", encoding="utf-8")
        m._load()
        self.assertEqual(m._preferences, {})

    def test_load_existing_data_with_decay(self):
        now = time.time()
        data = {
            "preferences": {"old": {"value": "v", "confidence": 0.9, "evidence": 1, "last_updated": now - 3 * 86400}},
            "corrections": [{"query": "q", "wrong": "A", "correct": "B", "ts": 1}],
            "topics": {"python": 2},
            "time_patterns": {"night": {"COD": 1}},
            "query_lengths": [1, 2],
            "expertise_level": "expert",
        }
        (self.data_dir / "memory.json").write_text(json.dumps(data), encoding="utf-8")
        with mock.patch.object(sm.time, "time", return_value=now):
            m = self._mem()
        self.assertIn("old", m._preferences)
        self.assertLess(m._preferences["old"].confidence, 0.9)
        self.assertEqual(m._corrections[0].wrong_agent, "A")
        self.assertEqual(m._topic_frequency["python"], 2)
        self.assertEqual(m._time_patterns["night"]["COD"], 1)
        self.assertEqual(m._expertise_level, "expert")

    def test_get_stats(self):
        m = self._mem()
        m._preferences["p"] = sm.UserPreference("p", "v")
        m._corrections.append(sm.Correction("q", "A", "B"))
        m._topic_frequency["python"] = 2
        m._agent_patterns["A:python"] = sm.AgentPattern("A", "python")
        m._query_lengths = [1, 2, 3]
        m._expertise_level = "beginner"
        stats = m.get_stats()
        self.assertEqual(stats["preferences"], 1)
        self.assertEqual(stats["corrections"], 1)
        self.assertEqual(stats["topics_tracked"], 1)
        self.assertEqual(stats["agent_patterns"], 1)
        self.assertEqual(stats["expertise_level"], "beginner")
        self.assertEqual(stats["query_samples"], 3)
        self.assertEqual(stats["top_topics"][0][0], "python")

    def test_get_data_dir(self):
        # _get_data_dir is patched in setUp; call the real function.
        self.patcher.stop()
        try:
            with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=Path("C:/x")):
                self.assertEqual(sm._get_data_dir(), Path("C:/x/smart_memory"))
        finally:
            self.patcher.start()

    def test_build_personalization_context_caps_at_eight(self):
        m = self._mem()
        for i in range(9):
            m._preferences[f"k{i}"] = sm.UserPreference(f"k{i}", f"v{i}", confidence=0.9)
        ctx = m.build_personalization_context("python")
        assert ctx is not None
        # first 8 included, 9th excluded due to count>=8 break
        for i in range(8):
            self.assertIn(f"User preference (k{i}): v{i}", ctx)
        self.assertNotIn("User preference (k8): v8", ctx)

    def test_singleton_get_smart_memory(self):
        sentinel = object()
        with mock.patch.object(sm, "SmartMemory", return_value=sentinel) as cls:
            a = sm.get_smart_memory()
            b = sm.get_smart_memory()
        self.assertIs(a, sentinel)
        self.assertIs(b, sentinel)
        cls.assert_called_once()


if __name__ == "__main__":
    unittest.main()
