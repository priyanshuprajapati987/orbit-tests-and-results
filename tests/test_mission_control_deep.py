"""Deep tests for orbit/orbit/core/mission_control.py (Mission Control, Task 1).

Covers the MissionStore persistence layer, the MissionController state machine
(approval gate, dry-run, cancel, trace hooks, factory reuse) and every
never-raise / fail-closed branch.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import mission_control as mc

# ── fakes ───────────────────────────────────────────────────────────────


class FakeOrchestrator:
    """Stands in for PipelineOrchestrator: happy path, no side effects."""

    def run(self, task, task_id=None):
        return {
            "status": "completed",
            "steps": [{"name": "a", "quality": 0.9}],
            "result": "done",
            "elapsed_seconds": 0.1,
        }


def fake_factory():
    return FakeOrchestrator()


class BoomOrchestrator:
    def run(self, task, task_id=None):
        raise RuntimeError("boom")


def boom_factory():
    return BoomOrchestrator()


class TextOrchestrator:
    def run(self, task, task_id=None):
        return "plain text answer"


def orchestrator_returning(payload):
    class _O:
        def run(self, task, task_id=None):
            return payload

    return lambda: _O()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = mc.MissionStore(path=self.tmp / "missions.json")
        self.ctl = mc.MissionController(self.store)
        self.addCleanup(mock.patch.stopall)

    def create(self, goal="Build a website", dry_run=False):
        res = self.ctl.create(goal, dry_run=dry_run)
        self.assertTrue(res["ok"], res)
        return res["mission"]["id"]


# ── _normalize_step ─────────────────────────────────────────────────────


class NormalizeStepTests(unittest.TestCase):
    def test_junk_returns_none(self):
        self.assertIsNone(mc._normalize_step("not a dict"))
        self.assertIsNone(mc._normalize_step(None))
        self.assertIsNone(mc._normalize_step([1, 2]))

    def test_name_fallbacks(self):
        self.assertEqual(mc._normalize_step({"description": "d"})["name"], "d")
        self.assertEqual(mc._normalize_step({"type": "t"})["name"], "t")
        self.assertEqual(mc._normalize_step({"id": 7})["name"], "step 7")
        self.assertEqual(mc._normalize_step({})["name"], "step")

    def test_quality_mapping(self):
        self.assertEqual(mc._normalize_step({"quality": "pass"})["status"], "success")
        self.assertEqual(mc._normalize_step({"quality": "ok"})["status"], "success")
        self.assertEqual(mc._normalize_step({"quality": "success"})["status"], "success")
        self.assertEqual(mc._normalize_step({"quality": "fail"})["status"], "failed")
        self.assertEqual(mc._normalize_step({"quality": "failed"})["status"], "failed")
        self.assertEqual(mc._normalize_step({"quality": "error"})["status"], "failed")
        self.assertEqual(mc._normalize_step({"quality": 0.75})["status"], "success")
        self.assertEqual(mc._normalize_step({"quality": 0.2})["status"], "failed")
        self.assertEqual(mc._normalize_step({"quality": None})["status"], "completed")
        self.assertEqual(mc._normalize_step({"quality": "weird"})["status"], "weird")

    def test_bool_quality_is_not_numeric(self):
        # bool is an int subclass but must not be scored as >= 0.5.
        self.assertEqual(mc._normalize_step({"quality": True})["status"], "True")

    def test_failed_quality_falls_back_to_feedback(self):
        step = mc._normalize_step({"quality": "fail", "feedback": "bad output"})
        self.assertEqual(step["error"], "bad output")

    def test_explicit_error_wins_over_feedback(self):
        step = mc._normalize_step({"quality": "fail", "error": "real", "feedback": "fb"})
        self.assertEqual(step["error"], "real")

    def test_success_step_has_no_error(self):
        step = mc._normalize_step({"quality": "pass", "feedback": "not an error"})
        self.assertIsNone(step["error"])

    def test_timestamps_passthrough(self):
        step = mc._normalize_step(
            {"name": "n", "started_at": "s", "finished_at": "f", "quality": "pass"}
        )
        self.assertEqual(step["started_at"], "s")
        self.assertEqual(step["finished_at"], "f")


# ── MissionStore ────────────────────────────────────────────────────────


class MissionStoreTests(Base):
    def test_default_path_is_live_orbit_data(self):
        self.assertTrue(str(mc.MissionStore().path).replace("\\", "/").endswith(
            "orbit_data/missions/missions.json"
        ))

    def test_create_rejects_non_dict(self):
        res = self.store.create("nope")
        self.assertFalse(res["ok"])
        self.assertIn("dict", res["error"])

    def test_create_assigns_id_when_missing(self):
        res = self.store.create({"goal": "g"})
        self.assertTrue(res["ok"])
        self.assertTrue(res["mission"]["id"])

    def test_create_survives_save_failure(self):
        with mock.patch.object(self.store, "_save_unlocked", side_effect=RuntimeError("disk")):
            res = self.store.create({"id": "x"})
        self.assertFalse(res["ok"])
        self.assertIn("disk", res["error"])

    def test_update_requires_id(self):
        self.assertFalse(self.store.update("nope")["ok"])
        self.assertFalse(self.store.update({"goal": "g"})["ok"])

    def test_update_missing_mission(self):
        res = self.store.update({"id": "ghost", "goal": "g"})
        self.assertFalse(res["ok"])
        self.assertIn("not found", res["error"])

    def test_update_exception_is_caught(self):
        with mock.patch.object(self.store, "_load_unlocked", side_effect=RuntimeError("bad")):
            self.assertFalse(self.store.update({"id": "x"})["ok"])

    def test_update_roundtrip(self):
        self.store.create({"id": "u1", "goal": "g", "created_at": "t"})
        self.assertTrue(self.store.update({"id": "u1", "goal": "g2", "created_at": "t"})["ok"])
        self.assertEqual(self.store.get("u1")["mission"]["goal"], "g2")

    def test_get_exception_is_caught(self):
        with mock.patch.object(self.store, "_load_unlocked", side_effect=RuntimeError("x")):
            self.assertFalse(self.store.get("a")["ok"])

    def test_missing_file_is_empty(self):
        store = mc.MissionStore(path=self.tmp / "nested" / "missions.json")
        self.assertEqual(store.list()["missions"], [])
        self.assertFalse(store.get("x")["ok"])

    def test_corrupt_file_is_empty(self):
        path = self.tmp / "corrupt.json"
        path.write_text("{{{ definitely not json", encoding="utf-8")
        store = mc.MissionStore(path=path)
        self.assertEqual(store.list()["missions"], [])

    def test_wrong_shape_file_is_empty(self):
        path = self.tmp / "shape.json"
        path.write_text('["not", "a", "dict"]', encoding="utf-8")
        store = mc.MissionStore(path=path)
        self.assertEqual(store.list()["missions"], [])
        self.assertFalse(store.get("x")["ok"])

    def test_list_invalid_limit_defaults_to_twenty(self):
        for i in range(3):
            self.store.create({"id": f"m{i}", "created_at": f"2026-01-0{i + 1}"})
        self.assertEqual(self.store.list(limit="abc")["count"], 3)

    def test_list_clamps_limit(self):
        for i in range(3):
            self.store.create({"id": f"m{i}", "created_at": f"2026-01-0{i + 1}"})
        self.assertEqual(self.store.list(limit=0)["count"], 1)
        self.assertEqual(self.store.list(limit=500)["count"], 3)

    def test_list_newest_first(self):
        self.store.create({"id": "old", "created_at": "2020-01-01T00:00:00"})
        self.store.create({"id": "new", "created_at": "2030-01-01T00:00:00"})
        self.assertEqual(self.store.list()["missions"][0]["id"], "new")

    def test_list_exception_is_caught(self):
        with mock.patch.object(self.store, "_load_unlocked", side_effect=RuntimeError("x")):
            self.assertFalse(self.store.list()["ok"])

    def test_atomic_write_failure_leaves_no_tmp(self):
        with mock.patch.object(mc.os, "replace", side_effect=OSError("nope")):
            res = self.store.create({"id": "z"})
        self.assertFalse(res["ok"])
        self.assertEqual([p for p in self.tmp.iterdir() if p.suffix == ".tmp"], [])

    def test_save_cleanup_failure_is_swallowed(self):
        with mock.patch.object(mc.os, "replace", side_effect=OSError("nope")), mock.patch.object(
            mc.os, "unlink", side_effect=OSError("gone")
        ):
            res = self.store.create({"id": "z2"})
        self.assertFalse(res["ok"])


# ── controller helpers ──────────────────────────────────────────────────


class HelperTests(Base):
    def test_assess_danger_empty(self):
        self.assertIsNone(self.ctl._assess_danger("", "goal"))
        self.assertIsNone(self.ctl._assess_danger(None, "goal"))

    def test_assess_danger_keyword(self):
        reason = self.ctl._assess_danger("please DELETE stuff", "goal")
        self.assertIsNotNone(reason)
        self.assertIn("delete", reason.lower())

    def test_assess_danger_high_impact_action(self):
        fake_action = mock.MagicMock()
        fake_action.level.value = "high"
        with mock.patch.dict(
            "orbit.core.permission.IMPACT_LEVELS", {"publish_content": fake_action}, clear=True
        ):
            reason = self.ctl._assess_danger("publish content today", "goal")
        self.assertIn("publish_content", reason)

    def test_assess_danger_permission_module_unavailable(self):
        broken = mock.MagicMock()
        broken.items.side_effect = RuntimeError("no table")
        with mock.patch(
            "orbit.orbit.core.permission.IMPACT_LEVELS", new=broken
        ), mock.patch("orbit.core.permission.IMPACT_LEVELS", new=broken):
            self.assertIsNone(self.ctl._assess_danger("a perfectly safe sentence", "goal"))

    def test_assess_danger_permission_fallback_import(self):
        # Force the absolute permission import to fail so the relative
        # fallback import path is exercised.
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.permission": None}):
            self.assertIsNone(self.ctl._assess_danger("a perfectly safe sentence", "goal"))

    def test_default_orchestrator_factory(self):
        orch = mc.MissionController._default_orchestrator_factory()
        self.assertTrue(hasattr(orch, "run"))

    def test_default_orchestrator_factory_fallback_import(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.agents.orchestrator": None}):
            orch = mc.MissionController._default_orchestrator_factory()
        self.assertTrue(hasattr(orch, "run"))

    def test_get_or_fail_missing(self):
        mission, err = self.ctl._get_or_fail("ghost")
        self.assertIsNone(mission)
        self.assertFalse(err["ok"])


# ── controller lifecycle ────────────────────────────────────────────────


class CreateTests(Base):
    def test_create_goal_too_long(self):
        res = self.ctl.create("x" * (mc.MAX_GOAL_LENGTH + 1))
        self.assertFalse(res["ok"])
        self.assertIn(str(mc.MAX_GOAL_LENGTH), res["error"])

    def test_create_store_failure_propagates(self):
        with mock.patch.object(self.store, "create", return_value={"ok": False, "error": "nope"}):
            res = self.ctl.create("goal")
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "nope")

    def test_create_exception_is_caught(self):
        with mock.patch.object(self.store, "create", side_effect=RuntimeError("kaboom")):
            res = self.ctl.create("goal")
        self.assertFalse(res["ok"])
        self.assertIn("kaboom", res["error"])


class RunTests(Base):
    def test_run_missing_mission(self):
        res = self.ctl.run("ghost", orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])
        self.assertIn("not found", res["error"])

    def test_run_refused_when_awaiting_approval(self):
        mid = self.create("delete all files")
        self.ctl.run(mid, orchestrator_factory=fake_factory)
        res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])
        self.assertIn("awaiting approval", res["error"])

    def test_run_refused_from_cancelled(self):
        mid = self.create()
        self.ctl.cancel(mid)
        res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])
        self.assertIn("cancelled", res["error"])

    def test_run_outer_exception_records_on_mission(self):
        mid = self.create()
        mission = self.ctl.get(mid)["mission"]
        # An unhashable status makes the membership check raise outside the
        # inner try, exercising the outer 'record failure' block.
        mission["status"] = {"not": "hashable"}
        self.store.update(mission)
        res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])
        saved = self.ctl.get(mid)["mission"]
        self.assertEqual(saved["status"], mc.STATUS_FAILED)
        self.assertTrue(saved["error"])

    def test_run_refused_when_already_running(self):
        mid = self.create()
        mission = self.ctl.get(mid)["mission"]
        mission["status"] = mc.STATUS_RUNNING
        self.store.update(mission)
        res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])
        self.assertIn("already running", res["error"])

    def test_run_honours_cancel_that_races_start(self):
        mid = self.create()
        event = mock.MagicMock()
        event.is_set.return_value = True
        with mock.patch.object(mc.threading, "Event", return_value=event):
            res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertEqual(res["status"], mc.STATUS_CANCELLED)
        self.assertEqual(self.ctl.get(mid)["mission"]["status"], mc.STATUS_CANCELLED)

    def test_run_dry_run_executes_nothing(self):
        mid = self.create("do a thing", dry_run=True)
        seen = []

        def factory():
            seen.append(1)
            return FakeOrchestrator()

        res = self.ctl.run(mid, orchestrator_factory=factory)
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)
        self.assertIn("dry_run", self.ctl.get(mid)["mission"]["result"])
        self.assertEqual(seen, [])

    def test_run_reuses_remembered_factory(self):
        mid = self.create()
        first = self.ctl.run(mid, orchestrator_factory=boom_factory)
        self.assertEqual(first["status"], mc.STATUS_FAILED)
        with mock.patch.object(self.ctl, "_default_orchestrator_factory") as fallback:
            res = self.ctl.run(mid)
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertIn("boom", res["mission"]["error"])
        fallback.assert_not_called()

    def test_run_uses_default_factory_when_unknown(self):
        mid = self.create()
        self.ctl._default_orchestrator_factory = fake_factory
        res = self.ctl.run(mid)
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)

    def test_run_trace_happy_path(self):
        tracer = mock.MagicMock()
        tracer.start_trace.return_value = "trace-1"
        with mock.patch(
            "orbit.core.execution_trace.get_execution_tracer", return_value=tracer
        ):
            res = self.ctl.run(self.create(), orchestrator_factory=fake_factory)
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)
        tracer.start_trace.assert_called_once()
        tracer.end_trace.assert_called_once()

    def test_run_trace_start_failure_is_ignored(self):
        tracer = mock.MagicMock()
        tracer.start_trace.side_effect = RuntimeError("no trace")
        with mock.patch(
            "orbit.core.execution_trace.get_execution_tracer", return_value=tracer
        ):
            res = self.ctl.run(self.create(), orchestrator_factory=fake_factory)
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)

    def test_run_trace_end_failure_is_ignored(self):
        tracer = mock.MagicMock()
        tracer.start_trace.return_value = "tid"
        tracer.end_trace.side_effect = RuntimeError("boom")
        with mock.patch(
            "orbit.core.execution_trace.get_execution_tracer", return_value=tracer
        ):
            res = self.ctl.run(self.create(), orchestrator_factory=fake_factory)
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)

    def test_run_non_dict_output_is_wrapped(self):
        res = self.ctl.run(self.create(), orchestrator_factory=lambda: TextOrchestrator())
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)
        self.assertEqual(self.ctl.get(res["mission"]["id"])["mission"]["result"], "plain text answer")

    def test_run_failed_output_uses_message(self):
        res = self.ctl.run(
            self.create(),
            orchestrator_factory=orchestrator_returning({"status": "error", "message": "kaput"}),
        )
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertEqual(res["mission"]["error"], "kaput")

    def test_run_failed_output_uses_error_key(self):
        res = self.ctl.run(
            self.create(),
            orchestrator_factory=orchestrator_returning({"status": "error", "error": "boom2"}),
        )
        self.assertEqual(res["mission"]["error"], "boom2")

    def test_run_unknown_output_status(self):
        res = self.ctl.run(
            self.create(), orchestrator_factory=orchestrator_returning({"status": ""})
        )
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertIn("orchestrator status", res["mission"]["error"])

    def test_run_cancel_while_running_marks_cancelled(self):
        ctl = self.ctl
        mid = self.create()

        class CancellingOrchestrator:
            def run(self, task, task_id=None):
                ctl.cancel(mid)
                return {"status": "completed", "steps": []}

        res = ctl.run(mid, orchestrator_factory=lambda: CancellingOrchestrator())
        self.assertEqual(res["status"], mc.STATUS_CANCELLED)
        self.assertIsNone(res["mission"]["error"])

    def test_run_steps_normalized_and_junk_dropped(self):
        payload = {
            "status": "completed",
            "steps": ["junk", {"name": "good", "quality": "pass"}],
            "result": "ok",
        }
        res = self.ctl.run(self.create(), orchestrator_factory=orchestrator_returning(payload))
        self.assertEqual([s["name"] for s in res["mission"]["steps"]], ["good"])

    def test_run_outer_exception_never_propagates(self):
        mid = self.create()
        with mock.patch.object(
            self.store, "get", return_value={"ok": True, "mission": "not-a-dict"}
        ):
            res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])


class ApprovalTests(Base):
    def _awaiting(self):
        mid = self.create("delete all files")
        self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertEqual(self.ctl.get(mid)["mission"]["status"], mc.STATUS_AWAITING)
        return mid

    def test_check_approval_fails_closed_on_error(self):
        mid = self.create()
        with mock.patch.object(self.ctl, "_assess_danger", side_effect=RuntimeError("x")):
            self.assertFalse(self.ctl.check_approval(mid, "s", "text"))

    def test_check_approval_uses_goal_when_text_empty(self):
        mid = self.create("delete everything")
        self.assertFalse(self.ctl.check_approval(mid, "step", "   "))

    def test_check_approval_allows_safe_step(self):
        mid = self.create()
        self.assertTrue(self.ctl.check_approval(mid, "step", "read the docs"))
        self.assertEqual(self.ctl.get(mid)["mission"]["status"], mc.STATUS_QUEUED)

    def test_check_approval_unknown_mission_fails_closed(self):
        self.assertFalse(self.ctl.check_approval("ghost", "step", "anything"))

    def test_approve_rejected_when_not_awaiting(self):
        mid = self.create()
        res = self.ctl.approve(mid, orchestrator_factory=fake_factory)
        self.assertFalse(res["ok"])
        self.assertIn("not awaiting", res["error"])

    def test_approve_resumes_with_remembered_factory(self):
        mid = self._awaiting()
        res = self.ctl.approve(mid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)
        self.assertEqual(self.ctl.get(mid)["mission"]["result"], "done")

    def test_approve_missing_mission(self):
        self.assertFalse(self.ctl.approve("ghost")["ok"])

    def test_approve_persist_failure(self):
        mid = self._awaiting()
        with mock.patch.object(self.store, "update", return_value={"ok": False}):
            res = self.ctl.approve(mid)
        self.assertFalse(res["ok"])
        self.assertIn("persist", res["error"])

    def test_approve_exception_is_caught(self):
        with mock.patch.object(self.ctl, "_get_or_fail", side_effect=RuntimeError("x")):
            self.assertFalse(self.ctl.approve("m")["ok"])

    def test_deny_missing_mission(self):
        self.assertFalse(self.ctl.deny("ghost")["ok"])

    def test_deny_rejected_when_not_awaiting(self):
        mid = self.create()
        res = self.ctl.deny(mid)
        self.assertFalse(res["ok"])
        self.assertIn("not awaiting", res["error"])

    def test_deny_exception_is_caught(self):
        with mock.patch.object(self.ctl, "_get_or_fail", side_effect=RuntimeError("x")):
            self.assertFalse(self.ctl.deny("m")["ok"])

    def test_deny_marks_failed(self):
        mid = self._awaiting()
        res = self.ctl.deny(mid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["mission"]["status"], mc.STATUS_FAILED)


class CancelTests(Base):
    def test_cancel_missing_mission(self):
        self.assertFalse(self.ctl.cancel("ghost")["ok"])

    def test_cancel_sets_inflight_event(self):
        mid = self.create()
        event = mock.MagicMock()
        self.ctl._cancel_events[mid] = event
        res = self.ctl.cancel(mid)
        self.assertTrue(res["ok"])
        event.set.assert_called_once()

    def test_cancel_exception_is_caught(self):
        with mock.patch.object(self.ctl, "_get_or_fail", side_effect=RuntimeError("x")):
            self.assertFalse(self.ctl.cancel("m")["ok"])


class Task2WiringTests(Base):
    """Task 2: routing persisted on the mission + pre-dispatch step gate."""

    def test_route_is_persisted_on_run(self):
        mid = self.create("build a website")
        with mock.patch.object(mc, "route_goal", return_value={"agents": [], "source": "x"}):
            res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertTrue(res["ok"])
        self.assertEqual(self.ctl.get(mid)["mission"]["route"]["source"], "x")

    def test_route_failure_still_runs(self):
        mid = self.create()
        with mock.patch.object(mc, "route_goal", side_effect=RuntimeError("no router")):
            res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertTrue(res["ok"])
        self.assertEqual(self.ctl.get(mid)["mission"]["status"], mc.STATUS_SUCCESS)

    def test_dry_run_also_records_route(self):
        mid = self.create(dry_run=True)
        res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertTrue(res["ok"])
        mission = self.ctl.get(mid)["mission"]
        self.assertIsInstance(mission["route"], dict)
        self.assertEqual(mission["status"], mc.STATUS_SUCCESS)

    def test_progress_is_persisted(self):
        events = {}

        class _Orch:
            def set_callback(self, cb=None):
                events["cb"] = cb

            def run(self, task, task_id=None):
                events["cb"]("planning", "Creating execution plan...")
                events["cb"]("executing", "Subtask 1: memory")
                return {"status": "completed", "steps": [], "result": "ok"}

        mid = self.create()
        res = self.ctl.run(mid, orchestrator_factory=lambda: _Orch())
        self.assertTrue(res["ok"])
        mission = self.ctl.get(mid)["mission"]
        self.assertEqual(mission["current_stage"], "executing")
        self.assertEqual(mission["current_step"], "Subtask 1: memory")
        self.assertEqual(mission["status"], mc.STATUS_SUCCESS)

    def test_dangerous_step_parks_mission_before_dispatch(self):
        executed = []

        class _Orch:
            def set_callback(self, cb=None):
                self._cb = cb

            def run(self, task, task_id=None):
                self._cb("executing", "Subtask 1: system_change")
                executed.append(task)
                return {"status": "completed", "result": "should not happen"}

        mid = self.create("tidy up the repo")
        res = self.ctl.run(mid, orchestrator_factory=lambda: _Orch())
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], mc.STATUS_AWAITING)
        mission = self.ctl.get(mid)["mission"]
        self.assertEqual(mission["status"], mc.STATUS_AWAITING)
        self.assertTrue(mission["approval"]["required"])
        self.assertIn("dangerous", mission["approval"]["reason"])
        self.assertEqual(executed, [])  # executor never saw the step

    def test_step_gate_approval_resumes_after_approve(self):
        class _Orch:
            def set_callback(self, cb=None):
                self._cb = cb

            def run(self, task, task_id=None):
                self._cb("executing", "Subtask 1: system_change")
                return {"status": "completed", "result": "done"}

        mid = self.create("tidy up the repo")
        self.ctl.run(mid, orchestrator_factory=lambda: _Orch())
        self.assertEqual(self.ctl.get(mid)["mission"]["status"], mc.STATUS_AWAITING)
        res = self.ctl.approve(mid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], mc.STATUS_SUCCESS)
        mission = self.ctl.get(mid)["mission"]
        self.assertEqual(mission["result"], "done")
        self.assertTrue(mission["approvals"])
        self.assertIn("dangerous", mission["approvals"][0]["reason"])

    def test_gate_install_failure_still_runs_orchestrator(self):
        mid = self.create()
        with mock.patch.object(mc, "install_step_gate", side_effect=RuntimeError("x")):
            res = self.ctl.run(mid, orchestrator_factory=fake_factory)
        self.assertTrue(res["ok"])
        self.assertEqual(self.ctl.get(mid)["mission"]["status"], mc.STATUS_SUCCESS)

    def test_park_awaiting_swallows_store_failure(self):
        mid = self.create()
        mission = self.ctl.get(mid)["mission"]
        with mock.patch.object(self.store, "update", side_effect=RuntimeError("disk")):
            out = self.ctl._park_awaiting(mission, "because")
        self.assertEqual(out["status"], mc.STATUS_AWAITING)
        self.assertEqual(out["approval"]["reason"], "because")

    def test_record_progress_swallows_store_failure(self):
        mission = self.ctl.get(self.create())["mission"]
        with mock.patch.object(self.store, "update", side_effect=RuntimeError("disk")):
            self.ctl._record_progress(mission, None, None)
        self.assertEqual(mission["current_stage"], "")
        self.assertEqual(mission["current_step"], "")

    def test_step_gate_parks_on_danger(self):
        mid = self.create()
        mission = self.ctl.get(mid)["mission"]
        assessor = self.ctl._step_gate(mission)
        self.assertTrue(assessor("delete all files", "step"))
        self.assertEqual(mission["status"], mc.STATUS_AWAITING)

    def test_step_gate_passes_safe_text(self):
        mission = self.ctl.get(self.create())["mission"]
        self.assertIsNone(self.ctl._step_gate(mission)("read the docs", "step"))

    def test_audit_gate_swallows_store_failure(self):
        mission = self.ctl.get(self.create())["mission"]
        assessor = self.ctl._step_gate(mission, enforce=False)
        with mock.patch.object(self.store, "update", side_effect=RuntimeError("disk")):
            self.assertIsNone(assessor("delete all files", "step"))


class StoreDelegateTests(Base):
    def test_list_missions_exception_is_caught(self):
        with mock.patch.object(self.store, "list", side_effect=RuntimeError("x")):
            self.assertFalse(self.ctl.list_missions()["ok"])

    def test_get_exception_is_caught(self):
        with mock.patch.object(self.store, "get", side_effect=RuntimeError("x")):
            self.assertFalse(self.ctl.get("m")["ok"])


class SingletonTests(unittest.TestCase):
    def test_get_controller_lazily_builds(self):
        with mock.patch.object(mc, "_controller", None):
            ctl = mc.get_controller()
        self.assertIsInstance(ctl, mc.MissionController)

    def test_get_controller_returns_cached(self):
        existing = mock.MagicMock()
        with mock.patch.object(mc, "_controller", existing):
            self.assertIs(mc.get_controller(), existing)


class CodingMissionTests(Base):
    """Task 4: guarded coding mission wired into MissionController."""

    def _fake_ca(self, propose_ok=True, apply_ok=True, test_ok=True):
        ca = mock.MagicMock()
        if propose_ok:
            ca.propose_edit.return_value = {
                "ok": True,
                "edit": {
                    "id": "edit-1",
                    "path": "example.py",
                    "diff": "--- a/example.py\n+++ b/example.py\n@@ -1 +1 @@\n-old\n+new\n",
                    "preview": {"before_bytes": 3, "after_bytes": 3},
                },
            }
        else:
            ca.propose_edit.return_value = {"ok": False, "error": "propose boom"}
        ca.apply_edit.return_value = {"ok": apply_ok, "error": None if apply_ok else "apply boom", "snapshot": {"point_id": "s1"}}
        ca.run_tests.return_value = {
            "ok": test_ok,
            "exit_code": 0 if test_ok else 1,
            "duration_s": 0.2,
            "output_tail": "tests tail",
            "error": None if test_ok else "tests failed",
        }
        return ca

    def _patch_ca(self, ca):
        patcher = mock.patch("orbit.core.coding_autonomy.get_coding_autonomy", return_value=ca)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _create_coding(self, **kw):
        body = {"goal": "Update example.py", "kind": "coding", "path": "example.py", "new_text": "new\n", "old_text": "old\n"}
        body.update(kw)
        res = self.ctl.create(body["goal"], dry_run=body.get("dry_run", False), kind=body["kind"],
                              path=body["path"], new_text=body["new_text"], old_text=body.get("old_text"),
                              pytest_args=body.get("pytest_args"), cwd=body.get("cwd"), timeout=body.get("timeout", 180))
        self.assertTrue(res["ok"], res)
        return res["mission"]["id"]

    def test_create_validation(self):
        self.assertFalse(self.ctl.create(None)["ok"])
        self.assertFalse(self.ctl.create("x", kind="bogus")["ok"])
        self.assertFalse(self.ctl.create("x", kind="coding")["ok"])
        self.assertFalse(self.ctl.create("x", kind="coding", path="a.py")["ok"])
        # cancel from a terminal state is rejected
        mid = self.ctl.create("x")["mission"]["id"]
        m = self.ctl.get(mid)["mission"]
        m["status"] = mc.STATUS_SUCCESS
        self.ctl.store.update(m)
        self.assertFalse(self.ctl.cancel(mid)["ok"])

    def test_dry_run_proposes_diff_without_apply(self):
        mid = self._create_coding(dry_run=True)
        ca = self._fake_ca()
        self._patch_ca(ca)
        res = self.ctl.run(mid)
        self.assertTrue(res["ok"], res)
        m = res["mission"]
        self.assertEqual(m["status"], mc.STATUS_SUCCESS)
        self.assertEqual(m["kind"], "coding")
        self.assertTrue(m["result"]["proposed"])
        self.assertIn("+new", m["coding"]["diff"])
        ca.apply_edit.assert_not_called()
        ca.run_tests.assert_not_called()

    def test_approval_gate_then_resume_success(self):
        mid = self._create_coding()
        ca = self._fake_ca()
        self._patch_ca(ca)
        first = self.ctl.run(mid)
        self.assertEqual(first["status"], mc.STATUS_AWAITING)
        ca.apply_edit.assert_not_called()
        # approve() resumes with run(resumed=True) in the same thread here
        approved = self.ctl.approve(mid)
        self.assertTrue(approved["ok"], approved)
        m = approved["mission"]
        self.assertEqual(m["status"], mc.STATUS_SUCCESS)
        ca.apply_edit.assert_called_once_with("edit-1", approved=True)
        ca.run_tests.assert_called_once()
        self.assertEqual(m["result"]["test"]["exit_code"], 0)
        self.assertTrue(m["result"]["applied"])
        self.assertEqual(len([s for s in m["steps"] if s["name"] == "run_tests"]), 1)

    def test_test_failure_is_not_success(self):
        mid = self._create_coding()
        ca = self._fake_ca(test_ok=False)
        self._patch_ca(ca)
        self.ctl.run(mid)
        res = self.ctl.approve(mid)
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertIn("tests failed", res["mission"]["error"])

    def test_propose_failure(self):
        mid = self._create_coding()
        self._patch_ca(self._fake_ca(propose_ok=False))
        res = self.ctl.run(mid)
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertIn("propose boom", res["mission"]["error"])

    def test_apply_failure(self):
        mid = self._create_coding()
        self._patch_ca(self._fake_ca(apply_ok=False))
        self.ctl.run(mid)
        res = self.ctl.approve(mid)
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertIn("apply boom", res["mission"]["error"])
        self.assertEqual(self.ctl.get(mid)["mission"]["steps"][-1]["name"], "apply_edit")

    def test_missing_path_and_outer_exception(self):
        mid = self._create_coding()
        m = self.ctl.get(mid)["mission"]
        m["coding"]["path"] = ""
        self.ctl.store.update(m)
        res = self.ctl.run(mid)
        self.assertEqual(res["status"], mc.STATUS_FAILED)
        self.assertIn("missing path", res["mission"]["error"])

        mid2 = self._create_coding()
        self._patch_ca(self._fake_ca())
        with mock.patch.object(mc, "get_coding_autonomy", side_effect=RuntimeError("import boom"), create=True):
            # _execute_coding uses a local import; patch the symbol it resolves.
            with mock.patch.dict(sys.modules, {"orbit.core.coding_autonomy": mock.MagicMock(get_coding_autonomy=mock.MagicMock(side_effect=RuntimeError("boom")))}):
                res2 = self.ctl.run(mid2)
        self.assertFalse(res2["ok"])
        self.assertIn("boom", res2.get("error", ""))

    def test_cancel_during_resume_apply_and_before_tests(self):
        mid = self._create_coding()
        ca = self._fake_ca()
        self._patch_ca(ca)
        m = self.ctl.get(mid)["mission"]
        m["status"] = mc.STATUS_RUNNING
        self.ctl.store.update(m)
        # cancel check right after approval (before apply)
        ev = mock.MagicMock()
        ev.is_set.return_value = True
        res = self.ctl._execute_coding(m, resumed=True, cancel_event=ev)
        self.assertEqual(res["status"], mc.STATUS_CANCELLED)
        ca.apply_edit.assert_not_called()

        # cancel check after apply, before test run
        ev2 = mock.MagicMock()
        ev2.is_set.side_effect = [False, True]
        m2 = self.ctl.get(mid)["mission"]
        m2["status"] = mc.STATUS_RUNNING
        self.ctl.store.update(m2)
        res2 = self.ctl._execute_coding(m2, resumed=True, cancel_event=ev2)
        self.assertEqual(res2["status"], mc.STATUS_CANCELLED)
        ca.apply_edit.assert_called()
        ca.run_tests.assert_not_called()

    def test_outer_exception_save_failure_is_swallowed(self):
        mid = self._create_coding()
        self._patch_ca(self._fake_ca())
        m = self.ctl.get(mid)["mission"]
        with mock.patch.object(mc, "get_coding_autonomy", side_effect=RuntimeError("boom"), create=True):
            with mock.patch.dict(sys.modules, {"orbit.core.coding_autonomy": mock.MagicMock(get_coding_autonomy=mock.MagicMock(side_effect=RuntimeError("boom")))}):
                with mock.patch.object(self.ctl, "_save", side_effect=RuntimeError("save fail")):
                    res = self.ctl._execute_coding(m, resumed=False)
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    unittest.main()
