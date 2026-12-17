import os

import pytest

# Hermetic test environment: the test suite must not depend on the developer's
# .env (real API keys). orbit/orbit/__init__.py loads the repo .env during
# import (pytest collection), so real provider keys would otherwise leak into
# the test environment and make provider-resolution tests depend on the
# developer's machine. Tests that specifically exercise auth (e.g.
# test_api_auth_security.py) set config attributes at runtime via monkeypatch.
# NOTE: these MUST stay at module level (not inside a fixture) so they run
# during conftest import — BEFORE any test module imports orbit, which caches
# config values from os.environ at import time.
os.environ.setdefault("ORBIT_API_KEY", "")
os.environ.setdefault("ORBIT_API_AUTH_ENABLED", "0")
os.environ.setdefault("ORBIT_SKIP_STARTUP", "1")

# --- Dual import-style bootstrap -------------------------------------------
# The suite contains two historically-coexisting import styles:
#   orbit-style:  from orbit.orbit.core.x import ...   (orbit -> <root>/orbit)
#   standard:    from orbit.core.x import ...        (orbit -> <root>/orbit/orbit)
# Python keeps a SINGLE sys.modules["orbit"], so whichever style imports first
# used to win and break the other half of the suite: with the repo root as
# CWD, test_a2a.py (orbit-style, alphabetically first) locked
# orbit.__path__ to <root>/orbit and 304 standard-style files died with
# "ModuleNotFoundError: No module named 'orbit.core'" during collection.
# Fix: import the outer package ONCE here (before any test module), then
# register the inner package root on orbit.__path__ so BOTH styles resolve
# deterministically regardless of import order:
#   orbit.*       -> <root>/orbit/*          (first entry, unchanged)
#   orbit.orbit.* -> <root>/orbit/orbit/*    (first entry)
#   orbit.core.*  -> <root>/orbit/orbit/*    (second entry; first entry has
#                                             no core/ dir, so no ambiguity)
import sys as _sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT)

import orbit as _orbit_pkg  # noqa: E402  (must follow env setdefaults above)

_inner_root = os.path.join(os.path.dirname(_orbit_pkg.__file__), "orbit")
if _inner_root not in _orbit_pkg.__path__:
    _orbit_pkg.__path__.append(_inner_root)
# ---------------------------------------------------------------------------

SENSITIVE_ENV_KEYS = [
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "ANTHROPIC_API_KEY",
    "CEREBRAS_API_KEY",
    "CLOUDFLARE_API_KEY",
    "OPPONENT_API_KEY",
    "OPPONENT_BASE_URL",
    "OPPONENT_MODEL",
    "OPPONENT_OPENAI_KEY",
    "OPPONENT_OPENAI_MODEL",
    "ORBIT_API_KEY",
    "ORBIT_SKIP_STARTUP",
]


@pytest.fixture(autouse=True, scope="session")
def _hermetic_environment():
    """Strip real API keys loaded from .env after collection.

    Runs after pytest collects (imports) all test modules, so any .env values
    loaded at import time are removed before the first test executes. This
    makes provider-resolution tests deterministic regardless of the developer's
    .env. Also normalizes ORBIT_SKIP_STARTUP so collection-time env mutations
    (e.g. module-level `os.environ[...]` in some test files) can never poison
    later tests like test_boot_wiring.py.
    """
    for key in SENSITIVE_ENV_KEYS:
        os.environ.pop(key, None)
    os.environ["ORBIT_API_KEY"] = ""
    os.environ["ORBIT_API_AUTH_ENABLED"] = "0"
    yield
    # process exits - nothing to restore


@pytest.fixture(autouse=True)
def _restore_environment():
    """Restore os.environ after each test so per-test env mutations never leak."""
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)


collect_ignore = [
    "test_all_core.py",
    "test_all_11_fixes.py",
    "test_file_create.py",
    "test_file_simple.py",
    "test_file_debug.py",
    "test_file_nl.py",
]
