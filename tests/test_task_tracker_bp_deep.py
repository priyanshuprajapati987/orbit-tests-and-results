"""Deep tests for orbit/orbit/core/task_tracker_bp.py (Loop 57/5)."""

import unittest
from dataclasses import dataclass
from unittest import mock

from flask import Flask

from orbit.orbit.core import task_tracker_bp as tb


@dataclass
class FakeComment:
    id: str = "c1"
    text: str = "hello"
    author: str = "user"


def _task(tid="t1"):
    task = mock.MagicMock()
    task.to_dict.return_value = {"id": tid}
    return task


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(tb.task_tracker_bp)
        self.client = self.app.test_client()
        patcher = mock.patch.object(tb, "get_task_tracker")
        self.tracker = patcher.start().return_value
        self.addCleanup(patcher.stop)


class RoutesTests(Base):
    def test_blueprint_and_routes(self):
        self.assertEqual(tb.task_tracker_bp.name, "task_tracker_bp")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for path in (
            "/api/tasks", "/api/tasks/<task_id>", "/api/tasks/<task_id>/move",
            "/api/tasks/board", "/api/tasks/backlog", "/api/tasks/stats",
            "/api/tasks/<task_id>/comments", "/api/tasks/<task_id>/subtasks",
            "/api/tasks/<task_id>/subtasks/<subtask_id>/toggle",
        ):
            self.assertIn(path, rules)


class CoercionTests(unittest.TestCase):
    def test_status(self):
        self.assertEqual(tb._coerce_status("done"), "done")
        self.assertEqual(tb._coerce_status("bogus"), "backlog")
        self.assertEqual(tb._coerce_status(None), "backlog")
        self.assertEqual(tb._coerce_status("x", default="todo"), "todo")

    def test_priority(self):
        self.assertEqual(tb._coerce_priority("3"), 3)
        self.assertEqual(tb._coerce_priority(99), 4)
        self.assertEqual(tb._coerce_priority(-5), 0)
        self.assertEqual(tb._coerce_priority("bad"), 2)
        self.assertEqual(tb._coerce_priority(None), 2)

    def test_nonneg_int(self):
        self.assertEqual(tb._coerce_nonneg_int("15"), 15)
        self.assertEqual(tb._coerce_nonneg_int(-3), 0)
        self.assertEqual(tb._coerce_nonneg_int("nope"), 0)
        self.assertEqual(tb._coerce_nonneg_int(None), 0)


class ListTests(Base):
    def test_all_filters_forwarded(self):
        self.tracker.list_tasks.return_value = [_task()]
        body = self.client.get(
            "/api/tasks?status=done&priority=2&assignee=bob&goal_id=g1&tag=x&search=add"
        ).get_json()
        self.assertEqual(body, {"tasks": [{"id": "t1"}], "count": 1})
        self.tracker.list_tasks.assert_called_once_with(
            status="done", priority=2, assignee="bob",
            goal_id="g1", tag="x", search="add")

    def test_defaults(self):
        self.tracker.list_tasks.return_value = []
        body = self.client.get("/api/tasks").get_json()
        self.assertEqual(body, {"tasks": [], "count": 0})
        self.tracker.list_tasks.assert_called_once_with(
            status=None, priority=None, assignee=None,
            goal_id=None, tag=None, search=None)

    def test_bad_priority_becomes_none(self):
        self.tracker.list_tasks.return_value = []
        self.client.get("/api/tasks?priority=abc")
        self.tracker.list_tasks.assert_called_once_with(
            status=None, priority=None, assignee=None,
            goal_id=None, tag=None, search=None)


class CreateTests(Base):
    def test_title_required(self):
        for payload in ({}, {"title": ""}, {"title": "   "}, {"title": 5}):
            r = self.client.post("/api/tasks", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "title required"})
        self.assertEqual(self.client.post("/api/tasks").status_code, 400)
        self.tracker.create.assert_not_called()

    def test_full_payload_coerced(self):
        self.tracker.create.return_value = _task()
        r = self.client.post("/api/tasks", json={
            "title": "  Build it  ",
            "description": "d",
            "status": "bogus",
            "priority": "9",
            "assignee": "bob",
            "goal_id": "g1",
            "tags": ["a"],
            "due_date": "2026-01-01",
            "estimated_minutes": "-4",
            "dependencies": ["t0"],
        })
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json(), {"task": {"id": "t1"}})
        self.tracker.create.assert_called_once_with(
            title="Build it", description="d", status="backlog", priority=4,
            assignee="bob", goal_id="g1", tags=["a"], due_date="2026-01-01",
            estimated_minutes=0, dependencies=["t0"])

    def test_non_string_fields_default(self):
        self.tracker.create.return_value = _task()
        self.client.post("/api/tasks", json={
            "title": "Ok", "description": 5, "assignee": [], "goal_id": {},
            "tags": "nope", "due_date": 1, "dependencies": "nope",
        })
        self.tracker.create.assert_called_once_with(
            title="Ok", description="", status="backlog", priority=2,
            assignee="", goal_id="", tags=[], due_date="",
            estimated_minutes=0, dependencies=[])


class GetTests(Base):
    def test_found(self):
        self.tracker.get.return_value = _task()
        self.assertEqual(self.client.get("/api/tasks/t1").get_json(),
                         {"task": {"id": "t1"}})

    def test_not_found_404(self):
        self.tracker.get.return_value = None
        r = self.client.get("/api/tasks/t1")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})


class UpdateTests(Base):
    def test_valid_status_and_priority(self):
        self.tracker.update.return_value = _task()
        body = self.client.put("/api/tasks/t1", json={
            "status": "done", "priority": 7, "title": "New",
            "id": "ignored", "created_at": "ignored",
        }).get_json()
        self.assertEqual(body, {"task": {"id": "t1"}})
        self.tracker.update.assert_called_once_with(
            "t1", status="done", priority=4, title="New")

    def test_invalid_status_400(self):
        r = self.client.put("/api/tasks/t1", json={"status": "bogus"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("status must be one of", r.get_json()["error"])

    def test_title_non_string_400(self):
        r = self.client.put("/api/tasks/t1", json={"title": 9})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "title must be a string"})

    def test_not_found_404(self):
        self.tracker.update.return_value = None
        r = self.client.put("/api/tasks/t1", json={"title": "x"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_empty_body(self):
        self.tracker.update.return_value = _task()
        self.client.put("/api/tasks/t1")
        self.tracker.update.assert_called_once_with("t1")


class DeleteTests(Base):
    def test_delete_ok(self):
        self.tracker.delete.return_value = True
        self.assertEqual(self.client.delete("/api/tasks/t1").get_json(), {"ok": True})

    def test_delete_missing_404(self):
        self.tracker.delete.return_value = False
        r = self.client.delete("/api/tasks/t1")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})


class MoveTests(Base):
    def test_move_ok(self):
        self.tracker.move.return_value = _task()
        body = self.client.post("/api/tasks/t1/move", json={"status": "review"}).get_json()
        self.assertEqual(body, {"task": {"id": "t1"}})
        self.tracker.move.assert_called_once_with("t1", "review")

    def test_move_invalid_status_400(self):
        for payload in ({}, {"status": "bogus"}, {"status": ""}):
            r = self.client.post("/api/tasks/t1/move", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertIn("status must be one of", r.get_json()["error"])
        self.assertEqual(self.client.post("/api/tasks/t1/move").status_code, 400)

    def test_move_missing_404(self):
        self.tracker.move.return_value = None
        r = self.client.post("/api/tasks/t1/move", json={"status": "done"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})


class BoardTests(Base):
    def test_board(self):
        self.tracker.get_board.return_value = {"backlog": []}
        self.assertEqual(self.client.get("/api/tasks/board").get_json(),
                         {"board": {"backlog": []}})

    def test_backlog(self):
        self.tracker.get_backlog.return_value = [{"id": "t1"}]
        self.assertEqual(self.client.get("/api/tasks/backlog").get_json(),
                         {"tasks": [{"id": "t1"}]})

    def test_stats(self):
        self.tracker.get_stats.return_value = {"total": 2}
        self.assertEqual(self.client.get("/api/tasks/stats").get_json(), {"total": 2})


class CommentTests(Base):
    def test_text_required(self):
        for payload in ({}, {"text": ""}, {"text": "  "}):
            r = self.client.post("/api/tasks/t1/comments", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "text required"})
        self.assertEqual(self.client.post("/api/tasks/t1/comments").status_code, 400)

    def test_add_comment_ok_with_asdict(self):
        self.tracker.add_comment.return_value = FakeComment()
        r = self.client.post("/api/tasks/t1/comments", json={"text": "hi", "author": "me"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["comment"],
                         {"id": "c1", "text": "hello", "author": "user"})
        self.tracker.add_comment.assert_called_once_with("t1", "hi", "me")

    def test_add_comment_default_author(self):
        self.tracker.add_comment.return_value = FakeComment()
        self.client.post("/api/tasks/t1/comments", json={"text": "hi"})
        self.tracker.add_comment.assert_called_once_with("t1", "hi", "user")

    def test_add_comment_missing_404(self):
        self.tracker.add_comment.return_value = None
        r = self.client.post("/api/tasks/t1/comments", json={"text": "hi"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})


class SubtaskTests(Base):
    def test_title_required(self):
        for payload in ({}, {"title": "   "}):
            r = self.client.post("/api/tasks/t1/subtasks", json=payload)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json(), {"error": "title required"})
        self.assertEqual(self.client.post("/api/tasks/t1/subtasks").status_code, 400)

    def test_add_subtask_ok(self):
        self.tracker.add_subtask.return_value = {"id": "s1", "title": "Sub"}
        r = self.client.post("/api/tasks/t1/subtasks", json={"title": "Sub"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json(), {"subtask": {"id": "s1", "title": "Sub"}})
        self.tracker.add_subtask.assert_called_once_with("t1", "Sub")

    def test_add_subtask_missing_404(self):
        self.tracker.add_subtask.return_value = None
        r = self.client.post("/api/tasks/t1/subtasks", json={"title": "Sub"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})

    def test_toggle_ok(self):
        self.tracker.toggle_subtask.return_value = True
        body = self.client.post("/api/tasks/t1/subtasks/s1/toggle").get_json()
        self.assertEqual(body, {"ok": True})
        self.tracker.toggle_subtask.assert_called_once_with("t1", "s1")

    def test_toggle_missing_404(self):
        self.tracker.toggle_subtask.return_value = False
        r = self.client.post("/api/tasks/t1/subtasks/s1/toggle")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "not found"})


if __name__ == "__main__":
    unittest.main()
