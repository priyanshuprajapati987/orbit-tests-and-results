"""Deep tests for orbit/orbit/core/api_validator.py (Loop 72)."""

from __future__ import annotations

import json
import urllib.error

import pytest

pytestmark = pytest.mark.unit

_ENV_KEYS = [
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
]


class Resp:
    def __init__(self, status=200, body=b"{}"):
        self.status = status
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


@pytest.fixture()
def av(tmp_path, monkeypatch):
    import orbit.orbit.core.api_validator as mod

    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(mod, "DATA_DIR", tmp_path / "providers")
    monkeypatch.setattr(mod, "_instance", None)
    return mod


def _validator(av):
    return av.APIValidator()


def _urlopen(monkeypatch, behaviour):
    calls = []

    def fake(req, timeout=None, *a, **k):
        calls.append(req)
        return behaviour(req, timeout)

    monkeypatch.setattr("urllib.request.urlopen", fake)
    return calls


class TestValidateAll:
    def test_no_keys_all_offline_or_missing(self, av, monkeypatch):
        _urlopen(monkeypatch, lambda req, timeout: (_ for _ in ()).throw(OSError("no route")))
        result = _validator(av).validate_all()
        assert result["total"] == 5
        assert result["online"] == 0
        assert result["offline"] == 5
        assert result["cached"] is False
        assert av.TITLE in result["report"]
        statuses = {p["name"]: p["status"] for p in result["providers"]}
        assert statuses["OpenRouter"] == "missing_key"
        assert statuses["Gemini"] == "missing_key"
        assert statuses["Groq"] == "missing_key"
        assert statuses["Cloudflare Workers AI"] == "missing_key"
        assert statuses["Ollama (Local)"] == "offline"

    def test_cloudflare_missing_token(self, av):
        result = _validator(av)._validate_cloudflare()
        assert result["status"] == "missing_key"
        assert result["error"] == "CLOUDFLARE_API_TOKEN not set"

    def test_cloudflare_missing_account(self, av, monkeypatch):
        monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "tok")
        result = _validator(av)._validate_cloudflare()
        assert result["status"] == "missing_key"
        assert result["error"] == "CLOUDFLARE_ACCOUNT_ID not set"

    def test_cache_returns_previous_results(self, av):
        validator = _validator(av)
        validator._results = {"sentinel": True}
        validator._last_check_ts = 10**12
        assert validator.validate_all() == {"sentinel": True}

    def test_force_bypasses_cache(self, av, monkeypatch):
        _urlopen(monkeypatch, lambda req, timeout: (_ for _ in ()).throw(OSError("down")))
        validator = _validator(av)
        validator._results = {"sentinel": True}
        validator._last_check_ts = 10**12
        result = validator.validate_all(force=True)
        assert result["total"] == 5
        assert "sentinel" not in result

    def test_all_providers_online(self, av, monkeypatch):
        for key in _ENV_KEYS:
            monkeypatch.setenv(key, "value")
        _urlopen(monkeypatch, lambda req, timeout: Resp(200, b'{"models": []}'))
        result = _validator(av).validate_all()
        assert result["online"] == 5
        assert result["offline"] == 0
        assert all(p["status"] == "online" for p in result["providers"])


_PROVIDERS = [
    ("_validate_openrouter", "OpenRouter", {"OPENROUTER_API_KEY": "key"}),
    ("_validate_gemini", "Gemini", {"GEMINI_API_KEY": "key"}),
    ("_validate_groq", "Groq", {"GROQ_API_KEY": "key"}),
    ("_validate_cloudflare", "Cloudflare Workers AI", {"CLOUDFLARE_API_TOKEN": "tok", "CLOUDFLARE_ACCOUNT_ID": "acct"}),
]


class TestProviders:
    @pytest.mark.parametrize("method,name,env", _PROVIDERS)
    def test_online(self, av, monkeypatch, method, name, env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        _urlopen(monkeypatch, lambda req, timeout: Resp(200))
        result = getattr(_validator(av), method)()
        assert result["name"] == name
        assert result["key_present"] is True
        assert result["status"] == "online"
        assert result["latency_ms"] >= 0

    @pytest.mark.parametrize("method,name,env", _PROVIDERS)
    def test_non_200_is_error(self, av, monkeypatch, method, name, env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        _urlopen(monkeypatch, lambda req, timeout: Resp(500))
        result = getattr(_validator(av), method)()
        assert result["status"] == "error"
        assert result["error"] == "HTTP 500"

    @pytest.mark.parametrize("method,name,env", _PROVIDERS)
    def test_http_error_is_error(self, av, monkeypatch, method, name, env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)

        def raise_http(req, timeout):
            raise urllib.error.HTTPError("url", 401, "unauthorized", {}, None)

        _urlopen(monkeypatch, raise_http)
        result = getattr(_validator(av), method)()
        assert result["status"] == "error"
        assert result["error"] == "HTTP 401"

    @pytest.mark.parametrize("method,name,env", _PROVIDERS)
    def test_generic_exception_is_offline(self, av, monkeypatch, method, name, env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)

        def boom(req, timeout):
            raise ConnectionError("x" * 200)

        _urlopen(monkeypatch, boom)
        result = getattr(_validator(av), method)()
        assert result["status"] == "offline"
        assert len(result["error"]) == 100

    @pytest.mark.parametrize("method,name,env", _PROVIDERS)
    def test_missing_key(self, av, method, name, env):
        result = getattr(_validator(av), method)()
        assert result["status"] == "missing_key"
        assert result["key_present"] is False
        assert result["latency_ms"] == 0


class TestOllama:
    def test_online_with_models(self, av, monkeypatch):
        body = json.dumps({"models": [{"name": "llama3"}, {"name": "qwen"}]}).encode()
        _urlopen(monkeypatch, lambda req, timeout: Resp(200, body))
        result = _validator(av)._validate_ollama()
        assert result["status"] == "online"
        assert result["models"] == ["llama3", "qwen"]
        assert result["key_present"] is True

    def test_non_200(self, av, monkeypatch):
        _urlopen(monkeypatch, lambda req, timeout: Resp(503))
        result = _validator(av)._validate_ollama()
        assert result["status"] == "offline"
        assert result["error"] == "HTTP 503"

    def test_exception(self, av, monkeypatch):
        _urlopen(monkeypatch, lambda req, timeout: (_ for _ in ()).throw(OSError("refused")))
        result = _validator(av)._validate_ollama()
        assert result["status"] == "offline"
        assert "refused" in result["error"]


class TestStatusAndSave:
    def test_get_status_runs_validation_when_empty(self, av, monkeypatch):
        _urlopen(monkeypatch, lambda req, timeout: (_ for _ in ()).throw(OSError("down")))
        result = _validator(av).get_status()
        assert result["total"] == 5

    def test_get_status_returns_existing(self, av):
        validator = _validator(av)
        validator._results = {"cached": True}
        assert validator.get_status() == {"cached": True}

    def test_save_success(self, av, monkeypatch):
        _urlopen(monkeypatch, lambda req, timeout: (_ for _ in ()).throw(OSError("down")))
        validator = _validator(av)
        validator.validate_all()
        saved = json.loads((av.DATA_DIR / "provider_status.json").read_text(encoding="utf-8"))
        assert saved["total"] == 5

    def test_save_failure(self, av, tmp_path):
        validator = _validator(av)
        blocker = tmp_path / "blocker"
        blocker.write_text("x", encoding="utf-8")
        av.DATA_DIR = blocker
        validator._results = {"x": 1}
        assert validator._save() is False


class TestSingletons:
    def test_singleton(self, av):
        first = av.get_api_validator()
        second = av.get_api_validator()
        assert first is second
        assert isinstance(first, av.APIValidator)

    def test_validate_providers_wrapper(self, av, monkeypatch):
        fake = type("V", (), {"validate_all": lambda self: {"wrapped": True}})()
        monkeypatch.setattr(av, "get_api_validator", lambda: fake)
        assert av.validate_providers() == {"wrapped": True}
