"""Deep tests for orbit/orbit/core/temporal_reasoner.py (Loop 73)."""

from __future__ import annotations

import json
import time

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def trm(tmp_path, monkeypatch):
    import orbit.orbit.core.temporal_reasoner as mod

    monkeypatch.setattr(mod, "orbit_data_dir", lambda: tmp_path)
    monkeypatch.setattr(mod, "_temporal", None)
    return mod


def _reasoner(trm, tmp_path, name="temporal.json"):
    return trm.TemporalReasoner(storage_file=str(tmp_path / name))


class TestDataclasses:
    def test_event_defaults(self, trm):
        event = trm.TemporalEvent(event_type="deploy")
        assert event.timestamp <= time.time()
        assert event.attributes == {}
        assert event.duration_ms == 0.0
        assert event.sequence_id == ""

    def test_pattern_defaults(self, trm):
        pattern = trm.TemporalPattern(sequence=["a", "b"])
        assert pattern.frequency == 1
        assert pattern.confidence == 0.5

    def test_trend_defaults(self, trm):
        trend = trm.TimeTrend(event_type="deploy")
        assert trend.peak_hour == -1
        assert trend.total_count == 0
        assert trend.trend_direction == "stable"


class TestPersistence:
    def test_missing_file(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        assert reasoner.get_stats()["total_events"] == 0

    def test_default_path_uses_orbit_data_dir(self, trm, tmp_path):
        reasoner = trm.TemporalReasoner()
        assert reasoner._storage_file == tmp_path / "smart_memory" / "temporal.json"

    def test_save_creates_parent(self, trm, tmp_path):
        reasoner = trm.TemporalReasoner(storage_file=str(tmp_path / "deep" / "dir" / "temporal.json"))
        reasoner.record_event("deploy")
        assert (tmp_path / "deep" / "dir" / "temporal.json").exists()

    def test_roundtrip(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner.record_event("start", {"host": "prod"})
        reasoner.record_event("deploy")
        reloaded = _reasoner(trm, tmp_path)
        stats = reloaded.get_stats()
        assert stats["total_events"] == 2
        assert stats["events_stored"] == 2
        assert reloaded.get_trend("start")["total_count"] == 1

    def test_load_corrupt_is_swallowed(self, trm, tmp_path):
        (tmp_path / "temporal.json").write_text("{bad", encoding="utf-8")
        assert _reasoner(trm, tmp_path).get_stats()["total_events"] == 0

    def test_load_with_patterns_and_trends(self, trm, tmp_path):
        payload = {
            "events": [{"event_type": "a", "timestamp": 1.0}],
            "patterns": [{"sequence": ["a", "b"], "frequency": 3}],
            "trends": {"a": {"event_type": "a", "total_count": 5, "peak_hour": 4}},
            "total_events": 9,
        }
        (tmp_path / "temporal.json").write_text(json.dumps(payload), encoding="utf-8")
        reasoner = _reasoner(trm, tmp_path)
        assert reasoner.get_stats()["total_events"] == 9
        assert reasoner.detect_pattern(["a", "b"])["frequency"] == 3
        assert reasoner.get_trend("a")["total_count"] == 5
        assert reasoner.get_stats()["sequence_length"] == 1

    def test_save_failure_is_swallowed(self, trm, tmp_path):
        target = tmp_path / "as_dir"
        target.mkdir()
        reasoner = trm.TemporalReasoner(storage_file=str(target))
        reasoner.record_event("deploy")
        assert reasoner.get_stats()["total_events"] == 1


class TestRecordEvent:
    def test_fields_and_sequence_id(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        event = reasoner.record_event("deploy", {"version": "1"}, 12.5)
        assert event.event_type == "deploy"
        assert event.attributes == {"version": "1"}
        assert event.duration_ms == 12.5
        assert event.sequence_id == "seq_1"
        assert reasoner.record_event("x").sequence_id == "seq_2"

    def test_trend_updates(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        for _ in range(3):
            reasoner.record_event("deploy")
        trend = reasoner._trends["deploy"]
        assert trend.total_count == 3
        assert sum(trend.hourly_counts.values()) == 3
        assert trend.peak_hour in trend.hourly_counts

    def test_sequence_buffer_capped(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        for i in range(20):
            reasoner.record_event(f"e{i}")
        assert len(reasoner._sequence_buffer) == reasoner.SEQUENCE_WINDOW
        assert reasoner._sequence_buffer[-1] == "e19"

    def test_trend_key_cap(self, trm, tmp_path, monkeypatch):
        reasoner = _reasoner(trm, tmp_path)
        monkeypatch.setattr(type(reasoner), "MAX_TRENDS", 2)
        reasoner.record_event("a")
        reasoner.record_event("a")
        reasoner.record_event("b")
        reasoner.record_event("c")
        assert set(reasoner._trends) == {"a", "c"}
        assert reasoner._trends["a"].total_count == 2

    def test_trend_cap_with_only_updated_key(self, trm, tmp_path, monkeypatch):
        reasoner = _reasoner(trm, tmp_path)
        reasoner._trends["only"] = trm.TimeTrend(event_type="only", total_count=1)
        monkeypatch.setattr(type(reasoner), "MAX_TRENDS", 0)
        reasoner.record_event("only")
        assert "only" in reasoner._trends


class TestPatterns:
    def test_no_patterns_below_three_events(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner.record_event("a")
        reasoner.record_event("b")
        assert reasoner._patterns == []

    def test_no_new_patterns_below_six_events(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        for name in ("a", "b", "c", "d", "e"):
            reasoner.record_event(name)
        assert reasoner._patterns == []

    def test_patterns_created_and_incremented(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        sequence = ["start", "deploy", "verify", "done", "start", "deploy"]
        for name in sequence:
            reasoner.record_event(name)
        found = reasoner.detect_pattern(["start", "deploy"])
        assert found is not None
        assert found["frequency"] >= 1
        assert found["pattern"] == ["start", "deploy"]

    def test_detect_unknown_pattern(self, trm, tmp_path):
        assert _reasoner(trm, tmp_path).detect_pattern(["nope"]) is None

    def test_prune_old_low_frequency_patterns(self, trm, tmp_path, monkeypatch):
        reasoner = _reasoner(trm, tmp_path)
        old = trm.TemporalPattern(sequence=["old", "pair"], frequency=1, last_seen=time.time() - 90000)
        recent = trm.TemporalPattern(sequence=["new", "pair"], frequency=1, last_seen=time.time())
        reasoner._patterns = [old, recent]
        monkeypatch.setattr(reasoner, "_sequence_buffer", ["a", "b", "c", "d", "e", "f"])
        reasoner._detect_patterns()
        sequences = [p.sequence for p in reasoner._patterns]
        assert ["new", "pair"] in sequences
        assert ["old", "pair"] not in sequences

    def test_pattern_cap_keeps_highest_frequency(self, trm, tmp_path, monkeypatch):
        reasoner = _reasoner(trm, tmp_path)
        monkeypatch.setattr(type(reasoner), "MAX_PATTERNS", 2)
        reasoner._patterns = [
            trm.TemporalPattern(sequence=["low"], frequency=1, last_seen=time.time() - 90000),
            trm.TemporalPattern(sequence=["mid"], frequency=3, last_seen=time.time()),
            trm.TemporalPattern(sequence=["high"], frequency=5, last_seen=time.time()),
        ]
        monkeypatch.setattr(reasoner, "_sequence_buffer", ["a", "b", "c", "d", "e", "f"])
        reasoner._detect_patterns()
        assert {tuple(p.sequence) for p in reasoner._patterns} >= {("mid",), ("high",)}
        assert len(reasoner._patterns) <= 2


class TestPredict:
    def test_uses_sequence_buffer_by_default(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner._patterns = [trm.TemporalPattern(sequence=["a", "b", "c"], frequency=2)]
        reasoner._sequence_buffer = ["a", "b"]
        predictions = reasoner.predict_next()
        assert [p["next_event"] for p in predictions] == ["c"]

    def test_prefix_match_and_limit(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner._patterns = [
            trm.TemporalPattern(sequence=["a", "b", f"n{i}"], frequency=i + 1, confidence=0.5) for i in range(8)
        ]
        reasoner._sequence_buffer = ["a", "b"]
        predictions = reasoner.predict_next(["a", "b"])
        assert len(predictions) == 5
        assert [p["next_event"] for p in predictions] == ["n7", "n6", "n5", "n4", "n3"]

    def test_no_prediction_when_pattern_too_short(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner._patterns = [trm.TemporalPattern(sequence=["a"], frequency=5)]
        assert reasoner.predict_next(["a"]) == []


class TestTrend:
    def test_unknown_event(self, trm, tmp_path):
        assert _reasoner(trm, tmp_path).get_trend("nope") == {
            "event_type": "nope",
            "total_count": 0,
            "trend_direction": "unknown",
        }

    def test_stable_when_uniform(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner._trends["x"] = trm.TimeTrend(event_type="x", hourly_counts={h: 2 for h in range(24)}, total_count=48)
        trend = reasoner.get_trend("x", hours=24)
        assert trend["trend_direction"] == "stable"
        assert trend["total_count"] == 48

    def test_increasing(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        recent_hour = int(time.time() // 3600) % 24
        counts = {}
        for offset in range(24):
            hour = (recent_hour - offset) % 24
            counts[hour] = 10 if offset < 4 else 0
        reasoner._trends["x"] = trm.TimeTrend(event_type="x", hourly_counts=counts, total_count=40)
        assert reasoner.get_trend("x", hours=24)["trend_direction"] == "increasing"

    def test_decreasing(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        recent_hour = int(time.time() // 3600) % 24
        counts = {}
        for offset in range(24):
            hour = (recent_hour - offset) % 24
            counts[hour] = 10 if offset >= 20 else 0
        reasoner._trends["x"] = trm.TimeTrend(event_type="x", hourly_counts=counts, total_count=40)
        assert reasoner.get_trend("x", hours=24)["trend_direction"] == "decreasing"


class TestContextAndStats:
    def test_empty_context(self, trm, tmp_path):
        assert _reasoner(trm, tmp_path).get_sequence_context() == ""

    def test_context_with_sequence_and_patterns(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        for name in ("start", "deploy", "verify", "done", "start", "deploy"):
            reasoner.record_event(name)
        context = reasoner.get_sequence_context("what next?")
        assert context.startswith("Recent event sequence:")
        assert "Detected patterns:" in context
        assert "→" in context

    def test_stats_top_patterns(self, trm, tmp_path):
        reasoner = _reasoner(trm, tmp_path)
        reasoner._patterns = [
            trm.TemporalPattern(sequence=["a", "b"], frequency=2),
            trm.TemporalPattern(sequence=["c", "d"], frequency=5),
        ]
        stats = reasoner.get_stats()
        assert stats["patterns"] == 2
        assert stats["top_patterns"][0] == {"sequence": ["c", "d"], "frequency": 5}


class TestSingleton:
    def test_singleton(self, trm):
        first = trm.get_temporal()
        second = trm.get_temporal()
        assert first is second
        assert isinstance(first, trm.TemporalReasoner)
