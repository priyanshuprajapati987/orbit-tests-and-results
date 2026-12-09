"""Deep tests for orbit/orbit/core/agent_identity.py (Loop 72)."""

from __future__ import annotations

import hashlib

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def aim(monkeypatch):
    import orbit.orbit.core.agent_identity as ai

    monkeypatch.setattr(ai, "_IDENTITY_KEY", None)
    monkeypatch.setattr(ai, "_manager", None)
    monkeypatch.delenv("ORBIT_API_KEY", raising=False)
    monkeypatch.delenv("ORBIT_SECRET", raising=False)
    return ai


class TestIdentityKey:
    def test_uses_api_key(self, aim, monkeypatch):
        monkeypatch.setenv("ORBIT_API_KEY", "super-secret")
        key = aim._get_identity_key()
        assert key == hashlib.sha256(b"super-secret").digest()

    def test_uses_orbit_secret(self, aim, monkeypatch):
        monkeypatch.setenv("ORBIT_SECRET", "fallback-secret")
        key = aim._get_identity_key()
        assert key == hashlib.sha256(b"fallback-secret").digest()

    def test_ephemeral_key_is_cached(self, aim, monkeypatch):
        monkeypatch.setattr(aim.os, "urandom", lambda n: b"x" * n)
        first = aim._get_identity_key()
        second = aim._get_identity_key()
        assert first == second
        assert len(first) == 32

    def test_sign_is_deterministic(self, aim):
        first = aim._sign("payload")
        second = aim._sign("payload")
        assert first == second
        assert len(first) == 64


class TestAgentIdentityCard:
    def test_default_created_at_and_id(self, aim):
        ident = aim.AgentIdentity(code="TAS", name="Task", role="ops", trust_level="HIGH")
        assert ident.created_at
        assert ident.agent_id.startswith("did:orbit:")
        assert ident.agent_id == ident.agent_id

    def test_explicit_created_at(self, aim):
        ident = aim.AgentIdentity(
            code="TAS", name="Task", role="ops", trust_level="HIGH", created_at="2020-01-01T00:00:00+00:00"
        )
        other = aim.AgentIdentity(
            code="TAS", name="Task", role="ops", trust_level="HIGH", created_at="2020-01-02T00:00:00+00:00"
        )
        assert ident.agent_id != other.agent_id

    def test_sign_and_verify(self, aim):
        ident = aim.AgentIdentity(code="COD", name="Code", role="gen", trust_level="HIGH", capabilities=["b", "a"])
        assert ident.verify() is False
        signature = ident.sign()
        assert signature == ident.signature
        assert ident.verify() is True

    def test_verify_detects_tampering(self, aim):
        ident = aim.AgentIdentity(code="COD", name="Code", role="gen", trust_level="HIGH", capabilities=["a"])
        ident.sign()
        ident.capabilities.append("evil")
        assert ident.verify() is False

    def test_verify_detects_trust_tampering(self, aim):
        ident = aim.AgentIdentity(code="COD", name="Code", role="gen", trust_level="HIGH")
        ident.sign()
        ident.trust_level = "CRITICAL"
        assert ident.verify() is False

    def test_to_dict_roundtrip_fields(self, aim):
        ident = aim.AgentIdentity(
            code="MEM", name="Memory", role="recall", trust_level="HIGH", capabilities=["memory_recall"]
        )
        ident.sign()
        data = ident.to_dict()
        assert data["agent_id"] == ident.agent_id
        assert data["code"] == "MEM"
        assert data["signature"] == ident.signature
        assert data["capabilities"] == ["memory_recall"]


class TestManager:
    def test_init_builds_all_agents(self, aim):
        manager = aim.AgentIdentityManager()
        agents = manager.get_all()
        assert len(agents) == len(aim._AGENT_DEFS)
        assert all(a.verify() for a in agents)
        assert manager.get("TAS").name == "TaskAgent"

    def test_get_unknown(self, aim):
        manager = aim.AgentIdentityManager()
        assert manager.get("NOPE") is None

    def test_infer_capabilities_known_and_fallback(self, aim):
        assert "file_read" in aim.AgentIdentityManager._infer_capabilities("TAS")
        assert aim.AgentIdentityManager._infer_capabilities("UNKNOWN") == ["llm"]

    def test_get_verified(self, aim):
        manager = aim.AgentIdentityManager()
        assert manager.get_verified("TAS") is not None
        assert manager.get_verified("NOPE") is None
        manager.get("TAS").capabilities.append("evil")
        assert manager.get_verified("TAS") is None

    def test_record_action_known_agent(self, aim):
        manager = aim.AgentIdentityManager()
        entry = manager.record_action("TAS", "file_read", "read a file")
        assert entry["agent_code"] == "TAS"
        assert entry["agent_id"].startswith("did:orbit:")
        assert manager.get("TAS").actions_count == 1
        assert manager.get("TAS").last_active

    def test_record_action_unknown_agent(self, aim):
        manager = aim.AgentIdentityManager()
        entry = manager.record_action("NOPE", "x" * 300, "d" * 600)
        assert entry["agent_id"] == "unknown"
        assert len(entry["action"]) == 200
        assert len(entry["detail"]) == 500

    def test_action_log_capped(self, aim):
        manager = aim.AgentIdentityManager()
        manager._ensure_init()
        manager._action_log = [{"agent_code": "TAS", "action": "x", "detail": "", "agent_id": "i"}] * 10_000
        manager.record_action("TAS", "new")
        assert len(manager._action_log) == 5_000

    def test_audit_trail_filter_and_limit(self, aim):
        manager = aim.AgentIdentityManager()
        manager.record_action("TAS", "one")
        manager.record_action("COD", "two")
        manager.record_action("TAS", "three")
        assert len(manager.get_audit_trail()) == 3
        only_tas = manager.get_audit_trail(code="TAS")
        assert [e["action"] for e in only_tas] == ["one", "three"]
        assert len(manager.get_audit_trail(limit=1)) == 1

    def test_stats(self, aim):
        manager = aim.AgentIdentityManager()
        manager.record_action("TAS", "one")
        stats = manager.get_stats()
        assert stats["total_agents"] == len(aim._AGENT_DEFS)
        assert stats["verified"] == len(aim._AGENT_DEFS)
        assert stats["total_actions_logged"] == 1
        assert set(stats["trust_distribution"]) == {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
        assert stats["trust_distribution"]["CRITICAL"] >= 1

    def test_export_registry(self, aim):
        manager = aim.AgentIdentityManager()
        registry = manager.export_registry()
        assert registry["version"] == "1.0"
        assert registry["generated_at"]
        assert len(registry["agents"]) == len(aim._AGENT_DEFS)
        assert all("agent_id" in a for a in registry["agents"])

    def test_double_checked_init_branch(self, aim):
        manager = aim.AgentIdentityManager()

        class Lock:
            def __enter__(self):
                manager._initialized = True
                return self

            def __exit__(self, *exc):
                return False

        manager._lock = Lock()
        manager._ensure_init()
        assert manager._identities == {}


class TestSingleton:
    def test_singleton(self, aim):
        first = aim.get_identity_manager()
        second = aim.get_identity_manager()
        assert first is second
        assert isinstance(first, aim.AgentIdentityManager)
