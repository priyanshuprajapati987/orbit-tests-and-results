"""Deep tests for orbit/orbit/core/agents_api.py (Loop 44/4)."""
import unittest
from unittest import mock
from flask import Flask
from orbit.orbit.core import agents_api as aa

class Tests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(aa.agents_bp, url_prefix="/api")
        self.client = self.app.test_client()

    def test_list_agents(self):
        r = self.client.get("/api/agents")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["total"], len(aa.AGENT_LIST))
        self.assertEqual(len(data["agents"]), len(aa.AGENT_LIST))

    def test_model_info_no_llm(self):
        # legacy_adapter import fails
        with mock.patch("orbit.orbit.core.agents_api.legacy_adapter" if False else "builtins.__import__", side_effect=lambda name, *a, **k: (_ for _ in ()).throw(ImportError("no")) if "legacy_adapter" in name else __import__(name, *a, **k)):
            r = self.client.get("/api/model-info")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["online"], False)
        self.assertEqual(data["tier"], "free")
        self.assertEqual(len(data["providers"]), 5)

    def test_model_info_with_status(self):
        status = {
            "model": "m1", "provider": "p1", "online": True, "tier": "pro",
            "stats": {"openrouter": {"ok": 5, "fail": 1, "avg_ms": 100}},
            "ollama": True, "gemini_configured": True, "groq_configured": True,
            "cloudflare_configured": True, "online": True,
        }
        mock_la = mock.MagicMock()
        mock_la.get_status.return_value = status
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.llm.legacy_adapter": mock_la}):
            # need the import inside to resolve; patch at module level by injecting
            import sys
            sys.modules["orbit.orbit.core.llm"] = mock.MagicMock(legacy_adapter=mock_la)
            # The import is `from ..core.llm import legacy_adapter as llm_router`
            # which resolves to orbit.orbit.core.llm.legacy_adapter; ensure attribute
            sys.modules["orbit.orbit.core.llm"].legacy_adapter = mock_la
            r = self.client.get("/api/model-info")
        self.assertEqual(r.status_code, 200)

    def test_system_info_no_psutil(self):
        with mock.patch.dict("sys.modules", {"psutil": None}):
            r = self.client.get("/api/system-info")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["error"], "psutil not installed")

    def test_system_info_with_psutil(self):
        ps = mock.MagicMock()
        ps.cpu_percent.return_value = 10.0
        ps.cpu_count.return_value = 4
        ps.cpu_freq.return_value = mock.MagicMock(current=2400.0)
        mem = mock.MagicMock()
        mem.total = 8 * 1024**3
        mem.used = 4 * 1024**3
        mem.percent = 50.0
        ps.virtual_memory.return_value = mem
        disk = mock.MagicMock()
        disk.total = 100 * 1024**3
        disk.used = 40 * 1024**3
        disk.percent = 40.0
        ps.disk_usage.return_value = disk
        ps.Process.return_value.pid = 123
        ps.Process.return_value.memory_info.return_value.rss = 1024**2
        with mock.patch.dict("sys.modules", {"psutil": ps}):
            r = self.client.get("/api/system-info")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["platform"], __import__("platform").system())
        self.assertIn("cpu", data)
        self.assertIn("memory", data)
        self.assertIn("disk", data)
        self.assertIn("process", data)

if __name__ == "__main__":
    unittest.main()
