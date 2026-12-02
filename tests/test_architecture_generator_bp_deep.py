"""Deep tests for orbit/orbit/core/architecture_generator_bp.py (Loop 59/1)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import architecture_generator_bp as abp


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(abp.architecture_generator_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(abp, "get_architecture_generator")
        self.gen = p.start().return_value
        self.addCleanup(p.stop)


class GenerateTests(Base):
    def test_missing_spec_400(self):
        r = self.client.post("/api/architecture/generate", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "parsed_spec with project_name required"})

    def test_spec_without_project_name_400(self):
        r = self.client.post("/api/architecture/generate", json={"parsed_spec": {"x": 1}})
        self.assertEqual(r.status_code, 400)

    def test_bad_body_400(self):
        r = self.client.post("/api/architecture/generate", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_success(self):
        self.gen.generate.return_value = {"ok": True}
        r = self.client.post("/api/architecture/generate", json={"parsed_spec": {"project_name": "p"}})
        self.assertEqual(r.get_json(), {"ok": True})
        self.gen.generate.assert_called_once_with({"project_name": "p"})

    def test_exception_500(self):
        self.gen.generate.side_effect = RuntimeError("boom")
        r = self.client.post("/api/architecture/generate", json={"parsed_spec": {"project_name": "p"}})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Architecture generation failed"})


class PlanTests(Base):
    def test_get_plan_found(self):
        self.gen.get_plan.return_value = {"name": "p"}
        r = self.client.get("/api/architecture/plan/p")
        self.assertEqual(r.get_json(), {"name": "p"})
        self.gen.get_plan.assert_called_once_with("p")

    def test_get_plan_missing_404(self):
        self.gen.get_plan.return_value = None
        r = self.client.get("/api/architecture/plan/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_list_plans(self):
        self.gen.list_plans.return_value = ["a", "b"]
        r = self.client.get("/api/architecture/list")
        self.assertEqual(r.get_json(), {"plans": ["a", "b"], "count": 2})

    def test_status(self):
        self.gen.list_plans.return_value = ["a"]
        r = self.client.get("/api/architecture/status")
        self.assertEqual(r.get_json(), {"status": "ready", "planned_projects": 1, "plans": ["a"]})


class SaveLoadTests(Base):
    def test_save_missing_filepath_400(self):
        r = self.client.post("/api/architecture/save", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "filepath required"})

    def test_save_traversal_400(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value=None):
            r = self.client.post("/api/architecture/save", json={"filepath": "../x"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("traversal", r.get_json()["error"])

    def test_save_not_allowed_403(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value="safe.json"), \
                mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(False, "outside")):
            r = self.client.post("/api/architecture/save", json={"filepath": "safe.json"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json(), {"error": "path not allowed: outside"})

    def test_save_success(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value="safe.json"), \
                mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "")), \
                mock.patch("orbit.orbit.core._security_utils.validate_path") as vp:
            vp.return_value = (True, "")
            r = self.client.post("/api/architecture/save", json={"filepath": "safe.json"})
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.gen.save.assert_called_once_with("safe.json")

    def test_load_missing_filepath_400(self):
        r = self.client.post("/api/architecture/load", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "filepath required"})

    def test_load_traversal_400(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value=None):
            r = self.client.post("/api/architecture/load", json={"filepath": "../x"})
        self.assertEqual(r.status_code, 400)

    def test_load_not_allowed_403(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value="safe.json"), \
                mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(False, "no")):
            r = self.client.post("/api/architecture/load", json={"filepath": "safe.json"})
        self.assertEqual(r.status_code, 403)

    def test_load_success_uses_mutate_false(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value="safe.json"), \
                mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "")) as vp:
            r = self.client.post("/api/architecture/load", json={"filepath": "safe.json"})
        self.assertEqual(r.get_json(), {"status": "ok"})
        vp.assert_called_once_with("safe.json", mutate=False)
        self.gen.load.assert_called_once_with("safe.json")

    def test_reset(self):
        r = self.client.post("/api/architecture/reset")
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.gen.reset.assert_called_once()


if __name__ == "__main__":
    unittest.main()
