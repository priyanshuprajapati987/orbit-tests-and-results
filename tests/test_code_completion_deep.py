"""Deep tests for orbit/orbit/tools/code_completion.py (Loop 80/1)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.tools import code_completion as cc


class LanguageTests(unittest.TestCase):
    def test_known_extensions(self):
        self.assertEqual(cc.detect_language("a.py"), "python")
        self.assertEqual(cc.detect_language("a.JSX"), "javascript")
        self.assertEqual(cc.detect_language("a.ts"), "typescript")
        self.assertEqual(cc.detect_language("a.rs"), "rust")

    def test_unknown_extension(self):
        self.assertEqual(cc.detect_language("a.xyz"), "text")


class PatternTests(unittest.TestCase):
    def test_python_patterns(self):
        self.assertEqual(cc._get_pattern_suggestion("def foo():", "python"), "    pass\n")
        self.assertEqual(cc._get_pattern_suggestion("class Foo:", "python"), "    pass\n")
        self.assertEqual(cc._get_pattern_suggestion("if x:", "python"), "    pass\n")
        self.assertEqual(cc._get_pattern_suggestion("for i in xs:", "python"), "    pass\n")
        self.assertEqual(cc._get_pattern_suggestion("while x:", "python"), "    pass\n")
        self.assertIn("except", cc._get_pattern_suggestion("try:", "python"))
        self.assertEqual(cc._get_pattern_suggestion("with open(x):", "python"), "    pass\n")
        self.assertEqual(cc._get_pattern_suggestion("async def f():", "python"), "    pass\n")

    def test_empty_suggestion_patterns_return_none(self):
        self.assertIsNone(cc._get_pattern_suggestion("@decorator", "python"))
        self.assertIsNone(cc._get_pattern_suggestion("import os", "python"))
        self.assertIsNone(cc._get_pattern_suggestion("from os import path", "python"))
        self.assertIsNone(cc._get_pattern_suggestion("print(1)", "python"))
        self.assertIsNone(cc._get_pattern_suggestion("return 1", "python"))
        self.assertIsNone(cc._get_pattern_suggestion("__init__.py", "python"))

    def test_javascript_patterns(self):
        self.assertEqual(cc._get_pattern_suggestion("function f() {", "javascript"), "  \n}\n")
        self.assertIn("catch", cc._get_pattern_suggestion("try {", "javascript"))
        self.assertIn("constructor", cc._get_pattern_suggestion("class A {", "javascript"))

    def test_typescript_patterns(self):
        self.assertEqual(cc._get_pattern_suggestion("interface Props {", "typescript"), "  \n}\n")
        self.assertIsNone(cc._get_pattern_suggestion("type X = Y", "typescript"))

    def test_unknown_language(self):
        self.assertIsNone(cc._get_pattern_suggestion("def foo():", "cobol"))


class AnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.code = self.dir / "sample.py"
        self.code.write_text(
            "import os\nfrom pathlib import Path\n\n"
            "def foo():\n    pass\n\n"
            "async def bar() -> None:\n    pass\n\n"
            "class Baz:\n    pass\n\n"
            "plain text\n",
            encoding="utf-8",
        )
        self.engine = cc.CodeCompletionEngine()

    def test_parses_imports_functions_classes(self):
        result = self.engine._analyze_file(str(self.code))
        self.assertEqual(result["imports"], ["import os", "from pathlib import Path"])
        self.assertEqual(result["functions"], ["foo", "bar"])
        self.assertEqual(result["classes"], ["Baz"])
        self.assertEqual(result["language"], "python")

    def test_cache_hit(self):
        first = self.engine._analyze_file(str(self.code))
        second = self.engine._analyze_file(str(self.code))
        self.assertIs(first, second)

    def test_missing_file(self):
        result = self.engine._analyze_file(str(self.dir / "missing.py"))
        self.assertEqual(result["functions"], [])
        self.assertIn(str(self.dir / "missing.py"), self.engine._analyzed)

    def test_unreadable_file(self):
        with mock.patch("builtins.open", side_effect=OSError("denied")):
            result = self.engine._analyze_file(str(self.code))
        self.assertEqual(result["imports"], [])

    def test_eviction_at_capacity(self):
        self.engine._analyzed_max = 1
        self.engine._analyze_file(str(self.dir / "one.py"))
        self.engine._analyze_file(str(self.dir / "two.py"))
        self.assertEqual(list(self.engine._analyzed), [str(self.dir / "two.py")])

    def test_clear_specific_and_all(self):
        self.engine._analyze_file(str(self.code))
        self.engine.clear_cache(str(self.code))
        self.assertEqual(self.engine._analyzed, {})
        self.engine._analyze_file(str(self.code))
        self.engine.clear_cache()
        self.assertEqual(self.engine._analyzed, {})


class CompleteLineTests(unittest.TestCase):
    def setUp(self):
        self.engine = cc.CodeCompletionEngine()

    def test_pattern_completion(self):
        self.assertEqual(self.engine.complete_line("x.py", "def f():", 1), "    pass\n")

    def test_import_prefix_python(self):
        result = self.engine.complete_line("x.py", "import", 1)
        self.assertEqual(result, " os")

    def test_from_prefix_python(self):
        self.assertIsNotNone(self.engine.complete_line("x.py", "from", 1))

    def test_import_prefix_javascript(self):
        self.assertIn("React", self.engine.complete_line("x.js", "import", 1))

    def test_import_prefix_typescript(self):
        self.assertIn("React", self.engine.complete_line("x.ts", "import", 1))

    def test_import_prefix_unknown_language(self):
        self.assertIsNone(self.engine.complete_line("x.txt", "import", 1))

    def test_super_init_suggestion(self):
        self.assertEqual(self.engine.complete_line("x.py", "        super().__init__()", 5), "")

    def test_main_guard_suggestion(self):
        result = self.engine.complete_line("x.py", "", 15, context_before=["x = 1"])
        self.assertIn("if __name__", result)

    def test_main_guard_skipped_when_present(self):
        self.assertIsNone(
            self.engine.complete_line("x.py", "", 15, context_before=["if __name__ == '__main__':"])
        )

    def test_no_main_guard_before_line_ten(self):
        self.assertIsNone(self.engine.complete_line("x.py", "", 5))

    def test_no_main_guard_when_context_after(self):
        self.assertIsNone(self.engine.complete_line("x.py", "", 15, context_after=["x = 1"]))

    def test_no_suggestion(self):
        self.assertIsNone(self.engine.complete_line("x.py", "x = 1", 1))


class SuggestCompletionsTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.code = self.dir / "mod.py"
        self.code.write_text(
            "import os\nimport json\n\ndef fetch_data():\n    pass\n\nclass Fetcher:\n    pass\n",
            encoding="utf-8",
        )
        self.engine = cc.CodeCompletionEngine()

    def test_import_matches(self):
        lines = ["import js"]
        results = self.engine.suggest_completions(str(self.code), 1, len("import js"), lines)
        imports = [r for r in results if r["type"] == "import"]
        self.assertEqual(imports[0]["detail"], "import json")
        self.assertEqual(imports[0]["text"], "son")

    def test_import_prefix_with_space_returns_full_import(self):
        lines = ["import "]
        results = self.engine.suggest_completions(str(self.code), 1, len("import "), lines)
        imports = [r for r in results if r["type"] == "import"]
        self.assertEqual(imports[0]["text"], "import os")

    def test_function_and_class_matches(self):
        lines = ["def fet"]
        results = self.engine.suggest_completions(str(self.code), 1, len("def fet"), lines)
        types = {r["type"] for r in results}
        self.assertIn("function", types)
        self.assertIn("class", types)
        fn = [r for r in results if r["type"] == "function"][0]
        self.assertEqual(fn["text"], "ch_data")
        self.assertEqual(fn["detail"], "def fetch_data(...)")

    def test_variable_matches(self):
        lines = ["alpha = 1", "al"]
        results = self.engine.suggest_completions(str(self.code), 2, 2, lines)
        variables = [r for r in results if r["type"] == "variable"]
        self.assertEqual(variables[0]["text"], "pha")
        self.assertEqual(variables[0]["detail"], "alpha")

    def test_private_variables_skipped(self):
        lines = ["_hidden = 1", "_h"]
        results = self.engine.suggest_completions(str(self.code), 2, 2, lines)
        self.assertEqual([r for r in results if r["type"] == "variable"], [])

    def test_keyword_matches(self):
        lines = ["ret"]
        results = self.engine.suggest_completions(str(self.code), 1, 3, lines)
        keywords = [r for r in results if r["type"] == "keyword"]
        self.assertEqual(keywords[0]["text"], "urn ")
        self.assertEqual(keywords[0]["detail"], "return")

    def test_javascript_keywords(self):
        lines = ["con"]
        results = self.engine.suggest_completions("x.js", 1, 3, lines)
        self.assertTrue(any(r["detail"] == "const" for r in results))

    def test_empty_lines(self):
        self.assertEqual(self.engine.suggest_completions(str(self.code), 1, 0, []), [])

    def test_results_limited_to_ten(self):
        lines = [f"var{i} = {i}" for i in range(20)] + [""]
        results = self.engine.suggest_completions(str(self.code), 21, 0, lines)
        self.assertLessEqual(len(results), 10)

    def test_sorted_by_score(self):
        lines = ["al"]
        results = self.engine.suggest_completions(str(self.code), 1, 2, lines)
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))


class NextEditTests(unittest.TestCase):
    def setUp(self):
        self.engine = cc.CodeCompletionEngine()

    def test_fill_def_body(self):
        result = self.engine.suggest_next_edits("x.py", ["def foo():", ""])
        self.assertEqual(result[0]["type"], "fill_body")
        self.assertEqual(result[0]["line"], 1)

    def test_fill_def_body_at_eof(self):
        result = self.engine.suggest_next_edits("x.py", ["def foo():"])
        self.assertEqual(result[0]["type"], "fill_body")

    def test_add_docstring(self):
        result = self.engine.suggest_next_edits("x.py", ["def foo():", "    x = 1"])
        self.assertEqual(result[0]["type"], "add_docstring")

    def test_docstring_not_added_when_present(self):
        for next_line in ('    """Doc."""', "    '''Doc.'''", "    # comment"):
            self.assertEqual(self.engine.suggest_next_edits("x.py", ["def foo():", next_line]), [])

    def test_fill_class_body(self):
        result = self.engine.suggest_next_edits("x.py", ["class Foo:", ""])
        self.assertEqual(result[0]["type"], "fill_body")

    def test_add_init(self):
        result = self.engine.suggest_next_edits("x.py", ["class Foo:", "    x = 1"])
        self.assertEqual(result[0]["type"], "add_init")

    def test_init_not_added_when_present(self):
        result = self.engine.suggest_next_edits(
            "x.py", ["class Foo:", "    def __init__(self):", "        pass"]
        )
        self.assertEqual([r for r in result if r["type"] == "add_init"], [])

    def test_close_brace_javascript(self):
        result = self.engine.suggest_next_edits("x.js", ["function f() {", ""])
        self.assertEqual(result[0]["type"], "close_brace")
        self.assertEqual(result[0]["suggestion"], "}\n")

    def test_close_brace_typescript(self):
        result = self.engine.suggest_next_edits("x.ts", ["if (x) {", ""])
        self.assertEqual(result[0]["type"], "close_brace")

    def test_balanced_braces_no_suggestion(self):
        self.assertEqual(self.engine.suggest_next_edits("x.js", ["function f() {}", ""]), [])

    def test_plain_python_no_suggestions(self):
        self.assertEqual(self.engine.suggest_next_edits("x.py", ["x = 1"]), [])

    def test_non_python_language_ignores_def(self):
        self.assertEqual(self.engine.suggest_next_edits("x.txt", ["def foo():", ""]), [])


class SingletonTests(unittest.TestCase):
    def test_get_engine_caches(self):
        with mock.patch.object(cc, "_engine", None):
            first = cc.get_engine()
            second = cc.get_engine()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
