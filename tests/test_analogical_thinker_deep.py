"""Deep tests for orbit/orbit/core/analogical_thinker.py (Loop 80/5)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import analogical_thinker as at


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "analogical.json"
        self.thinker = at.AnalogicalThinker(storage_file=str(self.storage))
        self.addCleanup(mock.patch.stopall)


class LoadSaveTests(Base):
    def test_builtins_seeded(self):
        stats = self.thinker.get_stats()
        self.assertEqual(stats["analogies"], 6)

    def test_seed_skips_existing(self):
        before = len(self.thinker._analogies)
        self.thinker._seed_builtin()
        self.assertEqual(len(self.thinker._analogies), before)

    def test_loads_saved_file(self):
        payload = {
            "analogies": [
                {
                    "source_domain": "custom_a",
                    "target_domain": "custom_b",
                    "mapping": {"x": "y"},
                    "explanation": "saved",
                }
            ],
            "total_queries": 7,
        }
        self.storage.write_text(json.dumps(payload), encoding="utf-8")
        thinker = at.AnalogicalThinker(storage_file=str(self.storage))
        self.assertEqual(thinker._total_queries, 7)
        self.assertTrue(any(a.source_domain == "custom_a" for a in thinker._analogies))

    def test_corrupt_file_logged(self):
        self.storage.write_text("{bad", encoding="utf-8")
        with mock.patch.object(at.logger, "exception") as exc:
            at.AnalogicalThinker(storage_file=str(self.storage))
        exc.assert_called_once()

    def test_save_failure_logged(self):
        blocker = self.dir / "blocker"
        blocker.write_text("x", encoding="utf-8")
        thinker = at.AnalogicalThinker(storage_file=str(blocker / "sub" / "a.json"))
        with mock.patch.object(at.logger, "exception") as exc:
            thinker._save()
        exc.assert_called_once()

    def test_data_persisted(self):
        self.thinker.find_analogy("quantum", "cooking")
        self.assertTrue(self.storage.exists())


class FindAnalogyTests(Base):
    def test_existing_builtin(self):
        result = self.thinker.find_analogy("microservices", "cell_biology")
        self.assertTrue(result["found"])
        self.assertEqual(result["analogy"]["mapping"]["service"], "cell")

    def test_case_insensitive(self):
        result = self.thinker.find_analogy("MICROSERVICES", "Cell_Biology")
        self.assertTrue(result["found"])

    def test_reverse_lookup(self):
        result = self.thinker.find_analogy("cell_biology", "microservices")
        self.assertTrue(result["found"])
        self.assertEqual(result["analogy"]["mapping"]["cell"], "service")
        self.assertTrue(result["analogy"]["explanation"].startswith("Reverse of:"))

    def test_new_with_shared_words(self):
        result = self.thinker.find_analogy("data pipeline", "pipeline flow")
        self.assertFalse(result["found"])
        self.assertTrue(result["created"])
        self.assertEqual(result["analogy"]["mapping"], {"pipeline": "pipeline"})

    def test_new_without_shared_words(self):
        result = self.thinker.find_analogy("foo", "bar")
        self.assertEqual(len(result["analogy"]["mapping"]), 3)
        self.assertIn("foo input", result["analogy"]["mapping"])

    def test_generate_explanation_without_mapping(self):
        text = self.thinker._generate_explanation("a", "b", {})
        self.assertIn("share structural similarities", text)

    def test_explain_by_analogy(self):
        text = self.thinker.explain_by_analogy("microservices", "cities")
        self.assertIn("neighborhoods", text)


class PatternTests(Base):
    def test_record_domain_pattern(self):
        self.thinker.record_domain_pattern("web", "layered", ["a", "b"], ["a->b"])
        self.assertEqual(self.thinker._domain_patterns["web"][0].pattern_name, "layered")

    def test_find_similar_problem(self):
        known = [{"problem": "database is slow", "solution": "add an index"}]
        match = self.thinker.find_similar_problem("slow database queries", known)
        self.assertIsNotNone(match)
        self.assertEqual(match["solution"], "add an index")
        self.assertIn("Structural match", match["analogy"])

    def test_find_similar_problem_no_match(self):
        known = [{"problem": "cooking pasta", "solution": "boil water"}]
        self.assertIsNone(self.thinker.find_similar_problem("quantum physics", known))

    def test_find_similar_problem_empty_entries(self):
        self.assertIsNone(self.thinker.find_similar_problem("", [{}]))


class ContextTests(Base):
    def test_relevant_context(self):
        text = self.thinker.get_context_for_query("how do microservices work")
        self.assertIn("Relevant analogies:", text)
        self.assertIn("microservices", text)

    def test_no_relevant_context(self):
        self.assertEqual(self.thinker.get_context_for_query("xyzzy"), "")

    def test_context_limited_to_three(self):
        text = self.thinker.get_context_for_query("microservices cell biology")
        self.assertLessEqual(text.count("→"), 3)

    def test_stats(self):
        stats = self.thinker.get_stats()
        self.assertEqual(stats["total_queries"], 0)
        self.assertGreater(stats["avg_similarity"], 0.0)
        self.assertGreater(stats["domains"], 0)


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        self.addCleanup(mock.patch.stopall)
        with mock.patch.object(at, "_analogical", None):
            first = at.get_analogical()
            second = at.get_analogical()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
