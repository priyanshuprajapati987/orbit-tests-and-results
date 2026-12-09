"""Deep tests for orbit/orbit/core/goal_drift.py (Loop 73)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def gdm(tmp_path, monkeypatch):
    import orbit.orbit.core.goal_drift as mod

    monkeypatch.setattr(mod, "orbit_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mod, "_detector", None)
    return mod


def _detector(gdm, tmp_path, name="goal_drift.json"):
    return gdm.GoalDriftDetector(store_path=str(tmp_path / name))


class TestKeywords:
    def test_filters_short_and_stopwords(self, gdm):
        assert gdm._keywords("I want to learn Rust and build a parser") == ["rust", "parser"]

    def test_dedupes_preserving_order(self, gdm):
        assert gdm._keywords("rust python rust") == ["rust", "python"]

    def test_handles_punctuation_and_empty(self, gdm):
        assert gdm._keywords("C++ & Rust!!!") == ["rust"]
        assert gdm._keywords("") == []
        assert gdm._keywords(None) == []

    def test_keeps_numbers_above_three(self, gdm):
        assert gdm._keywords("1000 days") == ["1000", "days"]


class TestPersistence:
    def test_missing_file(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        assert detector.report()["total_goals"] == 0

    def test_uses_orbit_data_dir_by_default(self, gdm, tmp_path):
        detector = gdm.GoalDriftDetector()
        assert detector._path == str(tmp_path / "goal_drift.json")

    def test_roundtrip(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        detector.record_activity("reading rust book")
        reloaded = _detector(gdm, tmp_path)
        report = reloaded.report()
        assert report["total_goals"] == 1
        assert report["goals"][0]["status"] == "on_track"

    def test_corrupt_file_is_ignored(self, gdm, tmp_path):
        (tmp_path / "goal_drift.json").write_text("{bad", encoding="utf-8")
        detector = _detector(gdm, tmp_path)
        assert detector.report()["total_goals"] == 0

    def test_save_failure_is_swallowed(self, gdm, tmp_path):
        target = tmp_path / "not_a_file"
        target.mkdir()
        detector = gdm.GoalDriftDetector(store_path=str(target))
        detector.set_goal("learn rust")
        assert detector.report()["total_goals"] == 1


class TestSetGoal:
    def test_basic(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        entry = detector.set_goal("  learn rust  ")
        assert entry["goal"] == "learn rust"
        assert entry["keywords"] == ["rust"]
        assert entry["matched_activity"] == 0.0
        assert entry["stated_at"]

    @pytest.mark.parametrize("goal", ["", "   ", None])
    def test_empty_goal_raises(self, gdm, tmp_path, goal):
        with pytest.raises(ValueError, match="non-empty"):
            _detector(gdm, tmp_path).set_goal(goal)

    def test_goal_truncated_to_200(self, gdm, tmp_path):
        entry = _detector(gdm, tmp_path).set_goal("rust " * 100)
        assert len(entry["goal"]) == 200

    def test_same_keywords_replace_previous(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        detector.set_goal("rust learning")
        report = detector.report()
        assert report["total_goals"] == 1
        assert report["goals"][0]["goal"] == "rust learning"

    def test_goal_cap(self, gdm, tmp_path, monkeypatch):
        detector = _detector(gdm, tmp_path)
        monkeypatch.setattr(type(detector), "MAX_GOALS", 2)
        for topic in ("rust", "python", "golang"):
            detector.set_goal(topic)
        assert detector.report()["total_goals"] == 2
        assert {g["goal"] for g in detector.report()["goals"]} == {"python", "golang"}

    def test_persisted_to_disk(self, gdm, tmp_path):
        _detector(gdm, tmp_path).set_goal("learn rust")
        raw = json.loads((tmp_path / "goal_drift.json").read_text(encoding="utf-8"))
        assert raw["goals"][0]["goal"] == "learn rust"


class TestRecordActivity:
    def test_empty_topic_returns_zero(self, gdm, tmp_path):
        assert _detector(gdm, tmp_path).record_activity("") == 0.0

    @pytest.mark.parametrize("weight", ["abc", None, float("nan"), float("inf"), float("-inf")])
    def test_invalid_weight_returns_zero(self, gdm, tmp_path, weight):
        assert _detector(gdm, tmp_path).record_activity("rust", weight) == 0.0

    def test_weight_clamped(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        assert detector.record_activity("rust", 500) == 100.0
        assert detector.record_activity("rust", -5) == 0.0
        assert detector.report()["goals"][0]["matched_activity"] == 100.0

    def test_topic_truncated_and_accumulated(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        detector.record_activity("rust " * 100, 2)
        detector.record_activity("rust " * 100, 3)
        assert detector.report()["total_activity"] == 5.0

    def test_non_matching_activity(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        assert detector.record_activity("cooking pasta") == 0.0
        assert detector.report()["goals"][0]["status"] == "drifting"

    def test_activity_key_cap_evicts_lowest(self, gdm, tmp_path, monkeypatch):
        detector = _detector(gdm, tmp_path)
        monkeypatch.setattr(type(detector), "MAX_ACTIVITY_KEYS", 2)
        detector.record_activity("alpha", 1)
        detector.record_activity("beta", 5)
        detector.record_activity("gamma", 3)
        assert set(detector._activity) == {"beta", "gamma"}


class TestReport:
    def test_drifting_note(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        report = detector.report()
        item = report["goals"][0]
        assert item["status"] == "drifting"
        assert "spent 0 time" in item["note"]
        assert "today" in item["note"]
        assert report["drifting"] == 1
        assert report["generated_at"]

    def test_on_track_note(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        detector.record_activity("reading rust", 4.5)
        item = detector.report()["goals"][0]
        assert item["status"] == "on_track"
        assert "4 units of effort" in item["note"]
        assert item["matched_activity"] == 4.5

    def test_old_goal_note_uses_days(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        old = (datetime.now(UTC) - timedelta(days=5)).isoformat()
        detector._goals[0]["stated_at"] = old
        assert "5d ago" in detector.report()["goals"][0]["note"]

    def test_report_is_a_copy(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        report = detector.report()
        report["goals"][0]["goal"] = "mutated"
        assert detector._goals[0]["goal"] == "learn rust"


class TestAgo:
    @pytest.mark.parametrize("value", [None, "", "not-a-date", 123])
    def test_fallbacks(self, gdm, value):
        assert gdm._ago(value) == "earlier"

    def test_today(self, gdm):
        assert gdm._ago(datetime.now(UTC).isoformat()) == "today"

    def test_days(self, gdm):
        then = datetime.now(UTC) - timedelta(days=3)
        assert gdm._ago(then.isoformat()) == "3d ago"

    def test_future_is_clamped_to_today(self, gdm):
        then = datetime.now(UTC) + timedelta(days=2)
        assert gdm._ago(then.isoformat()) == "today"


class TestResetAndSingleton:
    def test_reset(self, gdm, tmp_path):
        detector = _detector(gdm, tmp_path)
        detector.set_goal("learn rust")
        detector.record_activity("rust")
        detector.reset()
        report = detector.report()
        assert report["total_goals"] == 0
        assert report["total_activity"] == 0.0

    def test_singleton(self, gdm):
        first = gdm.get_goal_drift()
        second = gdm.get_goal_drift()
        assert first is second
        assert isinstance(first, gdm.GoalDriftDetector)
