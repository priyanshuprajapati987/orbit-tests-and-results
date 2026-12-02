"""Deep tests for orbit/orbit/core/code_generator_bp.py (Loop 61/6)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import code_generator_bp as cb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cb.code_generator_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(cb, "get_code_generator")
        self.gen = p.start().return_value
        self.addCleanup(p.stop)


class GenerateTests(Base):
    def test_requires_project_name(self):
        r = self.client.post("/api/code/generate", json={"architecture_plan": {}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "architecture_plan with project_name required"})

    def test_bad_body(self):
        r = self.client.post("/api/code/generate", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_success(self):
        self.gen.generate.return_value = {"files": 3}
        r = self.client.post("/api/code/generate", json={
            "architecture_plan": {"project_name": "p"}, "parsed_spec": {"x": 1},
        })
        self.assertEqual(r.get_json(), {"files": 3})
        self.gen.generate.assert_called_once_with({"project_name": "p"}, {"x": 1})

    def test_default_parsed_spec(self):
        self.gen.generate.return_value = {}
        r = self.client.post("/api/code/generate", json={"architecture_plan": {"project_name": "p"}})
        self.assertEqual(r.status_code, 200)
        self.gen.generate.assert_called_once_with({"project_name": "p"}, {})

    def test_exception_500(self):
        self.gen.generate.side_effect = RuntimeError("boom")
        r = self.client.post("/api/code/generate", json={"architecture_plan": {"project_name": "p"}})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Code generation failed"})


class ResultTests(Base):
    def test_get_result_found(self):
        self.gen.get_result.return_value = {"files": []}
        r = self.client.get("/api/code/result/p")
        self.assertEqual(r.get_json(), {"files": []})

    def test_get_result_missing_404(self):
        self.gen.get_result.return_value = None
        r = self.client.get("/api/code/result/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_list_results(self):
        self.gen.list_results.return_value = ["p"]
        r = self.client.get("/api/code/list")
        self.assertEqual(r.get_json(), {"results": ["p"], "count": 1})

    def test_status(self):
        self.gen.list_results.return_value = ["p", "q"]
        r = self.client.get("/api/code/status")
        self.assertEqual(r.get_json(), {
            "status": "ready", "generated_projects": 2, "projects": ["p", "q"],
        })

    def test_reset(self):
        r = self.client.post("/api/code/reset")
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.gen.reset.assert_called_once()


class WriteTests(Base):
    def test_requires_project_and_dir(self):
        r = self.client.post("/api/code/write", json={"project_name": "p"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "project_name and output_dir required"})

    def test_path_not_allowed_403(self):
        with mock.patch.object(cb, "validate_path", return_value=(False, "outside")), \
                mock.patch.object(cb.logger, "warning") as warn:
            r = self.client.post("/api/code/write", json={"project_name": "p", "output_dir": "C:/x"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json(), {"error": "path not allowed", "reason": "outside"})
        warn.assert_called_once()

    def test_success(self):
        with mock.patch.object(cb, "validate_path", return_value=(True, "")):
            self.gen.write_files.return_value = {"written": 2}
            r = self.client.post("/api/code/write", json={"project_name": "p", "output_dir": "d"})
        self.assertEqual(r.get_json(), {"written": 2})
        self.gen.write_files.assert_called_once_with("p", "d")

    def test_exception_500(self):
        with mock.patch.object(cb, "validate_path", return_value=(True, "")):
            self.gen.write_files.side_effect = RuntimeError("disk")
            r = self.client.post("/api/code/write", json={"project_name": "p", "output_dir": "d"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Code write failed"})


class SaveLoadTests(Base):
    def test_save_filepath_required(self):
        r = self.client.post("/api/code/save", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "filepath required"})

    def test_save_traversal_400(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value=None):
            r = self.client.post("/api/code/save", json={"filepath": "../x"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("traversal", r.get_json()["error"])

    def test_save_not_allowed_403(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value="f.json"), \
                mock.patch.object(cb, "validate_path", return_value=(False, "no")), \
                mock.patch.object(cb.logger, "warning") as warn:
            r = self.client.post("/api/code/save", json={"filepath": "f.json"})
        self.assertEqual(r.status_code, 403)
        warn.assert_called_once()

    def test_save_success(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value="f.json"), \
                mock.patch.object(cb, "validate_path", return_value=(True, "")):
            r = self.client.post("/api/code/save", json={"filepath": "f.json"})
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.gen.save.assert_called_once_with("f.json")

    def test_save_exception_500(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value="f.json"), \
                mock.patch.object(cb, "validate_path", return_value=(True, "")):
            self.gen.save.side_effect = RuntimeError("disk")
            r = self.client.post("/api/code/save", json={"filepath": "f.json"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Code save failed"})

    def test_load_filepath_required(self):
        r = self.client.post("/api/code/load", json={})
        self.assertEqual(r.status_code, 400)

    def test_load_traversal_400(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value=None):
            r = self.client.post("/api/code/load", json={"filepath": "../x"})
        self.assertEqual(r.status_code, 400)

    def test_load_not_allowed_403(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value="f.json"), \
                mock.patch.object(cb, "validate_path", return_value=(False, "no")), \
                mock.patch.object(cb.logger, "warning") as warn:
            r = self.client.post("/api/code/load", json={"filepath": "f.json"})
        self.assertEqual(r.status_code, 403)
        warn.assert_called_once()

    def test_load_success_uses_mutate_false(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value="f.json"), \
                mock.patch.object(cb, "validate_path", return_value=(True, "")) as vp:
            r = self.client.post("/api/code/load", json={"filepath": "f.json"})
        self.assertEqual(r.get_json(), {"status": "ok"})
        vp.assert_called_once_with("f.json", mutate=False)
        self.gen.load.assert_called_once_with("f.json")

    def test_load_exception_500(self):
        with mock.patch.object(cb, "sanitize_filepath", return_value="f.json"), \
                mock.patch.object(cb, "validate_path", return_value=(True, "")):
            self.gen.load.side_effect = RuntimeError("disk")
            r = self.client.post("/api/code/load", json={"filepath": "f.json"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Code load failed"})


if __name__ == "__main__":
    unittest.main()
