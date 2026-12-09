"""Deep tests for orbit/orbit/core/code_reviewer.py (Loop 72)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def crm(tmp_path, monkeypatch):
    import orbit.orbit.core.code_reviewer as mod

    monkeypatch.setattr(mod, "DATA_DIR", tmp_path / "reviews")
    (tmp_path / "reviews").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(mod, "_code_reviewer", None)
    return mod


class TestExtractAndSyntax:
    def test_extract_code_blocks(self, crm):
        text = "before\n```python\nprint(1)\n```\nmiddle\n```js\nlet x = 1;\n```"
        assert crm.extract_code_blocks(text) == ["print(1)", "let x = 1;"]

    def test_extract_skips_empty_blocks(self, crm):
        assert crm.extract_code_blocks("```python\n\n```") == []

    def test_extract_without_fence(self, crm):
        assert crm.extract_code_blocks("just prose") == []

    def test_valid_python(self, crm):
        assert crm.verify_python_syntax("x = 1") == (True, "")

    def test_syntax_error(self, crm):
        ok, message = crm.verify_python_syntax("def broken(")
        assert ok is False
        assert "line" in message

    def test_null_byte_value_error(self, crm, monkeypatch):
        def raise_value_error(code):
            raise ValueError("bad source")

        monkeypatch.setattr(crm.ast, "parse", raise_value_error)
        ok, message = crm.verify_python_syntax("\x00")
        assert ok is False
        assert message == "bad source"

    def test_null_byte_syntax_error(self, crm):
        ok, message = crm.verify_python_syntax("\x00")
        assert ok is False
        assert "null bytes" in message


class TestPatterns:
    def test_check_line_multiple_matches(self, crm):
        issues = crm._check_line('api_key = "abc"', 3, "f.py", crm.SECRET_PATTERNS, "security", "critical")
        assert len(issues) == 2
        assert {i.message for i in issues} == {"Hardcoded API key", "Possible hardcoded key"}
        assert all(i.line == 3 and i.file == "f.py" for i in issues)

    @pytest.mark.parametrize(
        "category,severity",
        [
            ("security", "critical"),
            ("bug", "high"),
            ("safety", "high"),
            ("style", "low"),
            ("quality", "low"),
            ("other", "medium"),
        ],
    )
    def test_classify_severity(self, crm, category, severity):
        assert crm._classify_severity(category) == severity


class TestReview:
    def _review(self, crm, content, path="file.py", project="p"):
        return crm.CodeReviewer().review([{"path": path, "content": content}], project_name=project)

    def test_clean_file_passes(self, crm):
        report = self._review(crm, "x = 1\nprint(x)")
        assert report["total_issues"] == 0
        assert report["summary"]["pass"] is True
        assert report["summary"]["score"] == 100

    def test_secret_patterns(self, crm):
        content = "\n".join(
            [
                'password = "p"',
                'secret = "s"',
                'api_key = "k"',
                'token = "t"',
                'key = "v"',
            ]
        )
        report = self._review(crm, content)
        messages = {i["message"] for i in report["issues"]}
        assert "Hardcoded password" in messages
        assert "Hardcoded secret" in messages
        assert "Hardcoded API key" in messages
        assert "Hardcoded token" in messages
        assert "Possible hardcoded key" in messages

    def test_sql_patterns(self, crm):
        content = "\n".join(
            [
                'cur = f"SELECT {x}".execute()',
                'cur.execute("SELECT %s" % x)',
                "raw_sql = build(x)",
            ]
        )
        report = self._review(crm, content)
        messages = {i["message"] for i in report["issues"]}
        assert "f-string in SQL execute" in messages
        assert "String formatting in SQL" in messages
        assert "Raw SQL assignment" in messages

    def test_safety_patterns(self, crm):
        content = "\n".join(["eval(x)", "exec(y)", "__import__('os')", "pickle.loads(data)"])
        report = self._review(crm, content)
        messages = {i["message"] for i in report["issues"]}
        assert "Use of eval()" in messages
        assert "Use of exec()" in messages
        assert "Use of __import__()" in messages
        assert "Unsafe deserialization" in messages

    def test_bug_patterns(self, crm):
        content = "\n".join(
            [
                "except:",
                "def a(x=[]):",
                "def b(x={}):",
                "    pass",
                "    class Empty():",
            ]
        )
        report = self._review(crm, content)
        messages = {i["message"] for i in report["issues"]}
        assert "Bare except clause" in messages
        assert "Mutable default argument (list)" in messages
        assert "Mutable default argument (dict)" in messages
        assert "Stub code (pass)" in messages
        assert "Empty class definition" in messages

    def test_long_file_and_todo(self, crm):
        content = "x = 1\n" * 500 + "TODO: finish"
        report = self._review(crm, content, project="long")
        messages = {i["message"] for i in report["issues"]}
        assert "File exceeds 500 lines" in messages
        assert "Contains TODO marker" in messages
        todo = next(i for i in report["issues"] if i["message"] == "Contains TODO marker")
        assert todo["line"] == content.find("TODO") + 1

    def test_missing_fields_are_defaulted(self, crm):
        report = crm.CodeReviewer().review([{}], project_name="blank")
        assert report["files_reviewed"] == 1
        assert report["issues"] == []

    def test_multiple_files_and_score(self, crm):
        report = crm.CodeReviewer().review(
            [
                {"path": "a.py", "content": "eval(x)"},
                {"path": "b.py", "content": "    pass"},
            ],
            project_name="multi",
        )
        assert report["files_reviewed"] == 2
        assert report["total_issues"] == 2
        assert report["summary"]["by_severity"] == {"high": 2}
        assert report["summary"]["score"] == 90

    def test_severity_distribution(self, crm):
        report = self._review(crm, 'password = "p"')
        assert report["summary"]["by_category"] == {"security": 1}
        assert report["summary"]["by_severity"] == {"critical": 1}

    def test_review_code_python(self, crm):
        report = crm.CodeReviewer().review_code("eval(x)", language="python")
        assert report["project_name"] == "inline"
        assert report["issues"][0]["file"] == "snippet.py"

    def test_review_code_unknown_language(self, crm):
        report = crm.CodeReviewer().review_code("x = 1", language="ruby")
        assert report["issues"] == []
        assert report["files_reviewed"] == 1
        # The report itself does not expose the path for clean files, so check via stored report.
        assert crm.CodeReviewer().review_code("eval(x)", language="ruby")["issues"][0]["file"] == "snippet.txt"


class TestReports:
    def test_get_report(self, crm):
        reviewer = crm.CodeReviewer()
        reviewer.review([{"path": "a.py", "content": "eval(x)"}], project_name="proj")
        assert reviewer.get_report("proj")["total_issues"] == 1
        assert reviewer.get_report("missing") is None

    def test_list_reports(self, crm):
        reviewer = crm.CodeReviewer()
        reviewer.review([{"path": "a.py", "content": "x = 1"}], project_name="one")
        reviewer.review([{"path": "b.py", "content": "x = 1"}], project_name="two")
        assert set(reviewer.list_reports()) == {"one", "two"}

    def test_reset(self, crm):
        reviewer = crm.CodeReviewer()
        reviewer.review([{"path": "a.py", "content": "x = 1"}], project_name="one")
        reviewer.reset()
        assert reviewer.list_reports() == []


class TestSaveLoad:
    def _seed(self, crm):
        reviewer = crm.CodeReviewer()
        reviewer.review([{"path": "a.py", "content": "eval(x)"}], project_name="proj")
        return reviewer

    def test_save_and_load_default(self, crm):
        reviewer = self._seed(crm)
        reviewer.save()
        reloaded = crm.CodeReviewer()
        reloaded.load()
        assert reloaded.get_report("proj")["total_issues"] == 1

    def test_save_explicit_path(self, crm, tmp_path):
        reviewer = self._seed(crm)
        reviewer.save(filepath=str(tmp_path / "custom.json"))
        assert (tmp_path / "custom.json").exists()

    def test_save_refuses_outside_path(self, crm):
        reviewer = self._seed(crm)
        assert reviewer.save(filepath="C:\\Windows\\System32\\evil.json") is False

    def test_save_failure_is_swallowed(self, crm, tmp_path):
        reviewer = self._seed(crm)
        blocker = tmp_path / "blocker"
        blocker.write_text("x", encoding="utf-8")
        crm.DATA_DIR = blocker
        assert reviewer.save() is False

    def test_load_explicit_path(self, crm, tmp_path):
        path = tmp_path / "custom.json"
        reviewer = self._seed(crm)
        reviewer.save(filepath=str(path))
        reloaded = crm.CodeReviewer()
        reloaded.load(filepath=str(path))
        assert reloaded.get_report("proj") is not None

    def test_load_refuses_outside_path(self, crm):
        reviewer = crm.CodeReviewer()
        assert reviewer.load(filepath="C:\\Windows\\System32\\evil.json") is None
        assert reviewer.list_reports() == []

    def test_load_missing_file(self, crm):
        reviewer = crm.CodeReviewer()
        reviewer.load()
        assert reviewer.list_reports() == []

    def test_load_corrupt_file(self, crm):
        (crm.DATA_DIR / "review_reports.json").write_text("{bad", encoding="utf-8")
        reviewer = crm.CodeReviewer()
        reviewer.load()
        assert reviewer.list_reports() == []

    def test_saved_payload_shape(self, crm):
        reviewer = self._seed(crm)
        reviewer.save()
        raw = json.loads((crm.DATA_DIR / "review_reports.json").read_text(encoding="utf-8"))
        assert raw["proj"]["files_reviewed"] == 1
        assert raw["proj"]["issues"][0]["message"] == "Use of eval()"


class TestSingleton:
    def test_singleton(self, crm):
        first = crm.get_code_reviewer()
        second = crm.get_code_reviewer()
        assert first is second
        assert isinstance(first, crm.CodeReviewer)
