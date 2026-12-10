"""Deep tests for orbit/orbit/core/self_test.py (Loop 75/1)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import self_test as st


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(st, "DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.suite = st.ORBITSelfTest()

    def result(self, component="c", name="n", status="pass", msg=""):
        return st.TestResult(component, name, status, 1.0, msg)


class DataclassTests(unittest.TestCase):
    def test_defaults(self):
        r = st.TestResult("c", "n")
        self.assertEqual(r.status, "pending")
        self.assertEqual(r.latency_ms, 0.0)
        self.assertEqual(r.details, {})


class RunAllTests(Base):
    def test_run_all_summary_and_save(self):
        def fake_agents():
            return [self.result("agents", "a", "pass")]

        def fake_llm():
            return [self.result("llm", "l", "fail"), self.result("llm", "l2", "skip")]

        with mock.patch.object(self.suite, "_test_agents", fake_agents), \
                mock.patch.object(self.suite, "_test_llm_providers", fake_llm), \
                mock.patch.object(self.suite, "_test_connections", lambda: []), \
                mock.patch.object(self.suite, "_test_tools", lambda: [self.result("tool", "t", "pass")]), \
                mock.patch.object(self.suite, "_save_report") as save:
            report = self.suite.run_all()
        self.assertEqual(report["summary"]["total"], 4)
        self.assertEqual(report["summary"]["passed"], 2)
        self.assertEqual(report["summary"]["failed"], 1)
        self.assertEqual(report["summary"]["skipped"], 1)
        self.assertEqual(report["summary"]["score"], "2/4")
        self.assertEqual(len(report["results"]), 4)
        self.assertGreaterEqual(report["elapsed_ms"], 0)
        save.assert_called_once()


class AgentTests(Base):
    def test_registry_import_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.agents": None}):
            results = self.suite._test_agents()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "fail")
        self.assertEqual(results[0].name, "AGENT_REGISTRY")

    def test_agents_pass_fail_and_ctor_error(self):
        class HasRun:
            def _run(self):
                pass

        class HasPrompt:
            DEFAULT_PROMPT = "x"

        class Nothing:
            pass

        class Boom:
            def __init__(self):
                raise RuntimeError("ctor boom")

        registry = {"run": HasRun, "prompt": HasPrompt, "none": Nothing, "boom": Boom}
        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", registry):
            results = self.suite._test_agents()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["run"].status, "pass")
        self.assertEqual(by_name["prompt"].status, "pass")
        self.assertEqual(by_name["none"].status, "fail")
        self.assertIn("Missing _run", by_name["none"].message)
        self.assertEqual(by_name["boom"].status, "fail")
        self.assertIn("ctor boom", by_name["boom"].message)


class ProviderDispatchTests(Base):
    def test_statuses_and_exception(self):
        ok = lambda: (True, "ok")  # noqa: E731
        no = lambda: (False, "no key")  # noqa: E731
        with mock.patch.object(self.suite, "_test_ollama", ok), \
                mock.patch.object(self.suite, "_test_openrouter", no), \
                mock.patch.object(self.suite, "_test_gemini", ok), \
                mock.patch.object(self.suite, "_test_groq", no), \
                mock.patch.object(self.suite, "_test_cloudflare", side_effect=RuntimeError("boom")):
            results = self.suite._test_llm_providers()
        statuses = {r.name: r.status for r in results}
        self.assertEqual(statuses["ollama"], "pass")
        self.assertEqual(statuses["openrouter"], "skip")
        self.assertEqual(statuses["gemini"], "pass")
        self.assertEqual(statuses["groq"], "skip")
        self.assertEqual(statuses["cloudflare"], "fail")


class IndividualProviderTests(Base):
    def test_ollama_ok(self):
        resp = SimpleNamespace(status_code=200, json=lambda: {"models": [1, 2]})
        with mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x"), mock.patch(
            "requests.get", return_value=resp
        ):
            ok, msg = self.suite._test_ollama()
        self.assertTrue(ok)
        self.assertIn("2 models", msg)

    def test_ollama_http_error(self):
        resp = SimpleNamespace(status_code=500, json=lambda: {})
        with mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x"), mock.patch(
            "requests.get", return_value=resp
        ):
            ok, msg = self.suite._test_ollama()
        self.assertFalse(ok)
        self.assertIn("HTTP 500", msg)

    def test_ollama_exception(self):
        with mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x"), mock.patch(
            "requests.get", side_effect=RuntimeError("down")
        ):
            ok, msg = self.suite._test_ollama()
        self.assertFalse(ok)
        self.assertIn("down", msg)

    def test_openrouter_key(self):
        with mock.patch("orbit.orbit.config.decrypt_env", return_value="k"):
            self.assertEqual(self.suite._test_openrouter(), (True, "API key present"))
        with mock.patch("orbit.orbit.config.decrypt_env", return_value=""):
            self.assertFalse(self.suite._test_openrouter()[0])

    def test_gemini_key(self):
        with mock.patch("orbit.orbit.config.decrypt_env", return_value="k"):
            self.assertTrue(self.suite._test_gemini()[0])
        with mock.patch("orbit.orbit.config.decrypt_env", return_value=""):
            self.assertFalse(self.suite._test_gemini()[0])

    def test_groq_key(self):
        with mock.patch("orbit.orbit.config.GROQ_API_KEY", "k"):
            self.assertTrue(self.suite._test_groq()[0])
        with mock.patch("orbit.orbit.config.GROQ_API_KEY", ""):
            self.assertFalse(self.suite._test_groq()[0])

    def test_cloudflare_token(self):
        with mock.patch("orbit.orbit.config.CLOUDFLARE_API_TOKEN", "t"):
            self.assertTrue(self.suite._test_cloudflare()[0])
        with mock.patch("orbit.orbit.config.CLOUDFLARE_API_TOKEN", ""):
            self.assertFalse(self.suite._test_cloudflare()[0])


def _fake_qdrant():
    client = mock.MagicMock()
    client.get_collections.return_value = []
    mod = mock.MagicMock()
    mod.QdrantClient.return_value = client
    return mod, client


class ConnectionTests(Base):
    def test_all_ok(self):
        qmod, client = _fake_qdrant()
        resp = SimpleNamespace(ok=True)

        def fake_get(url, timeout=0):
            return resp

        with mock.patch.dict(sys.modules, {"qdrant_client": qmod}), \
                mock.patch("requests.get", side_effect=fake_get), \
                mock.patch("orbit.orbit.memory._load", return_value={"a": 1}):
            results = self.suite._test_connections()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["ollama"].status, "pass")
        self.assertEqual(by_name["qdrant"].status, "pass")
        self.assertEqual(by_name["mem0_json"].status, "pass")
        self.assertEqual(by_name["n8n"].status, "pass")
        self.assertIn("1 entries", by_name["mem0_json"].message)
        client.close.assert_called_once()

    def test_ollama_fail_n8n_skip(self):
        qmod, client = _fake_qdrant()

        def fake_get(url, timeout=0):
            if "5678" in url:
                raise RuntimeError("n8n down")
            return SimpleNamespace(ok=False)

        with mock.patch.dict(sys.modules, {"qdrant_client": qmod}), \
                mock.patch("requests.get", side_effect=fake_get), \
                mock.patch("orbit.orbit.memory._load", return_value={}):
            results = self.suite._test_connections()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["ollama"].status, "fail")
        self.assertEqual(by_name["n8n"].status, "skip")

    def test_ollama_connection_exception(self):
        qmod, _ = _fake_qdrant()

        def fake_get(url, timeout=0):
            if "api/tags" in url:
                raise RuntimeError("ollama unreachable")
            return SimpleNamespace(ok=True)

        with mock.patch.dict(sys.modules, {"qdrant_client": qmod}), \
                mock.patch("requests.get", side_effect=fake_get), \
                mock.patch("orbit.orbit.memory._load", return_value={}):
            results = self.suite._test_connections()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["ollama"].status, "fail")
        self.assertIn("ollama unreachable", by_name["ollama"].message)

    def test_qdrant_import_error(self):
        with mock.patch.dict(sys.modules, {"qdrant_client": None}), \
                mock.patch("requests.get", return_value=SimpleNamespace(ok=True)), \
                mock.patch("orbit.orbit.memory._load", return_value={}):
            results = self.suite._test_connections()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["qdrant"].status, "skip")
        self.assertIn("not installed", by_name["qdrant"].message)

    def test_qdrant_generic_error_and_close_error(self):
        qmod, client = _fake_qdrant()
        client.get_collections.side_effect = RuntimeError("qdrant down")
        client.close.side_effect = RuntimeError("close boom")
        with mock.patch.dict(sys.modules, {"qdrant_client": qmod}), \
                mock.patch("requests.get", return_value=SimpleNamespace(ok=True)), \
                mock.patch("orbit.orbit.memory._load", return_value={}):
            results = self.suite._test_connections()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["qdrant"].status, "fail")
        self.assertIn("qdrant down", by_name["qdrant"].message)

    def test_mem0_failure(self):
        qmod, _ = _fake_qdrant()
        with mock.patch.dict(sys.modules, {"qdrant_client": qmod}), \
                mock.patch("requests.get", return_value=SimpleNamespace(ok=True)), \
                mock.patch("orbit.orbit.memory._load", side_effect=RuntimeError("mem down")):
            results = self.suite._test_connections()
        by_name = {r.name: r for r in results}
        self.assertEqual(by_name["mem0_json"].status, "fail")


class ToolTests(Base):
    def test_all_tools_pass(self):
        cls = mock.MagicMock()
        mod = mock.MagicMock()
        mod.WebSearchTool = cls
        mod.FileTools = cls
        mod.EmailTool = cls
        mod.CalendarTool = cls
        mod.ComputerTool = cls
        mod.SecurityTool = cls
        mod.N8nTool = cls
        mod.NewsTool = cls
        with mock.patch("importlib.import_module", return_value=mod):
            results = self.suite._test_tools()
        self.assertEqual(len(results), 8)
        self.assertTrue(all(r.status == "pass" for r in results))

    def test_tool_failure(self):
        mod = mock.MagicMock()
        del mod.WebSearchTool
        mod.FileTools = mock.MagicMock(side_effect=RuntimeError("ctor boom"))
        with mock.patch("importlib.import_module", return_value=mod):
            results = self.suite._test_tools()
        self.assertTrue(any(r.status == "fail" for r in results))


class SaveReportTests(Base):
    def test_save_creates_file(self):
        report = {"summary": {"score": "1/1"}, "results": []}
        with mock.patch.object(st.logger, "info") as info:
            self.assertIsNone(self.suite._save_report(report))
        files = list(self.dir.glob("*.json"))
        self.assertEqual(len(files), 1)
        self.assertEqual(json.loads(files[0].read_text(encoding="utf-8"))[-1], report)
        info.assert_called_once()

    def test_save_appends_and_caps(self):
        report = {"summary": {"score": "1/1"}, "results": []}
        for _ in range(12):
            self.suite._save_report(report)
        files = list(self.dir.glob("*.json"))
        data = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(len(data), 10)

    def test_save_recovers_from_corrupt_file(self):
        today = st.datetime.now().strftime("%Y-%m-%d")
        (self.dir / f"{today}.json").write_text("not-json", encoding="utf-8")
        report = {"summary": {"score": "2/2"}, "results": []}
        self.suite._save_report(report)
        data = json.loads((self.dir / f"{today}.json").read_text(encoding="utf-8"))
        self.assertEqual(data, [report])

    def test_save_persistence_failure(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(st.logger, "error") as err:
            self.assertFalse(self.suite._save_report({"summary": {"score": "0"}, "results": []}))
        err.assert_called_once()


class LatestHistoryTests(Base):
    def test_latest_none(self):
        self.assertIsNone(self.suite.get_latest())

    def test_latest_returns_last(self):
        (self.dir / "2026-01-01.json").write_text(
            json.dumps([{"summary": {"score": "a"}}, {"summary": {"score": "b"}}]), encoding="utf-8"
        )
        self.assertEqual(self.suite.get_latest(), {"summary": {"score": "b"}})

    def test_latest_corrupt(self):
        (self.dir / "2026-01-01.json").write_text("bad", encoding="utf-8")
        self.assertIsNone(self.suite.get_latest())

    def test_latest_empty_list(self):
        (self.dir / "2026-01-01.json").write_text("[]", encoding="utf-8")
        self.assertIsNone(self.suite.get_latest())

    def test_history_skips_corrupt_and_limits(self):
        for day in range(3):
            (self.dir / f"2026-01-0{day}.json").write_text(
                json.dumps([{"summary": {"score": str(day)}}]), encoding="utf-8"
            )
        (self.dir / "2026-01-09.json").write_text("bad", encoding="utf-8")
        (self.dir / "2026-01-08.json").write_text("[]", encoding="utf-8")
        history = self.suite.get_history(days=10)
        self.assertEqual(len(history), 3)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(st, "_instance", None), \
                mock.patch.object(st.ORBITSelfTest, "__init__", return_value=None):
            first = st.get_self_test()
            self.assertIs(first, st.get_self_test())
