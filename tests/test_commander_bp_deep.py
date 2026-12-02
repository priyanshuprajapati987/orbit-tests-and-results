"""Deep tests for orbit/orbit/core/commander_bp.py (Loop 53/3)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import commander_bp as cb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cb.commander_bp)
        self.client = self.app.test_client()


class ExecuteTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(cb.commander_bp.name, "commander")
        self.assertEqual(cb.commander_bp.url_prefix, "/api/commander")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/commander/execute", "/api/commander/parse",
                  "/api/commander/status", "/api/commander/history"):
            self.assertIn(p, rules)

    def test_missing_command_400(self):
        for payload in ({}, {"command": "   "}):
            r = self.client.post("/api/commander/execute", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertIn("error", r.get_json())
        self.assertEqual(self.client.post("/api/commander/execute").status_code, 400)

    def test_success(self):
        result = mock.Mock(success=True, message="ok", action="open",
                           latency_ms=12.34, data={"x": 1})
        with mock.patch.object(cb, "get_commander") as g:
            g.return_value.execute.return_value = result
            self.assertEqual(self.client.post("/api/commander/execute",
                                              json={"command": " open chrome "}).get_json(),
                             {"success": True, "message": "ok", "action": "open",
                              "latency_ms": 12.3, "data": {"x": 1}})
        g.return_value.execute.assert_called_once_with("open chrome")

    def test_error_500(self):
        with mock.patch.object(cb, "get_commander") as g:
            g.return_value.execute.side_effect = RuntimeError("boom")
            r = self.client.post("/api/commander/execute", json={"command": "x"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"], "boom")


class ParseTests(Base):
    def test_missing_command_400(self):
        r = self.client.post("/api/commander/parse", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.post("/api/commander/parse").status_code, 400)

    def test_success(self):
        intent = mock.Mock(action="open", target="chrome", params={"x": 1},
                           confidence=0.9, category="app", raw_input="open chrome")
        with mock.patch("orbit.orbit.core.commander.parse_command", return_value=intent) as pc:
            body = self.client.post("/api/commander/parse", json={"command": "open chrome"}).get_json()
        pc.assert_called_once_with("open chrome")
        self.assertEqual(body, {"action": "open", "target": "chrome", "params": {"x": 1},
                                "confidence": 0.9, "category": "app", "raw_input": "open chrome"})

    def test_error_500(self):
        with mock.patch("orbit.orbit.core.commander.parse_command", side_effect=RuntimeError("boom")):
            r = self.client.post("/api/commander/parse", json={"command": "x"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"], "boom")


class StatusHistoryTests(Base):
    def test_status(self):
        with mock.patch.object(cb, "get_commander") as g:
            g.return_value.get_status.return_value = {"running": True}
            self.assertEqual(self.client.get("/api/commander/status").get_json(), {"running": True})

    def test_status_error(self):
        with mock.patch.object(cb, "get_commander") as g:
            g.return_value.get_status.side_effect = RuntimeError("boom")
            r = self.client.get("/api/commander/status")
        self.assertEqual(r.status_code, 500)

    def test_history(self):
        with mock.patch.object(cb, "get_commander") as g:
            g.return_value.get_history.return_value = [{"id": 1}]
            self.assertEqual(self.client.get("/api/commander/history?limit=5").get_json(),
                             {"history": [{"id": 1}]})
            self.client.get("/api/commander/history")
        self.assertEqual([c.args[0] for c in g.return_value.get_history.call_args_list], [5, 20])

    def test_history_error(self):
        with mock.patch.object(cb, "get_commander") as g:
            g.return_value.get_history.side_effect = RuntimeError("boom")
            r = self.client.get("/api/commander/history")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"], "boom")


if __name__ == "__main__":
    unittest.main()
