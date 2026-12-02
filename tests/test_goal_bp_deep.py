"""Deep tests for orbit/orbit/core/goal_bp.py (Loop 54/1)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import goal_bp as gb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(gb.goal_bp)
        self.client = self.app.test_client()


class ListDetailTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(gb.goal_bp.name, "goals")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/goals", "/api/goals/<goal_id>", "/api/goals/add",
                  "/api/goals/<goal_id>/progress", "/api/goals/<goal_id>/milestone",
                  "/api/goals/<goal_id>/milestone/<int:idx>/complete",
                  "/api/goals/<goal_id>/subgoal", "/api/goals/suggestions",
                  "/api/goals/stats"):
            self.assertIn(p, rules)

    def test_list_ok_and_empty(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.get_all.return_value = [{"id": "g1"}]
            self.assertEqual(self.client.get("/api/goals").get_json(), {"goals": [{"id": "g1"}]})
            gt.return_value.get_all.return_value = []
            self.assertEqual(self.client.get("/api/goals").get_json(), {"goals": []})

    def test_list_error(self):
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            r = self.client.get("/api/goals")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})

    def test_detail_ok_not_found_error(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.get_goal.return_value = {"id": "g1"}
            self.assertEqual(self.client.get("/api/goals/g1").get_json(), {"id": "g1"})
            gt.return_value.get_goal.return_value = None
            r = self.client.get("/api/goals/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "goal not found"})
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.get("/api/goals/g1").status_code, 500)


class AddTests(Base):
    def test_defaults_and_full_payload(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.add_goal.return_value = {"id": "g1"}
            self.client.post("/api/goals/add", json={"title": "T"})
            gt.return_value.add_goal.assert_called_once_with(
                title="T", category="personal", description="",
                deadline="", priority="medium")
            self.client.post("/api/goals/add", json={
                "title": "T2", "category": "tech", "description": "D",
                "deadline": "2026-12-31", "priority": "high"})
            gt.return_value.add_goal.assert_called_with(
                title="T2", category="tech", description="D",
                deadline="2026-12-31", priority="high")

    def test_missing_title_and_no_body(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            r1 = self.client.post("/api/goals/add", json={"description": "x"})
            r2 = self.client.post("/api/goals/add")
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(r2.status_code, 400)
        gt.return_value.add_goal.assert_not_called()

    def test_error(self):
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.post("/api/goals/add", json={"title": "T"}).status_code, 500)


class ProgressTests(Base):
    def test_put_post_and_coercion(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.update_progress.return_value = {"id": "g1"}
            self.assertEqual(self.client.put("/api/goals/g1/progress", json={"progress": 50}).status_code, 200)
            gt.return_value.update_progress.assert_called_with("g1", 50)
            self.client.post("/api/goals/g1/progress", json={"progress": "75"})
            gt.return_value.update_progress.assert_called_with("g1", 75)
            self.client.post("/api/goals/g1/progress", json={})
            gt.return_value.update_progress.assert_called_with("g1", 0)

    def test_bad_progress(self):
        for payload in ({"progress": "abc"}, {"progress": None}):
            r = self.client.post("/api/goals/g1/progress", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertIn("must be a number", r.get_json()["error"])

    def test_not_found_and_error(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.update_progress.return_value = None
            self.assertEqual(self.client.post("/api/goals/nope/progress", json={"progress": 1}).status_code, 404)
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.post("/api/goals/g1/progress", json={"progress": 1}).status_code, 500)


class MilestoneTests(Base):
    def test_add_ok_and_defaults(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.add_milestone.return_value = {"id": "m1"}
            self.client.post("/api/goals/g1/milestone", json={"title": "M"})
            gt.return_value.add_milestone.assert_called_once_with("g1", "M", "")
            self.client.post("/api/goals/g1/milestone", json={"title": "M", "target": "T"})
            gt.return_value.add_milestone.assert_called_with("g1", "M", "T")

    def test_add_missing_title_and_not_found(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            self.assertEqual(self.client.post("/api/goals/g1/milestone", json={}).status_code, 400)
            gt.return_value.add_milestone.assert_not_called()
            gt.return_value.add_milestone.return_value = None
            self.assertEqual(self.client.post("/api/goals/nope/milestone", json={"title": "M"}).status_code, 404)

    def test_add_error(self):
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.post("/api/goals/g1/milestone", json={"title": "M"}).status_code, 500)

    def test_complete_ok_not_found_bad_idx_error(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.complete_milestone.return_value = True
            r = self.client.post("/api/goals/g1/milestone/0/complete")
            self.assertEqual(r.get_json(), {"status": "ok"})
            gt.return_value.complete_milestone.assert_called_once_with("g1", 0)
            gt.return_value.complete_milestone.return_value = False
            r = self.client.post("/api/goals/nope/milestone/3/complete")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})
        self.assertEqual(self.client.post("/api/goals/g1/milestone/abc/complete").status_code, 404)
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.post("/api/goals/g1/milestone/0/complete").status_code, 500)


class SubGoalDeleteTests(Base):
    def test_subgoal_ok_400_404_500(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.add_sub_goal.return_value = {"id": "s1"}
            self.assertEqual(self.client.post("/api/goals/g1/subgoal", json={"title": "S"}).get_json(), {"id": "s1"})
            gt.return_value.add_sub_goal.assert_called_once_with("g1", "S")
            self.assertEqual(self.client.post("/api/goals/g1/subgoal", json={}).status_code, 400)
            gt.return_value.add_sub_goal.return_value = None
            self.assertEqual(self.client.post("/api/goals/nope/subgoal", json={"title": "S"}).status_code, 404)
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.post("/api/goals/g1/subgoal", json={"title": "S"}).status_code, 500)

    def test_delete_ok_404_500(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.delete_goal.return_value = True
            self.assertEqual(self.client.delete("/api/goals/g1").get_json(), {"status": "deleted"})
            gt.return_value.delete_goal.return_value = False
            self.assertEqual(self.client.delete("/api/goals/nope").status_code, 404)
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.delete("/api/goals/g1").status_code, 500)


class SuggestionsStatsTests(Base):
    def test_suggestions(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.get_suggestions.return_value = ["do X"]
            self.assertEqual(self.client.get("/api/goals/suggestions").get_json(), {"suggestions": ["do X"]})
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.get("/api/goals/suggestions").status_code, 500)

    def test_stats(self):
        with mock.patch.object(gb, "get_goal_tracker") as gt:
            gt.return_value.get_stats.return_value = {"total": 5}
            self.assertEqual(self.client.get("/api/goals/stats").get_json(), {"total": 5})
        with mock.patch.object(gb, "get_goal_tracker", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.get("/api/goals/stats").status_code, 500)


if __name__ == "__main__":
    unittest.main()
