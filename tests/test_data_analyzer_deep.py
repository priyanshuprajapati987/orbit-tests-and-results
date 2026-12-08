"""Deep tests for orbit/orbit/core/data_analyzer.py (Loop 71)."""

from __future__ import annotations

import csv
import json
import sys
import types

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def dam(tmp_path, monkeypatch):
    import orbit.orbit.core.data_analyzer as da

    monkeypatch.setattr(da, "_analyzer", None)
    return da


def _analyzer(dam):
    return dam.DataAnalyzer()


def _write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


class _Decision:
    def __init__(self, allowed, reason=""):
        self.allowed = allowed
        self.reason = reason


class TestGateAndSize:
    def test_gate_allowed(self, dam, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "orbit.orbit.core.policy_engine.get_policy_engine",
            lambda: type("P", (), {"check_path": lambda self, p, mutate=False: _Decision(True)})(),
        )
        assert _analyzer(dam)._gate_read(str(tmp_path / "f.csv")) is None

    def test_gate_blocked(self, dam, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "orbit.orbit.core.policy_engine.get_policy_engine",
            lambda: type("P", (), {"check_path": lambda self, p, mutate=False: _Decision(False, "nope")})(),
        )
        assert _analyzer(dam)._gate_read(str(tmp_path / "f.csv")) == "Access blocked by ToolGate: nope"

    def test_gate_blocked_without_reason(self, dam, tmp_path, monkeypatch):
        path = str(tmp_path / "f.csv")
        monkeypatch.setattr(
            "orbit.orbit.core.policy_engine.get_policy_engine",
            lambda: type("P", (), {"check_path": lambda self, p, mutate=False: _Decision(False)})(),
        )
        assert _analyzer(dam)._gate_read(path) == f"Access blocked by ToolGate: {path}"

    def test_gate_exception_ignored(self, dam, tmp_path, monkeypatch):
        def boom():
            raise RuntimeError("no policy")

        monkeypatch.setattr("orbit.orbit.core.policy_engine.get_policy_engine", boom)
        assert _analyzer(dam)._gate_read(str(tmp_path / "f.csv")) is None

    def test_check_size_oversized(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer.MAX_FILE_BYTES = 1
        path = tmp_path / "big.csv"
        path.write_text("abc", encoding="utf-8")
        assert "File too large" in analyzer._check_size(str(path))

    def test_check_size_missing_file(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        assert analyzer._check_size(str(tmp_path / "missing.csv")) is None


class TestLoadCsv:
    def test_blocked(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: "blocked"
        assert analyzer.load_csv(str(tmp_path / "x.csv")) == {"error": "blocked"}

    def test_oversized(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        analyzer._check_size = lambda p: "too big"
        assert analyzer.load_csv(str(tmp_path / "x.csv")) == {"error": "too big"}

    def test_missing(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        analyzer._check_size = lambda p: None
        assert analyzer.load_csv(str(tmp_path / "missing.csv"))["error"].startswith("File not found")

    def test_read_exception(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        analyzer._check_size = lambda p: None
        # Passing a directory makes open() raise IsADirectoryError.
        result = analyzer.load_csv(str(tmp_path))
        assert "error" in result

    def test_success_with_limit(self, dam, tmp_path):
        path = tmp_path / "data.csv"
        _write_csv(path, [{"name": "a", "val": "10"}, {"name": "b", "val": "20"}])
        result = _analyzer(dam).load_csv(str(path), limit=1)
        assert result["rows"] == 1
        assert result["columns"] == 2

    def test_bad_encoding_is_replaced(self, dam, tmp_path):
        path = tmp_path / "latin.csv"
        path.write_bytes(b"name,val\ncaf\xe9,1\n")
        result = _analyzer(dam).load_csv(str(path))
        assert result["rows"] == 1


class TestLoadExcel:
    def _fake_openpyxl(self, sheets, monkeypatch):
        class Sheet:
            def __init__(self, rows):
                self._rows = rows

            def iter_rows(self, values_only=True):
                return iter(self._rows)

        class Workbook:
            def __init__(self):
                self.sheetnames = list(sheets)
                self._sheets = {name: Sheet(rows) for name, rows in sheets.items()}
                self.closed = False

            def __getitem__(self, name):
                return self._sheets[name]

            def close(self):
                self.closed = True

        workbook = Workbook()
        fake = types.ModuleType("openpyxl")
        fake.load_workbook = lambda *a, **k: workbook
        monkeypatch.setitem(sys.modules, "openpyxl", fake)
        return workbook

    def test_blocked(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: "blocked"
        assert analyzer.load_excel(str(tmp_path / "x.xlsx")) == {"error": "blocked"}

    def test_oversized(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        analyzer._check_size = lambda p: "too big"
        assert analyzer.load_excel(str(tmp_path / "x.xlsx")) == {"error": "too big"}

    def test_openpyxl_missing(self, dam, tmp_path, monkeypatch):
        monkeypatch.setitem(sys.modules, "openpyxl", None)
        result = _analyzer(dam).load_excel(str(tmp_path / "x.xlsx"))
        assert "openpyxl not installed" in result["error"]

    def test_missing_file(self, dam, tmp_path, monkeypatch):
        self._fake_openpyxl({"Sheet1": []}, monkeypatch)
        result = _analyzer(dam).load_excel(str(tmp_path / "missing.xlsx"))
        assert result["error"].startswith("File not found")

    def test_success(self, dam, tmp_path, monkeypatch):
        workbook = self._fake_openpyxl(
            {"Sheet1": [("a", "b"), (1, 2), (3, None)]}, monkeypatch
        )
        path = tmp_path / "book.xlsx"
        path.write_text("stub", encoding="utf-8")
        result = _analyzer(dam).load_excel(str(path))
        assert result["file"] == "book.xlsx"
        sheet = result["sheets"]["Sheet1"]
        assert sheet["rows"] == 2
        assert sheet["column_stats"]["b"]["null_count"] == 1
        assert workbook.closed is True

    def test_sheet_without_headers(self, dam, tmp_path, monkeypatch):
        self._fake_openpyxl({"Sheet1": [()]}, monkeypatch)
        path = tmp_path / "book.xlsx"
        path.write_text("stub", encoding="utf-8")
        result = _analyzer(dam).load_excel(str(path))
        assert result["sheets"]["Sheet1"]["rows"] == 0

    def test_exception(self, dam, tmp_path, monkeypatch):
        fake = types.ModuleType("openpyxl")

        def boom(*a, **k):
            raise ValueError("bad workbook")

        fake.load_workbook = boom
        monkeypatch.setitem(sys.modules, "openpyxl", fake)
        path = tmp_path / "book.xlsx"
        path.write_text("stub", encoding="utf-8")
        assert _analyzer(dam).load_excel(str(path)) == {"error": "bad workbook"}

    def test_row_limit_breaks_at_10000(self, dam, tmp_path, monkeypatch):
        import itertools

        rows = itertools.chain([("a",)], ((i,) for i in range(10001)))
        self._fake_openpyxl({"Sheet1": rows}, monkeypatch)
        path = tmp_path / "book.xlsx"
        path.write_text("stub", encoding="utf-8")
        result = _analyzer(dam).load_excel(str(path))
        assert result["sheets"]["Sheet1"]["rows"] == 10000


class TestAnalyze:
    def test_empty(self, dam):
        assert _analyzer(dam)._analyze([], "empty") == {"rows": 0, "columns": 0, "name": "empty"}

    def test_numeric(self, dam):
        analyzer = _analyzer(dam)
        result = analyzer._analyze([{"v": "1,000"}, {"v": "2"}, {"v": "3"}, {"v": "4"}, {"v": "5"}], "n")
        stats = result["column_stats"]["v"]
        assert stats["type"] == "numeric"
        assert stats["min"] == 2.0
        assert stats["max"] == 1000.0
        assert stats["sum"] == 1014.0

    def test_text_unique_over_cap(self, dam):
        analyzer = _analyzer(dam)
        analyzer.MAX_UNIQUE_TRACKED = 2
        result = analyzer._analyze([{"t": "a"}, {"t": "b"}, {"t": "c"}, {"t": "d"}], "t")
        assert result["column_stats"]["t"]["unique_count"] == ">2"

    def test_text_top_values(self, dam):
        result = _analyzer(dam)._analyze(
            [{"t": "a"}, {"t": "a"}, {"t": "b"}, {"t": "c"}], "t"
        )
        stats = result["column_stats"]["t"]
        assert stats["type"] == "text"
        assert stats["unique_count"] == 3
        assert stats["top_values"]["a"] == 2

    def test_nulls_and_unsorted_columns(self, dam):
        result = _analyzer(dam)._analyze([{"a": None, "b": "x"}, {"a": None, "b": "y"}], "n")
        assert result["column_stats"]["a"]["count"] == 0
        assert result["column_stats"]["a"]["null_count"] == 2
        assert result["column_stats"]["a"]["unique_count"] == 0


class TestExportSummary:
    def test_blocked(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: "blocked"
        assert analyzer.export_summary(str(tmp_path / "x.csv")) == "blocked"

    def test_unsupported(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        assert "Unsupported file type" in analyzer.export_summary(str(tmp_path / "x.txt")).split(":")[0]

    def test_csv_success(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        path = tmp_path / "data.csv"
        _write_csv(path, [{"v": "1"}])
        text = analyzer.export_summary(str(path))
        assert json.loads(text)["rows"] == 1

    def test_csv_error(self, dam, tmp_path):
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        result = analyzer.export_summary(str(tmp_path / "missing.csv"))
        assert result.startswith("File not found")

    def test_excel_branch(self, dam, tmp_path, monkeypatch):
        fake = types.ModuleType("openpyxl")

        class Workbook:
            sheetnames = []

            def close(self):
                pass

        fake.load_workbook = lambda *a, **k: Workbook()
        monkeypatch.setitem(sys.modules, "openpyxl", fake)
        analyzer = _analyzer(dam)
        analyzer._gate_read = lambda p: None
        path = tmp_path / "book.xlsx"
        path.write_text("stub", encoding="utf-8")
        text = analyzer.export_summary(str(path))
        assert json.loads(text)["sheets"] == {}


class TestSingleton:
    def test_singleton(self, dam):
        first = dam.get_analyzer()
        second = dam.get_analyzer()
        assert first is second
        assert isinstance(first, dam.DataAnalyzer)
