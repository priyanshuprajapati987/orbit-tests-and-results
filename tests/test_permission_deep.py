"""Deep tests for orbit/orbit/core/permission.py (Loop 73)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def pm(tmp_path, monkeypatch):
    import orbit.orbit.core.permission as mod

    monkeypatch.setattr(mod, "app_root", lambda: tmp_path)
    monkeypatch.setattr(mod, "_permission_manager", None)
    return mod


def _manager(pm, tmp_path, name="permission_log.json"):
    return pm.PermissionManager(log_file=str(tmp_path / name))


class TestLevels:
    def test_known_levels(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        assert manager.get_permission_level("read_file") is pm.PermissionLevel.LOW
        assert manager.get_permission_level("api_call") is pm.PermissionLevel.MEDIUM
        assert manager.get_permission_level("delete_file") is pm.PermissionLevel.HIGH

    def test_unknown_defaults_to_high(self, pm, tmp_path):
        assert _manager(pm, tmp_path).get_permission_level("rm_rf") is pm.PermissionLevel.HIGH

    def test_custom_rule_overrides(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.set_custom_rule("delete_file", pm.PermissionLevel.LOW)
        assert manager.get_permission_level("delete_file") is pm.PermissionLevel.LOW

    def test_custom_rule_can_target_unknown(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.set_custom_rule("custom_thing", pm.PermissionLevel.MEDIUM)
        assert manager.get_permission_level("custom_thing") is pm.PermissionLevel.MEDIUM

    def test_nested_log_dir_created(self, pm, tmp_path):
        nested = tmp_path / "a" / "b" / "permission_log.json"
        manager = pm.PermissionManager(log_file=str(nested))
        assert nested.parent.is_dir()
        assert manager.get_permission_history() == []


class TestCheckPermission:
    def test_low_is_auto_approved(self, pm, tmp_path):
        result = _manager(pm, tmp_path).check_permission("read_file", "details")
        assert result["approved"] is True
        assert result["approved_by"] == "auto"
        assert result["level"] == "low"
        assert result["reason"] == "Low impact - auto-approved"
        assert result["details"] == "details"
        assert result["timestamp"]

    def test_medium_is_auto_approved(self, pm, tmp_path):
        result = _manager(pm, tmp_path).check_permission("api_call")
        assert result["approved"] is True
        assert result["level"] == "medium"
        assert result["reason"] == "Medium impact - informed and proceeding"

    def test_high_requires_approval(self, pm, tmp_path):
        result = _manager(pm, tmp_path).check_permission("delete_file")
        assert result["approved"] is False
        assert result["approved_by"] is None
        assert result["level"] == "high"
        assert "requires Priyanshu approval" in result["reason"]

    def test_results_are_logged(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("read_file")
        manager.check_permission("delete_file")
        history = manager.get_permission_history()
        assert [e["level"] for e in history] == ["low", "high"]


class TestRequireApproval:
    def test_approved_action_does_not_call_callback(self, pm, tmp_path):
        calls = []
        result = _manager(pm, tmp_path).require_approval("read_file", "d", lambda r: calls.append(r))
        assert result["approved"] is True
        assert calls == []

    def test_high_without_callback_returns_result(self, pm, tmp_path):
        result = _manager(pm, tmp_path).require_approval("delete_file", "d")
        assert result["approved"] is False

    def test_high_with_callback_returns_callback_value(self, pm, tmp_path):
        seen = []

        def callback(result):
            seen.append(result)
            return "handled"

        assert _manager(pm, tmp_path).require_approval("delete_file", "d", callback) == "handled"
        assert seen[0]["action"] == "delete_file"


class TestApproveDeny:
    def test_approve_resolves_pending(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("delete_file")
        manager.check_permission("delete_file")
        manager.check_permission("publish_content")
        result = manager.approve_action("delete_file", approved_by="me", reason="ok")
        assert result["approved"] is True
        assert result["resolved"] == 2
        assert result["approved_by"] == "me"
        assert [e["action"] for e in manager.get_pending_approvals()] == ["publish_content"]

    def test_approve_skips_already_decided_and_low(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("read_file")
        manager.check_permission("delete_file")
        manager.approve_action("delete_file")
        result = manager.approve_action("delete_file")
        assert result["resolved"] == 0
        assert manager.approve_action("read_file")["resolved"] == 0

    def test_deny_resolves_pending(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("delete_file")
        result = manager.deny_action("delete_file", denied_by="me", reason="no")
        assert result["approved"] is False
        assert result["denied"] is True
        assert result["resolved"] == 1
        assert manager.get_pending_approvals() == []

    def test_deny_skips_approved(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("delete_file")
        manager.approve_action("delete_file")
        assert manager.deny_action("delete_file")["resolved"] == 0

    def test_deny_skips_low(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("read_file")
        assert manager.deny_action("read_file")["resolved"] == 0


class TestLogReading:
    def test_missing_file(self, pm, tmp_path):
        assert _manager(pm, tmp_path)._read_log_unlocked() == []

    def test_corrupt_json(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        (tmp_path / "permission_log.json").write_text("{bad", encoding="utf-8")
        assert manager._read_log_unlocked() == []
        assert manager.get_pending_approvals() == []
        assert manager.get_permission_history() == []

    def test_wrong_shape(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        (tmp_path / "permission_log.json").write_text(json.dumps({"x": 1}), encoding="utf-8")
        assert manager._read_log_unlocked() == []

    def test_valid_list(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        (tmp_path / "permission_log.json").write_text(json.dumps([{"action": "x"}]), encoding="utf-8")
        assert manager._read_log_unlocked() == [{"action": "x"}]


class TestLogWriting:
    def test_ring_cap(self, pm, tmp_path, monkeypatch):
        manager = _manager(pm, tmp_path)
        monkeypatch.setattr(pm, "MAX_LOG_ENTRIES", 3)
        entries = [{"n": i} for i in range(5)]
        written = manager._write_log_unlocked(entries)
        assert [e["n"] for e in written] == [2, 3, 4]
        on_disk = json.loads((tmp_path / "permission_log.json").read_text(encoding="utf-8"))
        assert [e["n"] for e in on_disk] == [2, 3, 4]

    def test_write_failure_is_swallowed(self, pm, tmp_path):
        blocker = tmp_path / "blocker"
        blocker.write_text("x", encoding="utf-8")
        manager = _manager(pm, tmp_path)
        manager.log_file = str(blocker / "nested" / "log.json")
        assert manager._write_log_unlocked([{"a": 1}]) == [{"a": 1}]

    def test_log_permission_failure_swallowed(self, pm, tmp_path, monkeypatch):
        manager = _manager(pm, tmp_path)

        def boom():
            raise RuntimeError("boom")

        monkeypatch.setattr(manager, "_read_log_unlocked", boom)
        manager._log_permission({"action": "x"})

    def test_history_respects_limit(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        for _ in range(4):
            manager.check_permission("read_file")
        assert len(manager.get_permission_history(limit=2)) == 2

    def test_history_missing_file(self, pm, tmp_path):
        assert pm.PermissionManager(log_file=str(tmp_path / "missing.json")).get_permission_history() == []

    def test_history_bad_file(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        (tmp_path / "permission_log.json").write_text("{bad", encoding="utf-8")
        assert manager.get_permission_history() == []


class TestPendingApprovals:
    def test_only_high_unresolved(self, pm, tmp_path):
        manager = _manager(pm, tmp_path)
        manager.check_permission("read_file")
        manager.check_permission("delete_file")
        manager.check_permission("publish_content")
        manager.approve_action("publish_content")
        pending = manager.get_pending_approvals()
        assert [e["action"] for e in pending] == ["delete_file"]

    def test_pending_cap(self, pm, tmp_path, monkeypatch):
        manager = _manager(pm, tmp_path)
        monkeypatch.setattr(pm, "MAX_PENDING", 2)
        for _ in range(5):
            manager.check_permission("delete_file")
        assert len(manager.get_pending_approvals()) == 2

    def test_pending_failure_returns_empty(self, pm, tmp_path, monkeypatch):
        manager = _manager(pm, tmp_path)

        def boom():
            raise RuntimeError("boom")

        monkeypatch.setattr(manager, "_read_log_unlocked", boom)
        assert manager.get_pending_approvals() == []


class TestModuleWrappers:
    def test_wrappers_use_singleton(self, pm, tmp_path, monkeypatch):
        manager = _manager(pm, tmp_path)
        monkeypatch.setattr(pm, "get_permission_manager", lambda: manager)
        assert pm.check_permission("read_file")["approved"] is True
        assert pm.require_approval("read_file")["approved"] is True
        assert pm.approve_action("delete_file")["resolved"] == 0
        assert pm.deny_action("delete_file")["resolved"] == 0
        pm.set_custom_rule("delete_file", pm.PermissionLevel.LOW)
        assert manager.custom_rules["delete_file"] is pm.PermissionLevel.LOW
        assert pm.get_pending_approvals() == []
        assert pm.get_permission_history() != []

    def test_singleton(self, pm):
        first = pm.get_permission_manager()
        second = pm.get_permission_manager()
        assert first is second
        assert isinstance(first, pm.PermissionManager)
        assert str(first.log_file).endswith("permission_log.json")
