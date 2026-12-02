"""Deep tests for orbit/orbit/core/portkey_gateway_bp.py (Loop 55/3)."""
import json
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import portkey_gateway_bp as pb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(pb.portkey_gateway_bp)
        self.client = self.app.test_client()

    def _gw(self):
        patcher = mock.patch.object(pb, "_get_gw")
        self.gw = patcher.start()
        self.addCleanup(patcher.stop)
        return self.gw


class RouteMapTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(pb.portkey_gateway_bp.name, "portkey_gateway_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/gateway/status", "/api/gateway/models", "/api/gateway/config",
                  "/api/gateway/chat", "/api/gateway/chat/stream", "/api/gateway/start",
                  "/api/gateway/stop", "/api/gateway/metrics",
                  "/api/gateway/metrics/reset", "/api/gateway/config-template"):
            self.assertIn(p, rules)

    def test_get_gw_imports_real_gateway(self):
        import orbit.orbit.core.portkey_gateway as pg

        with mock.patch.object(pg, "get_gateway", return_value="sentinel") as gg:
            self.assertEqual(pb._get_gw(), "sentinel")
        gg.assert_called_once_with()


class ReadRoutesTests(Base):
    def test_status(self):
        gw = self._gw()
        gw.return_value.get_status.return_value = {"ok": True}
        self.assertEqual(self.client.get("/api/gateway/status").get_json(), {"ok": True})

    def test_models_with_and_without_provider(self):
        gw = self._gw()
        gw.return_value.list_models.return_value = ["m1", "m2"]
        body = self.client.get("/api/gateway/models?provider=openai").get_json()
        self.assertEqual(body, {"models": ["m1", "m2"], "count": 2, "provider_filter": "openai"})
        gw.return_value.list_models.assert_called_with(filter_provider="openai")
        self.client.get("/api/gateway/models")
        gw.return_value.list_models.assert_called_with(filter_provider=None)

    def test_config_and_template(self):
        gw = self._gw()
        gw.return_value.get_config_template.return_value = {"template": 1}
        self.assertEqual(self.client.get("/api/gateway/config").get_json(), {"template": 1})
        self.assertEqual(self.client.get("/api/gateway/config-template").get_json(), {"template": 1})

    def test_metrics_and_reset(self):
        gw = self._gw()
        gw.return_value.get_metrics.return_value = {"calls": 3}
        self.assertEqual(self.client.get("/api/gateway/metrics").get_json(), {"calls": 3})
        gw.return_value.reset_metrics.return_value = {"calls": 0}
        self.assertEqual(self.client.post("/api/gateway/metrics/reset").get_json(),
                         {"status": "ok", "metrics": {"calls": 0}})

    def test_start_stop(self):
        gw = self._gw()
        gw.return_value.start.return_value = {"running": True}
        gw.return_value.stop.return_value = {"running": False}
        self.assertEqual(self.client.post("/api/gateway/start").get_json(), {"running": True})
        gw.return_value.start.assert_called_once_with(auto_start=True)
        self.assertEqual(self.client.post("/api/gateway/stop").get_json(), {"running": False})


class ConfigUpdateTests(Base):
    def test_missing_body_400(self):
        for payload in ({}, None):
            r = self.client.post("/api/gateway/config", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "No config data"})
        self.assertEqual(self.client.post("/api/gateway/config").status_code, 400)

    def test_success(self):
        gw = self._gw()
        gw.return_value.update_config.return_value = {"updated": True}
        body = self.client.post("/api/gateway/config", json={"key": "val"}).get_json()
        self.assertEqual(body, {"status": "ok", "config": {"updated": True}})
        gw.return_value.update_config.assert_called_once_with({"key": "val"})


class ChatTests(Base):
    def test_missing_or_bad_messages_400(self):
        for payload in ({}, {"messages": []}, {"messages": "nope"}):
            r = self.client.post("/api/gateway/chat", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "messages required"})

    def test_message_shape_400(self):
        for messages in (["str"], [{"role": "user"}], [{"content": "x"}], [{"role": "", "content": None, "extra": 1}]):
            # last one is valid shape -> skip through explicit check below
            if messages == [{"role": "", "content": None, "extra": 1}]:
                continue
            r = self.client.post("/api/gateway/chat", json={"messages": messages})
            self.assertEqual(r.status_code, 400)
            self.assertIn("role and content", r.get_json()["error"])

    def test_chat_defaults_and_passthrough(self):
        gw = self._gw()
        gw.return_value.generate.return_value = {"text": "hi"}
        msgs = [{"role": "user", "content": "yo"}]
        self.assertEqual(self.client.post("/api/gateway/chat", json={"messages": msgs}).get_json(),
                         {"text": "hi"})
        gw.return_value.generate.assert_called_once_with(
            msgs, model="gpt-4o-mini", temperature=None, max_tokens=None, config=None)
        self.client.post("/api/gateway/chat", json={
            "messages": msgs, "model": "m", "temperature": 0.2,
            "max_tokens": 10, "config": {"c": 1}})
        gw.return_value.generate.assert_called_with(
            msgs, model="m", temperature=0.2, max_tokens=10, config={"c": 1})


class StreamTests(Base):
    def test_missing_messages_400(self):
        for payload in ({}, {"messages": []}):
            r = self.client.post("/api/gateway/chat/stream", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "messages required"})

    def test_stream_sse(self):
        gw = self._gw()
        gw.return_value.generate_stream.return_value = ["a", "b"]
        msgs = [{"role": "user", "content": "yo"}]
        r = self.client.post("/api/gateway/chat/stream",
                             json={"messages": msgs, "model": "m", "temperature": 0.5, "max_tokens": 9})
        self.assertEqual(r.mimetype, "text/event-stream")
        self.assertEqual(r.headers["Cache-Control"], "no-cache")
        body = r.get_data(as_text=True)
        self.assertIn("data: " + json.dumps({"chunk": "a"}) + "\n\n", body)
        self.assertIn("data: " + json.dumps({"chunk": "b"}) + "\n\n", body)
        self.assertTrue(body.endswith("data: [DONE]\n\n"))
        gw.return_value.generate_stream.assert_called_once_with(
            msgs, model="m", temperature=0.5, max_tokens=9)

    def test_stream_defaults(self):
        gw = self._gw()
        gw.return_value.generate_stream.return_value = []
        msgs = [{"role": "user", "content": "yo"}]
        body = self.client.post("/api/gateway/chat/stream", json={"messages": msgs}).get_data(as_text=True)
        self.assertEqual(body, "data: [DONE]\n\n")
        gw.return_value.generate_stream.assert_called_once_with(
            msgs, model="gpt-4o-mini", temperature=None, max_tokens=None)


if __name__ == "__main__":
    unittest.main()
