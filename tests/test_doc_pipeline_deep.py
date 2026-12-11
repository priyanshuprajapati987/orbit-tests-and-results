"""Deep tests for orbit/orbit/core/doc_pipeline.py (Loop 76/2)."""

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from orbit.orbit.core import doc_pipeline as dp


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = str(self.dir / "docs.json")
        p = mock.patch.object(dp, "DOCS_FILE", Path(self.storage))
        p.start()
        self.addCleanup(p.stop)
        self.pipe = dp.DocumentPipeline(self.storage)


class DataclassTests(unittest.TestCase):
    def test_defaults(self):
        doc = dp.Document("d", "f.txt", "text", "hello")
        self.assertEqual(doc.metadata, {})
        self.assertEqual(doc.chunks_count, 0)
        self.assertGreater(doc.ingested_at, 0)
        self.assertEqual(doc.size_bytes, 0)


class LoadSaveTests(Base):
    def test_missing_file(self):
        self.assertEqual(self.pipe._documents, {})

    def test_load_valid(self):
        Path(self.storage).write_text(
            json.dumps({"documents": {"d1": {"doc_id": "d1", "filename": "a.txt",
                                             "doc_type": "text", "metadata": {}}}}),
            encoding="utf-8",
        )
        loaded = dp.DocumentPipeline(self.storage)
        self.assertIn("d1", loaded._documents)
        self.assertEqual(loaded._documents["d1"].filename, "a.txt")
        # content is metadata-only on disk, restored as empty
        self.assertEqual(loaded._documents["d1"].content, "")

    def test_load_keeps_persisted_content_when_present(self):
        Path(self.storage).write_text(
            json.dumps({"documents": {"d1": {"doc_id": "d1", "filename": "a.txt",
                                             "doc_type": "text", "content": "kept"}}}),
            encoding="utf-8",
        )
        loaded = dp.DocumentPipeline(self.storage)
        self.assertEqual(loaded._documents["d1"].content, "kept")

    def test_load_corrupt(self):
        Path(self.storage).write_text("not-json", encoding="utf-8")
        loaded = dp.DocumentPipeline(self.storage)
        self.assertEqual(loaded._documents, {})

    def test_save_failure_logs(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(dp.logger, "error") as err:
            self.pipe._save()
        err.assert_called_once()

    def test_save_metadata_only(self):
        self.pipe.ingest_text("hello world", filename="a.txt")
        data = json.loads(Path(self.storage).read_text(encoding="utf-8"))
        record = next(iter(data["documents"].values()))
        self.assertNotIn("content", record)


class DetectTypeTests(Base):
    def test_all_extensions(self):
        cases = {
            "a.pdf": "pdf", "a.docx": "docx", "a.doc": "docx", "a.html": "html",
            "a.htm": "html", "a.md": "markdown", "a.markdown": "markdown", "a.csv": "csv",
            "a.json": "json", "a.jsonl": "jsonl", "a.txt": "text", "a.py": "code",
            "a.js": "code", "a.ts": "code", "a.java": "code", "a.c": "code",
            "a.cpp": "code", "a.go": "code", "a.rs": "code", "a.unknown": "text",
        }
        for name, expected in cases.items():
            self.assertEqual(self.pipe._detect_type(name), expected, name)


class ExtractTests(Base):
    def test_pdf_extract(self):
        content = b"<</Type /Page>> Hello PDF world, this is content endobj"
        text = self.pipe._extract_pdf(content)
        self.assertIn("Hello PDF world", text)

    def test_pdf_fallback_when_clean_short(self):
        text = self.pipe._extract_pdf(b"abc%%EOF")
        self.assertEqual(text, "abc%%EOF")

    def _docx_bytes(self, text="Docx hello world"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", f"<root><t>{text}</t></root>")
        return buf.getvalue()

    def test_docx_extract_success(self):
        text = self.pipe._extract_docx(self._docx_bytes())
        self.assertIn("Docx hello world", text)

    def test_docx_extract_without_defusedxml(self):
        with mock.patch.dict("sys.modules", {"defusedxml": None}):
            text = self.pipe._extract_docx(self._docx_bytes())
        self.assertIn("Docx hello world", text)

    def test_docx_extract_fallback_on_bad_zip(self):
        text = self.pipe._extract_docx(b"plain text content")
        self.assertEqual(text, "plain text content")

    def test_html_extract_bytes(self):
        html = b"<html><script>x()</script><style>p{}</style><p>Hello</p></html>"
        text = self.pipe._extract_html(html)
        self.assertEqual(text, "Hello")

    def test_html_extract_str(self):
        self.assertEqual(self.pipe._extract_html("<b>Hi</b>"), "Hi")

    def test_csv_extract(self):
        content = "name,age\nAlice,30\nBob,\n"
        text = self.pipe._extract_csv(content)
        self.assertEqual(text.splitlines()[0], "name: Alice, age: 30")
        self.assertEqual(text.splitlines()[1], "name: Bob")

    def test_csv_extract_bytes(self):
        self.assertIn("name: Alice", self.pipe._extract_csv(b"name,age\nAlice,30\n"))

    def test_csv_extract_empty(self):
        self.assertEqual(self.pipe._extract_csv(""), "")

    def test_csv_short_rows(self):
        self.assertEqual(self.pipe._extract_csv("a,b\n1\n"), "a: 1")

    def test_json_extract_list(self):
        text = self.pipe._extract_json(json.dumps([{"a": 1}, {"b": 2}]))
        self.assertEqual(len(text.splitlines()), 2)

    def test_json_extract_dict(self):
        self.assertIn('"a": 1', self.pipe._extract_json(json.dumps({"a": 1})))

    def test_json_extract_bytes_invalid(self):
        self.assertEqual(self.pipe._extract_json(b"not json"), "not json")

    def test_text_extract(self):
        self.assertEqual(self.pipe._extract_text(b"bytes"), "bytes")
        self.assertEqual(self.pipe._extract_text("str"), "str")

    def test_chunk_text(self):
        pipe = dp.DocumentPipeline(self.storage, max_chunk_words=3, chunk_overlap=1)
        chunks = pipe._chunk_text("a b c d e")
        self.assertEqual(chunks, ["a b c", "c d e", "e"])

    def test_metadata(self):
        meta = self.pipe._extract_metadata("def foo():\n    pass", "x.py")
        self.assertEqual(meta["word_count"], 3)
        self.assertEqual(meta["line_count"], 2)
        self.assertTrue(meta["has_code"])
        self.assertEqual(meta["language"], "code")

    def test_metadata_plain(self):
        meta = self.pipe._extract_metadata("hello world", "x.txt")
        self.assertFalse(meta["has_code"])
        self.assertEqual(meta["language"], "text")


class IngestTests(Base):
    def test_ingest_string_detects_type(self):
        result = self.pipe.ingest_text("hello world", filename="a.md")
        self.assertEqual(result["type"], "markdown")
        self.assertEqual(result["words"], 2)
        self.assertEqual(result["chunks"], 1)

    def test_ingest_bytes_text(self):
        result = self.pipe.ingest_text(b"raw bytes", filename="a.txt")
        self.assertEqual(result["type"], "text")

    def test_ingest_other_type(self):
        result = self.pipe.ingest_text(12345, filename="a.txt")
        self.assertEqual(result["words"], 1)

    def test_ingest_explicit_type(self):
        result = self.pipe.ingest_text("x,y", filename="data.bin", doc_type="csv")
        self.assertEqual(result["type"], "csv")

    def test_ingest_bytes_extractor_dispatch(self):
        result = self.pipe.ingest_text(
            b'{"a": 1}', filename="data.json"
        )
        self.assertEqual(result["type"], "json")

    def test_ingest_too_large_raises(self):
        with mock.patch.object(dp.DocumentPipeline, "MAX_FILE_BYTES", 4):
            with self.assertRaises(ValueError):
                self.pipe.ingest_text(b"12345", filename="a.txt")

    def test_ingest_metadata_override(self):
        result = self.pipe.ingest_text("hello", filename="a.txt", metadata={"tag": "x"})
        doc = self.pipe.get_document(result["doc_id"])
        self.assertEqual(doc["metadata"]["tag"], "x")

    def test_ingest_chunks_content_capped(self):
        with mock.patch.object(dp.DocumentPipeline, "MAX_CONTENT_CHARS", 5):
            self.pipe.ingest_text("0123456789", filename="a.txt")
        doc = next(iter(self.pipe._documents.values()))
        self.assertEqual(doc.content, "01234")

    def test_max_docs_evicts_oldest(self):
        with mock.patch.object(dp.DocumentPipeline, "MAX_DOCS", 2):
            self.pipe.ingest_text("one", filename="1.txt")
            self.pipe.ingest_text("two", filename="2.txt")
            self.pipe.ingest_text("three", filename="3.txt")
        self.assertEqual(len(self.pipe._documents), 2)
        names = sorted(d.filename for d in self.pipe._documents.values())
        self.assertEqual(names, ["2.txt", "3.txt"])

    def test_ingest_file_missing(self):
        with self.assertRaises(FileNotFoundError):
            self.pipe.ingest_file(str(self.dir / "nope.txt"))

    def test_ingest_file_too_large(self):
        big = self.dir / "big.txt"
        big.write_bytes(b"x" * 100)
        with mock.patch.object(dp.DocumentPipeline, "MAX_FILE_BYTES", 10):
            with self.assertRaises(ValueError):
                self.pipe.ingest_file(str(big))

    def test_ingest_file_success(self):
        f = self.dir / "hello.txt"
        f.write_text("hello there", encoding="utf-8")
        result = self.pipe.ingest_file(str(f))
        self.assertEqual(result["filename"], "hello.txt")
        self.assertEqual(result["words"], 2)


class QueryTests(Base):
    def setUp(self):
        super().setUp()
        self.alpha = self.pipe.ingest_text("alpha beta gamma", filename="alpha.txt")["doc_id"]
        self.beta = self.pipe.ingest_text("delta epsilon", filename="beta.txt")["doc_id"]

    def test_get_document(self):
        doc = self.pipe.get_document(self.alpha)
        self.assertEqual(doc["filename"], "alpha.txt")
        self.assertIn("preview", doc)
        self.assertIsNone(self.pipe.get_document("missing"))

    def test_search(self):
        results = self.pipe.search_documents("alpha")
        self.assertEqual(results[0]["doc_id"], self.alpha)
        self.assertEqual(results[0]["score"], 1.0)

    def test_search_limit(self):
        results = self.pipe.search_documents("alpha delta", limit=1)
        self.assertEqual(len(results), 1)

    def test_search_partial_overlap_score(self):
        results = self.pipe.search_documents("alpha nope")
        self.assertEqual(results[0]["score"], 0.5)

    def test_delete_document(self):
        self.assertTrue(self.pipe.delete_document(self.alpha))
        self.assertFalse(self.pipe.delete_document(self.alpha))

    def test_list_documents(self):
        items = self.pipe.list_documents()
        self.assertEqual(len(items), 2)
        self.assertIn("words", items[0])

    def test_list_documents_limit(self):
        self.assertEqual(len(self.pipe.list_documents(limit=1)), 1)

    def test_stats(self):
        stats = self.pipe.get_stats()
        self.assertEqual(stats["total_documents"], 2)
        self.assertEqual(stats["by_type"], {"text": 2})
        self.assertGreater(stats["total_words"], 0)


class FactoryTests(unittest.TestCase):
    def test_factory_singleton(self):
        with mock.patch.object(dp, "_pipeline", None), \
                mock.patch.object(dp.DocumentPipeline, "__init__", return_value=None):
            first = dp.get_doc_pipeline()
            self.assertIs(first, dp.get_doc_pipeline())
