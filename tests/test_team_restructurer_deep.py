"""Deep tests for orbit/orbit/core/team_restructurer.py (Loop 71)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def mod(tmp_path, monkeypatch):
    import orbit.orbit.core.team_restructurer as tr

    monkeypatch.setattr(tr, "DATA_DIR", tmp_path / "team_restructurer")
    monkeypatch.setattr(tr, "_instance", None)
    return tr


def _restructurer(mod):
    return mod.TeamRestructurer()


class TestPersistence:
    def test_load_missing(self, mod):
        tr = _restructurer(mod)
        assert tr.get_history() == []

    def test_load_valid_list(self, mod):
        mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (mod.DATA_DIR / "restructures.json").write_text(json.dumps([{"id": "r1"}]), encoding="utf-8")
        tr = _restructurer(mod)
        assert tr.get_history()[0]["id"] == "r1"

    def test_load_non_list_payload(self, mod):
        mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (mod.DATA_DIR / "restructures.json").write_text(json.dumps({"bad": True}), encoding="utf-8")
        tr = _restructurer(mod)
        assert tr.get_history() == []

    def test_load_corrupt(self, mod):
        mod.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (mod.DATA_DIR / "restructures.json").write_text("{bad", encoding="utf-8")
        tr = _restructurer(mod)
        assert tr.get_history() == []

    def test_save_failure(self, mod, tmp_path):
        tr = _restructurer(mod)
        blocker = tmp_path / "as_dir"
        blocker.mkdir()
        tr._path = lambda: blocker
        # Writing blocker + ".tmp" works, but replacing it onto the directory fails.
        tr._save()

    def test_save_persists(self, mod):
        tr = _restructurer(mod)
        tr.restructure([{"label": "a"}], load_level="light")
        reloaded = _restructurer(mod)
        assert len(reloaded.get_history()) == 1


class TestAnalyzeLoad:
    def test_boundaries(self, mod):
        tr = _restructurer(mod)
        assert tr.analyze_load(0) == "light"
        assert tr.analyze_load(4) == "light"
        assert tr.analyze_load(5) == "medium"
        assert tr.analyze_load(14) == "medium"
        assert tr.analyze_load(15) == "heavy"


class TestRestructure:
    def test_light_flat(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure([{"label": "a"}, {"label": "b"}])
        assert record["load_level"] == "light"
        assert record["structure"]["type"] == "flat"
        assert record["structure"]["teams"][0]["agents"] == ["a", "b"]
        assert record["agent_count"] == 2

    def test_flat_name_fallback(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure([{"name": "n"}, {}], load_level="light")
        assert record["structure"]["teams"][0]["agents"] == ["n", "?"]

    def test_medium_specialist(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure(
            [
                {"label": "a", "category": "coding", "overall_accuracy": 0.9},
                {"label": "b", "category": "coding", "overall_accuracy": 0.5},
                {"label": "c", "category": "design", "overall_accuracy": 0.7},
            ],
            load_level="medium",
        )
        structure = record["structure"]
        assert structure["type"] == "specialist"
        assert structure["coordinator"] == "a"
        teams = {t["name"]: t["agents"] for t in structure["teams"]}
        assert teams == {"coding": ["a", "b"], "design": ["c"]}

    def test_specialist_defaults_and_name_fallback(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure(
            [
                {"name": "n1"},
                {"label": "l2", "category": "coding", "overall_accuracy": 0.4},
            ],
            load_level="medium",
        )
        structure = record["structure"]
        teams = {t["name"]: t["agents"] for t in structure["teams"]}
        assert teams["general"] == ["n1"]
        assert teams["coding"] == ["l2"]
        assert structure["coordinator"] == "n1"

    def test_empty_medium(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure([], load_level="medium")
        structure = record["structure"]
        assert structure["coordinator"] is None
        assert structure["teams"] == []

    def test_hierarchical(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure(
            [
                {"label": "lead", "category": "coding", "overall_accuracy": 0.8},
                {"label": "dev", "category": "coding", "overall_accuracy": 0.6},
                {"name": "designer", "category": "design"},
            ],
            load_level="heavy",
        )
        structure = record["structure"]
        assert structure["type"] == "hierarchical"
        assert structure["coordinator"] == "lead"
        assert "lead" in structure["description"]
        teams = {t["name"]: t for t in structure["teams"]}
        assert teams["coding"]["lead"] == "lead"
        assert teams["coding"]["members"] == ["lead", "dev"]
        assert teams["design"]["lead"] == "designer"

    def test_cap(self, mod):
        tr = _restructurer(mod)
        tr.MAX_RESTRUCTURES = 2
        for i in range(4):
            tr.restructure([{"label": f"a{i}"}], load_level="light")
        history = tr.get_history()
        assert len(history) == 2
        assert history[-1]["structure"]["teams"][0]["agents"] == ["a3"]

    def test_record_fields(self, mod):
        tr = _restructurer(mod)
        record = tr.restructure([{"label": "a"}], load_level="light")
        assert record["id"].startswith("rst_")
        assert "timestamp" in record


class TestPickBest:
    def test_empty(self, mod):
        tr = _restructurer(mod)
        assert tr._pick_best([]) is None

    def test_sorts_by_accuracy(self, mod):
        tr = _restructurer(mod)
        best = tr._pick_best(
            [
                {"label": "low", "overall_accuracy": 0.2},
                {"name": "high", "overall_accuracy": 0.9},
            ]
        )
        assert best == "high"

    def test_defaults_when_missing(self, mod):
        tr = _restructurer(mod)
        assert tr._pick_best([{}]) == "?"


class TestHistoryAndStats:
    def test_history_limit_coercion(self, mod):
        tr = _restructurer(mod)
        for i in range(3):
            tr.restructure([{"label": f"a{i}"}], load_level="light")
        assert len(tr.get_history(limit="bad")) == 3
        assert len(tr.get_history(limit=None)) == 3
        assert len(tr.get_history(limit=0)) == 1
        assert len(tr.get_history(limit=10**6)) == 3

    def test_current_structure(self, mod):
        tr = _restructurer(mod)
        assert tr.get_current_structure() is None
        record = tr.restructure([{"label": "a"}], load_level="light")
        assert tr.get_current_structure()["id"] == record["id"]

    def test_stats_empty(self, mod):
        tr = _restructurer(mod)
        stats = tr.get_stats()
        assert stats == {"total_restructures": 0, "load_distribution": {}, "current_structure": "none"}

    def test_stats_populated(self, mod):
        tr = _restructurer(mod)
        tr.restructure([{"label": "a"}], load_level="light")
        tr.restructure([{"label": "b"}], load_level="heavy")
        stats = tr.get_stats()
        assert stats["total_restructures"] == 2
        assert stats["load_distribution"] == {"light": 1, "heavy": 1}
        assert stats["current_structure"] == "hierarchical"

    def test_reset(self, mod):
        tr = _restructurer(mod)
        tr.restructure([{"label": "a"}], load_level="light")
        tr.reset()
        assert tr.get_history() == []


class TestSingleton:
    def test_singleton(self, mod):
        first = mod.get_team_restructurer()
        second = mod.get_team_restructurer()
        assert first is second
        assert isinstance(first, mod.TeamRestructurer)
