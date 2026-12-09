"""Deep tests for orbit/orbit/core/failure_learner.py (Loop 73)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def flm(tmp_path, monkeypatch):
    import orbit.orbit.core.failure_learner as mod

    monkeypatch.setattr(mod, "DATA_DIR", tmp_path / "failure_learner")
    monkeypatch.setattr(mod, "_instance", None)
    return mod


def _learner(flm):
    return flm.FailureLearner()


class TestPersistence:
    def test_creates_data_dir(self, flm):
        learner = _learner(flm)
        assert flm.DATA_DIR.is_dir()
        assert learner.get_failures() == []

    def test_roundtrip(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "build thing", "boom", "ctx", "high")
        learner.add_solution(failure["id"], "desc", "fix it")
        reloaded = _learner(flm)
        assert reloaded.get_failures()[0]["task"] == "build thing"
        assert reloaded.get_solutions()[0]["fix"] == "fix it"

    def test_load_corrupt_json(self, flm):
        flm.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (flm.DATA_DIR / "failures.json").write_text("{bad", encoding="utf-8")
        (flm.DATA_DIR / "solutions.json").write_text("{bad", encoding="utf-8")
        learner = _learner(flm)
        assert learner.get_failures() == []
        assert learner.get_solutions() == []

    def test_load_non_list_payload(self, flm):
        flm.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (flm.DATA_DIR / "failures.json").write_text(json.dumps({"x": 1}), encoding="utf-8")
        assert _learner(flm).get_failures() == []

    def test_load_oserror(self, flm):
        flm.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (flm.DATA_DIR / "failures.json").mkdir()
        assert _learner(flm).get_failures() == []

    def test_load_truncates(self, flm):
        flm.DATA_DIR.mkdir(parents=True, exist_ok=True)
        items = [{"id": str(i), "agent": "a", "task": "t", "error": "e"} for i in range(600)]
        (flm.DATA_DIR / "failures.json").write_text(json.dumps(items), encoding="utf-8")
        (flm.DATA_DIR / "solutions.json").write_text(json.dumps(items), encoding="utf-8")
        learner = _learner(flm)
        assert len(learner._failures) == learner.MAX_FAILURES
        assert learner._failures[0]["id"] == "100"

    def test_save_failures_error(self, flm):
        learner = _learner(flm)
        target = flm.DATA_DIR / "failures.json"
        target.mkdir()
        assert learner._save_failures() is False

    def test_save_solutions_error(self, flm):
        learner = _learner(flm)
        target = flm.DATA_DIR / "solutions.json"
        target.mkdir()
        assert learner._save_solutions() is False


class TestFailures:
    def test_log_failure_defaults(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "build", "boom")
        assert failure["id"].startswith("flr_")
        assert failure["severity"] == "medium"
        assert failure["context"] == ""
        assert failure["resolved"] is False
        assert failure["solution_id"] is None

    def test_log_failure_caps(self, flm, monkeypatch):
        learner = _learner(flm)
        monkeypatch.setattr(type(learner), "MAX_FAILURES", 2)
        ids = [learner.log_failure("COD", f"t{i}", "e")["id"] for i in range(4)]
        failures = learner.get_failures()
        assert len(failures) == 2
        assert {f["id"] for f in failures} == set(ids[-2:])

    def test_get_failures_filters_and_sorts(self, flm):
        learner = _learner(flm)
        learner.log_failure("COD", "one", "e1", severity="low")
        learner.log_failure("TAS", "two", "e2", severity="high")
        learner.log_failure("COD", "three", "e3", severity="high")
        assert len(learner.get_failures()) == 3
        assert {f["agent"] for f in learner.get_failures(agent="COD")} == {"COD"}
        assert [f["severity"] for f in learner.get_failures(severity="high")] == ["high", "high"]
        assert len(learner.get_failures(limit=1)) == 1

    def test_find_similar_matches_error_and_task(self, flm):
        learner = _learner(flm)
        learner.log_failure("COD", "deploy service", "connection timeout")
        learner.log_failure("COD", "unrelated", "nope")
        assert len(learner.find_similar_failures("timeout")) == 1
        assert len(learner.find_similar_failures("deploy")) == 1
        assert learner.find_similar_failures("timeout")[0]["task"] == "deploy service"
        assert learner.find_similar_failures("timeout", limit=0) == []

    def test_analyze_empty(self, flm):
        assert _learner(flm).analyze_error_patterns() == {"patterns": [], "top_agents": [], "top_errors": []}

    def test_analyze_patterns(self, flm):
        learner = _learner(flm)
        first = learner.log_failure("COD", "build", "Syntax error in module")
        learner.log_failure("COD", "build", "syntax error in module again")
        learner.log_failure("TAS", "deploy", "timeout")
        learner.add_solution(first["id"], "d", "f")
        report = learner.analyze_error_patterns()
        assert report["total_failures"] == 3
        assert report["unresolved"] == 2
        assert report["top_agents"][0] == ("COD", 2)
        assert report["top_errors"][0][0] == "syntax error in module"
        assert report["unresolved_by_agent"] == {"COD": 1, "TAS": 1}
        assert report["resolution_rate"] == pytest.approx(1 / 3)

    def test_prevention_hints(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "deploy service cluster", "port already in use")
        learner.log_failure("COD", "deploy service cluster", "unresolved one")
        learner.add_solution(failure["id"], "d", "stop old service first")
        hints = learner.get_prevention_hints("deploy service cluster")
        assert "Avoid: port already in use" in hints
        assert "Solution: stop old service first" in hints
        assert len(hints) == 2

    def test_prevention_hints_requires_two_word_overlap(self, flm):
        learner = _learner(flm)
        learner.log_failure("COD", "deploy service", "boom")
        assert learner.get_prevention_hints("deploy") == []

    def test_prevention_hints_cap(self, flm):
        learner = _learner(flm)
        for i in range(10):
            failure = learner.log_failure("COD", "deploy service", f"failure number {i}")
            learner.add_solution(failure["id"], "d", f"fix {i}")
        hints = learner.get_prevention_hints("deploy service")
        assert len(hints) == 5

    def test_reset(self, flm):
        learner = _learner(flm)
        learner.log_failure("COD", "t", "e")
        learner.reset()
        assert learner.get_failures() == []
        assert json.loads((flm.DATA_DIR / "failures.json").read_text(encoding="utf-8")) == []


class TestSolutions:
    def test_add_solution_unknown_failure(self, flm):
        assert _learner(flm).add_solution("nope", "d", "f") is None

    def test_add_solution_marks_failure_resolved(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "t", "e")
        solution = learner.add_solution(failure["id"], "desc", "fix", author="me")
        assert solution["id"].startswith("sol_")
        assert solution["author"] == "me"
        assert solution["applied_count"] == 0
        stored = learner.get_failures()[0]
        assert stored["resolved"] is True
        assert stored["solution_id"] == solution["id"]

    def test_solutions_capped(self, flm, monkeypatch):
        learner = _learner(flm)
        monkeypatch.setattr(type(learner), "MAX_SOLUTIONS", 2)
        for i in range(4):
            failure = learner.log_failure("COD", f"t{i}", "e")
            learner.add_solution(failure["id"], "d", f"fix{i}")
        solutions = learner.get_solutions()
        assert len(solutions) == 2
        assert {s["fix"] for s in solutions} == {"fix2", "fix3"}

    def test_get_solutions_filters_and_sorts_by_rating(self, flm):
        learner = _learner(flm)
        low = learner.log_failure("COD", "a", "e")
        high = learner.log_failure("TAS", "b", "e")
        low_sol = learner.add_solution(low["id"], "d", "f")
        high_sol = learner.add_solution(high["id"], "d", "f")
        learner.rate_solution(low_sol["id"], 1)
        learner.rate_solution(high_sol["id"], 5)
        assert [s["id"] for s in learner.get_solutions()] == [high_sol["id"], low_sol["id"]]
        assert [s["id"] for s in learner.get_solutions(agent="COD")] == [low_sol["id"]]
        assert len(learner.get_solutions(limit=1)) == 1

    def test_apply_solution(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "t", "e")
        solution = learner.add_solution(failure["id"], "d", "f")
        assert learner.apply_solution(solution["id"]) is True
        assert learner.apply_solution(solution["id"]) is True
        stored = learner.get_solutions()[0]
        assert stored["applied_count"] == 2
        assert learner.apply_solution("missing") is False

    @pytest.mark.parametrize("rating", [-0.1, 5.1, 100])
    def test_rate_solution_out_of_range(self, flm, rating):
        assert _learner(flm).rate_solution("missing", rating) is False

    def test_rate_solution_missing(self, flm):
        assert _learner(flm).rate_solution("missing", 3) is False

    def test_rate_solution_running_average(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "t", "e")
        solution = learner.add_solution(failure["id"], "d", "f")
        assert learner.rate_solution(solution["id"], 4) is True
        assert learner.rate_solution(solution["id"], 2) is True
        stored = learner.get_solutions()[0]
        assert stored["rating"] == 3.0
        assert stored["rating_count"] == 2

    def test_share_solution(self, flm):
        learner = _learner(flm)
        failure = learner.log_failure("COD", "t", "e")
        solution = learner.add_solution(failure["id"], "desc", "fix")
        learner.apply_solution(solution["id"])
        shared = learner.share_solution(solution["id"])
        assert shared["shared_solution"]["fix"] == "fix"
        assert shared["shared_solution"]["applied_count"] == 1
        assert shared["shared_solution"]["agent"] == "COD"
        assert learner.share_solution("missing") is None


class TestStats:
    def test_empty(self, flm):
        stats = _learner(flm).get_stats()
        assert stats == {
            "total_failures": 0,
            "resolved_failures": 0,
            "resolution_rate": 0,
            "total_solutions": 0,
            "unique_agents": 0,
            "avg_solution_rating": 0,
        }

    def test_populated(self, flm):
        learner = _learner(flm)
        one = learner.log_failure("COD", "t", "e")
        learner.log_failure("TAS", "u", "e")
        solution = learner.add_solution(one["id"], "d", "f")
        learner.rate_solution(solution["id"], 4)
        stats = learner.get_stats()
        assert stats["total_failures"] == 2
        assert stats["resolved_failures"] == 1
        assert stats["resolution_rate"] == 0.5
        assert stats["total_solutions"] == 1
        assert stats["unique_agents"] == 2
        assert stats["avg_solution_rating"] == 4


class TestSingleton:
    def test_singleton(self, flm):
        first = flm.get_failure_learner()
        second = flm.get_failure_learner()
        assert first is second
        assert isinstance(first, flm.FailureLearner)
