"""Deep tests for orbit/orbit/core/code_integrator_bp.py (Loop 59/2)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import code_integrator_bp as cib


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cib.code_integrator_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(cib, "get_code_integrator")
        self.integrator = p.start().return_value
        self.addCleanup(p.stop)


class IntegrateTests(Base):
    def test_files_required(self):
        r = self.client.post("/api/code-integrate/integrate", json={"target_dir": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "files list required"})

    def test_target_dir_required(self):
        r = self.client.post("/api/code-integrate/integrate", json={"files": ["a.py"]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "target_dir required"})

    def test_empty_body_400(self):
        r = self.client.post("/api/code-integrate/integrate", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_path_not_allowed_403(self):
        with mock.patch.object(cib, "validate_path", return_value=(False, "outside")):
            r = self.client.post("/api/code-integrate/integrate", json={
                "files": ["a.py"], "target_dir": "C:/x",
            })
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json(), {"error": "path not allowed", "reason": "outside"})

    def test_success_passes_flags(self):
        with mock.patch.object(cib, "validate_path", return_value=(True, "")), \
                mock.patch.object(cib.logger, "warning") as warn:
            self.integrator.integrate.return_value = {"ok": True}
            r = self.client.post("/api/code-integrate/integrate", json={
                "files": ["a.py"], "target_dir": "d", "project_name": "p",
                "skip_existing": False, "run_tests": True,
            })
        self.assertEqual(r.get_json(), {"ok": True})
        self.integrator.integrate.assert_called_once_with(["a.py"], "d", "p", False, True)
        warn.assert_not_called()

    def test_exception_500(self):
        with mock.patch.object(cib, "validate_path", return_value=(True, "")):
            self.integrator.integrate.side_effect = RuntimeError("boom")
            r = self.client.post("/api/code-integrate/integrate", json={
                "files": ["a.py"], "target_dir": "d",
            })
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Code integration failed"})


class ReportTests(Base):
    def test_report_found(self):
        self.integrator.get_report.return_value = {"project": "p"}
        r = self.client.get("/api/code-integrate/report/p")
        self.assertEqual(r.get_json(), {"project": "p"})
        self.integrator.get_report.assert_called_once_with("p")

    def test_report_missing_404(self):
        self.integrator.get_report.return_value = None
        r = self.client.get("/api/code-integrate/report/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_list_reports(self):
        self.integrator.list_reports.return_value = ["p"]
        r = self.client.get("/api/code-integrate/list")
        self.assertEqual(r.get_json(), {"reports": ["p"], "count": 1})

    def test_status(self):
        self.integrator.list_reports.return_value = ["p", "q"]
        r = self.client.get("/api/code-integrate/status")
        self.assertEqual(r.get_json(), {
            "status": "ready", "integrated_projects": 2, "projects": ["p", "q"],
        })


class SaveTests(Base):
    def test_filepath_required(self):
        r = self.client.post("/api/code-integrate/save", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "filepath required"})

    def test_traversal_400(self):
        with mock.patch.object(cib, "sanitize_filepath", return_value=None):
            r = self.client.post("/api/code-integrate/save", json={"filepath": "../x"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("traversal", r.get_json()["error"])

    def test_not_allowed_403(self):
        with mock.patch.object(cib, "sanitize_filepath", return_value="ok.json"), \
                mock.patch.object(cib, "validate_path", return_value=(False, "no")), \
                mock.patch.object(cib.logger, "warning") as warn:
            r = self.client.post("/api/code-integrate/save", json={"filepath": "ok.json"})
        self.assertEqual(r.status_code, 403)
        warn.assert_called_once()

    def test_success(self):
        with mock.patch.object(cib, "sanitize_filepath", return_value="ok.json"), \
                mock.patch.object(cib, "validate_path", return_value=(True, "")):
            r = self.client.post("/api/code-integrate/save", json={"filepath": "ok.json"})
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.integrator.save.assert_called_once_with("ok.json")

    def test_save_exception_500(self):
        with mock.patch.object(cib, "sanitize_filepath", return_value="ok.json"), \
                mock.patch.object(cib, "validate_path", return_value=(True, "")):
            self.integrator.save.side_effect = RuntimeError("boom")
            r = self.client.post("/api/code-integrate/save", json={"filepath": "ok.json"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Code save failed"})

    def test_reset(self):
        r = self.client.post("/api/code-integrate/reset")
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.integrator.reset.assert_called_once()


if __name__ == "__main__":
    unittest.main()
