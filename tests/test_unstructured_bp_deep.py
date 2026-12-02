"""Deep tests for orbit/orbit/core/unstructured_bp.py (Loop 56/2)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import unstructured_bp as ub


class _Result:
    def __init__(self, elements=None):
        self.elements = elements or []
        self._dict = {"chunks": 1}

    def to_dict(self):
        return self._dict


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(ub.unstructured_bp)
        self.client = self.app.test_client()

    def _processor(self):
        patcher = mock.patch.object(ub, "_get_up")
        up = patcher.start().return_value
        self.addCleanup(patcher.stop)
        return up


class StatusStatsTests(Base):
    def test_routes_status_stats(self):
        self.assertEqual(ub.unstructured_bp.name, "unstructured_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/unstructured/status", "/api/unstructured/process",
                  "/api/unstructured/tables", "/api/unstructured/elements",
                  "/api/unstructured/stats"):
            self.assertIn(p, rules)
        up = self._processor()
        up.get_status.return_value = {"ok": True}
        up.get_stats.return_value = {"docs": 3}
        self.assertEqual(self.client.get("/api/unstructured/status").get_json(), {"ok": True})
        self.assertEqual(self.client.get("/api/unstructured/stats").get_json(), {"docs": 3})

    def test_get_up_returns_processor(self):
        import orbit.orbit.core.unstructured_processor as proc

        with mock.patch.object(proc, "get_processor", return_value="sentinel") as gp:
            self.assertEqual(ub._get_up(), "sentinel")
        gp.assert_called_once_with()


class ProcessTests(Base):
    def test_requires_text_or_file(self):
        for payload in ({}, {"text": ""}, {"file_path": ""}):
            r = self.client.post("/api/unstructured/process", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "text or file_path required"})
        self.assertEqual(self.client.post("/api/unstructured/process").status_code, 400)

    def test_text_path(self):
        up = self._processor()
        up.process_text.return_value = _Result()
        body = self.client.post("/api/unstructured/process", json={
            "text": "hi", "strategy": "fast", "chunk_size": 5, "chunk_overlap": 1}).get_json()
        self.assertEqual(body, {"chunks": 1})
        up.process_text.assert_called_once_with("hi", strategy="fast", chunk_size=5, chunk_overlap=1)

    def test_text_defaults(self):
        up = self._processor()
        up.process_text.return_value = _Result()
        body = self.client.post("/api/unstructured/process", json={"text": "hi"}).get_json()
        self.assertEqual(body, {"chunks": 1})
        up.process_text.assert_called_once_with("hi", strategy="auto", chunk_size=None, chunk_overlap=None)

    def test_file_path_blocked_403(self):
        with mock.patch.object(ub, "validate_path", return_value=(False, "outside root")) as vp:
            r = self.client.post("/api/unstructured/process", json={"file_path": "/etc/passwd"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json(), {"error": "path not allowed", "reason": "outside root"})
        vp.assert_called_once_with("/etc/passwd", mutate=False)

    def test_file_path_allowed(self):
        up = self._processor()
        up.process_file.return_value = _Result()
        with mock.patch.object(ub, "validate_path", return_value=(True, "")):
            body = self.client.post("/api/unstructured/process", json={
                "file_path": "doc.pdf", "strategy": "auto"}).get_json()
        self.assertEqual(body, {"chunks": 1})
        up.process_file.assert_called_once_with("doc.pdf", strategy="auto",
                                                chunk_size=None, chunk_overlap=None)


class TablesTests(Base):
    def test_requires_file_path(self):
        for payload in ({}, {"file_path": ""}):
            r = self.client.post("/api/unstructured/tables", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "file_path required"})
        self.assertEqual(self.client.post("/api/unstructured/tables").status_code, 400)

    def test_blocked_403(self):
        with mock.patch.object(ub, "validate_path", return_value=(False, "bad")):
            r = self.client.post("/api/unstructured/tables", json={"file_path": "x"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json(), {"error": "path not allowed", "reason": "bad"})

    def test_ok(self):
        up = self._processor()
        up.extract_tables.return_value = [{"rows": 2}]
        with mock.patch.object(ub, "validate_path", return_value=(True, "")):
            body = self.client.post("/api/unstructured/tables", json={"file_path": "x"}).get_json()
        self.assertEqual(body, {"tables": [{"rows": 2}], "count": 1})
        up.extract_tables.assert_called_once_with("x")


class ElementsTests(Base):
    def test_requires_text_or_file(self):
        for payload in ({}, {}):
            r = self.client.post("/api/unstructured/elements", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "text or file_path required"})
        self.assertEqual(self.client.post("/api/unstructured/elements").status_code, 400)

    def test_text_path(self):
        up = self._processor()
        up.process_text.return_value = _Result(elements=["a", "b"])
        body = self.client.post("/api/unstructured/elements", json={
            "text": "hi", "strategy": "fast"}).get_json()
        self.assertEqual(body, {"elements": ["a", "b"], "count": 2})
        up.process_text.assert_called_once_with("hi", strategy="fast")

    def test_file_blocked_403(self):
        with mock.patch.object(ub, "validate_path", return_value=(False, "nope")):
            r = self.client.post("/api/unstructured/elements", json={"file_path": "x"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json(), {"error": "path not allowed", "reason": "nope"})

    def test_file_allowed(self):
        up = self._processor()
        up.process_file.return_value = _Result(elements=["e"])
        with mock.patch.object(ub, "validate_path", return_value=(True, "")):
            body = self.client.post("/api/unstructured/elements", json={
                "file_path": "x", "strategy": "auto"}).get_json()
        self.assertEqual(body, {"elements": ["e"], "count": 1})
        up.process_file.assert_called_once_with("x", strategy="auto")


if __name__ == "__main__":
    unittest.main()
