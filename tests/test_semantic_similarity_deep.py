"""Deep tests for orbit/orbit/core/semantic_similarity.py (Loop 80/3)."""

import unittest
from unittest import mock

from orbit.core import semantic_similarity as ss


class TokenizeTests(unittest.TestCase):
    def test_drops_stopwords_and_short_tokens(self):
        self.assertEqual(ss.tokenize("The QUANTUM a cat is"), ["quantum", "cat"])

    def test_empty(self):
        self.assertEqual(ss.tokenize(None), [])
        self.assertEqual(ss.tokenize(""), [])

    def test_keeps_numbers(self):
        self.assertEqual(ss.tokenize("result 36"), ["result", "36"])


class TFIDFTests(unittest.TestCase):
    def test_identical_is_one(self):
        scorer = ss.TFIDFScorer()
        self.assertAlmostEqual(scorer.similarity("quantum entanglement", "quantum entanglement"), 1.0)

    def test_empty_vectors_zero(self):
        scorer = ss.TFIDFScorer()
        self.assertEqual(scorer.similarity("the a an", "quantum"), 0.0)
        self.assertEqual(scorer.similarity("quantum", "the a an"), 0.0)

    def test_no_common_terms_zero(self):
        self.assertEqual(ss.TFIDFScorer().similarity("quantum physics", "cooking recipes"), 0.0)

    def test_partial_overlap(self):
        score = ss.TFIDFScorer().similarity("quantum physics theory", "quantum computing theory")
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)

    def test_cache_hit_reuses_vector(self):
        scorer = ss.TFIDFScorer()
        first = scorer._vec("quantum physics")
        second = scorer._vec("quantum physics")
        self.assertIs(first, second)

    def test_cache_eviction(self):
        scorer = ss.TFIDFScorer(max_cache=1)
        scorer._vec("first text")
        scorer._vec("second text")
        self.assertEqual(list(scorer._cache), ["second text"])


class CharNgramTests(unittest.TestCase):
    def test_identical_is_one(self):
        self.assertAlmostEqual(ss.char_ngram_cosine("entanglement", "entanglement"), 1.0)

    def test_short_texts_zero(self):
        self.assertEqual(ss.char_ngram_cosine("ab", "abcdef"), 0.0)
        self.assertEqual(ss.char_ngram_cosine("", ""), 0.0)

    def test_no_common_grams_zero(self):
        self.assertEqual(ss.char_ngram_cosine("abc", "xyz"), 0.0)

    def test_morphology_similarity(self):
        self.assertGreater(ss.char_ngram_cosine("entangled", "entanglement"), 0.0)


class EmbeddingTests(unittest.TestCase):
    def scorer(self, **kwargs):
        return ss.EmbeddingScorer(**kwargs)

    def test_availability_cached_and_present(self):
        scorer = self.scorer(model="nomic")
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"models": [{"name": "nomic-embed-text:latest"}]}
        with mock.patch.object(ss.requests, "get", return_value=resp) as get:
            self.assertTrue(scorer.is_available())
            self.assertTrue(scorer.is_available())
        get.assert_called_once()

    def test_availability_model_absent(self):
        scorer = self.scorer(model="missing-model")
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"models": [{"name": "other"}]}
        with mock.patch.object(ss.requests, "get", return_value=resp):
            self.assertFalse(scorer.is_available())

    def test_availability_http_error(self):
        scorer = self.scorer()
        resp = mock.Mock(status_code=500)
        with mock.patch.object(ss.requests, "get", return_value=resp):
            self.assertFalse(scorer.is_available())

    def test_availability_exception_logged(self):
        scorer = self.scorer()
        with mock.patch.object(ss.requests, "get", side_effect=OSError("down")):
            self.assertFalse(scorer.is_available())

    def test_embed_success_and_cache(self):
        scorer = self.scorer()
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"embedding": [1.0, 2.0]}
        with mock.patch.object(ss.requests, "post", return_value=resp) as post:
            self.assertEqual(scorer._embed("hello"), [1.0, 2.0])
            self.assertEqual(scorer._embed("hello"), [1.0, 2.0])
        post.assert_called_once()

    def test_embed_http_error(self):
        scorer = self.scorer()
        resp = mock.Mock(status_code=500)
        with mock.patch.object(ss.requests, "post", return_value=resp):
            self.assertIsNone(scorer._embed("hello"))

    def test_embed_exception(self):
        scorer = self.scorer()
        with mock.patch.object(ss.requests, "post", side_effect=OSError("down")):
            self.assertIsNone(scorer._embed("hello"))

    def test_embed_missing_embedding_key(self):
        scorer = self.scorer()
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {}
        with mock.patch.object(ss.requests, "post", return_value=resp):
            self.assertEqual(scorer._embed("hello"), [])

    def test_embed_cache_eviction(self):
        scorer = self.scorer(max_cache=1)
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"embedding": [1.0]}
        with mock.patch.object(ss.requests, "post", return_value=resp):
            scorer._embed("one")
            scorer._embed("two")
        self.assertEqual(list(scorer._cache), ["two"])

    def test_similarity_unavailable(self):
        scorer = self.scorer()
        with mock.patch.object(scorer, "is_available", return_value=False):
            self.assertIsNone(scorer.similarity("a", "b"))

    def test_similarity_missing_embedding(self):
        scorer = self.scorer()
        with mock.patch.object(scorer, "is_available", return_value=True), \
                mock.patch.object(scorer, "_embed", return_value=None):
            self.assertIsNone(scorer.similarity("a", "b"))

    def test_similarity_length_mismatch(self):
        scorer = self.scorer()
        with mock.patch.object(scorer, "is_available", return_value=True), \
                mock.patch.object(scorer, "_embed", side_effect=[[1.0], [1.0, 2.0]]):
            self.assertIsNone(scorer.similarity("a", "b"))

    def test_similarity_zero_vector(self):
        scorer = self.scorer()
        with mock.patch.object(scorer, "is_available", return_value=True), \
                mock.patch.object(scorer, "_embed", return_value=[0.0, 0.0]):
            self.assertEqual(scorer.similarity("a", "b"), 0.0)

    def test_similarity_clamped(self):
        scorer = self.scorer()
        with mock.patch.object(scorer, "is_available", return_value=True), \
                mock.patch.object(scorer, "_embed", side_effect=[[3.0], [4.0]]):
            self.assertEqual(scorer.similarity("a", "b"), 1.0)


class SemanticSimilarityTests(unittest.TestCase):
    def test_empty_inputs_zero(self):
        self.assertEqual(ss.semantic_similarity("", "text"), 0.0)
        self.assertEqual(ss.semantic_similarity("text", "   "), 0.0)

    def test_identical_is_one(self):
        self.assertAlmostEqual(ss.semantic_similarity("quantum entanglement", "quantum entanglement"), 1.0)

    def test_disjoint_is_zero(self):
        self.assertEqual(ss.semantic_similarity("quantum physics", "cooking recipes"), 0.0)

    def test_lexical_only_when_embeddings_disabled(self):
        score = ss.semantic_similarity("quantum physics", "quantum theory")
        self.assertGreater(score, 0.0)
        self.assertLessEqual(score, 1.0)

    def test_embeddings_unavailable_falls_back(self):
        with mock.patch.object(ss._embed_scorer, "similarity", return_value=None):
            lexical = ss.semantic_similarity("quantum physics", "quantum theory", use_embeddings=True)
        self.assertEqual(lexical, ss.semantic_similarity("quantum physics", "quantum theory"))

    def test_embeddings_blend(self):
        with mock.patch.object(ss._embed_scorer, "similarity", return_value=1.0):
            score = ss.semantic_similarity("quantum physics", "quantum theory", use_embeddings=True)
        self.assertGreater(score, 0.0)
        self.assertLessEqual(score, 1.0)


if __name__ == "__main__":
    unittest.main()
