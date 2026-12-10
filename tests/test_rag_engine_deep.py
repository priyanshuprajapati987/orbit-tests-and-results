"""Deep tests for orbit/orbit/core/rag_engine.py (Loop 74/5)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np  # keep a real reference so sys.modules patches restore safely

from orbit.orbit.core import rag_engine as rag


def _fresh_engine():
    """Build an engine without touching heavy optional deps (numpy/faiss/ST).

    The real ``_init_embedder`` would download a sentence-transformers model,
    so init is stubbed and the engine is left in TF-IDF fallback mode.
    """
    rag.RAGEngine._instance = None
    with mock.patch.object(rag.RAGEngine, "_init_embedder", lambda self: None), \
            mock.patch.object(rag.RAGEngine, "_init_index", lambda self: None):
        eng = rag.RAGEngine()
    eng._np = np
    eng._embedder = None
    eng._faiss = None
    eng._index = None
    return eng


class SafeIntTests(unittest.TestCase):
    def test_clamps_and_defaults(self):
        self.assertEqual(rag._safe_int(None, 5, 0, 10), 5)
        self.assertEqual(rag._safe_int("7", 5, 0, 10), 7)
        self.assertEqual(rag._safe_int("bad", 5, 0, 10), 5)
        self.assertEqual(rag._safe_int("100", 5, 0, 10), 10)
        self.assertEqual(rag._safe_int("-3", 5, 0, 10), 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.dict(os.environ, {"ORBIT_DATA_DIR": str(self.dir)})
        p.start()
        self.addCleanup(p.stop)
        self.engine = _fresh_engine()

    def cleanup_engine(self):
        Ragel = rag.RAGEngine
        Ragel._instance = None


class DataclassTests(unittest.TestCase):
    def test_document_and_result_defaults(self):
        d = rag.Document(doc_id="1", content="c")
        self.assertEqual(d.metadata, {})
        self.assertIsNone(d.embedding)
        r = rag.SearchResult(doc_id="1", content="c", score=0.5)
        self.assertEqual(r.source, "")


class InitTests(Base):
    def test_singleton_identity(self):
        rag.RAGEngine._instance = None
        with mock.patch.object(rag.RAGEngine, "_init_embedder", lambda self: None), \
                mock.patch.object(rag.RAGEngine, "_init_index", lambda self: None):
            a = rag.RAGEngine()
            b = rag.RAGEngine()
        self.assertIs(a, b)
        rag.RAGEngine._instance = None

    def test_overlap_clamped_to_quarter(self):
        rag.RAGEngine._instance = None
        with mock.patch.dict(
            os.environ,
            {"ORBIT_DATA_DIR": str(self.dir), "RAG_CHUNK_SIZE": "64", "RAG_CHUNK_OVERLAP": "999"},
        ), mock.patch.object(rag.RAGEngine, "_init_embedder", lambda self: None), \
                mock.patch.object(rag.RAGEngine, "_init_index", lambda self: None):
            eng = rag.RAGEngine()
        self.assertEqual(eng._chunk_size, 64)
        self.assertEqual(eng._chunk_overlap, 16)
        rag.RAGEngine._instance = None

    def test_init_embedder_numpy_missing(self):
        self.engine._np = "keep"
        saved = sys.modules.get("numpy", None)
        sys.modules["numpy"] = None
        try:
            self.engine._init_embedder()
        finally:
            if saved is not None:
                sys.modules["numpy"] = saved
            else:
                sys.modules.pop("numpy", None)
        self.assertIsNone(self.engine._np)

    def test_init_embedder_success(self):
        model = mock.MagicMock()
        model.get_sentence_embedding_dimension.return_value = 128
        fake_st = mock.MagicMock()
        fake_st.SentenceTransformer.return_value = model
        with mock.patch.dict(sys.modules, {"sentence_transformers": fake_st}):
            self.engine._init_embedder()
        self.assertIs(self.engine._embedder, model)
        self.assertEqual(self.engine._embed_dim, 128)

    def test_init_embedder_exception(self):
        fake_st = mock.MagicMock()
        fake_st.SentenceTransformer.side_effect = RuntimeError("load fail")
        with mock.patch.dict(sys.modules, {"sentence_transformers": fake_st}), \
                mock.patch.object(rag, "logger") as lg:
            self.engine._init_embedder()
        self.assertIsNone(self.engine._embedder)
        lg.warning.assert_called()

    def test_init_embedder_not_installed(self):
        with mock.patch.dict(sys.modules, {"sentence_transformers": None}), \
                mock.patch.object(rag, "logger") as lg:
            self.engine._init_embedder()
        self.assertIsNone(self.engine._embedder)
        lg.warning.assert_called()

    def test_init_index_numpy_missing(self):
        self.engine._np = None
        self.engine._index = "sentinel"
        self.engine._init_index()
        self.assertEqual(self.engine._index, "sentinel")

    def test_init_index_missing_faiss(self):
        self.engine._np = object()
        self.engine._index = "sentinel"
        with mock.patch.dict(sys.modules, {"faiss": None}), mock.patch.object(rag, "logger") as lg:
            self.engine._init_index()
        self.assertIsNone(self.engine._faiss)
        lg.warning.assert_called()

    def test_init_index_creates_new(self):
        self.engine._np = object()
        idx = object()
        fake_faiss = mock.MagicMock()
        fake_faiss.IndexFlatIP.return_value = idx
        with mock.patch.dict(sys.modules, {"faiss": fake_faiss}):
            self.engine._init_index()
        self.assertIs(self.engine._index, idx)
        self.assertIs(self.engine._faiss, fake_faiss)

    def test_init_index_loads_existing(self):
        self.engine._np = object()
        idx = mock.MagicMock()
        idx.ntotal = 5
        (self.engine._store_path / "index.faiss").write_bytes(b"x")
        fake_faiss = mock.MagicMock()
        fake_faiss.read_index.return_value = idx
        with mock.patch.dict(sys.modules, {"faiss": fake_faiss}):
            self.engine._init_index()
        self.assertIs(self.engine._index, idx)
        fake_faiss.read_index.assert_called_once()


class StoreTests(Base):
    def test_load_store_valid(self):
        doc = {"doc_id": "d1", "content": "hello", "metadata": {}, "source": "", "chunk_index": 0}
        (self.engine._store_path / "documents.json").write_text(json.dumps([doc]), encoding="utf-8")
        self.engine._load_store()
        self.assertIn("d1", self.engine._docs)
        self.assertEqual(self.engine._stats["total_documents"], 1)

    def test_load_store_corrupt(self):
        (self.engine._store_path / "documents.json").write_text("not-json", encoding="utf-8")
        with mock.patch.object(rag, "logger") as lg:
            self.engine._load_store()
        lg.error.assert_called()

    def test_save_store_writes(self):
        self.engine._docs["d1"] = rag.Document(doc_id="d1", content="c", embedding=[0.1])
        self.engine._save_store()
        data = json.loads((self.engine._store_path / "documents.json").read_text(encoding="utf-8"))
        self.assertEqual(data[0]["doc_id"], "d1")
        self.assertNotIn("embedding", data[0])

    def test_save_store_with_index(self):
        self.engine._docs["d1"] = rag.Document(doc_id="d1", content="c")
        self.engine._index = mock.MagicMock()
        self.engine._faiss = mock.MagicMock()
        self.engine._save_store()
        self.engine._faiss.write_index.assert_called_once()

    def test_save_store_failure(self):
        self.engine._docs["d1"] = rag.Document(doc_id="d1", content="c")
        with mock.patch.object(rag.json, "dumps", side_effect=RuntimeError("boom")), \
                mock.patch.object(rag, "logger") as lg:
            self.engine._save_store()
        lg.error.assert_called()


class IngestTests(Base):
    def test_ingest_chunks(self):
        r = self.engine.ingest("one two three four", metadata={"m": 1}, source="s")
        self.assertEqual(r["ingested"], 1)
        self.assertEqual(r["total_chunks"], 1)

    def test_ingest_duplicate_skipped(self):
        self.engine.ingest("dup content here", source="s")
        r = self.engine.ingest("dup content here", source="s")
        self.assertEqual(r["ingested"], 0)

    def test_ingest_with_embedding_and_index(self):
        import numpy as np

        self.engine._embedder = mock.MagicMock()
        self.engine._embedder.encode.return_value = np.array([0.1, 0.2], dtype=np.float32)
        self.engine._index = mock.MagicMock()
        r = self.engine.ingest("hello world", source="s")
        self.assertEqual(r["ingested"], 1)
        self.engine._index.add.assert_called()

    def test_ingest_without_embedding_uses_zero_vector(self):
        self.engine._embedder = None
        self.engine._index = mock.MagicMock()
        self.engine.ingest("no embedder", source="s")
        self.engine._index.add.assert_called()


class ValidatePathTests(Base):
    def test_inside_workspace(self):
        self.assertTrue(self.engine._validate_path(self.dir / "x.txt"))

    def test_extra_workspace(self):
        other = Path(tempfile.mkdtemp())
        miss = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_EXTRA_WORKSPACES": f";{miss};{other}"}):
            self.assertTrue(self.engine._validate_path(other / "y.txt"))

    def test_outside_everything(self):
        other = Path(tempfile.mkdtemp())
        self.assertFalse(self.engine._validate_path(other / "z.txt"))

    def test_exception(self):
        bad = mock.MagicMock()
        bad.resolve.side_effect = RuntimeError("boom")
        self.assertFalse(self.engine._validate_path(bad))


class IngestFileTests(Base):
    def test_security_denied(self):
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(False, "no")):
            out = self.engine.ingest_file(str(self.dir / "a.txt"))
        self.assertIn("Access denied", out["error"])

    def test_sensitive_file(self):
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")):
            out = self.engine.ingest_file(str(self.dir / ".env"))
        self.assertIn("sensitive", out["error"])

    def test_sensitive_key_extension(self):
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")):
            out = self.engine.ingest_file(str(self.dir / "server.pem"))
        self.assertIn("sensitive", out["error"])

    def test_not_found(self):
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")):
            out = self.engine.ingest_file(str(self.dir / "missing.txt"))
        self.assertIn("File not found", out["error"])

    def test_outside_workspace(self):
        other = Path(tempfile.mkdtemp()) / "external.txt"
        other.write_text("hi", encoding="utf-8")
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")):
            out = self.engine.ingest_file(str(other))
        self.assertIn("outside allowed workspace", out["error"])

    def test_read_failure(self):
        f = self.dir / "readme.txt"
        f.write_text("hi", encoding="utf-8")
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")), \
                mock.patch.object(Path, "read_text", side_effect=OSError("denied")):
            out = self.engine.ingest_file(str(f))
        self.assertIn("Read failed", out["error"])

    def test_success(self):
        f = self.dir / "doc.txt"
        f.write_text("alpha beta gamma", encoding="utf-8")
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")):
            out = self.engine.ingest_file(str(f))
        self.assertEqual(out["ingested"], 1)


class IngestDirectoryTests(Base):
    def test_missing_dir(self):
        out = self.engine.ingest_directory(str(self.dir / "nope"))
        self.assertIn("Directory not found", out["error"])

    def test_outside_workspace(self):
        other = Path(tempfile.mkdtemp())
        out = self.engine.ingest_directory(str(other))
        self.assertIn("outside allowed workspace", out["error"])

    def test_ingests_matching_files(self):
        sub = self.dir / "corpus"
        sub.mkdir()
        (sub / "a.txt").write_text("alpha beta", encoding="utf-8")
        (sub / "b.md").write_text("gamma delta", encoding="utf-8")
        (sub / "c.xyz").write_text("ignore", encoding="utf-8")
        with mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")):
            out = self.engine.ingest_directory(str(sub), extensions=[".txt", ".md"])
        self.assertGreaterEqual(out["total_ingested"], 2)

    def test_collects_errors_and_hits_max(self):
        files = []
        for _ in range(5001):
            m = mock.MagicMock()
            m.is_file.return_value = True
            m.suffix = ".txt"
            files.append(m)
        fake_path = mock.MagicMock()
        fake_path.exists.return_value = True
        fake_path.rglob.return_value = files
        with mock.patch.object(rag, "Path", return_value=fake_path), \
                mock.patch.object(self.engine, "_validate_path", return_value=True), \
                mock.patch.object(self.engine, "ingest_file", return_value={"ingested": 1}):
            out = self.engine.ingest_directory("whatever")
        self.assertIn("max file limit", " ".join(out["errors"]))
        self.assertEqual(out["total_ingested"], 5000)

    def test_collects_ingest_errors(self):
        sub = self.dir / "corpus2"
        sub.mkdir()
        (sub / "a.txt").write_text("alpha", encoding="utf-8")
        with mock.patch.object(self.engine, "_validate_path", return_value=True), \
                mock.patch.object(self.engine, "ingest_file", return_value={"error": "bad file"}):
            out = self.engine.ingest_directory(str(sub), extensions=[".txt"])
        self.assertEqual(out["total_ingested"], 0)
        self.assertIn("bad file", out["errors"])


class QueryTests(Base):
    def test_fallback_when_no_embedder(self):
        self.engine.ingest("alpha beta gamma", source="s")
        self.engine.ingest("completely other words", source="s")
        results = self.engine.query("alpha beta", top_k=5)
        self.assertEqual(results[0].content, "alpha beta gamma")
        self.assertGreater(self.engine._stats["total_queries"], 0)

    def test_empty_query_tokenless(self):
        self.engine._docs["d"] = rag.Document(doc_id="d", content="")
        self.assertEqual(self.engine.query(""), [])

    def test_query_index_none_uses_fallback(self):
        self.engine._embedder = mock.MagicMock()
        self.engine._embedder.encode.return_value = np.array([0.1], dtype=np.float32)
        self.engine._index = None
        self.engine._docs["a"] = rag.Document(doc_id="a", content="alpha beta")
        self.assertEqual(len(self.engine.query("alpha")), 1)

    def test_index_search_path(self):
        self.engine._embedder = mock.MagicMock()
        self.engine._embedder.encode.return_value = np.array([0.1, 0.2], dtype=np.float32)
        self.engine._docs["a"] = rag.Document(doc_id="a", content="a")
        self.engine._docs["b"] = rag.Document(doc_id="b", content="b")
        index = mock.MagicMock()
        index.ntotal = 2
        index.search.return_value = ([[0.9, 0.1]], [[0, 1]])
        self.engine._index = index
        results = self.engine.query("q", top_k=5)
        self.assertEqual([r.doc_id for r in results], ["a", "b"])

    def test_index_search_skips_out_of_range(self):
        import numpy as np

        self.engine._embedder = mock.MagicMock()
        self.engine._embedder.encode.return_value = np.array([0.1, 0.2], dtype=np.float32)
        self.engine._docs["a"] = rag.Document(doc_id="a", content="a")
        index = mock.MagicMock()
        index.ntotal = 1
        index.search.return_value = ([[0.9, 0.1]], [[0, 7]])
        self.engine._index = index
        self.assertEqual(len(self.engine.query("q", top_k=5)), 1)

    def test_tfidf_scores_and_truncation(self):
        self.engine._docs["a"] = rag.Document(doc_id="a", content="alpha beta")
        self.engine._docs["b"] = rag.Document(doc_id="b", content="alpha")
        res = self.engine._tfidf_fallback("alpha beta", top_k=1)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].doc_id, "a")

    def test_embed_with_embedder(self):
        self.engine._embedder = mock.MagicMock()
        self.engine._embedder.encode.return_value = "vec"
        self.assertEqual(self.engine._embed("x"), "vec")
        self.engine._embedder = None
        self.assertIsNone(self.engine._embed("x"))


class ChunkTests(Base):
    def test_empty_text_returns_original(self):
        self.assertEqual(self.engine._chunk_text(""), [""])

    def test_overlapping_chunks(self):
        self.engine._chunk_size = 2
        self.engine._chunk_overlap = 1
        chunks = self.engine._chunk_text("a b c d")
        self.assertEqual(chunks[0], "a b")


class DeleteRebuildTests(Base):
    def test_delete_missing(self):
        self.assertFalse(self.engine.delete("nope"))

    def test_delete_existing(self):
        self.engine.ingest("to delete", source="s")
        doc_id = next(iter(self.engine._docs))
        self.assertTrue(self.engine.delete(doc_id))
        self.assertNotIn(doc_id, self.engine._docs)

    def test_rebuild_no_index_returns(self):
        self.engine._index = None
        self.engine._rebuild_index()  # no raise

    def test_rebuild_builds_vectors(self):
        import numpy as np

        self.engine._embed_dim = 2
        self.engine._faiss = mock.MagicMock()
        self.engine._index = mock.MagicMock()
        self.engine._docs["a"] = rag.Document(doc_id="a", content="a", embedding=[0.1, 0.2])
        self.engine._docs["b"] = rag.Document(doc_id="b", content="b", embedding=None)
        self.engine._rebuild_index()
        self.engine._faiss.IndexFlatIP.assert_called_once()
        self.engine._index.add.assert_called()
        arr = self.engine._index.add.call_args[0][0]
        self.assertEqual(arr.shape, (2, 2))
        self.assertTrue(np.all(arr[1] == 0))

    def test_rebuild_failure_logs(self):
        self.engine._faiss = mock.MagicMock()
        self.engine._faiss.IndexFlatIP.side_effect = RuntimeError("boom")
        self.engine._index = mock.MagicMock()
        with mock.patch.object(rag, "logger") as lg:
            self.engine._rebuild_index()
        lg.error.assert_called()

    def test_rebuild_empty_docs_skips_add(self):
        self.engine._faiss = mock.MagicMock()
        index = mock.MagicMock()
        self.engine._faiss.IndexFlatIP.return_value = index
        self.engine._index = mock.MagicMock()
        self.engine._rebuild_index()
        index.add.assert_not_called()


class StatusTests(Base):
    def test_status_documents_and_clear(self):
        self.engine.ingest("hello", source="s")
        status = self.engine.get_status()
        self.assertEqual(status["documents"], 1)
        self.assertFalse(status["faiss_available"])
        docs = self.engine.get_documents()
        self.assertEqual(len(docs), 1)
        cleared = self.engine.clear()
        self.assertEqual(cleared, {"cleared": True})
        self.assertEqual(self.engine._docs, {})

    def test_clear_with_index(self):
        self.engine._index = mock.MagicMock()
        self.engine._faiss = mock.MagicMock()
        idx = object()
        self.engine._faiss.IndexFlatIP.return_value = idx
        self.engine.clear()
        self.assertIs(self.engine._index, idx)

    def test_factory(self):
        rag.RAGEngine._instance = None
        with mock.patch.object(rag.RAGEngine, "_init_embedder", lambda self: None), \
                mock.patch.object(rag.RAGEngine, "_init_index", lambda self: None):
            a = rag.get_rag_engine()
            b = rag.get_rag_engine()
        self.assertIs(a, b)
        rag.RAGEngine._instance = None
