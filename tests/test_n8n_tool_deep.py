"""Deep tests for orbit/orbit/tools/n8n.py (Loop 77/1)."""

import json
import os
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import requests

from orbit.orbit.tools import n8n as n8n_tool


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.cfg = self.root / "n8n_config.json"
        patcher = mock.patch.object(n8n_tool, "app_root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {}, clear=False)
        env.start()
        os.environ.pop("N8N_API_KEY", None)
        os.environ.pop("N8N_BASE_URL", None)
        self.addCleanup(env.stop)

    def make(self):
        return n8n_tool.N8nTool()


class ConfigTests(Base):
    def test_defaults(self):
        tool = self.make()
        self.assertEqual(tool.base_url, "http://localhost:5678")
        self.assertEqual(tool.api_key, "")
        self.assertIsNone(tool._process)

    def test_config_file_url_applied(self):
        self.cfg.write_text(json.dumps({"n8n_url": "http://127.0.0.1:6000"}), encoding="utf-8")
        self.assertEqual(self.make().base_url, "http://127.0.0.1:6000")

    def test_config_file_unsafe_url_ignored(self):
        self.cfg.write_text(json.dumps({"n8n_url": "http://evil.example.com"}), encoding="utf-8")
        self.assertEqual(self.make().base_url, "http://localhost:5678")

    def test_config_file_api_key_warns_and_reads_env(self):
        self.cfg.write_text(
            json.dumps({"n8n_url": "http://127.0.0.1:5678", "n8n_api_key": "legacy"}),
            encoding="utf-8",
        )
        with mock.patch.dict("os.environ", {"N8N_API_KEY": "env-key"}), \
                warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            tool = self.make()
        self.assertEqual(tool.api_key, "env-key")
        self.assertTrue(any(issubclass(w.category, DeprecationWarning) for w in caught))

    def test_config_corrupt_json_ignored(self):
        self.cfg.write_text("not-json", encoding="utf-8")
        self.assertEqual(self.make().base_url, "http://localhost:5678")

    def test_config_oserror_ignored(self):
        self.cfg.write_text("{}", encoding="utf-8")
        with mock.patch("builtins.open", side_effect=OSError("denied")):
            self.assertEqual(self.make().base_url, "http://localhost:5678")

    def test_config_non_dict_json_ignored(self):
        self.cfg.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
        self.assertEqual(self.make().base_url, "http://localhost:5678")

    def test_env_url_applied(self):
        with mock.patch.dict("os.environ", {"N8N_BASE_URL": "http://127.0.0.1:7000"}):
            self.assertEqual(self.make().base_url, "http://127.0.0.1:7000")

    def test_env_url_unsafe_ignored(self):
        with mock.patch.dict("os.environ", {"N8N_BASE_URL": "http://169.254.169.254"}):
            self.assertEqual(self.make().base_url, "http://localhost:5678")

    def test_env_api_key_only(self):
        with mock.patch.dict("os.environ", {"N8N_API_KEY": "k"}):
            self.assertEqual(self.make().api_key, "k")


class ValidateUrlTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_valid_urls(self):
        for url in ("http://localhost:5678", "https://127.0.0.1/x", "http://0.0.0.0", "http://[::1]:80"):
            self.assertEqual(self.tool._validate_url(url), url)

    def test_bad_scheme(self):
        with self.assertRaises(ValueError):
            self.tool._validate_url("ftp://localhost/x")

    def test_remote_host_blocked(self):
        with self.assertRaises(ValueError):
            self.tool._validate_url("http://example.com")

    def test_invalid_ipv6_raises_value_error(self):
        with self.assertRaises(ValueError):
            self.tool._validate_url("http://[::1")


class SaveConfigTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_rejects_unsafe_url(self):
        result = self.tool.save_config(url="http://evil.example.com")
        self.assertFalse(result["success"])
        self.assertIn("SSRF", result["error"])
        self.assertFalse(self.cfg.exists())

    def test_writes_and_updates_state(self):
        self.assertIsNone(self.tool.save_config(url="http://127.0.0.1:6100", api_key="k1"))
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(cfg["n8n_url"], "http://127.0.0.1:6100")
        self.assertEqual(cfg["n8n_api_key"], "k1")
        self.assertEqual(self.tool.base_url, "http://127.0.0.1:6100")
        self.assertEqual(self.tool.api_key, "k1")

    def test_keeps_existing_when_omitted(self):
        self.tool.base_url = "http://127.0.0.1:6200"
        self.tool.api_key = "existing"
        self.tool.save_config()
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(cfg["n8n_url"], "http://127.0.0.1:6200")
        self.assertEqual(cfg["n8n_api_key"], "existing")


class HeadersStatusTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_headers_without_key(self):
        self.assertEqual(self.tool._headers(), {"Content-Type": "application/json"})

    def test_headers_with_key(self):
        self.tool.api_key = "secret"
        self.assertEqual(self.tool._headers()["X-N8N-API-KEY"], "secret")

    def test_status_ok(self):
        with mock.patch("requests.get", return_value=mock.Mock(status_code=200)):
            result = self.tool.check_status()
        self.assertTrue(result["online"])
        self.assertEqual(result["status_code"], 200)

    def test_status_non_200(self):
        with mock.patch("requests.get", return_value=mock.Mock(status_code=503)):
            self.assertFalse(self.tool.check_status()["online"])

    def test_status_timeout_returns_offline(self):
        with mock.patch("requests.get", side_effect=requests.Timeout("slow")):
            result = self.tool.check_status()
        self.assertFalse(result["online"])
        self.assertIn("npm install -g n8n", result["error"])


class StartTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_already_running(self):
        self.tool._process = mock.Mock()
        self.tool._process.poll.return_value = None
        self.assertEqual(self.tool.start_n8n(), "n8n already running.")

    def test_command_missing(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertIn("not found", self.tool.start_n8n())

    def test_starts_and_reports_online(self):
        with mock.patch("shutil.which", return_value="n8n"), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(n8n_tool.time, "sleep"):
            result = self.tool.start_n8n()
        self.assertIn("started successfully", result)
        popen.assert_called_once()

    def test_starts_but_not_ready(self):
        with mock.patch("shutil.which", return_value="n8n"), \
                mock.patch("subprocess.Popen"), \
                mock.patch.object(self.tool, "check_status", return_value={"online": False}), \
                mock.patch.object(n8n_tool.time, "sleep") as sleep:
            result = self.tool.start_n8n()
        self.assertIn("starting...", result)
        self.assertEqual(sleep.call_count, 30)

    def test_exception_reported(self):
        with mock.patch("shutil.which", side_effect=RuntimeError("boom")):
            self.assertIn("Failed to start", self.tool.start_n8n())


class WorkflowApiTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_list_ok_dict(self):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"data": [{"id": "1"}]}
        with mock.patch("requests.get", return_value=resp):
            self.assertEqual(self.tool.list_workflows(), [{"id": "1"}])

    def test_list_ok_non_dict(self):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = [{"id": "1"}]
        with mock.patch("requests.get", return_value=resp):
            self.assertEqual(self.tool.list_workflows(), [])

    def test_list_non_200(self):
        with mock.patch("requests.get", return_value=mock.Mock(status_code=500)):
            self.assertEqual(self.tool.list_workflows(), [])

    def test_list_exception(self):
        with mock.patch("requests.get", side_effect=RuntimeError("down")):
            self.assertEqual(self.tool.list_workflows(), [])

    def test_get_workflow_ok(self):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"data": {"id": "1"}}
        with mock.patch("requests.get", return_value=resp):
            self.assertEqual(self.tool.get_workflow("1"), {"id": "1"})

    def test_get_workflow_non_200(self):
        with mock.patch("requests.get", return_value=mock.Mock(status_code=404)):
            self.assertEqual(self.tool.get_workflow("1"), {})

    def test_get_workflow_exception(self):
        with mock.patch("requests.get", side_effect=RuntimeError("no")):
            self.assertEqual(self.tool.get_workflow("1"), {})

    def test_activate_ok(self):
        with mock.patch("requests.post", return_value=mock.Mock(status_code=200)):
            self.assertEqual(self.tool.activate_workflow("1"), {"success": True, "status": 200})

    def test_activate_failure_status(self):
        with mock.patch("requests.post", return_value=mock.Mock(status_code=403)):
            self.assertFalse(self.tool.activate_workflow("1")["success"])

    def test_activate_exception(self):
        with mock.patch("requests.post", side_effect=RuntimeError("boom")):
            result = self.tool.activate_workflow("1")
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "boom")

    def test_deactivate_ok(self):
        with mock.patch("requests.post", return_value=mock.Mock(status_code=200)):
            self.assertTrue(self.tool.deactivate_workflow("1")["success"])

    def test_deactivate_exception(self):
        with mock.patch("requests.post", side_effect=RuntimeError("boom")):
            self.assertFalse(self.tool.deactivate_workflow("1")["success"])

    def test_trigger_webhook_success(self):
        resp = mock.Mock(status_code=201, text="done")
        with mock.patch("requests.post", return_value=resp) as post:
            result = self.tool.trigger_webhook("hook", {"a": 1})
        self.assertTrue(result["success"])
        self.assertEqual(result["data"], "done")
        self.assertEqual(post.call_args.kwargs["json"], {"a": 1})

    def test_trigger_webhook_failure_status(self):
        with mock.patch("requests.post", return_value=mock.Mock(status_code=500, text="err")):
            self.assertFalse(self.tool.trigger_webhook("hook")["success"])

    def test_trigger_webhook_exception(self):
        with mock.patch("requests.post", side_effect=RuntimeError("boom")):
            self.assertEqual(self.tool.trigger_webhook("hook")["error"], "boom")


class TriggerByNameTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_not_found_lists_available(self):
        with mock.patch.object(self.tool, "list_workflows", return_value=[{"name": "Alpha"}]):
            result = self.tool.trigger_workflow_by_name("beta")
        self.assertIn("not found", result)
        self.assertIn("Alpha", result)

    def test_not_found_no_workflows(self):
        with mock.patch.object(self.tool, "list_workflows", return_value=[]):
            result = self.tool.trigger_workflow_by_name("beta")
        self.assertIn("No workflows available", result)

    def test_webhook_node_exact_type(self):
        wf = {
            "id": "w1",
            "name": "Deploy",
            "nodes": [
                {"type": "n8n-nodes-base.webhook", "parameters": {"path": "deploy-hook"}},
            ],
        }
        with mock.patch.object(self.tool, "list_workflows", return_value=[wf]), \
                mock.patch.object(self.tool, "trigger_webhook", return_value={"success": True, "data": "ok"}) as tw:
            result = self.tool.trigger_workflow_by_name("deploy")
        self.assertIn("triggered via webhook 'deploy-hook'", result)
        self.assertIn("✅", result)
        tw.assert_called_once_with("deploy-hook", None)

    def test_webhook_node_http_method_fallback(self):
        wf = {
            "id": "w1",
            "name": "Deploy",
            "nodes": [
                {"type": "n8n-nodes-base.webhook", "parameters": {"httpMethod": "POST"}},
            ],
        }
        with mock.patch.object(self.tool, "list_workflows", return_value=[wf]), \
                mock.patch.object(self.tool, "trigger_webhook", return_value={"success": False, "error": "nope"}):
            result = self.tool.trigger_workflow_by_name("deploy")
        self.assertIn("webhook 'POST'", result)
        self.assertIn("❌", result)

    def test_webhook_paths_fallback_multiple(self):
        wf = {
            "id": "w1",
            "name": "Multi",
            "nodes": [
                {"type": "n8n-nodes-base.httpRequest", "parameters": {"path": "hook-a"}},
                {"type": "n8n-nodes-base.httpRequest", "parameters": {"path": "hook-b"}},
            ],
        }
        results = [
            {"success": True, "data": "ok-a"},
            {"success": False, "error": "bad-b"},
        ]
        with mock.patch.object(self.tool, "list_workflows", return_value=[wf]), \
                mock.patch.object(self.tool, "trigger_webhook", side_effect=results):
            result = self.tool.trigger_workflow_by_name("multi", {"x": 1})
        self.assertIn("Triggered workflow 'Multi'", result)
        self.assertIn("hook-a", result)
        self.assertIn("hook-b", result)

    def test_found_without_webhook_nodes(self):
        wf = {"id": "w1", "name": "Manual", "nodes": [{"type": "n8n-nodes-base.cron"}]}
        with mock.patch.object(self.tool, "list_workflows", return_value=[wf]):
            result = self.tool.trigger_workflow_by_name("manual")
        self.assertIn("no webhook trigger node", result)


class NaturalLanguageTests(Base):
    def setUp(self):
        super().setUp()
        self.tool = self.make()

    def test_start_n8n(self):
        with mock.patch.object(self.tool, "start_n8n", return_value="starting") as st:
            self.assertEqual(self.tool.handle_natural("start n8n"), "starting")
        st.assert_called_once()

    def test_offline(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": False}):
            self.assertIn("offline", self.tool.handle_natural("status"))

    def test_open_web_ui(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch("webbrowser.open") as wb:
            result = self.tool.handle_natural("open the browser ui")
        self.assertIn(self.tool.base_url, result)
        wb.assert_called_once_with(self.tool.base_url)

    def test_status_online(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}):
            self.assertIn("Online ✅", self.tool.handle_natural("status please"))

    def test_list_workflows(self):
        wfs = [{"id": "1", "name": "A", "active": True}, {"id": "2", "name": "B"}]
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=wfs):
            result = self.tool.handle_natural("list workflows")
        self.assertIn("2 workflow(s)", result)
        self.assertIn("🟢 A", result)
        self.assertIn("⚪ B", result)

    def test_list_workflows_empty(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=[]):
            self.assertIn("No workflows found", self.tool.handle_natural("show all workflows"))

    def test_run_with_json_payload(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "trigger_workflow_by_name", return_value="ok") as tw:
            self.assertEqual(self.tool.handle_natural('run daily-news with {"a": 1}'), "ok")
        tw.assert_called_once_with("daily-news", {"a": 1})

    def test_run_with_invalid_json_payload(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "trigger_workflow_by_name", return_value="ok") as tw:
            text = "run daily with {bad json}"
            self.tool.handle_natural(text)
        tw.assert_called_once_with("daily", {"raw": text})

    def test_run_with_plain_input(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "trigger_workflow_by_name", return_value="ok") as tw:
            self.tool.handle_natural("run daily with some data")
        tw.assert_called_once_with("daily", {"input": "some data"})

    def test_run_without_name_suggests(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=[{"name": "A"}]), \
                mock.patch.object(n8n_tool.re, "search", return_value=None):
            result = self.tool.handle_natural("run workflow")
        self.assertIn("Which workflow?", result)

    def test_run_without_name_and_no_workflows(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=[]), \
                mock.patch.object(n8n_tool.re, "search", return_value=None):
            self.assertEqual(self.tool.handle_natural("run workflow"), "No workflows found to run.")

    def test_activate_found(self):
        wfs = [{"id": "w1", "name": "daily news"}]
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=wfs), \
                mock.patch.object(self.tool, "activate_workflow", return_value={"success": True}) as act:
            result = self.tool.handle_natural("activate daily news")
        act.assert_called_once_with("w1")
        self.assertIn("activated: ✅", result)

    def test_deactivate_found(self):
        wfs = [{"id": "w1", "name": "daily news"}]
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=wfs), \
                mock.patch.object(self.tool, "deactivate_workflow", return_value={"success": False}) as deact:
            result = self.tool.handle_natural("deactivate daily news")
        deact.assert_called_once_with("w1")
        self.assertIn("deactivated: ❌", result)

    def test_activate_not_found(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(self.tool, "list_workflows", return_value=[{"name": "other"}]):
            result = self.tool.handle_natural("activate missing flow")
        self.assertIn("not found", result)

    def test_activate_without_name_falls_through(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}), \
                mock.patch.object(n8n_tool.re, "search", return_value=None):
            result = self.tool.handle_natural("activate")
        self.assertIn("I can:", result)

    def test_help_fallback(self):
        with mock.patch.object(self.tool, "check_status", return_value={"online": True}):
            self.assertIn("I can:", self.tool.handle_natural("hello there"))


if __name__ == "__main__":
    unittest.main()
