"""Deep tests for orbit/orbit/core/status_bp.py (Loop 61/3)."""

import os
import sys
import time
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import status_bp as sb


def _urlopen_ctx(payload: bytes):
    resp = mock.MagicMock()
    resp.read.return_value = payload
    ctx = mock.MagicMock()
    ctx.__enter__.return_value = resp
    return ctx


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(sb.status_bp)
        self.client = self.app.test_client()
        sb._ollama_cache["ts"] = 0.0
        sb._ollama_cache["ok"] = False
        sb._ollama_cache["models"] = []


class OllamaStateTests(Base):
    def test_cache_hit(self):
        sb._ollama_cache.update(ts=time.time(), ok=True, models=["m"])
        with mock.patch.object(sb.urllib.request, "urlopen") as up:
            state = sb._ollama_state()
        self.assertEqual(state, {"reachable": True, "models": ["m"]})
        up.assert_not_called()

    def test_network_success(self):
        ctx = _urlopen_ctx(b'{"models": [{"name": "a:1"}, {"name": "b"}]}')
        with mock.patch.object(sb.urllib.request, "urlopen", return_value=ctx):
            state = sb._ollama_state()
        self.assertTrue(state["reachable"])
        self.assertEqual(state["models"], ["a:1", "b"])
        self.assertIn("url", state)
        self.assertTrue(sb._ollama_cache["ok"])

    def test_network_failure(self):
        with mock.patch.object(sb.urllib.request, "urlopen", side_effect=OSError("down")):
            state = sb._ollama_state()
        self.assertFalse(state["reachable"])
        self.assertEqual(state["models"], [])
        self.assertFalse(sb._ollama_cache["ok"])

    def test_env_url_used(self):
        ctx = _urlopen_ctx(b'{"models": []}')
        with mock.patch.dict(os.environ, {"OLLAMA_URL": "http://example:9999/"}), \
                mock.patch.object(sb.urllib.request, "urlopen", return_value=ctx) as up:
            state = sb._ollama_state()
        self.assertEqual(state["url"], "http://example:9999")
        self.assertTrue(up.call_args.args[0].startswith("http://example:9999/api/tags"))


class PolicyStateTests(unittest.TestCase):
    def test_defaults(self):
        with mock.patch("orbit.orbit.config.OFFLINE_MODE", False, create=True), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ORBIT_LOCAL_FIRST", None)
            self.assertEqual(sb._policy_state(), {"offline_mode": False, "local_first": False})

    def test_local_first_env(self):
        with mock.patch("orbit.orbit.config.OFFLINE_MODE", False, create=True), \
                mock.patch.dict(os.environ, {"ORBIT_LOCAL_FIRST": "yes"}):
            self.assertTrue(sb._policy_state()["local_first"])

    def test_offline_mode_forces_local_first(self):
        with mock.patch("orbit.orbit.config.OFFLINE_MODE", True, create=True), \
                mock.patch.dict(os.environ, {}, clear=False):
            state = sb._policy_state()
        self.assertTrue(state["offline_mode"])
        self.assertTrue(state["local_first"])

    def test_config_import_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.config": None}), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ORBIT_LOCAL_FIRST", None)
            self.assertEqual(sb._policy_state(), {"offline_mode": False, "local_first": False})


class DiagnosticsPermissionTests(unittest.TestCase):
    def test_diagnostics_ok(self):
        fake = mock.MagicMock()
        fake.get_diagnostics.return_value.recent.return_value = [{"e": 1}]
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.diagnostics": fake}):
            self.assertEqual(sb._diagnostics_tail(2), [{"e": 1}])
        fake.get_diagnostics.return_value.recent.assert_called_once_with(2)

    def test_diagnostics_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.diagnostics": None}):
            self.assertEqual(sb._diagnostics_tail(), [])

    def test_permission_ok(self):
        fake = mock.MagicMock()
        fake.get_pending_approvals.return_value = [1, 2, 3]
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.permission": fake}):
            self.assertEqual(sb._permission_pending(), 3)

    def test_permission_none_returns_zero(self):
        fake = mock.MagicMock()
        fake.get_pending_approvals.return_value = None
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.permission": fake}):
            self.assertEqual(sb._permission_pending(), 0)

    def test_permission_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.permission": None}):
            self.assertEqual(sb._permission_pending(), 0)


class OrbitStatusTests(Base):
    def _patches(self, reachable=True, models=("llama3.2:latest",), default="llama3.2"):
        return [
            mock.patch.object(sb, "_ollama_state", return_value={"reachable": reachable, "models": list(models)}),
            mock.patch.object(sb, "_policy_state", return_value={"offline_mode": False, "local_first": False}),
            mock.patch.object(sb, "_diagnostics_tail", return_value=[]),
            mock.patch.object(sb, "_permission_pending", return_value=0),
            mock.patch("orbit.orbit.config.DEFAULT_OLLAMA_MODEL", default, create=True),
            mock.patch("orbit.orbit.config.OLLAMA_URL", "http://x", create=True),
        ]

    def test_ready_true(self):
        patchers = self._patches()
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        r = self.client.get("/orbit")
        body = r.get_json()
        self.assertTrue(body["ready_for_chat"])
        self.assertTrue(body["model"]["default_installed"])
        self.assertEqual(body["model"]["installed_count"], 1)

    def test_ready_false_unreachable(self):
        patchers = self._patches(reachable=False)
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        body = self.client.get("/orbit").get_json()
        self.assertFalse(body["ready_for_chat"])

    def test_model_not_installed(self):
        patchers = self._patches(models=("other:1",), default="llama3.2")
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        body = self.client.get("/orbit").get_json()
        self.assertFalse(body["model"]["default_installed"])
        self.assertFalse(body["ready_for_chat"])

    def test_config_import_failure_branch(self):
        patchers = [
            mock.patch.object(sb, "_ollama_state", return_value={"reachable": False, "models": []}),
            mock.patch.object(sb, "_policy_state", return_value={}),
            mock.patch.object(sb, "_diagnostics_tail", return_value=[]),
            mock.patch.object(sb, "_permission_pending", return_value=0),
            mock.patch.dict(sys.modules, {"orbit.orbit.config": None}),
        ]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        body = self.client.get("/orbit").get_json()
        self.assertFalse(body["model"]["default_installed"])
        self.assertEqual(body["model"]["installed_count"], 0)

    def test_runtime_stats_success(self):
        patchers = self._patches()
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        fake = mock.MagicMock()
        fake.get_stat.return_value = 42
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.runtime_stats": fake}):
            body = self.client.get("/orbit").get_json()
        self.assertEqual(body["runtime"]["blueprint_count"], 42)

    def test_runtime_stats_failure(self):
        patchers = self._patches()
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.runtime_stats": None}):
            body = self.client.get("/orbit").get_json()
        self.assertIsNone(body["runtime"]["blueprint_count"])

    def test_version_present(self):
        patchers = self._patches()
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        body = self.client.get("/orbit").get_json()
        self.assertIn("version", body)

    def test_version_import_failure_branch(self):
        import types

        fake_pkg = types.ModuleType("orbit.orbit")
        patchers = [
            mock.patch.object(sb, "_ollama_state", return_value={"reachable": False, "models": []}),
            mock.patch.object(sb, "_policy_state", return_value={}),
            mock.patch.object(sb, "_diagnostics_tail", return_value=[]),
            mock.patch.object(sb, "_permission_pending", return_value=0),
            mock.patch.dict(sys.modules, {
                "orbit.orbit": fake_pkg,
                "orbit.orbit.core.runtime_stats": None,
            }),
        ]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        body = self.client.get("/orbit").get_json()
        self.assertEqual(body["version"], "?")
        self.assertFalse(body["ready_for_chat"])


if __name__ == "__main__":
    unittest.main()
