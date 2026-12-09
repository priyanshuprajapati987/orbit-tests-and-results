"""Deep tests for orbit/orbit/core/token_manager.py (Loop 73)."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def tmm(tmp_path, monkeypatch):
    import orbit.orbit.core.token_manager as mod

    monkeypatch.setattr(mod, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(mod, "_token_manager", None)
    return mod


def _manager(tmm, tmp_path, name="token_manager.json", **kw):
    return tmm.TokenManager(storage_file=str(tmp_path / name), **kw)


class TestInit:
    def test_default_path_uses_data_dir(self, tmm, tmp_path):
        manager = tmm.TokenManager()
        assert manager.storage_file == str(tmp_path / "token_manager.json")

    def test_nested_storage_dir_created(self, tmm, tmp_path):
        nested = tmp_path / "a" / "b" / "token_manager.json"
        manager = tmm.TokenManager(storage_file=str(nested))
        assert nested.parent.is_dir()
        assert manager.get_statistics()["total_tokens"] == 0

    def test_secret_reused_from_file(self, tmm, tmp_path):
        first = _manager(tmm, tmp_path)
        second = _manager(tmm, tmp_path)
        assert first.secret_key == second.secret_key
        assert (tmp_path / ".token_secret").exists()

    def test_corrupt_secret_regenerated(self, tmm, tmp_path):
        (tmp_path / ".token_secret").write_bytes(b"\xff\xfe")
        manager = _manager(tmm, tmp_path)
        assert len(manager.secret_key) == 64

    def test_empty_secret_file_regenerated(self, tmm, tmp_path):
        (tmp_path / ".token_secret").write_text("", encoding="utf-8")
        manager = _manager(tmm, tmp_path)
        assert manager.secret_key

    def test_secret_persistence_failure(self, tmm, tmp_path):
        blocker = tmp_path / "blocker"
        blocker.write_text("x", encoding="utf-8")
        manager = _manager(tmm, tmp_path)
        manager.storage_file = str(blocker / "nested" / "tokens.json")
        key = manager._generate_secret_key()
        assert len(key) == 64

    def test_load_corrupt_data(self, tmm, tmp_path):
        (tmp_path / "token_manager.json").write_text("{bad", encoding="utf-8")
        assert _manager(tmm, tmp_path).get_statistics()["total_tokens"] == 0


class TestGenerate:
    def test_generate_token_shape(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1", ["read"], 1, {"k": "v"})
        data, signature = token.split(".")
        payload = json.loads(base64.b64decode(data.encode()).decode())
        assert payload["user_id"] == "user1"
        assert payload["permissions"] == ["read"]
        assert payload["metadata"] == {"k": "v"}
        assert payload["jti"]
        assert len(signature) == 64
        assert manager.get_statistics()["total_tokens"] == 1

    def test_generate_defaults(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        data = token.split(".")[0]
        payload = json.loads(base64.b64decode(data.encode()).decode())
        assert payload["permissions"] == []
        assert payload["metadata"] == {}

    def test_tokens_are_unique(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        one = manager.generate_token("user")
        two = manager.generate_token("user")
        assert one != two
        assert manager.get_statistics()["total_tokens"] == 2

    def test_token_record_metadata(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1", ["read"], 2)
        token_id = hashlib.sha256(token.encode()).hexdigest()[:16]
        record = manager.tokens[token_id]
        assert record["user_id"] == "user1"
        assert record["permissions"] == ["read"]
        assert record["is_active"] is True
        assert record["token_prefix"].endswith("...")

    def test_save_failure_is_swallowed(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        target = tmp_path / "token_manager.json"
        target.mkdir()
        token = manager.generate_token("user")
        assert manager.validate_token(token)["valid"] is True


class TestValidate:
    def test_valid_token(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1", ["read"], 2, {"k": "v"})
        result = manager.validate_token(token)
        assert result["valid"] is True
        assert result["user_id"] == "user1"
        assert result["permissions"] == ["read"]
        assert result["metadata"] == {"k": "v"}

    @pytest.mark.parametrize("token", ["", "no-dot", "a.b.c"])
    def test_bad_format(self, tmm, tmp_path, token):
        result = _manager(tmm, tmp_path).validate_token(token)
        assert result == {"valid": False, "error": "Invalid token format"}

    def test_bad_signature(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        assert manager.validate_token(token[:-1] + ("0" if token[-1] != "0" else "1"))["error"] == "Invalid signature"

    def test_wrong_secret(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        other = tmm.TokenManager(storage_file=str(tmp_path / "other.json"), secret_key="different")
        assert other.validate_token(token)["error"] == "Invalid signature"

    def test_non_dict_payload_returns_empty(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        payload = json.dumps([1, 2])
        signature = manager._create_signature(payload)
        token = f"{base64.b64encode(payload.encode()).decode()}.{signature}"
        assert manager.validate_token(token) == {}

    def test_revoked_token(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        assert manager.revoke_token(token) is True
        assert manager.validate_token(token)["error"] == "Token revoked"

    def test_deactivated_token_not_in_revoked(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        token_id = hashlib.sha256(token.encode()).hexdigest()[:16]
        manager.tokens[token_id]["is_active"] = False
        assert manager.validate_token(token)["error"] == "Token deactivated"

    def test_expired_token(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1", expires_in_hours=-1)
        assert manager.validate_token(token)["error"] == "Token expired"

    def test_garbage_payload(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        assert manager.validate_token("!!!.###")["valid"] is False

    def test_signed_payload_missing_fields(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        payload = json.dumps({"user_id": "x", "permissions": []})
        signature = manager._create_signature(payload)
        token = f"{base64.b64encode(payload.encode()).decode()}.{signature}"
        result = manager.validate_token(token)
        assert result["valid"] is False
        assert "expires_at" in result["error"]

    def test_prune_runs_on_interval(self, tmm, tmp_path, monkeypatch):
        manager = _manager(tmm, tmp_path)
        calls = []
        monkeypatch.setattr(manager, "cleanup_expired", lambda: calls.append(True))
        manager._last_cleanup = 0.0
        token = manager.generate_token("user1")
        manager.validate_token(token)
        assert calls == [True]
        manager.validate_token(token)
        assert calls == [True]

    def test_prune_failure_is_swallowed(self, tmm, tmp_path, monkeypatch):
        manager = _manager(tmm, tmp_path)
        monkeypatch.setattr(manager, "cleanup_expired", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        manager._last_cleanup = 0.0
        token = manager.generate_token("user1")
        assert manager.validate_token(token)["valid"] is True


class TestRefresh:
    def test_refresh_rotates_token(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1", ["read"], 1)
        refreshed = manager.refresh_token(token, extends_hours=5)
        assert refreshed is not None
        assert refreshed != token
        assert manager.validate_token(refreshed)["valid"] is True
        assert manager.validate_token(token)["error"] == "Token revoked"
        assert manager.get_statistics()["total_tokens"] == 1

    def test_refresh_invalid_token(self, tmm, tmp_path):
        assert _manager(tmm, tmp_path).refresh_token("garbage") is None

    def test_refresh_failure_is_swallowed(self, tmm, tmp_path, monkeypatch):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        original = manager._create_signature
        calls = []

        def flaky(payload):
            calls.append(payload)
            if len(calls) > 1:
                raise RuntimeError("boom")
            return original(payload)

        monkeypatch.setattr(manager, "_create_signature", flaky)
        assert manager.refresh_token(token) is None


class TestRevoke:
    def test_revoke_unknown(self, tmm, tmp_path):
        assert _manager(tmm, tmp_path).revoke_token("unknown") is False

    def test_revoke_all_user_tokens(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        first = manager.generate_token("user1")
        second = manager.generate_token("user1")
        manager.generate_token("user2")
        assert manager.revoke_all_user_tokens("user1") == 2
        assert manager.revoke_all_user_tokens("user1") == 0
        assert manager.validate_token(first)["error"] == "Token revoked"
        assert manager.validate_token(second)["error"] == "Token revoked"

    def test_get_user_tokens(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        manager.generate_token("user1", ["read"])
        manager.generate_token("user2")
        tokens = manager.get_user_tokens("user1")
        assert len(tokens) == 1
        assert tokens[0]["permissions"] == ["read"]
        assert tokens[0]["is_active"] is True
        assert manager.get_user_tokens("nobody") == []


class TestCleanupAndStats:
    def test_cleanup_removes_expired(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        expired = manager.generate_token("user1", expires_in_hours=-1)
        valid = manager.generate_token("user2", expires_in_hours=5)
        expired_id = hashlib.sha256(expired.encode()).hexdigest()[:16]
        manager.revoked_tokens.add(expired_id)
        manager.cleanup_expired()
        assert expired_id not in manager.tokens
        assert expired_id not in manager.revoked_tokens
        assert manager.validate_token(valid)["valid"] is True

    def test_cleanup_skips_bad_expiry(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1")
        token_id = hashlib.sha256(token.encode()).hexdigest()[:16]
        manager.tokens[token_id]["expires_at"] = "not-a-date"
        manager.cleanup_expired()
        assert token_id in manager.tokens

    def test_cleanup_without_expired_does_not_save(self, tmm, tmp_path, monkeypatch):
        manager = _manager(tmm, tmp_path)
        manager.generate_token("user1", expires_in_hours=5)
        saves = []
        monkeypatch.setattr(manager, "_save_data", lambda: saves.append(True))
        manager.cleanup_expired()
        assert saves == []

    def test_statistics(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        first = manager.generate_token("user1")
        manager.generate_token("user1")
        manager.generate_token("user2")
        manager.revoke_token(first)
        stats = manager.get_statistics()
        assert stats["total_tokens"] == 3
        assert stats["active_tokens"] == 2
        assert stats["revoked_tokens"] == 1
        assert stats["unique_users"] == 2

    def test_persistence_roundtrip(self, tmm, tmp_path):
        manager = _manager(tmm, tmp_path)
        token = manager.generate_token("user1", ["read"], 5)
        manager.revoke_token(token)
        reloaded = _manager(tmm, tmp_path)
        assert reloaded.get_statistics()["total_tokens"] == 1
        assert reloaded.validate_token(token)["error"] == "Token revoked"


class TestModuleWrappers:
    def test_wrappers_use_singleton(self, tmm, tmp_path, monkeypatch):
        manager = _manager(tmm, tmp_path)
        monkeypatch.setattr(tmm, "get_token_manager", lambda: manager)
        token = tmm.generate_token("user1", ["read"], 1)
        assert tmm.validate_token(token)["valid"] is True
        refreshed = tmm.refresh_token(token)
        assert refreshed is not None
        assert tmm.revoke_token(refreshed) is True
        assert tmm.get_statistics()["revoked_tokens"] >= 1

    def test_singleton(self, tmm):
        first = tmm.get_token_manager()
        second = tmm.get_token_manager()
        assert first is second
        assert isinstance(first, tmm.TokenManager)
        assert str(first.storage_file).endswith("token_manager.json")
