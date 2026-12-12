"""Deep tests for orbit/orbit/core/response_evaluator.py (Loop 80/4)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import response_evaluator as re_mod


class HelperTests(unittest.TestCase):
    def test_tokenize(self):
        self.assertEqual(re_mod._tokenize("Hello, World!"), {"hello", "world"})

    def test_sentence_split(self):
        self.assertEqual(re_mod._sentence_split("One. Two! Three?"), ["One", "Two", "Three"])


class EvaluatorBase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "evals.json"
        self.ev = re_mod.ResponseEvaluator(storage_file=str(self.storage))
        self.addCleanup(mock.patch.stopall)


class LoadSaveTests(EvaluatorBase):
    def test_missing_file(self):
        self.assertEqual(self.ev.get_stats(), {"total": 0, "avg_score": 0})

    def test_roundtrip(self):
        self.ev.evaluate("query", "response text here", agent_id="A")
        self.ev.flush()
        reloaded = re_mod.ResponseEvaluator(storage_file=str(self.storage))
        self.assertEqual(len(reloaded.get_recent()), 1)
        self.assertEqual(reloaded.get_recent()[0]["agent"], "A")

    def test_corrupt_file_warns(self):
        self.storage.write_text("{bad", encoding="utf-8")
        with mock.patch.object(re_mod.logger, "warning") as warn:
            ev = re_mod.ResponseEvaluator(storage_file=str(self.storage))
        warn.assert_called_once()
        self.assertEqual(ev.get_recent(), [])

    def test_save_failure_warns(self):
        with mock.patch.object(re_mod.json, "dumps", side_effect=ValueError("bad")), \
                mock.patch.object(re_mod.logger, "warning") as warn:
            self.ev.flush()
        warn.assert_called_once()


class ScoringTests(EvaluatorBase):
    def test_relevance_no_query_tokens(self):
        self.assertEqual(self.ev._score_relevance("what is the", "x"), 0.5)

    def test_relevance_overlap(self):
        self.assertGreater(self.ev._score_relevance("quantum physics", "quantum physics rocks"), 0.0)

    def test_faithfulness_no_context(self):
        self.assertEqual(self.ev._score_faithfulness("x", ""), 0.8)

    def test_faithfulness_empty_response(self):
        self.assertEqual(self.ev._score_faithfulness("", "context"), 0.0)

    def test_faithfulness_ratio(self):
        score = self.ev._score_faithfulness("alpha beta", "alpha beta gamma")
        self.assertGreater(score, 0.0)
        self.assertLessEqual(score, 1.0)

    def test_faithfulness_clamped(self):
        self.assertEqual(self.ev._score_faithfulness("alpha", "alpha"), 1.0)

    def test_coherence_empty(self):
        self.assertEqual(self.ev._score_coherence(""), 0.3)

    def test_coherence_single_sentence(self):
        self.assertEqual(self.ev._score_coherence("one sentence"), 0.5)

    def test_coherence_multi_sentence(self):
        text = "alpha beta gamma. beta gamma delta. gamma delta epsilon."
        score = self.ev._score_coherence(text)
        self.assertGreater(score, 0.5)

    def test_coherence_length_bonus(self):
        text = " ".join(["word"] * 30)
        self.assertAlmostEqual(self.ev._score_coherence(text), 0.6)


class HallucinationTests(EvaluatorBase):
    def test_unsupported_claims_flagged(self):
        flags = self.ev._detect_hallucinations("q", "Unrelated claim one. Another unrelated claim two.", "context")
        self.assertTrue(any("potential_hallucination" in f for f in flags))

    def test_supported_claims_not_flagged(self):
        flags = self.ev._detect_hallucinations("q", "context words here.", "context words here")
        self.assertFalse(any("potential_hallucination" in f for f in flags))

    def test_verbose_flagged(self):
        flags = self.ev._detect_hallucinations("q", " ".join(["word"] * 301), "")
        self.assertIn("verbose_response", flags)

    def test_insufficient_flagged(self):
        flags = self.ev._detect_hallucinations("one two three four five six", "short", "")
        self.assertIn("insufficient_response", flags)

    def test_uncertain_flagged(self):
        flags = self.ev._detect_hallucinations("q", "I don't know this one", "")
        self.assertIn("uncertain_response", flags)

    def test_repetitive_flagged(self):
        flags = self.ev._detect_hallucinations("q", "same " * 12, "")
        self.assertIn("repetitive_content", flags)

    def test_clean_response(self):
        self.assertEqual(self.ev._detect_hallucinations("q", "A clear and distinct answer here.", ""), [])


class EvaluateTests(EvaluatorBase):
    def test_scores_and_fields(self):
        ev = self.ev.evaluate("what is quantum physics", "Quantum physics explains matter.", agent_id="A")
        self.assertTrue(ev.eval_id)
        self.assertEqual(ev.agent_id, "A")
        self.assertEqual(set(ev.scores), {"relevance", "faithfulness", "coherence"})
        self.assertGreater(ev.overall_score, 0.0)

    def test_no_agent_id(self):
        ev = self.ev.evaluate("q", "an answer")
        self.assertEqual(ev.agent_id, "")
        self.assertEqual(self.ev.get_agent_stats("nobody"),
                         {"agent_id": "nobody", "evaluations": 0})

    def test_trim_rebuilds_agent_index(self):
        self.ev.MAX_RESULTS = 2
        for i in range(3):
            self.ev.evaluate(f"q{i}", f"answer number {i}", agent_id=f"agent{i}")
        stats = self.ev.get_stats()
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["agents_evaluated"], 2)
        self.assertEqual(self.ev.get_agent_stats("agent0"), {"agent_id": "agent0", "evaluations": 0})

    def test_save_every_n(self):
        self.ev.SAVE_EVERY = 2
        self.ev.evaluate("q1", "a1")
        self.assertFalse(self.storage.exists())
        self.ev.evaluate("q2", "a2")
        self.assertTrue(self.storage.exists())


class ReportTests(EvaluatorBase):
    def setUp(self):
        super().setUp()
        self.ev.evaluate("what is quantum theory", "Quantum theory explains nature well.", agent_id="A")
        self.ev.evaluate("q2", "short", agent_id="A")
        self.ev.evaluate("q3", "another answer that is longer and fine")

    def test_get_agent_stats(self):
        stats = self.ev.get_agent_stats("A")
        self.assertEqual(stats["evaluations"], 2)
        self.assertIn("avg_scores", stats)
        self.assertIn("avg_overall", stats)

    def test_get_agent_stats_flags(self):
        self.ev.evaluate("one two three four five six", "short", agent_id="B")
        stats = self.ev.get_agent_stats("B")
        self.assertEqual(stats["flag_counts"].get("insufficient_response"), 1)

    def test_get_recent(self):
        recent = self.ev.get_recent(limit=2)
        self.assertEqual(len(recent), 2)
        self.assertIn("query", recent[0])
        self.assertIn("score", recent[0])

    def test_get_lowest(self):
        lowest = self.ev.get_lowest(limit=2)
        self.assertEqual(len(lowest), 2)
        self.assertLessEqual(lowest[0]["score"], lowest[1]["score"])

    def test_get_stats(self):
        self.ev.evaluate("one two three four five six", "short")
        stats = self.ev.get_stats()
        self.assertEqual(stats["total"], 4)
        self.assertIn("avg_scores", stats)
        self.assertEqual(stats["flag_counts"].get("insufficient_response"), 1)
        self.assertEqual(stats["agents_evaluated"], 1)

    def test_query_truncated_in_reports(self):
        self.ev.evaluate("x" * 200, "answer")
        self.assertLessEqual(len(self.ev.get_recent(100)[-1]["query"]), 80)


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        storage = Path(tempfile.mkdtemp()) / "e.json"
        with mock.patch.object(re_mod, "_evaluator", None):
            first = re_mod.get_response_evaluator(storage_file=str(storage))
            second = re_mod.get_response_evaluator(storage_file=str(storage))
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
