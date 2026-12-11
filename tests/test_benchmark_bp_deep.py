"""Deep tests for orbit/orbit/core/benchmark_bp.py (Loop 78/6)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask

from orbit.orbit.core import benchmark_bp as bp


class Base(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(bp.benchmark_bp)
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(mock.patch.stopall)

    def json(self, response):
        return json.loads(response.data.decode("utf-8"))


class GuardedPathTests(Base):
    def test_empty(self):
        self.assertIsNone(bp._guarded_result_path(""))

    def test_sanitize_rejects(self):
        with mock.patch("orbit.orbit.core._security_utils.sanitize_filepath", return_value=None):
            self.assertIsNone(bp._guarded_result_path("../evil.json"))

    def test_allowed_by_validator(self):
        target = self.root / "out.json"
        with mock.patch(
            "orbit.orbit.core._security_utils.sanitize_filepath", return_value=str(target)
        ), mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(True, "")):
            self.assertEqual(bp._guarded_result_path(str(target)), str(target))

    def test_rejected_but_inside_tempdir(self):
        target = Path(tempfile.gettempdir()) / "orbit_export.json"
        with mock.patch(
            "orbit.orbit.core._security_utils.sanitize_filepath", return_value=str(target)
        ), mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(False, "outside")):
            self.assertEqual(bp._guarded_result_path(str(target)), str(target))

    def test_rejected_outside_tempdir(self):
        target = Path(tempfile.gettempdir()).parent / "outside_orbit_tmp" / "out.json"
        with mock.patch(
            "orbit.orbit.core._security_utils.sanitize_filepath", return_value=str(target)
        ), mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(False, "outside")):
            self.assertIsNone(bp._guarded_result_path(str(target)))

    def test_resolve_failure_returns_none(self):
        with mock.patch(
            "orbit.orbit.core._security_utils.sanitize_filepath", return_value="C:/tmp/bad\x00.json"
        ), mock.patch("orbit.orbit.core._security_utils.validate_path", return_value=(False, "x")):
            self.assertIsNone(bp._guarded_result_path("whatever"))


class EngineSyncTests(unittest.TestCase):
    def test_runs_coroutine(self):
        async def coro():
            return 42

        self.assertEqual(bp._engine_sync(coro()), 42)


class CompareGetTests(Base):
    def test_missing_prompt(self):
        response = self.client.get("/api/benchmark/compare")
        self.assertEqual(response.status_code, 400)
        self.assertIn("prompt", self.json(response)["error"])

    def test_success(self):
        result = mock.Mock()
        result.to_dict.return_value = {"winner": "orbit"}
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark") as get:
            get.return_value.compare.return_value = result
            response = self.client.get("/api/benchmark/compare?prompt=hi")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.json(response), {"winner": "orbit"})
        get.return_value.compare.assert_called_once_with("hi")

    def test_failure(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark") as get:
            get.return_value.compare.side_effect = RuntimeError("boom")
            response = self.client.get("/api/benchmark/compare?prompt=hi")
        self.assertEqual(response.status_code, 500)


class DepthGetTests(Base):
    def test_missing_response(self):
        response = self.client.get("/api/benchmark/depth?prompt=x")
        self.assertEqual(response.status_code, 400)

    def test_score_only(self):
        with mock.patch("orbit.orbit.core.reasoning_depth.score_depth", return_value={"score": 7}) as score:
            response = self.client.get("/api/benchmark/depth?response=hello")
        self.assertEqual(self.json(response), {"score": 7})
        score.assert_called_once_with("hello")

    def test_compare_with_prompt(self):
        with mock.patch(
            "orbit.orbit.core.reasoning_depth.compare_depth", return_value={"delta": 2}
        ) as compare:
            response = self.client.get("/api/benchmark/depth?response=a&prompt=b")
        self.assertEqual(self.json(response), {"delta": 2})
        compare.assert_called_once_with("a", "b")


class StatsTests(Base):
    def test_stats(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark") as get:
            get.return_value.get_stats.return_value = {"runs": 3}
            response = self.client.get("/api/benchmark/stats")
        self.assertEqual(self.json(response), {"runs": 3})


class ComparePostTests(Base):
    def test_missing_prompt(self):
        response = self.client.post("/api/benchmark/compare", json={})
        self.assertEqual(response.status_code, 400)

    def test_bad_max_tokens(self):
        response = self.client.post("/api/benchmark/compare", json={"prompt": "p", "max_tokens": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("max_tokens", self.json(response)["error"])

    def test_success(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get, \
                mock.patch.object(bp, "_engine_sync", return_value={"win": True}):
            engine = get.return_value
            response = self.client.post(
                "/api/benchmark/compare",
                json={"prompt": "p", "reasoning": True, "local": True, "max_tokens": 50, "use_embeddings": True},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.json(response), {"win": True})
        engine.compare_single.assert_called_once_with(
            "p", reasoning=True, local=True, max_tokens=50, system_prompt=None, use_embeddings=True
        )

    def test_failure(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.compare_single.side_effect = RuntimeError("boom")
            response = self.client.post("/api/benchmark/compare", json={"prompt": "p"})
        self.assertEqual(response.status_code, 500)


class BatchPostTests(Base):
    def test_missing_prompts(self):
        self.assertEqual(self.client.post("/api/benchmark/batch", json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/benchmark/batch", json={"prompts": "x"}).status_code, 400)

    def test_bad_numbers(self):
        response = self.client.post("/api/benchmark/batch", json={"prompts": ["a"], "sleep_ms": "x"})
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/api/benchmark/batch", json={"prompts": ["a"], "max_tokens": "x"})
        self.assertEqual(response.status_code, 400)

    def test_success_clamps_negative_sleep(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get, \
                mock.patch.object(bp, "_engine_sync", return_value={"batch": 1}):
            engine = get.return_value
            response = self.client.post(
                "/api/benchmark/batch",
                json={"prompts": ["a", "b"], "sleep_ms": -5, "max_tokens": 10, "reasoning": True},
            )
        self.assertEqual(response.status_code, 200)
        engine.compare_batch.assert_called_once_with(
            ["a", "b"], reasoning=True, sleep_ms=0.0, local=False, max_tokens=10, system_prompt=None,
            use_embeddings=False,
        )

    def test_failure(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.compare_batch.side_effect = RuntimeError("boom")
            self.assertEqual(
                self.client.post("/api/benchmark/batch", json={"prompts": ["a"]}).status_code, 500
            )


class MultiturnPostTests(Base):
    def test_too_few_prompts(self):
        response = self.client.post("/api/benchmark/multiturn", json={"prompts": ["a"]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("2+", self.json(response)["error"])

    def test_bad_numbers(self):
        self.assertEqual(
            self.client.post(
                "/api/benchmark/multiturn", json={"prompts": ["a", "b"], "max_tokens": "x"}
            ).status_code,
            400,
        )

    def test_success(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get, \
                mock.patch.object(bp, "_engine_sync", return_value={"turns": 2}):
            engine = get.return_value
            response = self.client.post(
                "/api/benchmark/multiturn", json={"prompts": ["a", "b"], "sleep_ms": 12}
            )
        self.assertEqual(response.status_code, 200)
        engine.compare_multiturn.assert_called_once_with(
            ["a", "b"], reasoning=True, sleep_ms=12.0, local=False, max_tokens=None,
            system_prompt=None, use_embeddings=False,
        )

    def test_failure(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.compare_multiturn.side_effect = RuntimeError("boom")
            self.assertEqual(
                self.client.post("/api/benchmark/multiturn", json={"prompts": ["a", "b"]}).status_code, 500
            )


class ReasoningDepthPostTests(Base):
    def test_missing_response(self):
        response = self.client.post("/api/benchmark/reasoning-depth", json={})
        self.assertEqual(response.status_code, 400)

    def test_analyze(self):
        with mock.patch(
            "orbit.orbit.core.reasoning_depth.analyze_reasoning", return_value={"depth": 3}
        ) as analyze:
            response = self.client.post("/api/benchmark/reasoning-depth", json={"response": "why"})
        self.assertEqual(self.json(response), {"depth": 3})
        analyze.assert_called_once_with("why")

    def test_compare_missing_jarvus(self):
        response = self.client.post("/api/benchmark/reasoning-depth/compare", json={})
        self.assertEqual(response.status_code, 400)

    def test_compare(self):
        with mock.patch(
            "orbit.orbit.core.reasoning_depth.compare_analyzer", return_value={"winner": "orbit"}
        ) as compare:
            response = self.client.post(
                "/api/benchmark/reasoning-depth/compare", json={"jarvus": "a", "baseline": "b"}
            )
        self.assertEqual(self.json(response), {"winner": "orbit"})
        compare.assert_called_once_with("a", "b")


class ExportTests(Base):
    def test_invalid_filepath(self):
        with mock.patch.object(bp, "_guarded_result_path", return_value=None):
            response = self.client.post("/api/benchmark/export", json={"filepath": "../../etc/x"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("invalid filepath", self.json(response)["error"])

    def test_success_without_filepath(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.export_results.return_value = "/tmp/out.json"
            response = self.client.post("/api/benchmark/export", json={})
        self.assertEqual(self.json(response), {"path": "/tmp/out.json"})
        get.return_value.export_results.assert_called_once_with(None)

    def test_success_with_filepath(self):
        with mock.patch.object(bp, "_guarded_result_path", return_value="/tmp/ok.json"), \
                mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.export_results.return_value = "/tmp/ok.json"
            response = self.client.post("/api/benchmark/export", json={"filepath": "/tmp/ok.json"})
        self.assertEqual(self.json(response), {"path": "/tmp/ok.json"})

    def test_failure(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.export_results.side_effect = OSError("no space")
            self.assertEqual(self.client.post("/api/benchmark/export", json={}).status_code, 500)


class ResultsStatusTests(Base):
    def test_results(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value._history = [{"id": 1}]
            response = self.client.get("/api/benchmark/results")
        self.assertEqual(self.json(response), {"results": [{"id": 1}]})

    def test_status(self):
        with mock.patch("orbit.orbit.core.benchmark.get_benchmark_engine") as get:
            get.return_value.get_status.return_value = {"runs": 1}
            response = self.client.get("/api/benchmark/status")
        self.assertEqual(self.json(response), {"runs": 1})


class BattleTests(Base):
    def patch_battle(self):
        payload = {"summary": {"wins": 3}}
        return (
            mock.patch("orbit.orbit.core.battle.run_battle_sync", return_value={"r": 1}),
            mock.patch("orbit.orbit.core.battle.build_payload", return_value=payload),
            mock.patch("orbit.orbit.core.battle.save_battle", return_value=Path("/tmp/battle.json")),
        )

    def test_invalid_prompts(self):
        self.assertEqual(self.client.post("/api/benchmark/battle", json={"prompts": []}).status_code, 400)
        self.assertEqual(self.client.post("/api/benchmark/battle", json={"prompts": "x"}).status_code, 400)

    def test_invalid_filepath(self):
        with mock.patch.object(bp, "_guarded_result_path", return_value=None):
            response = self.client.post("/api/benchmark/battle", json={"filepath": "../x"})
        self.assertEqual(response.status_code, 400)

    def test_bad_n(self):
        response = self.client.post("/api/benchmark/battle", json={"n": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("n must be an integer", self.json(response)["error"])

    def test_bad_max_tokens(self):
        response = self.client.post("/api/benchmark/battle", json={"max_tokens": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("max_tokens", self.json(response)["error"])

    def test_success(self):
        p1, p2, p3 = self.patch_battle()
        with p1 as run, p2, p3 as save:
            response = self.client.post(
                "/api/benchmark/battle",
                json={"quick": True, "category": "logic", "n": 5000, "max_tokens": 0, "prompts": ["a"]},
            )
        self.assertEqual(response.status_code, 200)
        body = self.json(response)
        self.assertEqual(body["summary"], {"wins": 3})
        kwargs = run.call_args.kwargs
        self.assertEqual(kwargs["n"], 1000)
        self.assertEqual(kwargs["max_tokens"], 1)
        self.assertTrue(kwargs["quick"])
        self.assertEqual(kwargs["category"], "logic")
        save.assert_called_once()

    def test_empty_strings_use_defaults(self):
        p1, p2, p3 = self.patch_battle()
        with p1 as run, p2, p3:
            response = self.client.post(
                "/api/benchmark/battle", json={"n": "", "max_tokens": ""}
            )
        self.assertEqual(response.status_code, 200)
        kwargs = run.call_args.kwargs
        self.assertIsNone(kwargs["n"])
        self.assertIsNone(kwargs["max_tokens"])

    def test_failure(self):
        with mock.patch("orbit.orbit.core.battle.run_battle_sync", side_effect=RuntimeError("boom")):
            self.assertEqual(self.client.post("/api/benchmark/battle", json={}).status_code, 500)

    def test_last_missing(self):
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", self.root / "none.json"):
            response = self.client.get("/api/benchmark/battle/last")
        self.assertEqual(response.status_code, 404)

    def test_last_valid(self):
        target = self.root / "battle.json"
        target.write_text(json.dumps({"summary": {"wins": 1}}), encoding="utf-8")
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", target):
            response = self.client.get("/api/benchmark/battle/last")
        self.assertEqual(self.json(response), {"summary": {"wins": 1}})

    def test_last_corrupt(self):
        target = self.root / "battle.json"
        target.write_text("{nope", encoding="utf-8")
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", target):
            response = self.client.get("/api/benchmark/battle/last")
        self.assertEqual(response.status_code, 404)


class GroundTruthTests(Base):
    def test_invalid_prompts(self):
        self.assertEqual(
            self.client.post("/api/benchmark/ground-truth/run", json={"prompts": []}).status_code, 400
        )

    def test_invalid_filepath(self):
        with mock.patch.object(bp, "_guarded_result_path", return_value=None):
            response = self.client.post("/api/benchmark/ground-truth/run", json={"filepath": "../x"})
        self.assertEqual(response.status_code, 400)

    def test_bad_n(self):
        response = self.client.post("/api/benchmark/ground-truth/run", json={"n": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_success(self):
        payload = {"summary": {"score": 0.9}}
        with mock.patch(
            "orbit.orbit.core.ground_truth.run_ground_truth", return_value=payload
        ) as run, mock.patch(
            "orbit.orbit.core.ground_truth.save_ground_truth", return_value=Path("/tmp/gt.json")
        ) as save:
            response = self.client.post(
                "/api/benchmark/ground-truth/run",
                json={"category": "math", "n": 0, "prompts": ["1+1"], "max_tokens": 9999},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.json(response)["summary"], {"score": 0.9})
        kwargs = run.call_args.kwargs
        self.assertEqual(kwargs["n"], 1)
        self.assertEqual(kwargs["max_tokens"], 1000)
        self.assertEqual(kwargs["category"], "math")
        save.assert_called_once()

    def test_failure(self):
        with mock.patch(
            "orbit.orbit.core.ground_truth.run_ground_truth", side_effect=RuntimeError("boom")
        ):
            self.assertEqual(
                self.client.post("/api/benchmark/ground-truth/run", json={}).status_code, 500
            )

    def test_status(self):
        with mock.patch(
            "orbit.orbit.core.ground_truth.CATEGORY_COUNTS", {"math": 3, "logic": 2}
        ):
            response = self.client.get("/api/benchmark/ground-truth/status")
        self.assertEqual(self.json(response), {"items": {"math": 3, "logic": 2}, "total": 5})

    def test_last_missing(self):
        with mock.patch("orbit.orbit.core.ground_truth.DEFAULT_GT_FILE", self.root / "none.json"):
            self.assertEqual(self.client.get("/api/benchmark/ground-truth/last").status_code, 404)

    def test_last_valid(self):
        target = self.root / "gt.json"
        target.write_text(json.dumps({"summary": {"score": 1}}), encoding="utf-8")
        with mock.patch("orbit.orbit.core.ground_truth.DEFAULT_GT_FILE", target):
            response = self.client.get("/api/benchmark/ground-truth/last")
        self.assertEqual(self.json(response), {"summary": {"score": 1}})

    def test_last_corrupt(self):
        target = self.root / "gt.json"
        target.write_text("nope", encoding="utf-8")
        with mock.patch("orbit.orbit.core.ground_truth.DEFAULT_GT_FILE", target):
            self.assertEqual(self.client.get("/api/benchmark/ground-truth/last").status_code, 404)


class OptimizeTests(Base):
    def setUp(self):
        super().setUp()
        app_root = self.root
        self.orbit_data = app_root / "orbit_data"
        self.orbit_data.mkdir()
        patcher = mock.patch("orbit.orbit.core.runtime_paths.app_root", return_value=str(app_root))
        patcher.start()

    def test_battle_file_outside_orbit_data(self):
        outside = self.root / "elsewhere.json"
        outside.write_text("{}", encoding="utf-8")
        response = self.client.post("/api/benchmark/optimize", json={"battle_file": str(outside)})
        self.assertEqual(response.status_code, 400)
        self.assertIn("inside orbit_data", self.json(response)["error"])

    def test_battle_file_missing(self):
        target = self.orbit_data / "missing.json"
        response = self.client.post("/api/benchmark/optimize", json={"battle_file": str(target)})
        self.assertEqual(response.status_code, 400)
        self.assertIn("battle file not found", self.json(response)["error"])

    def test_battle_file_used(self):
        target = self.orbit_data / "battle.json"
        target.write_text(json.dumps({"summary": {}}), encoding="utf-8")
        with mock.patch(
            "orbit.orbit.core.optimization.generate_optimization_report", return_value={"tips": []}
        ) as gen:
            response = self.client.post("/api/benchmark/optimize", json={"battle_file": str(target)})
        self.assertEqual(self.json(response), {"tips": []})
        gen.assert_called_once_with({"summary": {}})

    def test_inline_payload(self):
        with mock.patch(
            "orbit.orbit.core.optimization.generate_optimization_report", return_value={"tips": [1]}
        ) as gen:
            response = self.client.post("/api/benchmark/optimize", json={"payload": {"a": 1}})
        self.assertEqual(self.json(response), {"tips": [1]})
        gen.assert_called_once_with({"a": 1})

    def test_default_battle_file(self):
        target = self.root / "default_battle.json"
        target.write_text(json.dumps({"b": 2}), encoding="utf-8")
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", target), mock.patch(
            "orbit.orbit.core.optimization.generate_optimization_report", return_value={"ok": True}
        ):
            response = self.client.post("/api/benchmark/optimize", json={})
        self.assertEqual(self.json(response), {"ok": True})

    def test_no_source_available(self):
        with mock.patch(
            "orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", self.root / "absent.json"
        ):
            response = self.client.post("/api/benchmark/optimize", json={})
        self.assertEqual(response.status_code, 400)

    def test_generator_failure(self):
        with mock.patch(
            "orbit.orbit.core.optimization.generate_optimization_report", side_effect=RuntimeError("boom")
        ):
            response = self.client.post("/api/benchmark/optimize", json={"payload": {}})
        self.assertEqual(response.status_code, 500)

    def test_optimize_last_missing(self):
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", self.root / "absent.json"):
            self.assertEqual(self.client.get("/api/benchmark/optimize/last").status_code, 404)

    def test_optimize_last_valid(self):
        target = self.root / "battle.json"
        target.write_text(json.dumps({"summary": {"wins": 2}}), encoding="utf-8")
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", target), mock.patch(
            "orbit.orbit.core.optimization.generate_optimization_report", return_value={"tips": []}
        ):
            response = self.client.get("/api/benchmark/optimize/last")
        self.assertEqual(self.json(response), {"tips": []})

    def test_optimize_last_corrupt(self):
        target = self.root / "battle.json"
        target.write_text("nope", encoding="utf-8")
        with mock.patch("orbit.orbit.core.battle.DEFAULT_BATTLE_FILE", target):
            self.assertEqual(self.client.get("/api/benchmark/optimize/last").status_code, 500)


if __name__ == "__main__":
    unittest.main()
