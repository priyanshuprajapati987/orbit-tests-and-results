"""Deep tests for orbit/orbit/core/n8n_integration.py (Loop 76/1)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import n8n_integration as n8n


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.root = Path(tempfile.mkdtemp())
        p1 = mock.patch.object(n8n, "DATA_DIR", self.dir)
        p2 = mock.patch.object(n8n, "app_root", return_value=self.root)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)
        # importing the package seeds these from .env — clear for isolation
        env = mock.patch.dict("os.environ", {}, clear=False)
        env.start()
        os.environ.pop("N8N_BASE_URL", None)
        os.environ.pop("N8N_API_KEY", None)
        self.addCleanup(env.stop)

    def make(self):
        return n8n.N8nIntegration()


class DataclassTests(unittest.TestCase):
    def test_defaults(self):
        t = n8n.WorkflowTemplate()
        self.assertTrue(t.id == "")
        self.assertTrue(t.active)
        self.assertTrue(t.created_at)
        self.assertEqual(t.run_count, 0)


class ConfigTests(Base):
    def test_config_file_sets_values(self):
        (self.root / "n8n_config.json").write_text(
            json.dumps({"n8n_url": "http://127.0.0.1:9999", "n8n_api_key": "cfg-key"}),
            encoding="utf-8",
        )
        integ = self.make()
        self.assertEqual(integ._base_url, "http://127.0.0.1:9999")
        self.assertEqual(integ._api_key, "cfg-key")

    def test_corrupt_config_is_ignored(self):
        (self.root / "n8n_config.json").write_text("not-json", encoding="utf-8")
        integ = self.make()
        self.assertEqual(integ._base_url, "http://localhost:5678")
        self.assertEqual(integ._api_key, "")

    def test_env_vars_applied(self):
        with mock.patch.dict(
            "os.environ",
            {"N8N_API_KEY": "env-key", "N8N_BASE_URL": "http://127.0.0.1:7000"},
        ):
            integ = self.make()
        self.assertEqual(integ._api_key, "env-key")
        self.assertEqual(integ._base_url, "http://127.0.0.1:7000")

    def test_ssrf_blocks_remote_host(self):
        with mock.patch.dict("os.environ", {"N8N_BASE_URL": "http://evil.example.com:5678"}):
            integ = self.make()
        self.assertEqual(integ._base_url, "http://localhost:5678")

    def test_invalid_port_triggers_exception_fallback(self):
        with mock.patch.dict("os.environ", {"N8N_BASE_URL": "http://localhost:notaport"}):
            integ = self.make()
        self.assertEqual(integ._base_url, "http://localhost:5678")

    def test_localhost_without_port_is_safe(self):
        with mock.patch.dict("os.environ", {"N8N_BASE_URL": "http://localhost"}):
            integ = self.make()
        self.assertEqual(integ._base_url, "http://localhost")


class TemplateTests(Base):
    def test_default_builtins_seeded(self):
        integ = self.make()
        for tid in ("daily_news", "github_monitor", "error_alert", "backup_workflow"):
            self.assertIn(tid, integ._templates)
        saved = json.loads((self.dir / "templates.json").read_text(encoding="utf-8"))
        self.assertEqual(len(saved), 4)

    def test_existing_templates_are_kept(self):
        (self.dir / "templates.json").write_text(
            json.dumps([{"id": "daily_news", "name": "custom name"}]), encoding="utf-8"
        )
        integ = self.make()
        self.assertEqual(integ._templates["daily_news"].name, "custom name")
        self.assertIn("github_monitor", integ._templates)

    def test_corrupt_templates_are_reset(self):
        (self.dir / "templates.json").write_text("not-json", encoding="utf-8")
        integ = self.make()
        self.assertEqual(len(integ._templates), 4)

    def test_save_failure_logs(self):
        integ = self.make()
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(n8n.logger, "error") as err:
            self.assertFalse(integ._save_templates())
        err.assert_called_once()

    def test_create_template(self):
        integ = self.make()
        result = integ.create_template("My Flow", "desc", nodes=[{"type": "webhook"}])
        self.assertEqual(result["status"], "ok")
        tpl = integ._templates[result["template_id"]]
        self.assertEqual(tpl.name, "My Flow")
        self.assertEqual(tpl.nodes, [{"type": "webhook"}])

    def test_create_template_defaults(self):
        integ = self.make()
        result = integ.create_template("My Flow", "desc")
        tpl = integ._templates[result["template_id"]]
        self.assertEqual(tpl.trigger, "webhook")
        self.assertEqual(tpl.nodes, [])

    def test_toggle_template(self):
        integ = self.make()
        self.assertFalse(integ.toggle_template("daily_news"))
        self.assertTrue(integ.toggle_template("daily_news"))
        self.assertIsNone(integ.toggle_template("missing"))

    def test_delete_template(self):
        integ = self.make()
        self.assertTrue(integ.delete_template("daily_news"))
        self.assertFalse(integ.delete_template("daily_news"))

    def test_list_templates(self):
        integ = self.make()
        items = integ.list_templates()
        self.assertEqual(len(items), 4)
        self.assertEqual(
            set(items[0]), {"id", "name", "description", "trigger", "active", "run_count", "last_run"}
        )


class StatusTests(Base):
    def test_status_online(self):
        integ = self.make()
        with mock.patch("requests.get", return_value=mock.Mock(status_code=200)):
            status = integ.get_status()
        self.assertTrue(status["n8n_online"])
        self.assertEqual(status["templates"], 4)
        self.assertEqual(status["active_templates"], 4)
        self.assertEqual(status["total_runs"], 0)

    def test_status_offline(self):
        integ = self.make()
        with mock.patch("requests.get", side_effect=RuntimeError("down")):
            status = integ.get_status()
        self.assertFalse(status["n8n_online"])
        self.assertFalse(status["api_key_set"])


class TriggerTests(Base):
    def test_missing_template(self):
        result = self.make().trigger_workflow("missing")
        self.assertIn("not found", result["error"])

    def test_disabled_template(self):
        integ = self.make()
        integ.toggle_template("daily_news")
        result = integ.trigger_workflow("daily_news")
        self.assertIn("disabled", result["error"])

    def test_success_with_api_key(self):
        integ = self.make()
        integ._api_key = "secret"
        resp = mock.Mock(status_code=200)
        with mock.patch("requests.post", return_value=resp) as post:
            result = integ.trigger_workflow("daily_news", {"x": 1})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["response_code"], 200)
        self.assertEqual(integ._templates["daily_news"].run_count, 1)
        self.assertEqual(post.call_args.kwargs["headers"]["X-N8N-API-KEY"], "secret")
        self.assertEqual(integ.get_run_log()[0]["status"], "ok")

    def test_success_without_api_key(self):
        integ = self.make()
        integ._api_key = ""
        resp = mock.Mock(status_code=200)
        with mock.patch("requests.post", return_value=resp) as post:
            integ.trigger_workflow("daily_news")
        self.assertNotIn("X-N8N-API-KEY", post.call_args.kwargs["headers"])

    def test_request_exception_logs_error(self):
        integ = self.make()
        with mock.patch("requests.post", side_effect=RuntimeError("boom")):
            result = integ.trigger_workflow("daily_news")
        self.assertEqual(result["status"], "error")
        self.assertIn("boom", result["error"])
        log = integ.get_run_log()[0]
        self.assertEqual(log["status"], "error")
        self.assertEqual(log["error"], "boom")
        self.assertEqual(integ._templates["daily_news"].run_count, 0)


class RunLogTests(Base):
    def test_default_limit_and_reverse_order(self):
        integ = self.make()
        for i in range(3):
            integ._log_run(f"t{i}", "ok", 1.0)
        log = integ.get_run_log()
        self.assertEqual([e["template_id"] for e in log], ["t2", "t1", "t0"])

    def test_invalid_limit_falls_back(self):
        integ = self.make()
        integ._log_run("t", "ok", 1.0)
        self.assertEqual(len(integ.get_run_log("abc")), 1)
        self.assertEqual(len(integ.get_run_log(None)), 1)

    def test_limit_clamped(self):
        integ = self.make()
        for i in range(5):
            integ._log_run(f"t{i}", "ok", 1.0)
        self.assertEqual(len(integ.get_run_log(0)), 1)
        self.assertEqual(len(integ.get_run_log(9999)), 5)

    def test_log_capped_at_500(self):
        integ = self.make()
        for i in range(505):
            integ._log_run(f"t{i}", "ok", 1.0)
        self.assertEqual(len(integ._run_log), 500)
        self.assertEqual(integ._run_log[0]["template_id"], "t5")


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(n8n, "_instance", None), \
                mock.patch.object(n8n.N8nIntegration, "__init__", return_value=None):
            first = n8n.get_n8n_integration()
            self.assertIs(first, n8n.get_n8n_integration())
