"""Deep tests for orbit/orbit/core/skill_learning_bp.py (Loop 52/5)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import skill_learning_bp as sb


class _Skill:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(sb.skill_learning_bp)
        self.client = self.app.test_client()


class RouteTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(sb.skill_learning_bp.name, "skill_learning")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for path in ("/api/skill-learning/dashboard", "/api/skill-learning/record",
                     "/api/skill-learning/search", "/api/skill-learning/skills",
                     "/api/skill-learning/skills/<skill_id>", "/api/skill-learning/patterns",
                     "/api/skill-learning/stats"):
            self.assertIn(path, rules)

    def test_dashboard(self):
        with mock.patch.object(sb, "get_skill_dashboard", return_value={"total": 2}):
            self.assertEqual(self.client.get("/api/skill-learning/dashboard").get_json(), {"total": 2})

    def test_record_validation(self):
        self.assertEqual(self.client.post("/api/skill-learning/record", json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/skill-learning/record", json={"task_id": "t"}).status_code, 400)

    def test_record_success_and_defaults(self):
        trace = mock.Mock(task_id="t1", extracted_skills=["s"])
        with mock.patch.object(sb, "get_skill_learner") as gl:
            gl.return_value.record_task.return_value = trace
            r = self.client.post("/api/skill-learning/record", json={
                "task_id": "t1", "description": "d", "steps": [1], "result": "r",
                "success": False, "duration_ms": 9})
            self.assertEqual(r.get_json()["extracted_skills"], ["s"])
            self.client.post("/api/skill-learning/record", json={"task_id": "t2", "description": "d"})
        self.assertEqual(gl.return_value.record_task.call_args_list[0].args,
                         ("t1", "d", [1], "r", False, 9))
        self.assertEqual(gl.return_value.record_task.call_args_list[1].args,
                         ("t2", "d", [], "", True, 0))

    def test_search(self):
        with mock.patch.object(sb, "get_skill_store") as gs:
            gs.return_value.search.return_value = [_Skill(id="s1")]
            r = self.client.get("/api/skill-learning/search?q=q&category=c&limit=5")
        self.assertEqual(r.get_json(), {"skills": [{"id": "s1"}], "count": 1})
        gs.return_value.search.assert_called_once_with("q", category="c", limit=5)

    def test_search_defaults_and_clamp(self):
        with mock.patch.object(sb, "get_skill_store") as gs:
            gs.return_value.search.return_value = []
            self.client.get("/api/skill-learning/search")
            self.client.get("/api/skill-learning/search?limit=1000")
        self.assertEqual([c.kwargs["limit"] for c in gs.return_value.search.call_args_list], [20, 200])

    def test_search_invalid_limit_400(self):
        # args.get(type=int) returns the default for junk input; force a
        # non-int at module level so the explicit guard is exercised.
        fake_request = mock.MagicMock()
        fake_request.args.get.return_value = "bad"
        with mock.patch.object(sb, "request", fake_request), self.app.test_request_context():
            resp, status = sb.search_skills()
        self.assertEqual(status, 400)
        self.assertIn("error", resp.get_json())

    def test_list_get_delete_skills(self):
        with mock.patch.object(sb, "get_skill_store") as gs:
            gs.return_value._skills = {"s1": _Skill(id="s1")}
            self.assertEqual(self.client.get("/api/skill-learning/skills").get_json()["count"], 1)
            gs.return_value._skills = {}
            self.assertEqual(self.client.get("/api/skill-learning/skills").get_json()["skills"], [])
            gs.return_value.get.return_value = _Skill(id="s1")
            self.assertEqual(self.client.get("/api/skill-learning/skills/s1").get_json()["id"], "s1")
            gs.return_value.get.return_value = None
            self.assertEqual(self.client.get("/api/skill-learning/skills/s1").status_code, 404)
            gs.return_value.delete.return_value = True
            self.assertEqual(self.client.delete("/api/skill-learning/skills/s1").get_json()["status"], "ok")
            gs.return_value.delete.return_value = False
            self.assertEqual(self.client.delete("/api/skill-learning/skills/s1").status_code, 404)

    def test_patterns_and_stats(self):
        with mock.patch.object(sb, "get_skill_learner") as gl, \
                mock.patch.object(sb, "get_skill_store") as gs:
            gl.return_value.learn_from_failures.return_value = [{"p": 1}]
            self.assertEqual(self.client.get("/api/skill-learning/patterns").get_json()["count"], 1)
            gs.return_value.get_stats.return_value = {"total": 4}
            self.assertEqual(self.client.get("/api/skill-learning/stats").get_json()["total"], 4)

    def test_error_handler_wraps_exception(self):
        with mock.patch.object(sb, "get_skill_dashboard", side_effect=RuntimeError("boom")):
            r = self.client.get("/api/skill-learning/dashboard")
        self.assertEqual(r.status_code, 500)
        body = r.get_json()
        self.assertEqual(body["error"], "boom")
        self.assertEqual(body["route"], "dashboard")
        self.assertEqual(body["type"], "RuntimeError")


if __name__ == "__main__":
    unittest.main()
