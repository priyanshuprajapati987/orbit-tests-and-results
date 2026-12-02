"""Deep tests for orbit/orbit/core/multi_candidate.py (Loop 49/1)."""
import sys
import unittest
from unittest import mock

from orbit.orbit.core import multi_candidate as mc


class ScoringTests(unittest.TestCase):
    def test_tokenize(self):
        self.assertEqual(mc._tokenize("Hello, WORLD! it's fine"), ["hello", "world", "it's", "fine"])

    def test_creativity_empty(self):
        self.assertEqual(mc._creativity_score(""), 0.0)

    def test_creativity_stopwords_only(self):
        self.assertEqual(mc._creativity_score("the and a of to"), 0.0)

    def test_creativity_diverse(self):
        self.assertGreater(mc._creativity_score("alpha beta gamma delta"), 0.9)

    def test_creativity_repetitive(self):
        self.assertLess(mc._creativity_score("alpha alpha alpha alpha"), 0.6)

    def test_relevance_no_prompt_words(self):
        self.assertEqual(mc._relevance_score("the a of", "anything"), 0.5)

    def test_relevance_full(self):
        self.assertEqual(mc._relevance_score("rain cloud storm", "storm rain cloud"), 1.0)

    def test_relevance_partial(self):
        self.assertAlmostEqual(mc._relevance_score("rain cloud storm", "rain only"), 1 / 3, places=4)

    def test_fitness_short(self):
        self.assertEqual(mc._fitness_score("one two"), 0.2)

    def test_fitness_normal(self):
        self.assertEqual(mc._fitness_score(" ".join(["w"] * 10)), 1.0)

    def test_fitness_long(self):
        score = mc._fitness_score(" ".join(["w"] * 240), min_words=5, max_words=120)
        self.assertGreaterEqual(score, 0.3)
        self.assertLess(score, 1.0)

    def test_fitness_extremely_long_floor(self):
        self.assertEqual(mc._fitness_score(" ".join(["w"] * 10000)), 0.3)

    def test_score_candidate(self):
        s = mc.score_candidate("write a poem about rain", "rain falls softly on the roof")
        self.assertEqual(set(s), {"creativity", "relevance", "fitness", "total"})
        self.assertGreater(s["total"], 0)


class GenerateOneTests(unittest.TestCase):
    def test_str_result(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="  nice text  "):
            self.assertEqual(mc._generate_one("p", "sys", None, "elegant"), "nice text")

    def test_dict_response(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value={"response": "r1"}):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "r1")

    def test_dict_content(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value={"content": "c1"}):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "c1")

    def test_other_type(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value=12345):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "12345")

    def test_empty_result(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="   "):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "")

    def test_error_result(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="[Error boom]"):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "")
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", return_value="[All providers down]"):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "")

    def test_exception(self):
        with mock.patch("orbit.orbit.core.llm.legacy_adapter.generate", side_effect=RuntimeError("x")):
            self.assertEqual(mc._generate_one("p", "s", None, "x"), "")


class BestCreativeTests(unittest.TestCase):
    def test_single_candidate(self):
        with mock.patch.object(mc, "_generate_one", return_value="rain falls softly here"):
            text, meta = mc.generate_best_creative("rain", n=1)
        self.assertEqual(text, "rain falls softly here")
        self.assertEqual(meta["n"], 1)
        self.assertEqual(meta["best_idx"], 0)
        self.assertIn("total", meta["scores"][0])

    def test_single_candidate_empty(self):
        with mock.patch.object(mc, "_generate_one", return_value=""):
            text, meta = mc.generate_best_creative("rain", n=0)
        self.assertEqual(text, "")
        self.assertEqual(meta["scores"][0], {"total": 0.0})

    def test_multi_picks_best(self):
        def fake(prompt, system_prompt, model, tag):
            if tag == "elegant":
                return "rain rain rain rain rain"
            return "silver droplets cascade over sleeping city streets tonight"

        with mock.patch.object(mc, "_generate_one", side_effect=fake):
            text, meta = mc.generate_best_creative("write rain poem", n=3)
        self.assertEqual(text, "silver droplets cascade over sleeping city streets tonight")
        self.assertEqual(meta["n"], 3)
        self.assertNotEqual(meta["best_idx"], 0)
        self.assertIn("best_total", meta)
        self.assertEqual(len(meta["scores"]), 3)

    def test_multi_all_empty(self):
        with mock.patch.object(mc, "_generate_one", return_value=""):
            text, meta = mc.generate_best_creative("x", n=2)
        self.assertEqual(text, "")
        self.assertEqual(meta["best_idx"], -1)

    def test_multi_prompt_fallback_on_import_error(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.prompts": None}), \
                mock.patch.object(mc, "_generate_one", return_value="ok text here") as gen:
            mc.generate_best_creative("x", n=2)
        self.assertTrue(gen.call_args[0][1].startswith("Be creative"))

    def test_future_exception_logged(self):
        bad = mock.MagicMock()
        bad.result.side_effect = RuntimeError("future blew up")
        pool = mock.MagicMock()
        pool.__enter__.return_value = pool
        pool.submit.return_value = mock.MagicMock()
        with mock.patch.object(mc, "ThreadPoolExecutor", return_value=pool), \
                mock.patch.object(mc, "as_completed", return_value=[bad]):
            text, meta = mc.generate_best_creative("x", n=2)
        self.assertEqual(text, "")
        self.assertEqual(meta["best_idx"], -1)


class CreativeQueryTests(unittest.TestCase):
    def test_true(self):
        self.assertTrue(mc.is_creative_query("Write a haiku about rain"))
        self.assertTrue(mc.is_creative_query("tell me a joke"))
        self.assertTrue(mc.is_creative_query("brainstorm names"))

    def test_false(self):
        self.assertFalse(mc.is_creative_query("what is 2 + 2"))
        self.assertFalse(mc.is_creative_query("list running processes"))


if __name__ == "__main__":
    unittest.main()
