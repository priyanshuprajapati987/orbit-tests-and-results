"""Deep tests for orbit/orbit/core/policy_engine.py (Loop 81/5)."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import execution_trace, loop_detector, observability
from orbit.core import policy_engine as pe


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ws = self.dir / "workspace"
        self.ws.mkdir()
        self.audit = self.dir / "security"
        self.addCleanup(mock.patch.stopall)
        self.ks = mock.MagicMock()
        self.ks.is_active.return_value = False
        self.ks.is_dry_run.return_value = False
        self._ks_patch = mock.patch("orbit.core.kill_switch.get_kill_switch", return_value=self.ks)
        self._ks_patch.start()
        self.engine = pe.PolicyEngine(workspace=str(self.ws), audit_dir=str(self.audit))

    def mock_telemetry(self):
        tracer = mock.MagicMock()
        tracer._active = {"t1": object()}
        tracer.start_span.return_value = "span1"
        mock.patch.object(execution_trace, "get_execution_tracer", return_value=tracer).start()
        mock.patch.object(execution_trace, "_current_span_id", mock.Mock(get=lambda: "p1")).start()
        detector = mock.MagicMock()
        mock.patch.object(loop_detector, "get_loop_detector", return_value=detector).start()
        obs = mock.MagicMock()
        mock.patch.object(observability, "get_observability", return_value=obs).start()
        return tracer, detector, obs


class WorkspaceHelpersTests(unittest.TestCase):
    def tearDown(self):
        mock.patch.stopall()

    def test_workspace_from_env(self):
        ws = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_WORKSPACE": str(ws)}, clear=False):
            root = pe.get_workspace_root()
        self.assertEqual(root, ws.resolve())

    def test_workspace_default_app_root(self):
        fake = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_WORKSPACE": ""}, clear=False):
            with mock.patch.object(pe, "app_root", return_value=fake):
                self.assertEqual(pe.get_workspace_root(), fake.resolve())

    def test_extra_workspaces_empty(self):
        with mock.patch.dict(os.environ, {"ORBIT_EXTRA_WORKSPACES": ""}, clear=False):
            self.assertEqual(pe.get_extra_workspaces(), [])

    def test_extra_workspaces_parsed(self):
        a = Path(tempfile.mkdtemp())
        b = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_EXTRA_WORKSPACES": f"{a};; {b} "}, clear=False):
            self.assertEqual(pe.get_extra_workspaces(), [a.resolve(), b.resolve()])


class DecisionTests(unittest.TestCase):
    def test_to_dict(self):
        d = pe.PolicyDecision(True, pe.RiskLevel.LOW, "file.read", reason="ok", audit_id="a1")
        out = d.to_dict()
        self.assertTrue(out["allowed"])
        self.assertEqual(out["risk"], "low")
        self.assertEqual(out["audit_id"], "a1")


class InitTests(unittest.TestCase):
    def tearDown(self):
        mock.patch.stopall()

    def test_env_workspace_and_audit_dir(self):
        ws = Path(tempfile.mkdtemp())
        audit = Path(tempfile.mkdtemp())
        env = {"ORBIT_WORKSPACE": str(ws), "ORBIT_AUDIT_DIR": str(audit / "sub"), "ORBIT_STRICT_POLICY": "0"}
        with mock.patch.dict(os.environ, env, clear=False):
            engine = pe.PolicyEngine()
        self.assertEqual(engine.workspace, ws.resolve())
        self.assertFalse(engine.strict)
        self.assertEqual(engine._audit_file.parent, audit / "sub")

    def test_strict_env_values(self):
        for value, expected in (("yes", True), ("on", True), ("true", True), ("0", False), ("no", False), ("", False)):
            with mock.patch.dict(os.environ, {"ORBIT_STRICT_POLICY": value}, clear=False):
                engine = pe.PolicyEngine(
                    workspace=str(Path(tempfile.mkdtemp())), audit_dir=str(Path(tempfile.mkdtemp()))
                )
            self.assertEqual(engine.strict, expected, value)

    def test_default_audit_dir_inside_workspace(self):
        ws = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_AUDIT_DIR": ""}, clear=False):
            engine = pe.PolicyEngine(workspace=str(ws))
        self.assertEqual(engine._audit_file.parent, ws / "orbit_data" / "security")

    def test_default_workspace_is_app_root(self):
        fake = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_WORKSPACE": ""}, clear=False):
            with mock.patch.object(pe, "app_root", return_value=fake):
                engine = pe.PolicyEngine(audit_dir=str(Path(tempfile.mkdtemp())))
        self.assertEqual(engine.workspace, fake.resolve())


class SandboxTests(Base):
    def test_resolve_failure(self):
        with mock.patch.object(pe.os.path, "realpath", side_effect=OSError("boom")):
            decision = self.engine.check_path("x", mutate=False)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "path_resolve_failed")

    def test_blocked_system_directory(self):
        decision = self.engine.check_path("C:/Windows/System32/drivers", mutate=False)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "blocked_system_directory")
        self.assertEqual(decision.risk, pe.RiskLevel.HIGH)

    def test_read_outside_workspace_allowed(self):
        outside = Path(tempfile.mkdtemp()) / "file.txt"
        decision = self.engine.check_path(str(outside), mutate=False)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "read_allowed")
        self.assertEqual(decision.risk, pe.RiskLevel.LOW)

    def test_mutate_inside_workspace(self):
        decision = self.engine.check_path(str(self.ws / "file.txt"), mutate=True)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "inside_workspace")

    def test_mutate_workspace_itself(self):
        decision = self.engine.is_in_workspace(self.ws.resolve())
        self.assertTrue(decision)

    def test_mutate_outside_denied(self):
        outside = Path(tempfile.mkdtemp()) / "file.txt"
        decision = self.engine.check_path(str(outside), mutate=True)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "outside_workspace_requires_approval")

    def test_extra_workspace_allowed(self):
        extra = Path(tempfile.mkdtemp())
        self.engine.extra_workspaces = [extra.resolve()]
        decision = self.engine.check_path(str(extra / "x.txt"), mutate=True)
        self.assertTrue(decision.allowed)

    def test_is_in_workspace_error_returns_false(self):
        class BadList(list):
            def __iter__(self):
                raise RuntimeError("nope")

        self.engine.extra_workspaces = BadList()
        self.assertFalse(self.engine.is_in_workspace(self.dir.resolve()))

    def test_has_blocked_part_error_returns_false(self):
        fake = mock.MagicMock()
        type(fake).parts = mock.PropertyMock(side_effect=RuntimeError("no parts"))
        self.assertFalse(self.engine._has_blocked_part(fake))

    def test_approved_external_path(self):
        outside = Path(tempfile.mkdtemp())
        self.assertTrue(self.engine.approve_path(str(outside)))
        decision = self.engine.check_path(str(outside / "x.txt"), mutate=True)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "approved_external_path")
        self.assertEqual(decision.approved_by, "explicit")


class ApprovalsTests(Base):
    def test_approve_and_deny_path(self):
        target = Path(tempfile.mkdtemp())
        self.assertTrue(self.engine.approve_path(str(target)))
        self.assertIn(target.resolve(), self.engine.approved_paths)
        self.assertTrue(self.engine.deny_path(str(target)))
        self.assertNotIn(target.resolve(), self.engine.approved_paths)

    def test_approve_resolve_failure(self):
        with mock.patch.object(pe.os.path, "realpath", side_effect=OSError("x")):
            self.assertFalse(self.engine.approve_path("x"))
            self.assertFalse(self.engine.deny_path("x"))

    def test_approve_root_denied(self):
        self.assertFalse(self.engine.approve_path(os.path.abspath(os.sep)))

    def test_approve_blocked_system_dir_denied(self):
        self.assertFalse(self.engine.approve_path("C:/Windows"))

    def test_persist_and_reload(self):
        target = Path(tempfile.mkdtemp())
        self.engine.approve_path(str(target))
        self.engine.approve_action("desktop.ps")
        reloaded = pe.PolicyEngine(workspace=str(self.ws), audit_dir=str(self.audit))
        self.assertIn(target.resolve(), reloaded.approved_paths)
        self.assertIn("desktop.ps", reloaded.approved_actions)

    def test_load_corrupt_approvals_ignored(self):
        (self.audit / "approvals.json").write_text("{bad", encoding="utf-8")
        reloaded = pe.PolicyEngine(workspace=str(self.ws), audit_dir=str(self.audit))
        self.assertEqual(reloaded.approved_actions, set())

    def test_load_skips_missing_paths(self):
        payload = {"paths": [str(self.dir / "does_not_exist")], "actions": ["desktop.ps"]}
        (self.audit / "approvals.json").write_text(json.dumps(payload), encoding="utf-8")
        reloaded = pe.PolicyEngine(workspace=str(self.ws), audit_dir=str(self.audit))
        self.assertEqual(reloaded.approved_paths, set())
        self.assertIn("desktop.ps", reloaded.approved_actions)

    def test_save_failure_logged(self):
        with mock.patch("orbit.core.runtime_paths.atomic_write_text", side_effect=OSError("disk")):
            with mock.patch.object(pe.logger, "error") as err:
                self.engine.approve_action("x")
        err.assert_called_once()

    def test_revoke_action(self):
        self.engine.approve_action("a")
        self.engine.revoke_action("a")
        self.assertNotIn("a", self.engine.approved_actions)
        self.assertTrue(self.engine.is_strict())


class CheckTests(Base):
    def test_kill_switch_blocks(self):
        self.ks.is_active.return_value = True
        decision = self.engine.check("file", "read")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "kill_switch_active")
        self.assertEqual(decision.risk, pe.RiskLevel.LOW)

    def test_dry_run_logs(self):
        self.ks.is_dry_run.return_value = True
        decision = self.engine.check("file", "read", details="d")
        self.assertTrue(decision.allowed)
        self.ks.log_dry_run.assert_called_once()

    def test_path_denied_combines_risk(self):
        decision = self.engine.check("file", "delete", path="C:/Windows/System32/x", mutate=True)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "blocked_system_directory")
        self.assertEqual(decision.risk, pe.RiskLevel.HIGH)

    def test_path_denied_low_risk_upgraded(self):
        outside = Path(tempfile.mkdtemp()) / "x.txt"
        decision = self.engine.check("file", "write", path=str(outside), mutate=True)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.risk, pe.RiskLevel.HIGH)

    def test_low_risk_auto_allowed(self):
        decision = self.engine.check("file", "read")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "low_risk_auto")

    def test_medium_risk_audited(self):
        decision = self.engine.check("file", "write")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "medium_risk_audited")

    def test_unknown_action_defaults_medium(self):
        decision = self.engine.check("mystery", "action")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.risk, pe.RiskLevel.MEDIUM)

    def test_strict_high_with_path_allowed(self):
        decision = self.engine.check("file", "delete", path=str(self.ws / "x.txt"), mutate=True)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "sandbox_validated_high_risk")

    def test_strict_high_without_path_blocked(self):
        decision = self.engine.check("desktop", "ps")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "strict_mode_requires_approval")

    def test_approved_action_allows(self):
        self.engine.approve_action("desktop.ps")
        decision = self.engine.check("desktop", "ps")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "approved")
        self.assertEqual(decision.approved_by, "explicit")

    def test_non_strict_high_audited(self):
        with mock.patch.dict(os.environ, {"ORBIT_STRICT_POLICY": "0"}, clear=False):
            engine = pe.PolicyEngine(workspace=str(self.ws), audit_dir=str(self.audit))
        decision = engine.check("desktop", "ps")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "audited_high_risk")
        self.assertEqual(decision.approved_by, "policy")

    def test_dry_run_bypasses_strict(self):
        self.ks.is_dry_run.return_value = True
        decision = self.engine.check("desktop", "ps")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "audited_high_risk")

    def test_stats(self):
        self.engine.approve_action("b")
        self.engine.approve_action("a")
        stats = self.engine.stats()
        self.assertEqual(stats["approved_actions"], ["a", "b"])
        self.assertTrue(stats["strict"])
        self.assertEqual(stats["approved_paths"], 0)


class FinalizeTelemetryTests(Base):
    def test_span_and_metrics_recorded(self):
        tracer, detector, obs = self.mock_telemetry()
        decision = self.engine.check("file", "read", details="payload")
        tracer.start_span.assert_called_once()
        tracer.end_span.assert_called_once()
        detector.record_tool_call.assert_called_once()
        obs.record_tool.assert_called_once()
        self.assertTrue(decision.allowed)

    def test_denied_span_gets_error(self):
        tracer, _, _ = self.mock_telemetry()
        self.engine.check("desktop", "ps")
        kwargs = tracer.end_span.call_args.kwargs
        self.assertEqual(kwargs["status"], "error")
        self.assertTrue(kwargs["error"])

    def test_telemetry_failures_swallowed(self):
        with mock.patch.object(execution_trace, "get_execution_tracer", side_effect=RuntimeError("x")):
            with mock.patch.object(loop_detector, "get_loop_detector", side_effect=RuntimeError("y")):
                with mock.patch.object(observability, "get_observability", side_effect=RuntimeError("z")):
                    decision = self.engine.check("file", "read")
        self.assertTrue(decision.allowed)

    def test_no_active_trace(self):
        tracer = mock.MagicMock()
        tracer._active = {}
        mock.patch.object(execution_trace, "get_execution_tracer", return_value=tracer).start()
        mock.patch.object(loop_detector, "get_loop_detector", return_value=mock.MagicMock()).start()
        mock.patch.object(observability, "get_observability", return_value=mock.MagicMock()).start()
        self.engine.check("file", "read")
        tracer.start_span.assert_not_called()


class AuditTests(Base):
    def test_audit_written_and_readable(self):
        self.engine.check("file", "read", details="secret")
        self.assertTrue(self.engine._audit_file.exists())
        logs = self.engine.get_audit_log()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["action"], "file.read")

    def test_audit_redacts(self):
        with mock.patch.object(self.engine._redactor, "redact_dict", return_value={"redacted": True}) as red:
            self.engine.check("file", "read")
        red.assert_called()
        logs = self.engine.get_audit_log()
        self.assertTrue(logs)

    def test_audit_failure_logged(self):
        with mock.patch.object(self.engine._redactor, "redact_dict", side_effect=RuntimeError("boom")):
            with mock.patch.object(pe.logger, "error") as err:
                self.engine.check("file", "read")
        err.assert_called_once()

    def test_prune_runs_when_stale(self):
        old = self.audit / "audit_20200101.jsonl"
        old.write_text("{}\n", encoding="utf-8")
        bad = self.audit / "audit_badname.jsonl"
        bad.write_text("{}\n", encoding="utf-8")
        self.engine._last_prune_time = time.time() - 4000
        self.engine.check("file", "read")
        self.assertFalse(old.exists())
        self.assertTrue(bad.exists())
        self.assertTrue((self.audit / "audit.jsonl").exists())

    def test_prune_keeps_recent_files(self):
        recent = self.audit / f"audit_{time.strftime('%Y%m%d')}.jsonl"
        recent.write_text("{}\n", encoding="utf-8")
        self.engine._prune_audit_logs(self.audit)
        self.assertTrue(recent.exists())

    def test_prune_failure_swallowed(self):
        broken = mock.MagicMock()
        broken.glob.side_effect = OSError("denied")
        self.engine._prune_audit_logs(broken)

    def test_get_audit_log_missing_file(self):
        self.assertEqual(self.engine.get_audit_log(), [])

    def test_get_audit_log_skips_bad_lines(self):
        self.engine._audit_file.write_text(
            '{"action": "a"}\n\nnot-json\n{"action": "b"}\n', encoding="utf-8"
        )
        logs = self.engine.get_audit_log(limit=10)
        self.assertEqual([x["action"] for x in logs], ["a", "b"])
        self.assertEqual(len(self.engine.get_audit_log(limit=1)), 1)

    def test_get_audit_log_open_failure(self):
        self.engine._audit_file.write_text("{}\n", encoding="utf-8")
        with mock.patch("builtins.open", side_effect=OSError("denied")):
            self.assertEqual(self.engine.get_audit_log(), [])


class ModuleWrappersTests(Base):
    def test_wrappers_use_singleton(self):
        with mock.patch.object(pe, "_engine", self.engine):
            self.assertTrue(pe.check_tool("file", "read").allowed)
            target = Path(tempfile.mkdtemp())
            self.assertTrue(pe.approve_path(str(target)))
            self.assertEqual(pe.get_audit_log(), pe.get_policy_engine().get_audit_log())

    def test_get_policy_engine_singleton(self):
        ws = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ORBIT_WORKSPACE": str(ws)}, clear=False):
            with mock.patch.object(pe, "_engine", None):
                first = pe.get_policy_engine()
                second = pe.get_policy_engine()
        self.assertIs(first, second)


class BackcompatTests(unittest.TestCase):
    def test_risk_table_covers_core_actions(self):
        self.assertEqual(pe.TOOL_ACTION_RISK["file.read"], pe.RiskLevel.LOW)
        self.assertEqual(pe.TOOL_ACTION_RISK["file.delete"], pe.RiskLevel.HIGH)
        self.assertEqual(pe.TOOL_ACTION_RISK["github.delete_repo"], pe.RiskLevel.CRITICAL)
        self.assertEqual(pe.TOOL_ACTION_RISK["financial.transaction"], pe.RiskLevel.CRITICAL)


if __name__ == "__main__":
    unittest.main()
