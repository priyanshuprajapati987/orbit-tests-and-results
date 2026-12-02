"""Deep tests for orbit/orbit/core/team_restructurer_bp.py (Loop 53/1)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import team_restructurer_bp as tb

TR = "orbit.orbit.core.team_restructurer.get_team_restructurer"


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(tb.team_restructurer_bp)
        self.client = self.app.test_client()

    def tearDown(self):
        pass


class RouteTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(tb.team_restructurer_bp.name, "team_restructurer")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/team/analyze-load", "/api/team/restructure", "/api/team/history",
                  "/api/team/current", "/api/team/stats", "/api/team/reset"):
            self.assertIn(p, rules)

    def test_analyze_load(self):
        with mock.patch(TR) as g:
            g.return_value.analyze_load.return_value = "high"
            r = self.client.post("/api/team/analyze-load", json={"pending_tasks": 5})
        self.assertEqual(r.get_json(), {"load_level": "high"})
        g.return_value.analyze_load.assert_called_once_with(5)

    def test_analyze_load_defaults_and_clamps(self):
        with mock.patch(TR) as g:
            self.client.post("/api/team/analyze-load", json={"agents": ["a", "b"]})
            self.assertEqual(g.return_value.analyze_load.call_args.args, (2,))
            self.client.post("/api/team/analyze-load", json={"pending_tasks": 999999})
            self.assertEqual(g.return_value.analyze_load.call_args.args, (100000,))
            self.client.post("/api/team/analyze-load")
            self.assertEqual(g.return_value.analyze_load.call_args.args, (0,))

    def test_analyze_load_bad_int_400(self):
        r = self.client.post("/api/team/analyze-load", json={"pending_tasks": "abc"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.get_json())

    def test_restructure(self):
        with mock.patch(TR) as g:
            g.return_value.restructure.return_value = {"ok": True}
            r = self.client.post("/api/team/restructure", json={"agents": ["a"], "load_level": "high"})
            g.return_value.restructure.assert_called_once_with(["a"], "high")
            self.client.post("/api/team/restructure")
            g.return_value.restructure.assert_called_with([], None)
        self.assertTrue(r.get_json()["ok"])

    def test_history_clamp_and_default(self):
        with mock.patch(TR) as g:
            g.return_value.get_history.return_value = []
            self.client.get("/api/team/history?limit=5")
            self.client.get("/api/team/history")
            self.client.get("/api/team/history?limit=500")
        self.assertEqual([c.args[0] for c in g.return_value.get_history.call_args_list], [5, 20, 200])

    def test_history_non_int_400(self):
        # args.get(type=int) already falls back for junk input; force a bad
        # value to exercise the explicit isinstance guard.
        fake = mock.MagicMock()
        fake.args.get.return_value = "bad"
        with mock.patch.object(tb, "request", fake), self.app.test_request_context():
            resp, status = tb.history()
        self.assertEqual(status, 400)
        self.assertIn("error", resp.get_json())

    def test_current_found_and_404(self):
        with mock.patch(TR) as g:
            g.return_value.get_current_structure.return_value = {"s": 1}
            self.assertEqual(self.client.get("/api/team/current").get_json(), {"s": 1})
            g.return_value.get_current_structure.return_value = None
            self.assertEqual(self.client.get("/api/team/current").status_code, 404)

    def test_stats_and_reset(self):
        with mock.patch(TR) as g:
            g.return_value.get_stats.return_value = {"n": 2}
            self.assertEqual(self.client.get("/api/team/stats").get_json(), {"n": 2})
            self.assertEqual(self.client.post("/api/team/reset").get_json(), {"status": "reset"})
            g.return_value.reset.assert_called_once()


if __name__ == "__main__":
    unittest.main()
