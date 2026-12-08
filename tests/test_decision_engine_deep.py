"""Deep tests for orbit/orbit/core/decision_engine.py (Loop 71)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def mod(tmp_path, monkeypatch):
    import orbit.orbit.core.decision_engine as de

    monkeypatch.setattr(de, "DATA_DIR", tmp_path / "decisions")
    monkeypatch.setattr(de, "_instance", None)
    return de


def _engine(mod):
    return mod.DecisionEngine()


def _full_scores(base):
    return {
        "Impact": base,
        "Feasibility": base,
        "Risk": 100 - base,
        "Cost": base,
        "Time": base,
    }


class TestPersistence:
    def test_load_missing(self, mod):
        eng = _engine(mod)
        assert eng.get_history() == []

    def test_load_valid(self, mod):
        mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (mod.DATA_DIR / "decisions.json").write_text(
            json.dumps([{"id": "d1", "category": "personal", "confidence": 10}]), encoding="utf-8"
        )
        eng = _engine(mod)
        assert eng.get_history()[0]["id"] == "d1"

    def test_load_corrupt(self, mod):
        mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (mod.DATA_DIR / "decisions.json").write_text("{bad", encoding="utf-8")
        eng = _engine(mod)
        assert eng.get_history() == []

    def test_save_failure(self, mod, tmp_path):
        eng = _engine(mod)
        eng._path = lambda: tmp_path / "missing_dir" / "decisions.json"
        assert eng._save() is False

    def test_save_persists(self, mod):
        eng = _engine(mod)
        eng.analyze("Q", [{"name": "A", "scores": _full_scores(80)}])
        reloaded = _engine(mod)
        assert len(reloaded.get_history()) == 1


class TestAnalyze:
    def test_default_criteria_and_winner(self, mod):
        eng = _engine(mod)
        result = eng.analyze(
            "Which stack?",
            [
                {"name": "FastAPI", "scores": _full_scores(90), "pros": ["fast"], "cons": []},
                {"name": "Flask", "scores": _full_scores(60)},
            ],
        )
        assert result["winner"] == "FastAPI"
        assert result["winner_score"] > 60
        assert result["confidence"] == 74
        assert len(result["criteria"]) == 5
        assert result["options"][0]["pros"] == ["fast"]
        assert result["options"][0]["cons"] == []

    def test_unknown_personality_falls_back(self, mod):
        eng = _engine(mod)
        result = eng.analyze("Q", [{"name": "A", "scores": _full_scores(80)}], personality="nobody")
        assert result["personality"]["name"] == "Tony Stark"
        assert "Tony Stark" in result["recommendation"]

    def test_custom_criteria(self, mod):
        eng = _engine(mod)
        result = eng.analyze(
            "Q",
            [{"name": "A", "scores": {"Speed": "7"}}],
            criteria=[{"name": "Speed", "weight": 2}],
        )
        assert result["winner_score"] == 14.0
        assert result["confidence"] == 14.0
        assert result["options"][0]["risk"] == "MEDIUM"

    def test_missing_and_invalid_scores(self, mod):
        eng = _engine(mod)
        result = eng.analyze(
            "Q",
            [
                {"name": "A", "scores": {"Impact": "abc"}},
                {"name": "B", "scores": [1, 2, 3]},
            ],
        )
        assert result["confidence"] == 0
        assert result["winner"] is not None

    def test_no_options(self, mod):
        eng = _engine(mod)
        result = eng.analyze("Q", [])
        assert result["winner"] is None
        assert result["winner_score"] == 0
        assert result["confidence"] == 0
        assert result["recommendation"] == "Insufficient data for recommendation."

    def test_risk_levels(self, mod):
        eng = _engine(mod)
        result = eng.analyze(
            "Q",
            [
                {"name": "High", "scores": {"Risk": "80"}},
                {"name": "Medium", "scores": {"Risk": "50"}},
                {"name": "Low", "scores": {"Risk": "10"}},
            ],
        )
        risks = {o["name"]: o["risk"] for o in result["options"]}
        assert risks == {"High": "HIGH", "Medium": "MEDIUM", "Low": "LOW"}

    def test_unknown_option_name(self, mod):
        eng = _engine(mod)
        result = eng.analyze("Q", [{"scores": _full_scores(50)}])
        assert result["winner"] == "Unknown"

    def test_history_is_reversed(self, mod):
        eng = _engine(mod)
        first = eng.analyze("first", [{"name": "A", "scores": _full_scores(50)}])
        second = eng.analyze("second", [{"name": "B", "scores": _full_scores(60)}])
        history = eng.get_history()
        assert history[0]["id"] == second["id"]
        assert history[1]["id"] == first["id"]
        assert len(eng.get_history(limit=1)) == 1


class TestRiskAndRecommendation:
    def test_assess_risk_boundaries(self, mod):
        eng = _engine(mod)
        assert eng._assess_risk({"scores": {"Risk": 70}}, []) == "HIGH"
        assert eng._assess_risk({"scores": {"Risk": 69}}, []) == "MEDIUM"
        assert eng._assess_risk({"scores": {"Risk": 40}}, []) == "MEDIUM"
        assert eng._assess_risk({"scores": {"Risk": 39}}, []) == "LOW"

    def test_assess_risk_invalid_defaults_to_medium(self, mod):
        eng = _engine(mod)
        assert eng._assess_risk({"scores": {"Risk": "abc"}}, []) == "MEDIUM"
        assert eng._assess_risk({}, []) == "MEDIUM"

    def test_recommendation_without_prefix(self, mod):
        eng = _engine(mod)
        text = eng._generate_recommendation(
            "Q", {"name": "A", "weighted_total": 55.5, "risk": "LOW"}, {"name": "X"}
        )
        assert text.startswith("Consider this:")
        assert "55.5" in text


class TestLookup:
    def test_get_decision(self, mod):
        eng = _engine(mod)
        decision = eng.analyze("Q", [{"name": "A", "scores": _full_scores(80)}])
        assert eng.get_decision(decision["id"])["id"] == decision["id"]
        assert eng.get_decision("nope") is None

    def test_stats_empty(self, mod):
        eng = _engine(mod)
        assert eng.get_stats() == {"total": 0, "categories": {}, "avg_confidence": 0}

    def test_stats_populated(self, mod):
        eng = _engine(mod)
        eng.analyze("Q1", [{"name": "A", "scores": _full_scores(80)}], category="technical")
        eng.analyze("Q2", [{"name": "B", "scores": _full_scores(40)}], category="technical")
        eng.analyze("Q3", [{"name": "C", "scores": _full_scores(60)}], category="personal")
        stats = eng.get_stats()
        assert stats["total"] == 3
        assert stats["categories"] == {"technical": 2, "personal": 1}
        assert stats["avg_confidence"] > 0

    def test_stats_category_default(self, mod):
        eng = _engine(mod)
        eng._decisions.append({"id": "x", "confidence": 10})
        stats = eng.get_stats()
        assert stats["categories"] == {"other": 1}


class TestSingleton:
    def test_singleton(self, mod):
        first = mod.get_decision_engine()
        second = mod.get_decision_engine()
        assert first is second
        assert isinstance(first, mod.DecisionEngine)
