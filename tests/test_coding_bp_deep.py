"""Deep tests for orbit/orbit/core/coding_bp.py (guarded coding API).

Every route: happy path + error mapping + never-500 catch-all.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask
from orbit.core import coding_bp as cb
from orbit.core.coding_autonomy import CodingAutonomy, PendingEditStore


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ctl = CodingAutonomy(store=PendingEditStore(path=self.tmp / "store.json"))
        self._patch(cb, "get_coding_autonomy", return_value=self.ctl)
        app = Flask(__name__)
        app.register_blueprint(cb.coding_bp)
        app.config["TESTING"] = True
        self.client = app.test_client()

    def _patch(self, target, attr, **kw):
        p = mock.patch.object(target, attr, **kw)
        p.start()
        self.addCleanup(p.stop)

    def _fail(self, method, attr):
        self._patch(self.ctl, attr, side_effect=RuntimeError("boom"))
        return getattr(self.client, method)


class TestCodingBP(Base):
    def test_scan(self):
        (self.tmp / "a.py").write_text("x=1", encoding="utf-8")
        r = self.client.get("/api/code/scan", query_string={"root": str(self.tmp), "max_files": "5"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["count"], 1)
        r2 = self.client.get("/api/code/scan", query_string={"root": str(self.tmp / "missing")})
        self.assertEqual(r2.status_code, 400)
        self._fail("get", "scan_repo")
        self.assertEqual(self.client.get("/api/code/scan").status_code, 400)

    def test_read(self):
        f = self.tmp / "f.txt"
        f.write_text("hello", encoding="utf-8")
        self.assertEqual(self.client.get("/api/code/read", query_string={"path": str(f)}).status_code, 200)
        self.assertEqual(self.client.get("/api/code/read", query_string={"path": ""}).status_code, 400)
        missing = self.client.get("/api/code/read", query_string={"path": str(self.tmp / "none")})
        self.assertEqual(missing.status_code, 404)
        self._fail("get", "read_file")
        self.assertEqual(self.client.get("/api/code/read").status_code, 400)

    def test_propose_apply_rollback_edits(self):
        target = self.tmp / "c.py"
        target.write_text("v1", encoding="utf-8")
        r = self.client.post("/api/code/propose", json={"path": str(target), "new_text": "v2"})
        self.assertEqual(r.status_code, 200, r.get_json())
        eid = r.get_json()["edit"]["id"]
        self.assertNotIn("new_text", r.get_json()["edit"])

        edits = self.client.get("/api/code/edits", query_string={"limit": "5"})
        self.assertEqual(edits.status_code, 200)
        self.assertTrue(any(e["id"] == eid for e in edits.get_json()["edits"]))

        # policy blocks by default in a non-approved temp root scenario -> 409
        applied = self.client.post(f"/api/code/apply/{eid}", json={"approved": True})
        self.assertIn(applied.status_code, (200, 409), applied.get_json())
        if applied.status_code == 200:
            rb = self.client.post(f"/api/code/rollback/{eid}")
            self.assertEqual(rb.status_code, 200, rb.get_json())

        self.assertEqual(self.client.post("/api/code/propose", json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/code/apply/missing", json={}).status_code, 404)
        self.assertEqual(self.client.post("/api/code/rollback/missing").status_code, 404)
        self.assertEqual(self.client.get("/api/code/edits", query_string={"limit": "x"}).status_code, 400)

        self._fail("post", "propose_edit")
        self.assertEqual(self.client.post("/api/code/propose", json={}).status_code, 400)
        self._fail("post", "apply_edit")
        self.assertEqual(self.client.post("/api/code/apply/x", json={}).status_code, 400)
        self._fail("post", "rollback_edit")
        self.assertEqual(self.client.post("/api/code/rollback/x").status_code, 400)
        self._fail("get", "list_pending")
        self.assertEqual(self.client.get("/api/code/edits").status_code, 400)

    def test_test_route_never_500(self):
        r = self.client.post("/api/code/test", json={"pytest_args": ["-c", "evil.ini"]})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()["ok"])
        self._fail("post", "run_tests")
        self.assertEqual(self.client.post("/api/code/test", json={}).status_code, 400)

    def test_git_routes(self):
        self._patch(self.ctl, "git_status", return_value={"ok": True, "branch": "main"})
        r = self.client.get("/api/code/git/status")
        self.assertEqual(r.status_code, 200)
        self._patch(self.ctl, "git_diff", return_value={"ok": True, "diff": ""})
        self.assertEqual(self.client.get("/api/code/git/diff").status_code, 200)

        self._patch(self.ctl, "git_status", return_value={"ok": False, "error": "no git"})
        self.assertEqual(self.client.get("/api/code/git/status").status_code, 400)
        self._patch(self.ctl, "git_diff", return_value={"ok": False, "error": "no git"})
        self.assertEqual(self.client.get("/api/code/git/diff").status_code, 400)

        self._patch(self.ctl, "git_status", side_effect=RuntimeError("boom"))
        self.assertEqual(self.client.get("/api/code/git/status").status_code, 400)
        self._patch(self.ctl, "git_diff", side_effect=RuntimeError("boom"))
        self.assertEqual(self.client.get("/api/code/git/diff").status_code, 400)


if __name__ == "__main__":
    unittest.main()
