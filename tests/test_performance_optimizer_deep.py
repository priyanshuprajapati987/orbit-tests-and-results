"""Deep tests for orbit/orbit/core/performance_optimizer.py (Loop 71)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def mod(tmp_path, monkeypatch):
    import orbit.orbit.core.performance_optimizer as po

    monkeypatch.setattr(po, "DATA_DIR", tmp_path / "perf")
    monkeypatch.setattr(po, "_instance", None)
    return po


def _optimizer(mod):
    return mod.PerformanceOptimizer()


class TestPersistence:
    def test_load_missing_files(self, mod):
        opt = _optimizer(mod)
        assert opt.get_metrics() == []
        assert opt.get_suggestions() == []

    def test_load_valid_files(self, mod):
        perf_dir = mod.DATA_DIR
        perf_dir.mkdir(parents=True, exist_ok=True)
        (perf_dir / "metrics.json").write_text(
            json.dumps([{"category": "latency", "name": "db", "value": 1}]), encoding="utf-8"
        )
        (perf_dir / "suggestions.json").write_text(
            json.dumps([{"id": "s1", "title": "t", "description": "d", "category": "general"}]), encoding="utf-8"
        )
        opt = _optimizer(mod)
        assert len(opt.get_metrics()) == 1
        assert len(opt.get_suggestions()) == 1

    def test_load_corrupt_files(self, mod):
        perf_dir = mod.DATA_DIR
        perf_dir.mkdir(parents=True, exist_ok=True)
        (perf_dir / "metrics.json").write_text("{bad", encoding="utf-8")
        (perf_dir / "suggestions.json").write_text("{bad", encoding="utf-8")
        opt = _optimizer(mod)
        assert opt.get_metrics() == []

    def test_load_oserror(self, mod):
        perf_dir = mod.DATA_DIR
        perf_dir.mkdir(parents=True, exist_ok=True)
        # A directory in place of the JSON file makes open() raise OSError.
        (perf_dir / "metrics.json").mkdir()
        (perf_dir / "suggestions.json").mkdir()
        opt = _optimizer(mod)
        assert opt.get_metrics() == []

    def test_save_metrics_failure(self, mod, tmp_path):
        opt = _optimizer(mod)
        opt._path_metrics = lambda: tmp_path / "missing_dir" / "metrics.json"
        assert opt._save_metrics() is False

    def test_save_suggestions_failure(self, mod, tmp_path):
        opt = _optimizer(mod)
        opt._path_suggestions = lambda: tmp_path / "missing_dir" / "suggestions.json"
        assert opt._save_suggestions() is False

    def test_save_roundtrip(self, mod):
        opt = _optimizer(mod)
        opt.record_metric("latency", "db", 1.5, unit="s")
        opt.add_suggestion("Speed", "Cache it")
        reloaded = _optimizer(mod)
        assert len(reloaded.get_metrics()) == 1
        assert len(reloaded.get_suggestions()) == 1


class TestMetrics:
    def test_record_and_filter(self, mod):
        opt = _optimizer(mod)
        opt.record_metric("latency", "db", 1.0, tags=["a"])
        opt.record_metric("cpu", "load", 2.0)
        assert len(opt.get_metrics()) == 2
        assert len(opt.get_metrics(category="latency")) == 1
        assert len(opt.get_metrics(limit=1)) == 1

    def test_metrics_cap(self, mod):
        opt = _optimizer(mod)
        opt.MAX_METRICS = 3
        for i in range(5):
            opt.record_metric("cpu", f"m{i}", i)
        metrics = opt.get_metrics()
        assert len(metrics) == 3
        assert metrics[-1]["name"] == "m4"

    def test_get_metrics_defaults(self, mod):
        opt = _optimizer(mod)
        entry = opt.record_metric("cpu", "load", 1.0)
        assert entry["unit"] == ""
        assert entry["tags"] == []
        assert entry["id"].startswith("perf_")


class TestSuggestions:
    def test_add_and_filter(self, mod):
        opt = _optimizer(mod)
        opt.add_suggestion("A", "desc", expected_impact="high", category="infra")
        opt.add_suggestion("B", "desc", category="infra")
        opt.add_suggestion("C", "desc", category="ui")
        assert len(opt.get_suggestions()) == 3
        assert len(opt.get_suggestions(category="infra")) == 2
        assert len(opt.get_suggestions(limit=1)) == 1
        assert opt.get_suggestions()[0]["category"] in {"infra", "ui"}

    def test_suggestions_cap(self, mod):
        opt = _optimizer(mod)
        opt.MAX_SUGGESTIONS = 2
        for i in range(4):
            opt.add_suggestion(f"S{i}", "d")
        suggestions = opt.get_suggestions()
        assert len(suggestions) == 2
        assert {s["title"] for s in suggestions} == {"S2", "S3"}

    def test_sort_by_votes(self, mod):
        opt = _optimizer(mod)
        low = opt.add_suggestion("Low", "d")
        high = opt.add_suggestion("High", "d")
        opt.vote_suggestion(high["id"])
        opt.vote_suggestion(high["id"])
        ordered = opt.get_suggestions()
        assert ordered[0]["id"] == high["id"]
        assert ordered[1]["id"] == low["id"]

    def test_vote_missing(self, mod):
        opt = _optimizer(mod)
        assert opt.vote_suggestion("nope") is False

    def test_mark_implemented(self, mod):
        opt = _optimizer(mod)
        sug = opt.add_suggestion("X", "d")
        assert opt.mark_implemented(sug["id"]) is True
        assert opt.mark_implemented("nope") is False

    def test_stats(self, mod):
        opt = _optimizer(mod)
        assert opt.get_stats()["avg_suggestions_per_category"] == 0
        opt.record_metric("latency", "db", 1.0)
        opt.record_metric("cpu", "load", 2.0)
        sug = opt.add_suggestion("A", "d", category="latency")
        opt.mark_implemented(sug["id"])
        stats = opt.get_stats()
        assert stats["total_metrics"] == 2
        assert stats["total_suggestions"] == 1
        assert stats["implemented_suggestions"] == 1
        assert stats["avg_suggestions_per_category"] == 0.5


class TestAutoSuggestions:
    def test_too_few_metrics(self, mod):
        opt = _optimizer(mod)
        opt.record_metric("latency", "db", 9.0)
        assert opt.generate_auto_suggestions() == []

    def test_generates_for_slow_ops(self, mod):
        opt = _optimizer(mod)
        opt.record_metric("latency", "db", 2.0, unit="s")
        opt.record_metric("execution_time", "build", 9.0, unit="s")
        opt.record_metric("cpu", "load", 0.1)
        opt.record_metric("response_time", "api", 0.5)
        generated = opt.generate_auto_suggestions()
        assert len(generated) == 2
        impacts = {g["title"]: g["expected_impact"] for g in generated}
        assert impacts["Optimize db"] == "medium"
        assert impacts["Optimize build"] == "high"

    def test_caps_at_three(self, mod):
        opt = _optimizer(mod)
        for i in range(5):
            opt.record_metric("latency", f"op{i}", 2.0)
        assert len(opt.generate_auto_suggestions()) == 3

    def test_skips_non_float_values(self, mod):
        opt = _optimizer(mod)
        for i in range(3):
            opt.record_metric("cpu", f"m{i}", 0)
        opt._metrics.append({"category": "latency", "name": "bad", "value": "not-a-number"})
        opt._metrics.append({"category": "latency", "name": "zero", "value": 0})
        assert opt.generate_auto_suggestions() == []


class TestResetSingleton:
    def test_reset(self, mod):
        opt = _optimizer(mod)
        opt.record_metric("cpu", "load", 1.0)
        opt.add_suggestion("A", "d")
        opt.reset()
        assert opt.get_metrics() == []
        assert opt.get_suggestions() == []

    def test_singleton(self, mod):
        first = mod.get_performance_optimizer()
        second = mod.get_performance_optimizer()
        assert first is second

    def test_singleton_reset_state(self, mod):
        mod._instance = None
        first = mod.get_performance_optimizer()
        assert isinstance(first, mod.PerformanceOptimizer)
