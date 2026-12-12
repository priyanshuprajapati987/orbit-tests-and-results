"""Deep tests for orbit/orbit/tools/pdf_reader.py (Loop 79/6)."""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from orbit.tools import pdf_reader as pr


class TempPdfBase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.pdf = self.dir / "doc.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fake")
        self.addCleanup(mock.patch.stopall)


def fake_pypdf(pages):
    page_objs = [types.SimpleNamespace(extract_text=lambda t=t: t) for t in pages]
    module = types.ModuleType("pypdf")

    class PdfReader:
        def __init__(self, path):
            self.path = path
            self.pages = page_objs

    module.PdfReader = PdfReader
    return module


class JavaVersionTests(unittest.TestCase):
    def test_reads_stderr(self):
        result = mock.Mock(stderr='openjdk version "17.0.1"', stdout="")
        with mock.patch.object(pr.subprocess, "run", return_value=result):
            self.assertEqual(pr._java_version(), "17.0.1")

    def test_reads_stdout_when_stderr_empty(self):
        result = mock.Mock(stderr="", stdout='java version "1.8.0_301"')
        with mock.patch.object(pr.subprocess, "run", return_value=result):
            self.assertEqual(pr._java_version(), "1.8.0_301")

    def test_no_version_line(self):
        result = mock.Mock(stderr="", stdout="nothing useful")
        with mock.patch.object(pr.subprocess, "run", return_value=result):
            self.assertIsNone(pr._java_version())

    def test_subprocess_error(self):
        with mock.patch.object(pr.subprocess, "run", side_effect=OSError("no java")):
            self.assertIsNone(pr._java_version())


class Java11PlusTests(unittest.TestCase):
    def test_missing_java(self):
        with mock.patch.object(pr, "_java_version", return_value=None):
            self.assertFalse(pr._java11plus())

    def test_modern_version(self):
        with mock.patch.object(pr, "_java_version", return_value="17.0.1"):
            self.assertTrue(pr._java11plus())

    def test_old_version(self):
        with mock.patch.object(pr, "_java_version", return_value="8"):
            self.assertFalse(pr._java11plus())

    def test_legacy_one_dot_version(self):
        with mock.patch.object(pr, "_java_version", return_value="1.8.0"):
            self.assertFalse(pr._java11plus())
        with mock.patch.object(pr, "_java_version", return_value="1.11.2"):
            self.assertTrue(pr._java11plus())

    def test_legacy_single_component(self):
        with mock.patch.object(pr, "_java_version", return_value="1"):
            self.assertFalse(pr._java11plus())

    def test_unparsable_version(self):
        with mock.patch.object(pr, "_java_version", return_value="banana"):
            self.assertFalse(pr._java11plus())


class OpenDataLoaderTests(TempPdfBase):
    def _fake_module(self, write_md=True, write_json=True, raw=None):
        module = types.ModuleType("opendataloader_pdf")

        def convert(input_path, output_dir, format, quiet):
            out = Path(output_dir)
            if write_md:
                (out / "doc.md").write_text("# Title\n\nBody text", encoding="utf-8")
            if write_json:
                payload = raw if raw is not None else {
                    "metadata": {"pages": 3},
                    "elements": [{"type": "table"}, {"type": "figure"}],
                }
                (out / "doc.json").write_text(json.dumps(payload), encoding="utf-8")

        module.convert = convert
        return module

    def test_reads_markdown_and_metadata(self):
        with mock.patch.dict(sys.modules, {"opendataloader_pdf": self._fake_module()}):
            result = pr._read_with_opendataloader(str(self.pdf))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["engine"], "opendataloader")
        self.assertEqual(result["content"], "# Title\n\nBody text")
        self.assertEqual(result["metadata"]["pages"], 3)
        self.assertEqual(result["metadata"]["elements"], 2)
        self.assertTrue(result["metadata"]["has_tables"])
        self.assertTrue(result["metadata"]["has_images"])
        self.assertGreaterEqual(result["size_mb"], 0)

    def test_no_output_files(self):
        with mock.patch.dict(sys.modules, {"opendataloader_pdf": self._fake_module(False, False)}):
            result = pr._read_with_opendataloader(str(self.pdf))
        self.assertEqual(result["content"], "")
        self.assertEqual(result["metadata"], {})

    def test_missing_metadata_defaults(self):
        module = self._fake_module(raw={})
        with mock.patch.dict(sys.modules, {"opendataloader_pdf": module}):
            result = pr._read_with_opendataloader(str(self.pdf))
        self.assertEqual(result["metadata"], {
            "pages": 0, "elements": 0, "has_tables": False, "has_images": False,
        })


class PyPdf2Tests(TempPdfBase):
    def test_reads_pages_with_pypdf(self):
        with mock.patch.dict(sys.modules, {"pypdf": fake_pypdf(["Page one", "Page two"])}):
            result = pr._read_with_pypdf2(str(self.pdf))
        self.assertEqual(result["engine"], "pypdf2")
        self.assertEqual(result["content"], "Page one\n\n---\n\nPage two")
        self.assertEqual(result["metadata"]["pages"], 2)
        self.assertFalse(result["metadata"]["has_tables"])

    def test_falls_back_to_pypdf2_package(self):
        legacy = types.ModuleType("PyPDF2")
        legacy.PdfReader = fake_pypdf(["Legacy page"]).PdfReader
        with mock.patch.dict(sys.modules, {"pypdf": None, "PyPDF2": legacy}):
            result = pr._read_with_pypdf2(str(self.pdf))
        self.assertEqual(result["content"], "Legacy page")


class ReadPdfTests(TempPdfBase):
    def test_missing_file(self):
        result = pr.read_pdf(str(self.dir / "missing.pdf"))
        self.assertEqual(result["error"], f"PDF not found: {self.dir / 'missing.pdf'}")

    def test_non_pdf_suffix(self):
        txt = self.dir / "notes.txt"
        txt.write_text("hi", encoding="utf-8")
        result = pr.read_pdf(str(txt))
        self.assertEqual(result["error"], f"Not a PDF file: {txt}")

    def test_uses_opendataloader_when_java_available(self):
        with mock.patch.object(pr, "_java11plus", return_value=True), \
                mock.patch.object(pr, "_read_with_opendataloader", return_value={"engine": "odl"}) as odl, \
                mock.patch.object(pr.logger, "info") as info:
            result = pr.read_pdf(str(self.pdf))
        self.assertEqual(result, {"engine": "odl"})
        odl.assert_called_once()
        info.assert_called_once()

    def test_opendataloader_failure_falls_back(self):
        with mock.patch.object(pr, "_java11plus", return_value=True), \
                mock.patch.object(pr, "_read_with_opendataloader", side_effect=RuntimeError("bad")), \
                mock.patch.object(pr, "_read_with_pypdf2", return_value={"engine": "pypdf2"}), \
                mock.patch.object(pr.logger, "warning") as warn:
            result = pr.read_pdf(str(self.pdf))
        self.assertEqual(result, {"engine": "pypdf2"})
        warn.assert_called_once()

    def test_skips_opendataloader_without_java(self):
        with mock.patch.object(pr, "_java11plus", return_value=False), \
                mock.patch.object(pr, "_read_with_opendataloader") as odl, \
                mock.patch.object(pr, "_read_with_pypdf2", return_value={"engine": "pypdf2"}):
            result = pr.read_pdf(str(self.pdf))
        self.assertEqual(result, {"engine": "pypdf2"})
        odl.assert_not_called()

    def test_both_engines_fail(self):
        with mock.patch.object(pr, "_java11plus", return_value=False), \
                mock.patch.object(pr, "_read_with_pypdf2", side_effect=RuntimeError("nope")):
            result = pr.read_pdf(str(self.pdf))
        self.assertEqual(result["error"], "Failed to read PDF: nope")

    def test_uppercase_suffix_accepted(self):
        upper = self.dir / "DOC.PDF"
        upper.write_bytes(b"%PDF")
        with mock.patch.object(pr, "_java11plus", return_value=False), \
                mock.patch.object(pr, "_read_with_pypdf2", return_value={"engine": "pypdf2"}):
            self.assertEqual(pr.read_pdf(str(upper))["engine"], "pypdf2")


class EditTests(unittest.TestCase):
    def test_edit_returns_guidance(self):
        result = pr.edit_pdf_text("x.pdf", "change title")
        self.assertEqual(result["status"], "info")
        self.assertIn("message", result)
        self.assertIn("note", result)


if __name__ == "__main__":
    unittest.main()
