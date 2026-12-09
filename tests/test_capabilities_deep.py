"""Deep tests for orbit/orbit/core/capabilities.py (Loop 72)."""

from __future__ import annotations

import dataclasses
import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def capm(monkeypatch):
    import orbit.orbit.core.capabilities as mod

    monkeypatch.setattr(mod, "_capability_manager", None)
    return mod


def _manager(capm, tmp_path):
    return capm.CapabilityManager(audit_path=tmp_path / "audit" / "capability_audit.jsonl")


def _audit_events(manager):
    if not manager._audit_path.exists():
        return []
    lines = manager._audit_path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


class TestCapabilityRegistry:
    def test_list_capabilities_returns_registry(self, capm):
        caps = capm.list_capabilities()
        assert caps is capm.CAPABILITIES
        assert len(caps) > 5

    def test_registry_entries_are_well_formed(self, capm):
        ids = [c["id"] for c in capm.CAPABILITIES]
        assert len(ids) == len(set(ids))
        for entry in capm.CAPABILITIES:
            assert set(entry) == {"id", "name", "endpoint", "desc"}
            assert all(isinstance(v, str) and v for v in entry.values())

    def test_grant_dataclass_is_frozen(self, capm):
        grant = capm.CapabilityGrant(agent="a", capabilities={"x"}, task_id="t", expires_at=1.0)
        assert grant.granted_by == "system"
        with pytest.raises(dataclasses.FrozenInstanceError):
            grant.agent = "b"


class TestGrant:
    def test_grant_basic(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        grant = manager.grant("agent", ["read", "write"], task_id="t1", ttl_seconds=60, granted_by="tester")
        assert grant.capabilities == {"read", "write"}
        assert grant.granted_by == "tester"
        assert grant.expires_at > 0
        events = _audit_events(manager)
        assert events[-1]["event"] == "grant"
        assert events[-1]["capabilities"] == ["read", "write"]

    def test_grant_accepts_set(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        grant = manager.grant("agent", {"x"}, task_id="t")
        assert grant.capabilities == {"x"}

    def test_grant_ttl_floor(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        before = manager.grant("a", ["x"], task_id="t", ttl_seconds=0).expires_at
        after = manager.grant("a", ["x"], task_id="t2", ttl_seconds=-100).expires_at
        assert before > 0
        assert after > 0

    def test_key_defaults_to_wildcard(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        assert manager._key("agent", "") == "agent:*"
        assert manager._key("agent", "t") == "agent:t"

    def test_subset_replaces_grant(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        manager.grant("agent", ["read", "write"], task_id="t")
        grant = manager.grant("agent", ["read"], task_id="t")
        assert grant.capabilities == {"read"}

    def test_escalation_denied(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        manager.grant("agent", ["read"], task_id="t")
        with pytest.raises(PermissionError):
            manager.grant("agent", ["read", "admin"], task_id="t")
        events = _audit_events(manager)
        assert events[-1]["event"] == "escalation_denied"
        assert events[-1]["capabilities"] == ["admin"]

    def test_expired_grant_allows_new_capabilities(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        grant = manager.grant("agent", ["read"], task_id="t")
        manager._grants[manager._key("agent", "t")] = dataclasses.replace(grant, expires_at=0.0)
        renewed = manager.grant("agent", ["admin"], task_id="t")
        assert renewed.capabilities == {"admin"}


class TestCheck:
    def test_allowed_for_exact_task(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        manager.grant("agent", ["read"], task_id="t1")
        assert manager.check("agent", "read", task_id="t1") is True

    def test_allowed_via_wildcard(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        manager.grant("agent", ["read"], task_id="*")
        assert manager.check("agent", "read", task_id="other") is True

    def test_denied_and_audited(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        assert manager.check("agent", "read", task_id="t") is False
        events = _audit_events(manager)
        assert events[-1]["event"] == "denial"
        assert events[-1]["capability"] == "read"

    def test_expired_grants_are_purged(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        grant = manager.grant("agent", ["read"], task_id="t")
        manager._grants[manager._key("agent", "t")] = dataclasses.replace(grant, expires_at=0.0)
        assert manager.check("agent", "read", task_id="t") is False
        events = [e["event"] for e in _audit_events(manager)]
        assert "expiry" in events
        assert manager._grants == {}


class TestRevokeAndAudit:
    def test_revoke_existing(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        manager.grant("agent", ["read"], task_id="t")
        assert manager.revoke("agent", task_id="t") is True
        assert _audit_events(manager)[-1]["event"] == "revoke"
        assert manager.check("agent", "read", task_id="t") is False

    def test_revoke_missing(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        assert manager.revoke("nobody") is False

    def test_audit_write_failure_is_swallowed(self, capm, tmp_path):
        manager = _manager(capm, tmp_path)
        manager._audit_path = tmp_path  # directory: open("a") fails
        manager.grant("agent", ["read"], task_id="t")


class TestSingleton:
    def test_singleton(self, capm, tmp_path, monkeypatch):
        monkeypatch.setenv("ORBIT_AUDIT_DIR", str(tmp_path / "secure"))
        first = capm.get_capability_manager()
        second = capm.get_capability_manager()
        assert first is second
        assert isinstance(first, capm.CapabilityManager)
