"""Deep tests for orbit/orbit/core/mission_bp.py (Mission Control JSON API).

Every route is exercised on its happy path, its 404/409 mapping, and its
'never 500s' catch-all branches (route exception -> JSON 400).
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask
from orbit.core import mission_bp as mb
from orbit.core.mission_control import MissionController, MissionStore


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ctl = MissionController(MissionStore(path=self.tmp / "missions.json"))
        self._patch(mb, "get_controller", return_value=self.ctl)
        app = Flask(__name__)
        app.register_blueprint(mb.mission_bp)
        app.config["TESTING"] = True
        self.client = app.test_client()

    def _patch(self, target, attr, **kw):
        patcher = mock.patch.object(target, attr, **kw)
        patcher.start()
        self.addCleanup(patcher.stop)

    def use(self, controller):
        """Swap the patched controller for this test only."""
        self._patch(mb, "get_controller", return_value=controller)
        return controller

    def create(self, goal="Build a website", **kw):
        body = self.client.post("/api/missions", json={"goal": goal, **kw}).get_json()
        self.assertTrue(body["ok"], body)
        return body["mission"]["id"]

    def seed(self, status, goal="Build a website"):
        mid = self.create(goal)
        mission = self.ctl.get(mid)["mission"]
        mission["status"] = status
        self.ctl.store.update(mission)
        return mid


class HappyPathTests(Base):
    def test_create_list_get(self):
        mid = self.create("Ship the release")
        listed = self.client.get("/api/missions?limit=10")
        self.assertEqual(listed.status_code, 200)
        self.assertIn(mid, [m["id"] for m in listed.get_json()["missions"]])

        got = self.client.get(f"/api/missions/{mid}")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.get_json()["mission"]["goal"], "Ship the release")

    def test_create_dry_run_flag(self):
        mid = self.create("dry goal", dry_run=True)
        self.assertTrue(self.ctl.get(mid)["mission"]["dry_run"])

    def test_create_without_json_body_still_validates(self):
        resp = self.client.post("/api/missions")
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.get_json()["ok"])

    def test_run_route_spawns_and_returns_running(self):
        mid = self.create()
        with mock.patch.object(MissionController, "run") as mocked_run:
            resp = self.client.post(f"/api/missions/{mid}/run")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_json()["status"], "running")
            for _ in range(200):
                if mocked_run.called:
                    break
                import time

                time.sleep(0.01)

    def test_approve_route_spawns_resume(self):
        mid = self.seed("awaiting_approval")
        with mock.patch.object(MissionController, "approve") as mocked:
            resp = self.client.post(f"/api/missions/{mid}/approve")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_json()["status"], "resuming")
            for _ in range(200):
                if mocked.called:
                    break
                import time

                time.sleep(0.01)

    def test_deny_route_success(self):
        mid = self.seed("awaiting_approval")
        resp = self.client.post(f"/api/missions/{mid}/deny")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["mission"]["status"], "failed")

    def test_cancel_route_success(self):
        mid = self.create()
        resp = self.client.post(f"/api/missions/{mid}/cancel")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["mission"]["status"], "cancelled")


class StatusMappingTests(Base):
    def test_create_validation_400(self):
        resp = self.client.post("/api/missions", json={"goal": ""})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.get_json()["ok"])

    def test_get_missing_404(self):
        resp = self.client.get("/api/missions/nope")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("not found", resp.get_json()["error"])

    def test_get_non_not_found_error_maps_400(self):
        fake = self.use(mock.MagicMock())
        fake.get.return_value = {"ok": False, "error": "totally broken"}
        resp = self.client.get("/api/missions/abc")
        self.assertEqual(resp.status_code, 400)

    def test_list_invalid_limit_400(self):
        resp = self.client.get("/api/missions?limit=abc")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("integer", resp.get_json()["error"])

    def test_list_controller_failure_400(self):
        fake = self.use(mock.MagicMock())
        fake.list_missions.return_value = {"ok": False, "error": "store down"}
        resp = self.client.get("/api/missions")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["error"], "store down")

    def test_run_missing_404(self):
        self.assertEqual(self.client.post("/api/missions/ghost/run").status_code, 404)

    def test_run_wrong_state_409(self):
        mid = self.seed("success")
        self.assertEqual(self.client.post(f"/api/missions/{mid}/run").status_code, 409)

    def test_approve_missing_404(self):
        self.assertEqual(self.client.post("/api/missions/ghost/approve").status_code, 404)

    def test_approve_not_awaiting_409(self):
        mid = self.create()
        self.assertEqual(self.client.post(f"/api/missions/{mid}/approve").status_code, 409)

    def test_deny_missing_404(self):
        self.assertEqual(self.client.post("/api/missions/ghost/deny").status_code, 404)

    def test_deny_not_awaiting_409(self):
        mid = self.create()
        self.assertEqual(self.client.post(f"/api/missions/{mid}/deny").status_code, 409)

    def test_deny_controller_failure_409(self):
        mid = self.seed("awaiting_approval")
        with mock.patch.object(MissionController, "deny", return_value={"ok": False, "error": "no"}):
            resp = self.client.post(f"/api/missions/{mid}/deny")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()["error"], "no")

    def test_cancel_missing_404(self):
        self.assertEqual(self.client.post("/api/missions/ghost/cancel").status_code, 404)

    def test_cancel_wrong_state_409(self):
        mid = self.seed("success")
        self.assertEqual(self.client.post(f"/api/missions/{mid}/cancel").status_code, 409)


class Never500Tests(Base):
    """A controller exception must surface as JSON 400, never a Flask 500."""

    def _boom(self):
        fake = self.use(mock.MagicMock())
        return fake

    def test_create_exception_json_400(self):
        fake = self._boom()
        fake.create.side_effect = RuntimeError("create blew up")
        resp = self.client.post("/api/missions", json={"goal": "g"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("create blew up", resp.get_json()["error"])

    def test_list_exception_json_400(self):
        fake = self._boom()
        fake.list_missions.side_effect = RuntimeError("list blew up")
        resp = self.client.get("/api/missions")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("list blew up", resp.get_json()["error"])

    def test_get_exception_json_400(self):
        fake = self._boom()
        fake.get.side_effect = RuntimeError("get blew up")
        resp = self.client.get("/api/missions/x")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("get blew up", resp.get_json()["error"])

    def test_run_exception_json_400(self):
        fake = self._boom()
        fake.get.side_effect = RuntimeError("run blew up")
        resp = self.client.post("/api/missions/x/run")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("run blew up", resp.get_json()["error"])

    def test_approve_exception_json_400(self):
        fake = self._boom()
        fake.get.side_effect = RuntimeError("approve blew up")
        resp = self.client.post("/api/missions/x/approve")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("approve blew up", resp.get_json()["error"])

    def test_deny_exception_json_400(self):
        fake = self._boom()
        fake.get.side_effect = RuntimeError("deny blew up")
        resp = self.client.post("/api/missions/x/deny")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("deny blew up", resp.get_json()["error"])

    def test_cancel_exception_json_400(self):
        fake = self._boom()
        fake.get.side_effect = RuntimeError("cancel blew up")
        resp = self.client.post("/api/missions/x/cancel")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("cancel blew up", resp.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
