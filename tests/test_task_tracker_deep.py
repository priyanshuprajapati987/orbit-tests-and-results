"""Deep tests for orbit/orbit/core/task_tracker.py (Loop 75/2)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import task_tracker as tt


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.tracker = tt.TaskTracker(str(self.dir))


class DataclassTests(unittest.TestCase):
    def test_comment_defaults(self):
        c = tt.TaskComment(text="hi")
        self.assertTrue(c.id)
        self.assertEqual(c.author, "user")
        self.assertGreater(c.created_at, 0)

    def test_comment_explicit_id_kept(self):
        c = tt.TaskComment(id="abc", text="x", author="bot", created_at=5.0)
        self.assertEqual(c.id, "abc")
        self.assertEqual(c.author, "bot")
        self.assertEqual(c.created_at, 5.0)

    def test_task_post_init_generates_fields(self):
        t = tt.Task(title="t")
        self.assertTrue(t.id)
        self.assertGreater(t.created_at, 0)
        self.assertGreater(t.updated_at, 0)

    def test_task_post_init_keeps_existing(self):
        t = tt.Task(id="fixed", title="t", created_at=1.0, updated_at=2.0)
        self.assertEqual(t.id, "fixed")
        self.assertEqual(t.created_at, 1.0)
        self.assertEqual(t.updated_at, 2.0)

    def test_task_to_dict(self):
        t = tt.Task(title="t", status="done", priority=0)
        d = t.to_dict()
        self.assertEqual(d["status"], "done")
        self.assertEqual(d["priority"], 0)
        self.assertEqual(d["title"], "t")

    def test_task_from_dict_filters_unknown(self):
        t = tt.Task.from_dict({"title": "x", "unknown_key": 1, "created_at": 5, "updated_at": 6})
        self.assertEqual(t.title, "x")
        self.assertGreater(t.created_at, 0)
        self.assertNotEqual(t.created_at, 5)


class InitTests(unittest.TestCase):
    def test_default_storage_dir(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=tmp):
            tracker = tt.TaskTracker()
        self.assertEqual(tracker._storage_dir, tmp / "task_tracker")
        self.assertTrue((tmp / "task_tracker").is_dir())

    def test_load_valid_file(self):
        d = Path(tempfile.mkdtemp())
        task = tt.Task(title="persisted")
        (d / "tasks.json").write_text(
            json.dumps({"tasks": [task.to_dict()]}), encoding="utf-8"
        )
        tracker = tt.TaskTracker(str(d))
        self.assertIn(task.id, tracker._tasks)
        self.assertEqual(tracker._tasks[task.id].title, "persisted")

    def test_load_corrupt_file_is_ignored(self):
        d = Path(tempfile.mkdtemp())
        (d / "tasks.json").write_text("not-json", encoding="utf-8")
        tracker = tt.TaskTracker(str(d))
        self.assertEqual(tracker._tasks, {})

    def test_load_missing_tasks_key(self):
        d = Path(tempfile.mkdtemp())
        (d / "tasks.json").write_text("{}", encoding="utf-8")
        tracker = tt.TaskTracker(str(d))
        self.assertEqual(tracker._tasks, {})

    def test_save_failure_returns_false(self):
        d = Path(tempfile.mkdtemp())
        tracker = tt.TaskTracker(str(d))
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(tt.logger, "error") as err:
            self.assertFalse(tracker._save())
        err.assert_called_once()


class CrudTests(Base):
    def test_create_and_get(self):
        task = self.tracker.create("A", description="d", tags=["x"], dependencies=["z"])
        self.assertEqual(task.title, "A")
        self.assertEqual(task.tags, ["x"])
        self.assertEqual(task.dependencies, ["z"])
        fetched = self.tracker.get(task.id)
        self.assertEqual(fetched.title, "A")
        self.assertIsNot(fetched, task)

    def test_create_none_lists(self):
        task = self.tracker.create("B", tags=None, dependencies=None)
        self.assertEqual(task.tags, [])
        self.assertEqual(task.dependencies, [])

    def test_get_missing(self):
        self.assertIsNone(self.tracker.get("nope"))

    def test_update(self):
        task = self.tracker.create("A")
        before = task.updated_at
        updated = self.tracker.update(
            task.id, title="B", id="hacked", created_at=1.0, bogus="x"
        )
        self.assertEqual(updated.title, "B")
        self.assertEqual(updated.id, task.id)
        self.assertNotEqual(updated.created_at, 1.0)
        self.assertFalse(hasattr(updated, "bogus"))
        self.assertGreaterEqual(updated.updated_at, before)

    def test_update_missing(self):
        self.assertIsNone(self.tracker.update("nope", title="x"))

    def test_delete(self):
        task = self.tracker.create("A")
        self.assertTrue(self.tracker.delete(task.id))
        self.assertFalse(self.tracker.delete(task.id))

    def test_move_missing(self):
        self.assertIsNone(self.tracker.move("nope", "done"))

    def test_move_in_progress_sets_started(self):
        task = self.tracker.create("A")
        moved = self.tracker.move(task.id, "in_progress")
        self.assertEqual(moved.status, "in_progress")
        self.assertGreater(moved.started_at, 0)

    def test_move_done_sets_completed(self):
        task = self.tracker.create("A")
        moved = self.tracker.move(task.id, "done")
        self.assertEqual(moved.status, "done")
        self.assertGreater(moved.completed_at, 0)

    def test_move_other_status(self):
        task = self.tracker.create("A")
        moved = self.tracker.move(task.id, "review")
        self.assertEqual(moved.status, "review")
        self.assertEqual(moved.started_at, 0.0)
        self.assertEqual(moved.completed_at, 0.0)

    def test_move_does_not_reset_timestamps(self):
        task = self.tracker.create("A")
        self.tracker.move(task.id, "in_progress")
        first = self.tracker.get(task.id).started_at
        self.tracker.move(task.id, "in_progress")
        self.assertEqual(self.tracker.get(task.id).started_at, first)


class CommentSubtaskTests(Base):
    def test_add_comment(self):
        task = self.tracker.create("A")
        c = self.tracker.add_comment(task.id, "hello", author="bot")
        self.assertEqual(c.text, "hello")
        self.assertEqual(self.tracker.get(task.id).comments[0]["text"], "hello")

    def test_add_comment_missing(self):
        self.assertIsNone(self.tracker.add_comment("nope", "x"))

    def test_add_subtask(self):
        task = self.tracker.create("A")
        s = self.tracker.add_subtask(task.id, "step")
        self.assertEqual(s["title"], "step")
        self.assertFalse(s["done"])
        self.assertEqual(len(self.tracker.get(task.id).subtasks), 1)

    def test_add_subtask_missing(self):
        self.assertIsNone(self.tracker.add_subtask("nope", "x"))

    def test_toggle_subtask(self):
        task = self.tracker.create("A")
        s = self.tracker.add_subtask(task.id, "step")
        self.assertTrue(self.tracker.toggle_subtask(task.id, s["id"]))
        self.assertTrue(self.tracker.get(task.id).subtasks[0]["done"])
        self.assertTrue(self.tracker.toggle_subtask(task.id, s["id"]))
        self.assertFalse(self.tracker.get(task.id).subtasks[0]["done"])

    def test_toggle_subtask_missing_task(self):
        self.assertFalse(self.tracker.toggle_subtask("nope", "s"))

    def test_toggle_subtask_missing_subtask(self):
        task = self.tracker.create("A")
        self.assertFalse(self.tracker.toggle_subtask(task.id, "nope"))


class QueryTests(Base):
    def setUp(self):
        super().setUp()
        self.a = self.tracker.create(
            "Alpha", description="first", status="todo", priority=0,
            assignee="agent", goal_id="g1", tags=["red"],
        )
        self.b = self.tracker.create(
            "Beta", description="second", status="done", priority=3,
            tags=["blue"],
        )

    def test_list_all_sorted(self):
        tasks = self.tracker.list_tasks()
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0].priority, 0)

    def test_list_by_status(self):
        self.assertEqual([t.id for t in self.tracker.list_tasks(status="done")], [self.b.id])

    def test_list_by_priority(self):
        self.assertEqual([t.id for t in self.tracker.list_tasks(priority=0)], [self.a.id])
        self.assertEqual([t.id for t in self.tracker.list_tasks(priority=2)], [])

    def test_list_by_assignee(self):
        self.assertEqual([t.id for t in self.tracker.list_tasks(assignee="agent")], [self.a.id])

    def test_list_by_goal(self):
        self.assertEqual([t.id for t in self.tracker.list_tasks(goal_id="g1")], [self.a.id])

    def test_list_by_tag(self):
        self.assertEqual([t.id for t in self.tracker.list_tasks(tag="blue")], [self.b.id])

    def test_list_by_search_title_and_description(self):
        self.assertEqual([t.id for t in self.tracker.list_tasks(search="alpha")], [self.a.id])
        self.assertEqual([t.id for t in self.tracker.list_tasks(search="SECOND")], [self.b.id])

    def test_get_board(self):
        board = self.tracker.get_board()
        self.assertEqual(board["todo"][0]["id"], self.a.id)
        self.assertEqual(board["done"][0]["id"], self.b.id)
        self.assertEqual(board["backlog"], [])

    def test_get_board_skips_unknown_status(self):
        task = self.tracker.create("Weird", status="weird")
        board = self.tracker.get_board()
        for column in board.values():
            self.assertNotIn(task.id, [t["id"] for t in column])

    def test_get_backlog(self):
        task = self.tracker.create("C", status="backlog")
        backlog = self.tracker.get_backlog()
        self.assertEqual([t["id"] for t in backlog], [task.id])

    def test_get_stats(self):
        stats = self.tracker.get_stats()
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["by_status"]["done"], 1)
        self.assertEqual(stats["by_priority"]["P0"], 1)
        self.assertEqual(stats["by_assignee"], {"agent": 1})
        self.assertEqual(stats["completion_rate"], 50.0)

    def test_get_stats_empty(self):
        tracker = tt.TaskTracker(str(Path(tempfile.mkdtemp())))
        stats = tracker.get_stats()
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["completion_rate"], 0.0)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(tt, "_tracker", None), \
                mock.patch.object(tt.TaskTracker, "__init__", return_value=None):
            first = tt.get_task_tracker()
            self.assertIs(first, tt.get_task_tracker())
