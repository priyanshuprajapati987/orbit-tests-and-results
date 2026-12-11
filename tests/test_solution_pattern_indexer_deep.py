"""Deep tests for orbit/orbit/core/solution_pattern_indexer.py (Loop 76/4)."""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import solution_pattern_indexer as sp


class ZeroCounter(dict):
    """Counter stand-in whose vocabulary is empty (zero magnitude)."""

    def __init__(self, *args, **kwargs):
        super().__init__()

    def get(self, key, default=0):
        return 0


class FakeHit:
    def __init__(self, payload, score):
        self.payload = payload
        self.score = score


class FakeQdrant:
    def __init__(self, upsert_error=None, search_result=None, search_error=None):
        self.upsert_error = upsert_error
        self.search_result = search_result
        self.search_error = search_error
        self.upserted = []
        self.searches = []

    def upsert(self, collection_name, points):
        if self.upsert_error:
            raise self.upsert_error
        self.upserted.append({"collection_name": collection_name, "points": points})

    def search(self, collection_name, query_vector, limit):
        self.searches.append({"collection_name": collection_name, "limit": limit})
        if self.search_error:
            raise self.search_error
        return self.search_result


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "patterns.json"
        p = mock.patch.object(sp, "PATTERNS_FILE", self.file)
        p.start()
        self.addCleanup(p.stop)
        self.indexer = sp.SolutionPatternIndexer()

    def pattern(self, solution="Added timeout retry with exponential backoff", problem="api_timeout"):
        return self.indexer.create_pattern(
            "CodeAgent", problem, solution, {"success_rate": 0.9, "time_taken": 2.0}
        )


class TokenizeTests(unittest.TestCase):
    def test_tokenize_filters_short_words(self):
        self.assertEqual(sp.tokenize("A bb ccc DDDD"), ["ccc", "dddd"])

    def test_cosine_identical_is_one(self):
        self.assertAlmostEqual(sp.calculate_cosine_similarity("alpha beta", "alpha beta"), 1.0)

    def test_cosine_empty_inputs(self):
        self.assertEqual(sp.calculate_cosine_similarity("", "alpha"), 0.0)
        self.assertEqual(sp.calculate_cosine_similarity("alpha", ""), 0.0)

    def test_cosine_zero_magnitude_guard(self):
        with mock.patch.object(sp, "Counter", ZeroCounter):
            self.assertEqual(sp.calculate_cosine_similarity("alpha beta", "gamma"), 0.0)

    def test_cosine_partial_overlap(self):
        score = sp.calculate_cosine_similarity("alpha beta gamma", "alpha beta delta")
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)


class EmbedTests(Base):
    def test_empty_text_returns_zero_vector(self):
        vec = self.indexer._embed("")
        self.assertEqual(len(vec), 768)
        self.assertEqual(sum(vec), 0.0)

    def test_vector_is_normalized(self):
        vec = self.indexer._embed("timeout retry cache timeout")
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in vec)), 1.0)
        self.assertEqual(len(vec), 768)

    def test_skips_normalization_when_magnitude_zero(self):
        real_sqrt = math.sqrt
        calls = {"n": 0}

        def fake_sqrt(value):
            calls["n"] += 1
            return real_sqrt(value) if calls["n"] == 1 else 0.0

        with mock.patch.object(sp.math, "sqrt", side_effect=fake_sqrt):
            vec = self.indexer._embed("hello world")
        self.assertEqual(len(vec), 768)
        self.assertEqual(calls["n"], 2)


class CreateIndexTests(Base):
    def test_create_pattern_fields(self):
        pattern = self.pattern()
        self.assertEqual(pattern["agent_source"], "CodeAgent")
        self.assertIn("network", pattern["domain_tags"])
        self.assertIn("timeout", pattern["keywords"])
        self.assertEqual(pattern["outcome"]["success_rate"], 0.9)
        self.assertTrue(pattern["id"])

    def test_index_without_qdrant_persists(self):
        pattern = self.pattern()
        self.indexer.index_pattern(pattern)
        self.assertEqual(len(self.indexer.local_patterns), 1)
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(saved["patterns"][0]["id"], pattern["id"])

    def test_index_with_qdrant_upserts_vector(self):
        qdrant = FakeQdrant()
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        indexer.index_pattern(self.pattern())
        self.assertEqual(len(qdrant.upserted), 1)
        payload = qdrant.upserted[0]["points"][0]
        self.assertEqual(len(payload["vector"]), 768)
        self.assertEqual(qdrant.upserted[0]["collection_name"], "agent_solution_patterns")

    def test_index_qdrant_failure_warns_and_keeps_fallback(self):
        qdrant = FakeQdrant(upsert_error=RuntimeError("qdrant down"))
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        with mock.patch.object(sp.logger, "warning") as warn:
            indexer.index_pattern(self.pattern())
        warn.assert_called_once()
        self.assertEqual(len(indexer.local_patterns), 1)

    def test_max_patterns_trims_oldest(self):
        indexer = sp.SolutionPatternIndexer()
        indexer.MAX_PATTERNS = 2
        for i in range(3):
            indexer.index_pattern(indexer.create_pattern("A", f"p{i}", "use cache", {}))
        self.assertEqual([p["problem_type"] for p in indexer.local_patterns], ["p1", "p2"])


class FindSimilarTests(Base):
    def test_qdrant_hit_objects(self):
        payload = self.pattern()
        qdrant = FakeQdrant(search_result=[FakeHit(payload, 0.91)])
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        results = indexer.find_similar_patterns("api timeout")
        self.assertEqual(results[0]["score"], 0.911 - 0.001)
        self.assertEqual(results[0]["id"], payload["id"])
        self.assertEqual(qdrant.searches[0]["limit"], 5)

    def test_qdrant_dict_hits(self):
        payload = self.pattern()
        qdrant = FakeQdrant(search_result=[{"payload": payload, "score": 0.8}])
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        results = indexer.find_similar_patterns("api timeout")
        self.assertEqual(results[0]["score"], 0.8)

    def test_qdrant_hit_without_score_attribute(self):
        payload = self.pattern()

        class PayloadOnly:
            pass

        hit = PayloadOnly()
        hit.payload = payload
        qdrant = FakeQdrant(search_result=[hit])
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        results = indexer.find_similar_patterns("api timeout")
        self.assertEqual(results[0]["score"], 0.0)

    def test_qdrant_empty_result_falls_back(self):
        qdrant = FakeQdrant(search_result=[])
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        indexer.local_patterns.append(self.pattern())
        results = indexer.find_similar_patterns("api timeout retry", similarity_threshold=0.1)
        self.assertTrue(results)

    def test_qdrant_error_falls_back(self):
        qdrant = FakeQdrant(search_error=RuntimeError("boom"))
        indexer = sp.SolutionPatternIndexer(qdrant_client=qdrant)
        indexer.local_patterns.append(self.pattern())
        with mock.patch.object(sp.logger, "warning") as warn:
            results = indexer.find_similar_patterns("api timeout", similarity_threshold=0.1)
        warn.assert_called_once()
        self.assertTrue(results)

    def test_in_memory_threshold_filters(self):
        self.indexer.index_pattern(self.pattern())
        self.assertEqual(
            self.indexer.find_similar_patterns("completely unrelated topic", 0.95), []
        )

    def test_keyword_boost_applies(self):
        self.indexer.index_pattern(
            self.indexer.create_pattern(
                "A", "slow_api", "Used a cache layer here", {"success_rate": 0.8}
            )
        )
        results = self.indexer.find_similar_patterns("cache", similarity_threshold=0.0)
        self.assertTrue(results)
        self.assertGreater(results[0]["score"], 0.0)
        # keyword boost must not exceed 1.0
        self.assertLessEqual(results[0]["score"], 1.0)

    def test_results_sorted_by_score(self):
        self.indexer.index_pattern(
            self.indexer.create_pattern("A", "p1", "cache timeout retry", {})
        )
        self.indexer.index_pattern(
            self.indexer.create_pattern("B", "p2", "unrelated database migration", {})
        )
        results = self.indexer.find_similar_patterns("cache timeout retry", 0.0)
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))


class LearningTests(Base):
    def test_learn_from_pattern_logs_adaptation(self):
        pattern = self.pattern()
        self.indexer.index_pattern(pattern)
        learned = self.indexer.learn_from_pattern(pattern, "Added retry backoff")
        self.assertEqual(learned["original_pattern_id"], pattern["id"])
        self.assertEqual(learned["adapted_by"], "ResearcherAgent")
        self.assertTrue(learned["improved_outcome"]["estimated"])
        self.assertEqual(len(self.indexer.adaptations), 1)
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(saved["adaptations"][0]["id"], learned["id"])

    def test_adaptation_cap(self):
        indexer = sp.SolutionPatternIndexer()
        indexer.MAX_ADAPTATIONS = 2
        pattern = indexer.create_pattern("A", "p", "s", {})
        for i in range(3):
            indexer.learn_from_pattern(pattern, f"adaptation {i}")
        self.assertEqual(len(indexer.adaptations), 2)


class MeasureImprovementTests(Base):
    def test_actionable_adaptation_improves(self):
        result = self.indexer.measure_improvement(
            "use cache and batch the retry", {"success_rate": 0.8, "time_taken": 2.0}
        )
        self.assertGreater(result["success_rate"], 0.8)
        self.assertLess(result["time_taken"], 2.0)
        self.assertGreater(result["pct_improvement"], 0)
        self.assertGreater(result["pct_time_saved"], 0)
        self.assertTrue(result["estimated"])

    def test_non_actionable_adaptation_is_neutral(self):
        result = self.indexer.measure_improvement("just a thought", {"success_rate": 0.9, "time_taken": 1.0})
        self.assertEqual(result["success_rate"], 0.9)
        self.assertEqual(result["time_taken"], 1.0)
        self.assertEqual(result["pct_improvement"], 0.0)

    def test_empty_adaptation_and_defaults(self):
        result = self.indexer.measure_improvement("", {})
        self.assertEqual(result["success_rate"], 0.8)
        self.assertEqual(result["time_taken"], 2.0)

    def test_zero_original_values_guarded(self):
        result = self.indexer.measure_improvement(
            "use cache", {"success_rate": 0, "time_taken": 0}
        )
        self.assertEqual(result["pct_improvement"], 0.0)
        self.assertEqual(result["pct_time_saved"], 0.0)


class ExtractionTests(Base):
    def test_domains(self):
        self.assertEqual(self.indexer.extract_domains("sanitize and encrypt keys"), ["security"])
        self.assertIn("code", self.indexer.extract_domains("refactor function regex"))
        self.assertIn("performance", self.indexer.extract_domains("cache speedup thread"))
        self.assertEqual(self.indexer.extract_domains("something else"), ["general"])

    def test_multiple_domains(self):
        tags = self.indexer.extract_domains("cache the api http timeout")
        self.assertIn("network", tags)
        self.assertIn("performance", tags)

    def test_keywords(self):
        self.assertEqual(
            self.indexer.extract_keywords("Add exponential backoff retry with regex"),
            ["retry", "backoff", "exponential", "regex"],
        )
        self.assertEqual(self.indexer.extract_keywords("nothing here"), [])


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "store.json"
        p = mock.patch.object(sp, "PATTERNS_FILE", self.file)
        p.start()
        self.addCleanup(p.stop)

    def test_save_creates_parent_dirs(self):
        nested = self.dir / "a" / "b" / "store.json"
        with mock.patch.object(sp, "PATTERNS_FILE", nested):
            sp.SolutionPatternIndexer().save_local_store()
        self.assertTrue(nested.exists())

    def test_load_restores_and_caps(self):
        pattern = {"id": "p", "problem_type": "x", "solution_approach": "y",
                   "keywords": [], "outcome": {}, "domain_tags": [], "agent_source": "A"}
        self.file.write_text(
            json.dumps({"patterns": [pattern] * 3, "adaptations": [{"id": "a"}] * 3}),
            encoding="utf-8",
        )
        indexer = sp.SolutionPatternIndexer()
        indexer.MAX_PATTERNS = 2
        indexer.MAX_ADAPTATIONS = 2
        indexer.load_local_store()
        self.assertEqual(len(indexer.local_patterns), 2)
        self.assertEqual(len(indexer.adaptations), 2)

    def test_load_corrupt_file_logs(self):
        self.file.write_text("not-json", encoding="utf-8")
        with mock.patch.object(sp.logger, "error") as err:
            indexer = sp.SolutionPatternIndexer()
        err.assert_called_once()
        self.assertEqual(indexer.local_patterns, [])

    def test_load_missing_file_is_noop(self):
        missing = self.dir / "nope.json"
        with mock.patch.object(sp, "PATTERNS_FILE", missing):
            indexer = sp.SolutionPatternIndexer()
        self.assertEqual(indexer.local_patterns, [])


class VerificationSuiteTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(sp, "PATTERNS_FILE", self.dir / "patterns.json")
        p.start()
        self.addCleanup(p.stop)

    def test_run_indexes_then_reuses_store(self):
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sp.run_verification()
            first = out.getvalue()
            sp.run_verification()
            second = out.getvalue()
        self.assertIn("Indexing 10 historical agent interaction patterns", first)
        self.assertIn("Indexed patterns count: 10", first)
        self.assertIn("Loaded existing patterns from persistent storage", second)
        self.assertIn("RETRIEVAL TEST FOR SIMILARITY", first)
        self.assertIn("CROSS-AGENT LEARNING EXAMPLE", first)
        self.assertIn("MEASURING LEARNING IMPROVEMENT", first)

    def test_run_without_similar_matches(self):
        import contextlib
        import io

        out = io.StringIO()
        with mock.patch.object(
            sp.SolutionPatternIndexer, "find_similar_patterns", return_value=[]
        ), contextlib.redirect_stdout(out):
            sp.run_verification()
        self.assertIn("RETRIEVAL TEST FOR SIMILARITY", out.getvalue())

    def test_module_main_guard(self):
        import contextlib
        import io
        import runpy
        import sys

        from orbit.orbit.core import runtime_paths

        saved = sys.modules.pop("orbit.orbit.core.solution_pattern_indexer", None)
        buf = io.StringIO()
        try:
            with mock.patch.object(runtime_paths, "orbit_data_dir", return_value=self.dir), \
                    contextlib.redirect_stdout(buf):
                runpy.run_module(
                    "orbit.orbit.core.solution_pattern_indexer", run_name="__main__"
                )
        finally:
            if saved is not None:
                sys.modules["orbit.orbit.core.solution_pattern_indexer"] = saved
        self.assertIn("RETRIEVAL TEST FOR SIMILARITY", buf.getvalue())
        self.assertTrue((self.dir / "agent_solution_patterns.json").exists())


if __name__ == "__main__":
    unittest.main()
