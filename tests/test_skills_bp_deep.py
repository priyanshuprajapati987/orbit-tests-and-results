"""Deep tests for orbit/orbit/core/skills_bp.py (Loop 60/2)."""

import types
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import skills_bp as sb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(sb.skills_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(sb, "get_skills_marketplace")
        self.market = p.start().return_value
        self.addCleanup(p.stop)


class ListTests(Base):
    def test_list_skills(self):
        self.market.list_skills.return_value = [{"id": "s1"}]
        r = self.client.get("/api/skills")
        self.assertEqual(r.get_json(), {"skills": [{"id": "s1"}]})

    def test_categories(self):
        self.market.get_categories.return_value = {"a": 2}
        r = self.client.get("/api/skills/categories")
        self.assertEqual(r.get_json(), {"a": 2})


class InstallTests(Base):
    def test_id_required(self):
        r = self.client.post("/api/skills/install", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "id required"})

    def test_defaults(self):
        self.market.install.return_value = {"ok": True}
        r = self.client.post("/api/skills/install", json={"id": "s1"})
        self.assertEqual(r.get_json(), {"ok": True})
        self.market.install.assert_called_once_with(
            "s1", name="", description="", version="1.0.0", author="user",
            category="general", filename="",
        )

    def test_all_fields(self):
        self.market.install.return_value = {"ok": True}
        r = self.client.post("/api/skills/install", json={
            "id": "s1", "name": "N", "description": "D", "version": "2.0.0",
            "author": "me", "category": "dev", "filename": "s.py",
        })
        self.assertEqual(r.status_code, 200)
        self.market.install.assert_called_once_with(
            "s1", name="N", description="D", version="2.0.0", author="me",
            category="dev", filename="s.py",
        )

    def test_bad_body(self):
        self.market.install.return_value = {"ok": True}
        r = self.client.post("/api/skills/install", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)


class ToggleUninstallTests(Base):
    def test_toggle_ok(self):
        self.market.toggle.return_value = True
        r = self.client.post("/api/skills/s1/toggle")
        self.assertEqual(r.get_json(), {"status": "ok", "enabled": True})
        self.market.toggle.assert_called_once_with("s1")

    def test_toggle_missing_404(self):
        self.market.toggle.return_value = None
        r = self.client.post("/api/skills/s1/toggle")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})

    def test_uninstall_ok(self):
        self.market.uninstall.return_value = True
        r = self.client.delete("/api/skills/s1")
        self.assertEqual(r.get_json(), {"status": "ok"})

    def test_uninstall_missing_404(self):
        self.market.uninstall.return_value = False
        r = self.client.delete("/api/skills/s1")
        self.assertEqual(r.status_code, 404)


class RunTests(Base):
    def test_json_body(self):
        self.market.run_skill.return_value = {"out": 1}
        r = self.client.post("/api/skills/s1/run", json={"x": 2})
        self.assertEqual(r.get_json(), {"out": 1})
        self.market.run_skill.assert_called_once_with("s1", x=2)

    def test_non_json_body(self):
        self.market.run_skill.return_value = {"out": 0}
        r = self.client.post("/api/skills/s1/run", data="x", content_type="text/plain")
        self.assertEqual(r.status_code, 200)
        self.market.run_skill.assert_called_once_with("s1")

    def test_bad_json_body(self):
        self.market.run_skill.return_value = {"out": 0}
        r = self.client.post("/api/skills/s1/run", data="{bad", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.market.run_skill.assert_called_once_with("s1")

    def test_exception_500(self):
        self.market.run_skill.side_effect = RuntimeError("boom")
        with mock.patch.object(sb.logger, "exception") as exc:
            r = self.client.post("/api/skills/s1/run", json={"x": 1})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Skill execution failed"})
        exc.assert_called_once()


class LibraryTests(Base):
    def test_crystallize_task_required(self):
        r = self.client.post("/api/skills/crystallize", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "task is required"})

    def test_crystallize_success(self):
        lib = mock.MagicMock()
        lib.crystallize.return_value = types.SimpleNamespace(id="sk1", name="My Skill")
        with mock.patch("orbit.orbit.skill_library.get_skill_library", return_value=lib):
            r = self.client.post("/api/skills/crystallize", json={"task": "do it"})
        self.assertEqual(r.get_json(), {"status": "crystallized", "skill_id": "sk1", "name": "My Skill"})
        lib.crystallize.assert_called_once_with(
            task="do it", steps=[], tools_used=[], agent_id="",
            success=True, tags=[], duration_ms=0.0,
        )

    def test_crystallize_all_fields(self):
        lib = mock.MagicMock()
        lib.crystallize.return_value = types.SimpleNamespace(id="sk2", name="N")
        with mock.patch("orbit.orbit.skill_library.get_skill_library", return_value=lib):
            r = self.client.post("/api/skills/crystallize", json={
                "task": "t", "steps": ["a"], "tools_used": ["shell"], "agent_id": "queen",
                "success": False, "tags": ["x"], "duration_ms": 12.5,
            })
        self.assertEqual(r.status_code, 200)
        lib.crystallize.assert_called_once_with(
            task="t", steps=["a"], tools_used=["shell"], agent_id="queen",
            success=False, tags=["x"], duration_ms=12.5,
        )

    def test_crystallize_exception_500(self):
        lib = mock.MagicMock()
        lib.crystallize.side_effect = RuntimeError("boom")
        with mock.patch("orbit.orbit.skill_library.get_skill_library", return_value=lib), \
                mock.patch.object(sb.logger, "exception") as exc:
            r = self.client.post("/api/skills/crystallize", json={"task": "t"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Skill crystallize failed"})
        exc.assert_called_once()

    def test_recall_query_required(self):
        r = self.client.post("/api/skills/recall", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "query is required"})

    def test_recall_success(self):
        lib = mock.MagicMock()
        lib.recall.return_value = [{"id": "s1"}]
        with mock.patch("orbit.orbit.skill_library.get_skill_library", return_value=lib):
            r = self.client.post("/api/skills/recall", json={"query": "deploy"})
        self.assertEqual(r.get_json(), {"skills": [{"id": "s1"}], "count": 1})
        lib.recall.assert_called_once_with("deploy", 5)

    def test_recall_custom_limit(self):
        lib = mock.MagicMock()
        lib.recall.return_value = []
        with mock.patch("orbit.orbit.skill_library.get_skill_library", return_value=lib):
            r = self.client.post("/api/skills/recall", json={"query": "q", "limit": 2})
        self.assertEqual(r.status_code, 200)
        lib.recall.assert_called_once_with("q", 2)

    def test_recall_exception_500(self):
        lib = mock.MagicMock()
        lib.recall.side_effect = RuntimeError("boom")
        with mock.patch("orbit.orbit.skill_library.get_skill_library", return_value=lib), \
                mock.patch.object(sb.logger, "exception") as exc:
            r = self.client.post("/api/skills/recall", json={"query": "q"})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Skill recall failed"})
        exc.assert_called_once()


if __name__ == "__main__":
    unittest.main()
