"""Deep tests for orbit/orbit/core/smart_router.py (Loop 66/1)."""

import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import smart_router as sr


def reset_module():
    sr._TRAINING_FILE = None
    sr._training_data = {}
    sr._last_training_save = 0.0
    sr._router = None


class RouteResultTests(unittest.TestCase):
    def test_empty(self):
        r = sr.RouteResult()
        self.assertIsNone(r.best_agent())
        self.assertIsNone(r.best_feature())
        d = r.to_dict()
        self.assertEqual(d["agents"], [])
        self.assertEqual(d["features"], [])
        self.assertIsNone(d["best_agent"])

    def test_populated(self):
        r = sr.RouteResult(
            agents=[sr.AgentMatch("TAS", 0.9, "m")],
            features=[sr.FeatureMatch("Dash", "dashboard", 0.7, "f")],
            intent="computer",
            confidence=0.9,
            is_tool_command=True,
            routing="direct_agent",
            negated=True,
        )
        self.assertEqual(r.best_agent(), "TAS")
        self.assertEqual(r.best_feature(), "dashboard")
        d = r.to_dict()
        self.assertEqual(d["agents"][0]["label"], "TAS")
        self.assertEqual(d["features"][0]["command"], "dashboard")
        self.assertTrue(d["negated"])


class NegationTests(unittest.TestCase):
    def test_single_word(self):
        self.assertTrue(sr._has_negation("never open the file", 6))

    def test_two_word(self):
        # "do not" only matches via the two-word branch on the first token
        self.assertTrue(sr._has_negation("do not open", 7))

    def test_none(self):
        self.assertFalse(sr._has_negation("please open the file", 7))

    def test_empty(self):
        self.assertFalse(sr._has_negation("", 0))


class TrainingFileTests(unittest.TestCase):
    def setUp(self):
        reset_module()

    def tearDown(self):
        reset_module()

    def test_training_path_cached(self):
        fake = Path("C:/x/train.json")
        with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=Path("C:/x")):
            first = sr._training_path()
            second = sr._training_path()
        self.assertEqual(first.name, "smart_router_training.json")
        self.assertIs(first, second)

    def test_load_training_success(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            p = Path(tmp.name) / "t.json"
            p.write_text(json.dumps({"TAS": {"open": 0.5}}), encoding="utf-8")
            with mock.patch.object(sr, "_training_path", return_value=p):
                sr._load_training()
            self.assertEqual(sr._training_data["TAS"]["open"], 0.5)
        finally:
            tmp.cleanup()

    def test_load_training_missing(self):
        with mock.patch.object(sr, "_training_path", return_value=Path("NUL/none.json")):
            sr._load_training()
        self.assertEqual(sr._training_data, {})

    def test_load_training_bad_json(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            p = Path(tmp.name) / "bad.json"
            p.write_text("{not json", encoding="utf-8")
            with mock.patch.object(sr, "_training_path", return_value=p):
                sr._load_training()
            self.assertEqual(sr._training_data, {})
        finally:
            tmp.cleanup()

    def test_load_training_exists_exception(self):
        fake = mock.MagicMock()
        fake.exists.side_effect = RuntimeError("x")
        with mock.patch.object(sr, "_training_path", return_value=fake):
            sr._load_training()
        self.assertEqual(sr._training_data, {})

    def test_save_training_debounce(self):
        sr._last_training_save = time.time()
        with mock.patch.object(sr, "_training_path") as tp:
            sr._save_training(force=False)
        tp.assert_not_called()

    def test_save_training_force(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            p = Path(tmp.name) / "t.json"
            sr._training_data = {"TAS": {"open": 0.5}}
            with mock.patch.object(sr, "_training_path", return_value=p):
                sr._save_training(force=True)
            self.assertTrue(p.exists())
            self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["TAS"]["open"], 0.5)
        finally:
            tmp.cleanup()

    def test_save_training_exception(self):
        with mock.patch.object(sr, "_training_path", side_effect=RuntimeError("x")), mock.patch.object(
            sr.logger, "exception"
        ) as err:
            sr._save_training(force=True)
        err.assert_called_once()

    def test_record_feedback_correct_and_incorrect(self):
        with mock.patch.object(sr, "_save_training") as save:
            sr.record_routing_feedback("TAS", "open the file", True)
            sr.record_routing_feedback("TAS", "open the file", False)
        self.assertAlmostEqual(sr._training_data["TAS"]["open"], -0.05)
        self.assertAlmostEqual(sr._training_data["TAS"]["the"], -0.05)
        self.assertAlmostEqual(sr._training_data["TAS"]["file"], -0.05)
        self.assertEqual(save.call_count, 2)

    def test_record_feedback_short_words_skipped(self):
        with mock.patch.object(sr, "_save_training"):
            sr.record_routing_feedback("COD", "a b xy", True)
        self.assertEqual(sr._training_data["COD"], {})


class TopicMemoryTests(unittest.TestCase):
    def setUp(self):
        reset_module()
        self.router = sr.SmartRouter()

    def tearDown(self):
        reset_module()

    def test_push_topic_trims(self):
        for i in range(12):
            self.router._push_topic("A", "intent")
        self.assertEqual(len(self.router._recent_topics), 10)
        self.assertEqual(len(self.router._recent_intents), 10)

    def test_is_followup(self):
        self.assertTrue(self.router._is_followup("and then?"))
        self.assertTrue(self.router._is_followup("aur batao"))
        self.assertFalse(self.router._is_followup("open chrome"))

    def test_has_pronoun(self):
        self.assertTrue(self.router._has_pronoun("it works"))
        self.assertFalse(self.router._has_pronoun("open chrome"))

    def test_topic_boost_no_agents(self):
        result = sr.RouteResult()
        self.router._topic_boost(result)
        self.assertEqual(result.agents, [])

    def test_topic_boost_match(self):
        self.router._recent_topics = ["TAS"]
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        self.router._topic_boost(result)
        self.assertAlmostEqual(result.agents[0].score, 0.65)
        self.assertIn("+topic_followup", result.agents[0].reason)

    def test_topic_boost_caps_at_one(self):
        self.router._recent_topics = ["TAS"]
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.95, "m")])
        self.router._topic_boost(result)
        self.assertEqual(result.agents[0].score, 1.0)

    def test_topic_boost_no_match(self):
        self.router._recent_topics = ["COD"]
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        self.router._topic_boost(result)
        self.assertEqual(result.agents[0].score, 0.5)


class LearnedPrefTests(unittest.TestCase):
    def setUp(self):
        reset_module()
        self.router = sr.SmartRouter()

    def tearDown(self):
        reset_module()

    def _mem(self, topic="t", worst=None, best=None):
        mem = mock.MagicMock()
        mem._extract_topic.return_value = topic
        mem.get_worst_agent_for_topic.return_value = worst
        mem.get_best_agent_for_topic.return_value = best
        return mem

    def test_no_agents(self):
        result = sr.RouteResult()
        self.router._learned_pref_boost(result, "q")
        self.assertEqual(result.agents, [])

    def test_no_topic(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", return_value=self._mem(topic="")
        ):
            self.router._learned_pref_boost(result, "q")
        self.assertEqual(result.agents[0].score, 0.5)

    def test_worst_penalized(self):
        result = sr.RouteResult(
            agents=[sr.AgentMatch("TAS", 0.8, "m"), sr.AgentMatch("COD", 0.5, "m")]
        )
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(worst="TAS", best=None),
        ):
            self.router._learned_pref_boost(result, "q")
        self.assertAlmostEqual(result.agents[0].score, 0.5)
        self.assertIn("-low_success", result.agents[0].reason)

    def test_preferred_boosted_and_moved_to_top(self):
        result = sr.RouteResult(
            agents=[sr.AgentMatch("TAS", 0.8, "m"), sr.AgentMatch("COD", 0.5, "m")]
        )
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(worst=None, best="COD"),
        ):
            self.router._learned_pref_boost(result, "q")
        self.assertEqual(result.agents[0].label, "COD")
        self.assertAlmostEqual(result.agents[0].score, 0.7)
        self.assertIn("+learned_pref", result.agents[0].reason)

    def test_preferred_already_top(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.8, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(worst=None, best="TAS"),
        ):
            self.router._learned_pref_boost(result, "q")
        self.assertAlmostEqual(result.agents[0].score, 1.0)
        self.assertEqual(len(result.agents), 1)

    def test_preferred_appended(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.8, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(worst=None, best="COD"),
        ):
            self.router._learned_pref_boost(result, "q")
        self.assertEqual([a.label for a in result.agents], ["TAS", "COD"])
        self.assertEqual(result.agents[-1].score, 0.4)

    def test_exception_swallowed(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.8, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", side_effect=RuntimeError("x")
        ):
            self.router._learned_pref_boost(result, "q")
        self.assertEqual(result.agents[0].score, 0.8)


class ConfidenceBoostTests(unittest.TestCase):
    def setUp(self):
        reset_module()
        self.router = sr.SmartRouter()

    def tearDown(self):
        reset_module()

    def _mem(self, topic="t", rate=0.5):
        mem = mock.MagicMock()
        mem._extract_topic.return_value = topic
        mem.get_agent_success_rate.return_value = rate
        return mem

    def test_no_agents(self):
        self.router._agent_confidence_boost(sr.RouteResult(), "q")

    def test_no_topic(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", return_value=self._mem(topic="")
        ):
            self.router._agent_confidence_boost(result, "q")
        self.assertEqual(result.agents[0].score, 0.5)

    def test_boost_high_rate(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(rate=0.9),
        ):
            self.router._agent_confidence_boost(result, "q")
        self.assertAlmostEqual(result.agents[0].score, 0.62)
        self.assertIn("+conf", result.agents[0].reason)

    def test_penalty_low_rate(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.9, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(rate=0.1),
        ):
            self.router._agent_confidence_boost(result, "q")
        self.assertAlmostEqual(result.agents[0].score, 0.74)
        self.assertIn("-conf", result.agents[0].reason)

    def test_mid_rate_unchanged(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory",
            return_value=self._mem(rate=0.5),
        ):
            self.router._agent_confidence_boost(result, "q")
        self.assertEqual(result.agents[0].score, 0.5)

    def test_exception_swallowed(self):
        result = sr.RouteResult(agents=[sr.AgentMatch("TAS", 0.5, "m")])
        with mock.patch(
            "orbit.orbit.core.smart_memory.get_smart_memory", side_effect=RuntimeError("x")
        ):
            self.router._agent_confidence_boost(result, "q")
        self.assertEqual(result.agents[0].score, 0.5)


class ScoringTests(unittest.TestCase):
    def setUp(self):
        reset_module()
        self.router = sr.SmartRouter()

    def tearDown(self):
        reset_module()

    def test_expand_query(self):
        out = self.router._expand_query("build app")
        self.assertIn("compile", out)
        self.assertIn("app", out)

    def test_score_agents_basic(self):
        scores = self.router._score_agents("open the file")
        self.assertEqual(scores[0][0], "TAS")
        self.assertGreater(scores[0][1], 0.3)
        self.assertIn("open", scores[0][2])

    def test_score_agents_negated(self):
        scores = self.router._score_agents("do not open the file")
        tas = [s for s in scores if s[0] == "TAS"][0]
        self.assertIn("negated", tas[2])

    def test_score_agents_multiword_negated(self):
        scores = self.router._score_agents("do not read file")
        tas = [s for s in scores if s[0] == "TAS"][0]
        self.assertIn("negated", tas[2])

    def test_score_agents_training_boost(self):
        base = self.router._score_agents("open")[0][1]
        sr._training_data = {"TAS": {"open": 2.0}}
        boosted = self.router._score_agents("open")[0][1]
        self.assertGreater(boosted, base)

    def test_score_agents_word_match_reason(self):
        sr._training_data = {"TAS": {"zebra": 2.0}}
        scores = self.router._score_agents("zebra")
        tas = [s for s in scores if s[0] == "TAS"][0]
        self.assertEqual(tas[2], "word_match")

    def test_score_agents_empty(self):
        self.assertEqual(self.router._score_agents(""), [])

    def test_score_agents_returns_top_three(self):
        scores = self.router._score_agents(
            "open write code search email schedule security memory research"
        )
        self.assertLessEqual(len(scores), 3)

    def test_score_features(self):
        scores = self.router._score_features("open the dashboard")
        self.assertEqual(scores[0][1], "dashboard")
        self.assertGreater(scores[0][2], 0.3)

    def test_score_features_title_strips_overkill(self):
        scores = self.router._score_features("smart browser")
        self.assertEqual(scores[0][0], "Smartbrowser")

    def test_score_features_empty(self):
        self.assertEqual(self.router._score_features("zzz"), [])

    def test_classify_intents(self):
        cases = {
            "open the folder": "computer",
            "google search this": "websearch",
            "latest news": "news",
            "remember this": "memory",
            "security scan": "security",
            "send an email": "email",
            "schedule a meeting": "calendar",
            "debug this code": "code",
            "write a blog article": "writing",
            "investigate this topic": "research",
            "hello there": "chat",
        }
        for text, intent in cases.items():
            self.assertEqual(self.router._classify_intent(text), intent, text)

    def test_classify_default_chat(self):
        self.assertEqual(self.router._classify_intent("zzzz"), "chat")


class RouteTests(unittest.TestCase):
    def setUp(self):
        reset_module()
        self.router = sr.SmartRouter()

    def tearDown(self):
        reset_module()

    def test_empty_text(self):
        result = self.router.route("   ")
        self.assertEqual(result.agents, [])
        self.assertEqual(self.router.get_stats()["routes"], 1)

    def test_tool_pattern_open(self):
        result = self.router.route("open notepad")
        self.assertTrue(result.is_tool_command)
        self.assertEqual(result.agents[0].label, "TAS")
        self.assertEqual(result.agents[0].score, 1.0)
        self.assertEqual(result.agents[0].reason, "tool_pattern")
        self.assertEqual(result.intent, "computer")
        self.assertEqual(result.routing, "direct_agent")

    def test_tool_pattern_screenshot(self):
        result = self.router.route("take a screenshot")
        self.assertEqual(result.agents[0].label, "SCR")
        self.assertEqual(result.intent, "screenshot")

    def test_tool_pattern_clipboard(self):
        result = self.router.route("show clipboard")
        self.assertEqual(result.agents[0].label, "TAS")
        self.assertEqual(result.intent, "computer")

    def test_tool_pattern_code(self):
        result = self.router.route("write a python function")
        self.assertEqual(result.agents[0].label, "COD")
        self.assertEqual(result.intent, "code")

    def test_tool_pattern_system_info(self):
        result = self.router.route("tell me the system information")
        self.assertEqual(result.agents[0].label, "TAS")
        self.assertEqual(result.intent, "computer")

    def test_tool_pattern_email(self):
        result = self.router.route("send an email to bob")
        self.assertEqual(result.agents[0].label, "WRI")
        self.assertEqual(result.intent, "email")

    def test_tool_pattern_calendar(self):
        result = self.router.route("schedule a meeting tomorrow")
        self.assertEqual(result.agents[0].label, "MTG")
        self.assertEqual(result.intent, "calendar")

    def test_tool_pattern_ip(self):
        result = self.router.route("what is my ip")
        self.assertEqual(result.agents[0].label, "TAS")
        self.assertEqual(result.intent, "computer")

    def test_history_context_boost(self):
        calls = [
            [("TAS", 0.5, "m")],
            [("TAS", 0.2, "m")],
            [("TAS", 0.2, "m")],
        ]
        with mock.patch.object(self.router, "_score_agents", side_effect=calls), mock.patch.object(
            self.router, "_learned_pref_boost"
        ), mock.patch.object(self.router, "_agent_confidence_boost"), mock.patch.object(
            self.router, "_score_features", return_value=[]
        ), mock.patch.object(
            self.router, "_classify_intent", return_value="chat"
        ):
            result = self.router.route("qwerty", history=["qwer", "qwert"])
        self.assertAlmostEqual(result.agents[0].score, 0.6)
        self.assertIn("+context", result.agents[0].reason)

    def test_topic_boost_integrated(self):
        self.router._recent_topics = ["TAS"]
        with mock.patch.object(
            self.router, "_score_agents", return_value=[("TAS", 0.5, "m")]
        ), mock.patch.object(self.router, "_learned_pref_boost"), mock.patch.object(
            self.router, "_agent_confidence_boost"
        ), mock.patch.object(
            self.router, "_score_features", return_value=[]
        ), mock.patch.object(
            self.router, "_classify_intent", return_value="chat"
        ):
            result = self.router.route("anything")
        self.assertIn("+topic_followup", result.agents[0].reason)

    def test_learned_pref_hook_called(self):
        with mock.patch.object(
            self.router, "_score_agents", return_value=[("TAS", 0.5, "m")]
        ), mock.patch.object(self.router, "_learned_pref_boost") as lp, mock.patch.object(
            self.router, "_agent_confidence_boost"
        ), mock.patch.object(
            self.router, "_score_features", return_value=[]
        ), mock.patch.object(
            self.router, "_classify_intent", return_value="chat"
        ):
            self.router.route("anything")
        lp.assert_called_once()

    def test_confidence_boost_hook_called(self):
        with mock.patch.object(
            self.router, "_score_agents", return_value=[("TAS", 0.5, "m")]
        ), mock.patch.object(self.router, "_learned_pref_boost"), mock.patch.object(
            self.router, "_agent_confidence_boost"
        ) as cb, mock.patch.object(
            self.router, "_score_features", return_value=[]
        ), mock.patch.object(
            self.router, "_classify_intent", return_value="chat"
        ):
            self.router.route("anything")
        cb.assert_called_once()

    def test_routing_thresholds(self):
        # score > 0.3 so agent is appended; routing is decided by score thresholds
        for score, expected in [(0.8, "direct_agent"), (0.5, "agent_with_llm"), (0.31, "llm_only")]:
            with mock.patch.object(
                self.router, "_score_agents", return_value=[("TAS", score, "m")]
            ), mock.patch.object(self.router, "_learned_pref_boost"), mock.patch.object(
                self.router, "_agent_confidence_boost"
            ), mock.patch.object(self.router, "_topic_boost"), mock.patch.object(
                self.router, "_score_features", return_value=[]
            ), mock.patch.object(self.router, "_classify_intent", return_value="chat"):
                result = self.router.route("qwerty")
            self.assertEqual(result.routing, expected, score)

    def test_negated_flag_from_reason(self):
        with mock.patch.object(
            self.router, "_score_agents", return_value=[("TAS", 0.9, "negated: m")]
        ), mock.patch.object(self.router, "_learned_pref_boost"), mock.patch.object(
            self.router, "_agent_confidence_boost"
        ), mock.patch.object(
            self.router, "_score_features", return_value=[]
        ), mock.patch.object(
            self.router, "_classify_intent", return_value="chat"
        ):
            result = self.router.route("qwerty")
        self.assertTrue(result.negated)

    def test_features_counted(self):
        result = self.router.route("open the dashboard")
        self.assertTrue(result.features)
        self.assertGreaterEqual(self.router.get_stats()["feature_hits"], 1)

    def test_intent_fallback(self):
        # No tool pattern, no agent/feature scores: step 4 must classify intent.
        result = self.router.route("zzzz qwerty")
        self.assertEqual(result.intent, "chat")
        self.assertEqual(result.routing, "llm_only")

    def test_intent_classified_when_no_tool_match(self):
        # RouteResult defaults intent to 'chat' (truthy), so step 4 is normally skipped.
        # Force an empty intent to exercise the fallback classification branch.
        real_rr = sr.RouteResult

        def rr_empty_intent():
            r = real_rr()
            r.intent = ""
            return r

        with mock.patch.object(sr, "TOOL_PATTERNS", []), mock.patch.object(
            sr, "RouteResult", side_effect=rr_empty_intent
        ), mock.patch.object(self.router, "_score_agents", return_value=[]), mock.patch.object(
            self.router, "_score_features", return_value=[]
        ), mock.patch.object(
            self.router, "_classify_intent", return_value="custom_intent"
        ) as ci:
            result = self.router.route("open notepad")
        ci.assert_called_once_with("open notepad")
        self.assertEqual(result.intent, "custom_intent")

    def test_stats_accumulate(self):
        self.router.route("open notepad")
        self.router.route("open the dashboard")
        stats = self.router.get_stats()
        self.assertEqual(stats["routes"], 2)
        self.assertGreaterEqual(stats["agent_hits"], 1)

    def test_stats_returned_as_copy(self):
        stats = self.router.get_stats()
        stats["routes"] = 999
        self.assertNotEqual(self.router.get_stats()["routes"], 999)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        reset_module()

    def tearDown(self):
        reset_module()

    def test_get_smart_router_singleton(self):
        sentinel = object()
        with mock.patch.object(sr, "SmartRouter", return_value=sentinel) as cls:
            a = sr.get_smart_router()
            b = sr.get_smart_router()
        self.assertIs(a, sentinel)
        self.assertIs(b, sentinel)
        cls.assert_called_once()

    def test_auto_route(self):
        fake = mock.MagicMock()
        fake.route.return_value = "RESULT"
        with mock.patch.object(sr, "get_smart_router", return_value=fake):
            self.assertEqual(sr.auto_route("hello"), "RESULT")
        fake.route.assert_called_once_with("hello")


if __name__ == "__main__":
    unittest.main()
