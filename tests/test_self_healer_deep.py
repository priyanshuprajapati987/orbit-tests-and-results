"""Deep tests for orbit/orbit/core/self_healer.py (Loop 78/5)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import self_healer as sh


class Finding:
    def __init__(self, **kwargs):
        self.finding_id = kwargs.get("finding_id", "f1")
        self.file = kwargs.get("file", "mod.py")
        self.line = kwargs.get("line", 10)
        self.pattern = kwargs.get("pattern", "verify_false")
        self.severity = kwargs.get("severity", "high")
        self.description = kwargs.get("description", "SSL disabled")
        self.auto_fixable = kwargs.get("auto_fixable", True)
        self.suggested_fix = kwargs.get("suggested_fix", "Fix manually")


class Report:
    def __init__(self, findings):
        self.findings = findings
        self.total_findings = len(findings)


def fake_scanner(findings, rescan_findings=None):
    scanner = mock.Mock()
    scanner.full_scan.return_value = Report(findings)
    scanner.scan_code.return_value = Report(list(findings if rescan_findings is None else rescan_findings))
    return scanner


class FakePoint:
    def __init__(self, point_id="p1"):
        self.point_id = point_id


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(mock.patch.stopall)

    def healer(self):
        healer = sh.SelfHealer()
        patcher = mock.patch.object(sh.SelfHealer, "_resolve_root", return_value=self.root)
        patcher.start()
        return healer

    def scanner(self, findings, rescan_findings=None):
        scanner = fake_scanner(findings, rescan_findings)
        patcher = mock.patch("orbit.orbit.core.vuln_scanner.get_vuln_scanner", return_value=scanner)
        patcher.start()
        return scanner

    def rollback(self):
        store = mock.Mock()
        rb = mock.Mock()
        rb.store = store
        rb.snapshot_file.return_value = FakePoint()
        patcher = mock.patch("orbit.orbit.core.rollback.get_rollback_manager", return_value=rb)
        patcher.start()
        return rb

    def write(self, name="mod.py", content="requests.get(url, verify=False)\n"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path


class HelperTests(unittest.TestCase):
    def test_sensitive_markers(self):
        self.assertTrue(sh._is_sensitive("orbit/core/auth.py"))
        self.assertTrue(sh._is_sensitive("orbit/core/Kill_Switch.py"))
        self.assertFalse(sh._is_sensitive("orbit/tools/weather.py"))

    def test_evidence_built_on_first_change(self):
        evidence = sh._make_evidence("a\nb\nc", "a\nB\nc")
        self.assertIn("L2: - b", evidence)
        self.assertIn("L2: + B", evidence)

    def test_evidence_empty_when_identical(self):
        self.assertEqual(sh._make_evidence("a\nb", "a\nb"), "")


class DataclassTests(unittest.TestCase):
    def test_fix_action_roundtrip(self):
        action = sh.FixAction(
            finding_id="f",
            file="a.py",
            line=1,
            pattern="p",
            severity="high",
            description="d",
            fix_type="auto",
            fix_description="fd",
        )
        data = action.to_dict()
        self.assertFalse(data["applied"])
        self.assertTrue(data["compile_ok"])

    def test_healing_cycle_serialises_actions(self):
        action = sh.FixAction(
            finding_id="f",
            file="a.py",
            line=1,
            pattern="p",
            severity="high",
            description="d",
            fix_type="auto",
            fix_description="fd",
        )
        cycle = sh.HealingCycle(
            cycle_id="c",
            timestamp="t",
            findings_total=2,
            auto_fixable=1,
            manual_required=1,
            fixes_applied=1,
            fixes_verified=1,
            rollbacks=0,
            actions=[action, {"plain": True}],
        )
        data = cycle.to_dict()
        self.assertIsInstance(data["actions"][0], dict)
        self.assertEqual(data["actions"][1], {"plain": True})


class AuditTests(Base):
    def test_audit_path_uses_runtime_builder(self):
        target = self.root / "security" / "self_heal_audit.jsonl"
        with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=self.root):
            healer = sh.SelfHealer()
            healer._audit_cycle_op("applied", "sh_1", "detail")
        record = json.loads(target.read_text(encoding="utf-8").strip())
        self.assertEqual(record["op"], "applied")
        self.assertEqual(record["cycle"], "sh_1")

    def test_audit_path_falls_back_on_error(self):
        with mock.patch(
            "orbit.orbit.core.runtime_paths.orbit_data_dir", side_effect=RuntimeError("no paths")
        ):
            path = sh.SelfHealer._audit_path()
        self.assertEqual(path, Path("orbit_data/security/self_heal_audit.jsonl"))

    def test_audit_write_failure_is_swallowed(self):
        healer = sh.SelfHealer()
        with mock.patch.object(sh.SelfHealer, "_audit_path", return_value=self.root / "a" / "b.jsonl"), \
                mock.patch("builtins.open", side_effect=OSError("disk")):
            self.assertIsNone(healer._audit_cycle_op("applied", "sh_1"))


class ApprovalTests(Base):
    def seed(self, healer, sensitive=True, finding_id="f1"):
        cycle = sh.HealingCycle(
            cycle_id="c",
            timestamp="t",
            findings_total=1,
            auto_fixable=1,
            manual_required=0,
            fixes_applied=0,
            fixes_verified=0,
            rollbacks=0,
        )
        cycle.actions.append(
            sh.FixAction(
                finding_id=finding_id,
                file="a.py",
                line=1,
                pattern="verify_false",
                severity="high",
                description="d",
                fix_type="auto",
                fix_description="fd",
                sensitive=sensitive,
            )
        )
        healer._cycles.append(cycle)
        return cycle

    def test_approve_sensitive(self):
        healer = self.healer()
        cycle = self.seed(healer)
        self.assertTrue(healer.approve_sensitive("f1"))
        self.assertTrue(cycle.actions[0].approved)
        self.assertTrue(healer.approve_sensitive("f1", approve=False))
        self.assertFalse(cycle.actions[0].approved)

    def test_approve_non_sensitive_ignored(self):
        healer = self.healer()
        cycle = self.seed(healer, sensitive=False)
        self.assertFalse(healer.approve_sensitive("f1"))
        self.assertFalse(cycle.actions[0].approved)

    def test_approve_unknown(self):
        self.assertFalse(self.healer().approve_sensitive("nope"))


class DryRunTests(Base):
    def test_classifies_and_previews(self):
        self.write()
        healer = self.healer()
        self.scanner(
            [
                Finding(finding_id="a", pattern="verify_false", auto_fixable=True),
                Finding(finding_id="b", pattern="noisy", auto_fixable=False),
            ]
        )
        cycle = healer.run_cycle(dry_run=True)
        self.assertEqual(cycle.findings_total, 2)
        self.assertEqual(cycle.auto_fixable, 1)
        self.assertEqual(cycle.manual_required, 1)
        self.assertEqual(cycle.actions[1].fix_description, "Fix manually")
        self.assertIn("verify=False", cycle.actions[0].evidence)
        self.assertIn("verify=True", cycle.actions[0].preview)
        self.assertEqual(cycle.fixes_applied, 0)

    def test_auto_without_rule_is_manual(self):
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True, pattern="unknown-pattern")])
        cycle = healer.run_cycle(dry_run=True)
        self.assertEqual(cycle.actions[0].fix_type, "manual")
        self.assertEqual(cycle.actions[0].fix_description, "Fix manually")

    def test_manual_uses_suggested_fix(self):
        healer = self.healer()
        self.scanner([Finding(auto_fixable=False, suggested_fix="Use a safe lib")])
        cycle = healer.run_cycle(dry_run=True)
        self.assertEqual(cycle.actions[0].fix_description, "Use a safe lib")

    def test_missing_file_skipped_from_preview(self):
        healer = self.healer()
        self.scanner([Finding(file="missing.py", auto_fixable=True)])
        cycle = healer.run_cycle(dry_run=True)
        self.assertEqual(cycle.actions[0].preview, "")

    def test_read_failure_ignored(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)])
        with mock.patch.object(Path, "read_text", side_effect=OSError("denied")):
            cycle = healer.run_cycle(dry_run=True)
        self.assertEqual(cycle.actions[0].preview, "")

    def test_unchanged_content_no_preview(self):
        self.write(content="clean = True\n")
        healer = self.healer()
        self.scanner([Finding(pattern="verify_false", auto_fixable=True)])
        cycle = healer.run_cycle(dry_run=True)
        self.assertEqual(cycle.actions[0].preview, "")

    def test_preview_cycle_alias(self):
        healer = self.healer()
        self.scanner([])
        cycle = healer.preview_cycle()
        self.assertEqual(cycle.findings_total, 0)


class ApplyTests(Base):
    def test_manual_actions_skipped_when_applying(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(finding_id="m", auto_fixable=False)], rescan_findings=[])
        rb = self.rollback()
        cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.manual_required, 1)
        self.assertEqual(cycle.fixes_applied, 0)
        rb.snapshot_file.assert_not_called()

    def test_applies_and_verifies(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)], rescan_findings=[])
        rb = self.rollback()
        cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.fixes_applied, 1)
        self.assertEqual(cycle.fixes_verified, 1)
        self.assertTrue(cycle.actions[0].applied)
        self.assertTrue(cycle.actions[0].compile_ok)
        self.assertIn("verify=True", (self.root / "mod.py").read_text(encoding="utf-8"))
        rb.store.delete_point.assert_called()

    def test_no_change_releases_point(self):
        self.write(content="clean = True\n")
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)])
        rb = self.rollback()
        cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.fixes_applied, 0)
        self.assertEqual(cycle.actions[0].rollback_point, "")
        rb.store.delete_point.assert_called_once()

    def test_sensitive_blocked_without_approval(self):
        self.write(name="auth.py")
        healer = self.healer()
        self.scanner([Finding(file="auth.py", auto_fixable=True)])
        self.rollback()
        with mock.patch.object(healer, "_audit_cycle_op") as audit:
            healer.run_cycle(dry_run=False)
        ops = [c.args[0] for c in audit.call_args_list]
        self.assertIn("gate_blocked", ops)
        self.assertIn("verify=False", (self.root / "auth.py").read_text(encoding="utf-8"))

    def test_sensitive_applied_with_global_approval(self):
        self.write(name="auth.py")
        healer = self.healer()
        self.scanner([Finding(file="auth.py", auto_fixable=True)], rescan_findings=[])
        self.rollback()
        healer.run_cycle(dry_run=False, approve_sensitive=True)
        self.assertIn("verify=True", (self.root / "auth.py").read_text(encoding="utf-8"))

    def test_sensitive_applied_when_action_pre_approved(self):
        self.write(name="auth.py")
        healer = self.healer()
        self.scanner([Finding(file="auth.py", auto_fixable=True)], rescan_findings=[])
        self.rollback()

        class PreApproved(sh.FixAction):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                if self.sensitive:
                    self.approved = True

        with mock.patch.object(sh, "FixAction", PreApproved):
            healer.run_cycle(dry_run=False)
        self.assertIn("verify=True", (self.root / "auth.py").read_text(encoding="utf-8"))

    def test_missing_file_skipped_when_applying(self):
        healer = self.healer()
        self.scanner([Finding(file="nope.py", auto_fixable=True)])
        rb = self.rollback()
        healer.run_cycle(dry_run=False)
        rb.snapshot_file.assert_not_called()

    def test_write_failure_rolls_back(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)])
        rb = self.rollback()
        with mock.patch(
            "orbit.orbit.core.runtime_paths.atomic_write_text", side_effect=OSError("disk full")
        ), mock.patch.object(sh.logger, "warning") as warn:
            cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.rollbacks, 1)
        self.assertFalse(cycle.actions[0].applied)
        rb.restore_file.assert_called_once_with("p1")
        warn.assert_called()

    def test_failure_without_point_does_not_rollback(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)])
        rb = self.rollback()
        rb.snapshot_file.side_effect = RuntimeError("cannot snapshot")
        cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.rollbacks, 0)
        rb.restore_file.assert_not_called()

    def test_rollback_failure_swallowed(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)])
        rb = self.rollback()
        rb.restore_file.side_effect = RuntimeError("cannot restore")
        with mock.patch(
            "orbit.orbit.core.runtime_paths.atomic_write_text", side_effect=OSError("disk")
        ):
            cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.rollbacks, 0)

    def test_compile_failure_triggers_rollback(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)], rescan_findings=[])
        self.rollback()
        with mock.patch("py_compile.compile", side_effect=RuntimeError("syntax error")):
            cycle = healer.run_cycle(dry_run=False)
        self.assertFalse(cycle.actions[0].compile_ok)
        self.assertFalse(cycle.actions[0].verified)
        self.assertFalse(cycle.actions[0].applied)
        self.assertEqual(cycle.rollbacks, 1)

    def test_compile_failure_without_rollback_point(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)], rescan_findings=[])
        rb = self.rollback()
        rb.snapshot_file.return_value = FakePoint(point_id="")
        with mock.patch("py_compile.compile", side_effect=RuntimeError("syntax")):
            cycle = healer.run_cycle(dry_run=False)
        self.assertFalse(cycle.actions[0].compile_ok)
        self.assertEqual(cycle.rollbacks, 0)

    def test_compile_failure_rollback_failure_swallowed(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)], rescan_findings=[])
        rb = self.rollback()
        rb.restore_file.side_effect = RuntimeError("cannot restore")
        with mock.patch("py_compile.compile", side_effect=RuntimeError("syntax")):
            cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.rollbacks, 0)
        self.assertFalse(cycle.actions[0].compile_ok)

    def test_pattern_still_present_rolls_back(self):
        self.write()
        healer = self.healer()
        self.scanner([Finding(auto_fixable=True)], rescan_findings=[Finding(auto_fixable=True)])
        rb = self.rollback()
        cycle = healer.run_cycle(dry_run=False)
        self.assertFalse(cycle.actions[0].verified)
        self.assertFalse(cycle.actions[0].applied)
        self.assertEqual(cycle.rollbacks, 1)
        rb.restore_file.assert_called_once()

    def test_rescan_failure_logged(self):
        self.write()
        healer = self.healer()
        scanner = self.scanner([Finding(auto_fixable=True)])
        scanner.scan_code.side_effect = RuntimeError("scan blew up")
        self.rollback()
        with mock.patch.object(sh.logger, "debug") as debug:
            cycle = healer.run_cycle(dry_run=False)
        self.assertEqual(cycle.fixes_applied, 1)
        self.assertFalse(cycle.actions[0].verified)
        debug.assert_called()

    def test_cycles_trimmed(self):
        healer = self.healer()
        self.scanner([])
        healer._max_cycles = 4
        for _ in range(6):
            healer.run_cycle(dry_run=True)
        self.assertEqual(len(healer._cycles), 3)


class StatsTests(Base):
    def test_history_and_stats(self):
        healer = self.healer()
        self.scanner([])
        healer.run_cycle(dry_run=True)
        self.assertEqual(len(healer.get_history()), 1)
        stats = healer.get_stats()
        self.assertEqual(stats["total_cycles"], 1)
        self.assertEqual(stats["total_fixes_applied"], 0)
        self.assertEqual(stats["success_rate"], 0.0)

    def test_history_limit(self):
        healer = self.healer()
        self.scanner([])
        healer.run_cycle(dry_run=True)
        healer.run_cycle(dry_run=True)
        self.assertEqual(len(healer.get_history(1)), 1)

    def test_success_rate(self):
        healer = self.healer()
        cycle = sh.HealingCycle(
            cycle_id="c",
            timestamp="t",
            findings_total=1,
            auto_fixable=1,
            manual_required=0,
            fixes_applied=4,
            fixes_verified=3,
            rollbacks=1,
        )
        healer._cycles.append(cycle)
        stats = healer.get_stats()
        self.assertEqual(stats["success_rate"], 0.75)
        self.assertEqual(stats["total_rollbacks"], 1)


class ResolveRootTests(unittest.TestCase):
    def test_uses_app_root(self):
        with mock.patch("orbit.orbit.core.runtime_paths.app_root", return_value="D:/x"):
            self.assertEqual(
                sh.SelfHealer._resolve_root(),
                Path("D:/x") / "orbit" / "orbit",
            )

    def test_falls_back_on_error(self):
        with mock.patch("orbit.orbit.core.runtime_paths.app_root", side_effect=RuntimeError("x")):
            self.assertEqual(sh.SelfHealer._resolve_root(), Path("orbit/orbit"))


class SingletonTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(sh, "_healer", None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_singleton(self):
        self.assertIs(sh.get_self_healer(), sh.get_self_healer())


if __name__ == "__main__":
    unittest.main()
