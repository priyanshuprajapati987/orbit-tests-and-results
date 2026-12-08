"""Deep tests for orbit/orbit/core/reality_anchor.py (Loop 71)."""

from __future__ import annotations

import json
import os

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def ram(tmp_path, monkeypatch):
    import orbit.orbit.core.reality_anchor as ra

    monkeypatch.setattr(ra, "_anchor", None)
    return ra


def _anchor(ram, tmp_path, name="ra.json"):
    return ram.RealityAnchor(store_path=str(tmp_path / name))


class TestPersistence:
    def test_load_missing(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        assert anchor.scan_text("hello")["findings"] == []

    def test_load_valid(self, ram, tmp_path):
        path = tmp_path / "ra.json"
        path.write_text(json.dumps([{"text": "I love rust", "keywords": ["love", "rust"]}]), encoding="utf-8")
        anchor = ram.RealityAnchor(store_path=str(path))
        result = anchor.scan_text("i will not love rust")
        assert any(f["type"] == "stance_contradiction" for f in result["findings"])

    def test_load_corrupt(self, ram, tmp_path):
        path = tmp_path / "ra.json"
        path.write_text("{bad", encoding="utf-8")
        anchor = ram.RealityAnchor(store_path=str(path))
        assert anchor._stances == []

    def test_save_failure_is_swallowed(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        anchor._path = str(tmp_path)  # a directory: os.replace onto it fails
        anchor.record_stance("I believe testing matters")
        assert len(anchor._stances) == 1

    def test_save_without_dirname(self, ram, monkeypatch):
        anchor = ram.RealityAnchor(store_path=os.path.join(os.getcwd(), "unused.json"))
        anchor._path = "ra_no_dir.json"
        anchor._save()  # os.makedirs("") raises, must be swallowed


class TestRecordStance:
    def test_rejects_invalid(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        assert anchor.record_stance(123) is None
        assert anchor.record_stance("   ") is None
        assert anchor.record_stance("just a plain statement") is None

    def test_records_matching(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        stance = anchor.record_stance("I believe rust is great")
        assert stance["text"] == "I believe rust is great"
        assert "rust" in stance["keywords"]
        assert "recorded_at" in stance
        assert len(anchor._stances) == 1

    def test_deduplicates_by_keywords(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        anchor.record_stance("I believe rust is great")
        anchor.record_stance("I believe great rust")
        assert len(anchor._stances) == 1


class TestScanText:
    def test_invalid_input(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        assert anchor.scan_text(None) == {"findings": [], "safe": True}
        assert anchor.scan_text(123) == {"findings": [], "safe": True}
        assert anchor.scan_text("") == {"findings": [], "safe": True}

    def test_clean_text(self, ram, tmp_path, monkeypatch):
        monkeypatch.setattr(ram, "get_redactor", lambda: type("R", (), {"redact": lambda self, t: t})())
        anchor = _anchor(ram, tmp_path)
        result = anchor.scan_text("everything is fine")
        assert result == {"findings": [], "safe": True}

    def test_secret_long_preview(self, ram, tmp_path, monkeypatch):
        class FakeRedactor:
            def redact(self, text):
                return "X" * 170

        monkeypatch.setattr(ram, "get_redactor", lambda: FakeRedactor())
        anchor = _anchor(ram, tmp_path)
        finding = anchor.scan_text("my key")["findings"][0]
        assert finding["type"] == "secret"
        assert finding["severity"] == "high"
        assert finding["preview"].endswith("...")

    def test_secret_short_preview(self, ram, tmp_path, monkeypatch):
        class FakeRedactor:
            def redact(self, text):
                return "REDACTED"

        monkeypatch.setattr(ram, "get_redactor", lambda: FakeRedactor())
        anchor = _anchor(ram, tmp_path)
        finding = anchor.scan_text("my key")["findings"][0]
        assert finding["preview"] == "REDACTED"

    def test_redactor_exception_is_safe(self, ram, tmp_path, monkeypatch):
        def boom():
            raise RuntimeError("no redactor")

        monkeypatch.setattr(ram, "get_redactor", boom)
        anchor = _anchor(ram, tmp_path)
        result = anchor.scan_text("plain text")
        assert result["safe"] is True

    def _patch_goals(self, monkeypatch, goals, raises=None):
        class FakeDrift:
            def report(self):
                if raises:
                    raise raises
                return {"goals": goals}

        monkeypatch.setattr(
            "orbit.orbit.core.goal_drift.get_goal_drift", lambda: FakeDrift(), raising=False
        )

    def test_goal_contradiction(self, ram, tmp_path, monkeypatch):
        self._patch_goals(monkeypatch, [{"goal": "learn rust"}])
        anchor = _anchor(ram, tmp_path)
        findings = anchor.scan_text("i will not learn rust")["findings"]
        assert any(f["type"] == "goal_contradiction" for f in findings)

    def test_goal_without_negation(self, ram, tmp_path, monkeypatch):
        self._patch_goals(monkeypatch, [{"goal": "learn rust"}])
        anchor = _anchor(ram, tmp_path)
        assert anchor.scan_text("i will learn rust")["safe"] is True

    def test_goal_with_short_words_only(self, ram, tmp_path, monkeypatch):
        self._patch_goals(monkeypatch, [{"goal": "ai"}])
        anchor = _anchor(ram, tmp_path)
        assert anchor.scan_text("i will not ai")["safe"] is True

    def test_goal_no_keyword_overlap(self, ram, tmp_path, monkeypatch):
        self._patch_goals(monkeypatch, [{"goal": "fitness"}])
        anchor = _anchor(ram, tmp_path)
        assert anchor.scan_text("i will not learn rust")["safe"] is True

    def test_goal_check_exception(self, ram, tmp_path, monkeypatch):
        self._patch_goals(monkeypatch, [], raises=RuntimeError("drift down"))
        anchor = _anchor(ram, tmp_path)
        assert anchor.scan_text("i will not learn rust")["safe"] is True

    def test_stance_contradiction(self, ram, tmp_path, monkeypatch):
        monkeypatch.setattr(ram, "get_redactor", lambda: type("R", (), {"redact": lambda self, t: t})())
        anchor = _anchor(ram, tmp_path)
        anchor.record_stance("I believe rust is great")
        findings = anchor.scan_text("i will not do rust")["findings"]
        assert any(f["type"] == "stance_contradiction" for f in findings)

    def test_stance_without_keywords_skipped(self, ram, tmp_path, monkeypatch):
        monkeypatch.setattr(ram, "get_redactor", lambda: type("R", (), {"redact": lambda self, t: t})())
        anchor = _anchor(ram, tmp_path)
        anchor._stances.append({"text": "broken", "keywords": []})
        assert anchor.scan_text("i will not do rust")["safe"] is True


class TestHelpers:
    def test_keywords(self, ram):
        assert ram._keywords("Hello world AI x1") == ["hello", "world"]
        assert ram._keywords(None) == []
        assert ram._keywords("ab cd", min_len=2) == ["ab", "cd"]

    def test_reset(self, ram, tmp_path):
        anchor = _anchor(ram, tmp_path)
        anchor.record_stance("I prefer tea")
        anchor.reset()
        assert anchor._stances == []

    def test_singleton(self, ram, monkeypatch):
        sentinel = object()
        monkeypatch.setattr(ram, "RealityAnchor", lambda: sentinel)
        assert ram.get_reality_anchor() is sentinel
        assert ram.get_reality_anchor() is sentinel
