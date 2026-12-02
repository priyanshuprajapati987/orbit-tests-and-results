"""Deep tests for orbit/orbit/core/idea_bp.py (Loop 60/3)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import idea_bp as ib


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(ib.idea_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(ib, "get_idea_vault")
        self.vault = p.start().return_value
        self.addCleanup(p.stop)


class AddTests(Base):
    def test_title_required(self):
        r = self.client.post("/api/ideas/add", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "title required"})

    def test_defaults(self):
        self.vault.add_idea.return_value = {"id": "i1"}
        r = self.client.post("/api/ideas/add", json={"title": "T"})
        self.assertEqual(r.get_json(), {"id": "i1"})
        self.vault.add_idea.assert_called_once_with(
            title="T", description="", category="personal", feasibility=5, impact=5, tags=None,
        )

    def test_all_fields(self):
        self.vault.add_idea.return_value = {"id": "i2"}
        r = self.client.post("/api/ideas/add", json={
            "title": "T", "description": "D", "category": "tech",
            "feasibility": 8, "impact": 9, "tags": ["a"],
        })
        self.assertEqual(r.status_code, 200)
        self.vault.add_idea.assert_called_once_with(
            title="T", description="D", category="tech", feasibility=8, impact=9, tags=["a"],
        )

    def test_bad_body(self):
        r = self.client.post("/api/ideas/add", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_error_handler_500(self):
        self.vault.add_idea.side_effect = RuntimeError("db")
        r = self.client.post("/api/ideas/add", json={"title": "T"})
        self.assertEqual(r.status_code, 500)


class ListGetTests(Base):
    def test_list_defaults(self):
        self.vault.list_ideas.return_value = [{"id": "i1"}]
        r = self.client.get("/api/ideas/list")
        self.assertEqual(r.get_json(), {"ideas": [{"id": "i1"}]})
        self.vault.list_ideas.assert_called_once_with(category=None, sort_by="score")

    def test_list_filters(self):
        self.vault.list_ideas.return_value = []
        r = self.client.get("/api/ideas/list?category=tech&sort=recent")
        self.assertEqual(r.status_code, 200)
        self.vault.list_ideas.assert_called_once_with(category="tech", sort_by="recent")

    def test_list_error_500(self):
        self.vault.list_ideas.side_effect = RuntimeError("db")
        r = self.client.get("/api/ideas/list")
        self.assertEqual(r.status_code, 500)

    def test_get_found(self):
        self.vault.get_idea.return_value = {"id": "i1"}
        r = self.client.get("/api/ideas/i1")
        self.assertEqual(r.get_json(), {"id": "i1"})

    def test_get_missing_404(self):
        self.vault.get_idea.return_value = None
        r = self.client.get("/api/ideas/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "idea not found"})


class UpdateDeleteTests(Base):
    def test_update_ok(self):
        self.vault.update_idea.return_value = {"id": "i1", "title": "new"}
        r = self.client.post("/api/ideas/update/i1", json={"title": "new"})
        self.assertEqual(r.get_json(), {"id": "i1", "title": "new"})
        self.vault.update_idea.assert_called_once_with("i1", title="new")

    def test_update_missing_404(self):
        self.vault.update_idea.return_value = None
        r = self.client.post("/api/ideas/update/x", json={"title": "new"})
        self.assertEqual(r.status_code, 404)

    def test_update_bad_body(self):
        self.vault.update_idea.return_value = {"id": "i1"}
        r = self.client.post("/api/ideas/update/i1", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.vault.update_idea.assert_called_once_with("i1")

    def test_delete_post_ok(self):
        self.vault.delete_idea.return_value = True
        r = self.client.post("/api/ideas/delete/i1")
        self.assertEqual(r.get_json(), {"deleted": True})
        self.vault.delete_idea.assert_called_once_with("i1")

    def test_delete_route_via_delete_verb(self):
        self.vault.delete_idea.return_value = True
        r = self.client.delete("/api/ideas/i1")
        self.assertEqual(r.get_json(), {"deleted": True})

    def test_delete_missing_404(self):
        self.vault.delete_idea.return_value = False
        r = self.client.post("/api/ideas/delete/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "idea not found"})


class TopScoreTests(Base):
    def test_top_default_limit(self):
        self.vault.get_top_ideas.return_value = []
        r = self.client.get("/api/ideas/top")
        self.assertEqual(r.get_json(), {"ideas": []})
        self.vault.get_top_ideas.assert_called_once_with(limit=5)

    def test_top_custom_limit(self):
        self.vault.get_top_ideas.return_value = [{"id": "i1"}]
        r = self.client.get("/api/ideas/top?limit=2")
        self.assertEqual(r.status_code, 200)
        self.vault.get_top_ideas.assert_called_once_with(limit=2)

    def test_score_defaults(self):
        self.vault.score_idea.return_value = {"id": "i1", "score": 7}
        r = self.client.post("/api/ideas/i1/score", json={})
        self.assertEqual(r.get_json(), {"id": "i1", "score": 7})
        self.vault.score_idea.assert_called_once_with("i1", 5, 5)

    def test_score_custom(self):
        self.vault.score_idea.return_value = {"id": "i1"}
        r = self.client.post("/api/ideas/i1/score", json={"feasibility": 3, "impact": 9})
        self.assertEqual(r.status_code, 200)
        self.vault.score_idea.assert_called_once_with("i1", 3, 9)

    def test_score_missing_404(self):
        self.vault.score_idea.return_value = None
        r = self.client.post("/api/ideas/x/score", json={})
        self.assertEqual(r.status_code, 404)


class ConvertSearchRelatedTests(Base):
    def test_convert_ok(self):
        self.vault.convert_to_goal.return_value = {"id": "i1", "goal_id": "g1"}
        r = self.client.post("/api/ideas/i1/convert-to-goal")
        self.assertEqual(r.get_json(), {"id": "i1", "goal_id": "g1"})
        self.vault.convert_to_goal.assert_called_once_with("i1")

    def test_convert_short_route(self):
        self.vault.convert_to_goal.return_value = {"id": "i1"}
        r = self.client.post("/api/ideas/i1/convert")
        self.assertEqual(r.status_code, 200)

    def test_convert_missing_404(self):
        self.vault.convert_to_goal.return_value = None
        r = self.client.post("/api/ideas/x/convert")
        self.assertEqual(r.status_code, 404)

    def test_search_empty_returns_empty(self):
        r = self.client.get("/api/ideas/search")
        self.assertEqual(r.get_json(), {"ideas": []})
        self.vault.search_ideas.assert_not_called()

    def test_search_found(self):
        self.vault.search_ideas.return_value = [{"id": "i1"}]
        r = self.client.get("/api/ideas/search?q=ai")
        self.assertEqual(r.get_json(), {"ideas": [{"id": "i1"}]})
        self.vault.search_ideas.assert_called_once_with("ai")

    def test_related(self):
        self.vault.get_related_ideas.return_value = [{"id": "i2"}]
        r = self.client.get("/api/ideas/i1/related")
        self.assertEqual(r.get_json(), {"ideas": [{"id": "i2"}]})
        self.vault.get_related_ideas.assert_called_once_with("i1")


if __name__ == "__main__":
    unittest.main()
