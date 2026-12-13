"""Deep tests for orbit/orbit/core/self_evolution.py (Loop 81/6)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.core import self_evolution as se


def _weakness(category, current=0.4, metric="m", severity="major"):
    return se.Weakness(
        category=category,
        severity=severity,
        metric=metric,
        current_value=current,
        target_value=0.9,
        evidence="test",
    )


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(se, "_data_dir", return_value=self.dir).start()


class DataDirTests(unittest.TestCase):
    def tearDown(self):
        mock.patch.stopall()

    def test_runtime_paths_used(self):
        target = Path(tempfile.mkdtemp())
        with mock.patch("orbit.core.runtime_paths.orbit_data_dir", return_value=target):
            self.assertEqual(se._data_dir(), target)

    def test_env_fallback_on_error(self):
        fallback = tempfile.mkdtemp()
        with mock.patch("orbit.core.runtime_paths.orbit_data_dir", side_effect=RuntimeError("x")):
            with mock.patch.dict(os.environ, {"ORBIT_DATA_DIR": fallback}, clear=False):
                self.assertEqual(se._data_dir(), Path(fallback))


class DetectTests(Base):
    def test_ground_truth_accuracy(self):
        (self.dir / "ground_truth_eval.json").write_text(
            json.dumps(
                {
                    "per_category": {
                        "math": {"accuracy": 0.5},
                        "coding": {"accuracy": 0.75},
                        "facts": {"score": 0.95},
                        "skipped": {"accuracy": "n/a"},
                    }
                }
            ),
            encoding="utf-8",
        )
        found = {w.category: w for w in se._detect_weaknesses()}
        self.assertEqual(found["accuracy:math"].severity, "critical")
        self.assertEqual(found["accuracy:coding"].severity, "major")
        self.assertNotIn("accuracy:facts", found)
        self.assertNotIn("accuracy:skipped", found)

    def test_ground_truth_alternate_shape(self):
        (self.dir / "ground_truth_eval.json").write_text(
            json.dumps({"categories": {"math": {"accuracy": 0.4}}}), encoding="utf-8"
        )
        self.assertIn("accuracy:math", {w.category for w in se._detect_weaknesses()})

    def test_battle_win_rate_and_categories(self):
        (self.dir / "battle_v2_latest.json").write_text(
            json.dumps(
                {
                    "win_rate": 0.5,
                    "by_category": {
                        "coding": {"win_rate": 0.5},
                        "not_a_dict": "x",
                        "derived": {"wins": 1, "total": 4},
                        "strong": {"win_rate": 0.9},
                    },
                }
            ),
            encoding="utf-8",
        )
        found = {w.category: w for w in se._detect_weaknesses()}
        self.assertEqual(found["battle:overall"].severity, "critical")
        self.assertEqual(found["battle:coding"].severity, "major")
        self.assertIn("battle:derived", found)
        self.assertNotIn("battle:strong", found)
        self.assertNotIn("battle:not_a_dict", found)

    def test_battle_summary_shape(self):
        (self.dir / "battle_v2_latest.json").write_text(
            json.dumps({"summary": {"win_rate": 0.65}}), encoding="utf-8"
        )
        found = {w.category: w for w in se._detect_weaknesses()}
        self.assertEqual(found["battle:overall"].severity, "major")

    def test_battle_rounds_derive_win_rate(self):
        (self.dir / "battle_vs_chatgpt.json").write_text(
            json.dumps({"rounds": [{"winner": "jarvus"}, {"winner": "chatgpt"}]}), encoding="utf-8"
        )
        found = {w.category: w for w in se._detect_weaknesses()}
        self.assertEqual(found["battle:overall"].current_value, 0.5)

    def test_battle_healthy_no_weakness(self):
        (self.dir / "battle_v2_latest.json").write_text(
            json.dumps({"win_rate": 0.95, "by_category": {"x": {"win_rate": 0.99}}}), encoding="utf-8"
        )
        self.assertEqual(se._detect_weaknesses(), [])

    def test_code_interpreter_failures(self):
        (self.dir / "code_interpreter").mkdir()
        (self.dir / "code_interpreter" / "stats.json").write_text(
            json.dumps({"total_executions": 20, "failed": 10}), encoding="utf-8"
        )
        found = {w.category for w in se._detect_weaknesses()}
        self.assertIn("tool:code_interpreter", found)

    def test_code_interpreter_healthy(self):
        (self.dir / "code_interpreter").mkdir()
        (self.dir / "code_interpreter" / "stats.json").write_text(
            json.dumps({"total": 20, "errors": 1}), encoding="utf-8"
        )
        self.assertEqual(se._detect_weaknesses(), [])

    def test_provider_health(self):
        (self.dir / "security").mkdir()
        lines = []
        for i in range(12):
            lines.append(
                json.dumps(
                    {"provider": "openai", "success": i >= 6, "latency_ms": 100},
                )
            )
        lines.append("not-json")
        (self.dir / "security" / "llm_audit.jsonl").write_text("\n".join(lines), encoding="utf-8")
        found = {w.category: w for w in se._detect_weaknesses()}
        self.assertEqual(found["routing:openai"].severity, "major")
        self.assertEqual(found["routing:openai"].current_value, 0.5)

    def test_provider_health_critical(self):
        (self.dir / "security").mkdir()
        lines = [
            json.dumps({"provider": "bad", "success": i < 4, "latency_ms": 1}) for i in range(10)
        ]
        (self.dir / "security" / "llm_audit.jsonl").write_text("\n".join(lines), encoding="utf-8")
        found = {w.category: w for w in se._detect_weaknesses()}
        self.assertEqual(found["routing:bad"].severity, "critical")

    def test_provider_below_threshold_ignored(self):
        (self.dir / "security").mkdir()
        lines = [json.dumps({"provider": "few", "success": False}) for _ in range(5)]
        (self.dir / "security" / "llm_audit.jsonl").write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(se._detect_weaknesses(), [])

    def test_provider_defaults(self):
        (self.dir / "security").mkdir()
        lines = [json.dumps({}) for _ in range(10)]
        (self.dir / "security" / "llm_audit.jsonl").write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(se._detect_weaknesses(), [])

    def test_corrupt_sources_ignored(self):
        (self.dir / "ground_truth_eval.json").write_text("{bad", encoding="utf-8")
        (self.dir / "battle_v2_latest.json").write_text("{bad", encoding="utf-8")
        (self.dir / "code_interpreter").mkdir()
        (self.dir / "code_interpreter" / "stats.json").write_text("{bad", encoding="utf-8")
        (self.dir / "security").mkdir()
        (self.dir / "security" / "llm_audit.jsonl").write_text("{}\n", encoding="utf-8")
        with mock.patch("builtins.open", side_effect=OSError("denied")):
            self.assertEqual(se._detect_weaknesses(), [])


class ActionGenerationTests(unittest.TestCase):
    def test_accuracy_known_and_unknown_template(self):
        actions = se._generate_actions([_weakness("accuracy:math"), _weakness("accuracy:mystery")])
        self.assertEqual(len(actions), 2)
        by_cat = {a.payload["category"]: a.payload["prompt_template"] for a in actions}
        self.assertIn("calculation", by_cat["math"].lower())
        self.assertIn("step-by-step", by_cat["mystery"].lower())

    def test_routing_action(self):
        action = se._generate_actions([_weakness("routing:openai")])[0]
        self.assertEqual(action.action_type, "routing_tweak")
        self.assertEqual(action.payload["fallback"], "ollama")

    def test_battle_action(self):
        action = se._generate_actions([_weakness("battle:coding")])[0]
        self.assertTrue(action.payload["battle_focus"])

    def test_tool_action(self):
        action = se._generate_actions([_weakness("tool:browser")])[0]
        self.assertEqual(action.payload["action"], "retry_with_fallback")

    def test_advisor_action(self):
        action = se._generate_actions([_weakness("advisor:critic")])[0]
        self.assertEqual(action.action_type, "advisor_weight")

    def test_unknown_prefix_ignored(self):
        self.assertEqual(se._generate_actions([_weakness("other:thing")]), [])

    def test_dedupe_keeps_first_on_tie(self):
        actions = se._generate_actions([_weakness("accuracy:math", current=0.5), _weakness("accuracy:math", current=0.4)])
        self.assertEqual(len(actions), 1)
        self.assertIn("50.0%", actions[0].description)


class PromptStoreTests(Base):
    def setUp(self):
        super().setUp()
        self.path = self.dir / "evolution" / "prompts.json"
        self.store = se.EvolvedPromptStore(self.path)

    def test_set_get_and_rollback(self):
        self.assertIsNone(self.store.get_prompt("math"))
        self.store.set_prompt("math", "v1")
        self.assertEqual(self.store.get_prompt("math"), "v1")
        self.store.set_prompt("math", "v2")
        self.assertIn("math", self.store.all_prompts())
        self.assertTrue(self.store.rollback("math"))
        self.assertEqual(self.store.get_prompt("math"), "v1")

    def test_rollback_unavailable(self):
        self.assertFalse(self.store.rollback("missing"))
        self.store.set_prompt("once", "v1")
        self.assertFalse(self.store.rollback("once"))

    def test_previous_truncated(self):
        self.store.set_prompt("long", "x" * 800)
        self.store.set_prompt("long", "y")
        self.assertEqual(len(self.store._prompts["long"]["previous"]), 500)

    def test_load_existing(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"math": {"prompt": "loaded"}}), encoding="utf-8")
        self.assertEqual(se.EvolvedPromptStore(self.path).get_prompt("math"), "loaded")

    def test_load_corrupt_returns_empty(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{bad", encoding="utf-8")
        self.assertEqual(se.EvolvedPromptStore(self.path).all_prompts(), {})

    def test_save_failure_logged(self):
        with mock.patch("orbit.core.runtime_paths.atomic_write_json", side_effect=OSError("disk")):
            with mock.patch.object(se.logger, "warning") as warn:
                self.store.set_prompt("math", "v1")
        warn.assert_called_once()


class EngineTests(Base):
    def setUp(self):
        super().setUp()
        self.engine = se.SelfEvolutionEngine()

    def test_dry_run_records_no_actions(self):
        with mock.patch.object(se, "_detect_weaknesses", return_value=[_weakness("accuracy:math")]):
            result = self.engine.run_cycle(dry_run=True)
        self.assertEqual(result["dry_run"], True)
        self.assertEqual(result["weaknesses_found"], 1)
        self.assertEqual(result["actions_generated"], 1)
        self.assertEqual(result["actions_applied"], 0)
        history = self.engine.get_history()
        self.assertFalse(history[-1]["applied"])
        self.assertFalse(history[-1]["rollback_available"])

    def test_real_cycle_applies_prompt_routing_and_tool(self):
        weaknesses = [
            _weakness("accuracy:math", metric="ground_truth_accuracy"),
            _weakness("routing:openai", metric="provider_success_rate"),
            _weakness("tool:browser", metric="tool_success_rate"),
            _weakness("advisor:critic", metric="advisor_quality"),
        ]
        with mock.patch.object(se, "_detect_weaknesses", return_value=weaknesses):
            result = self.engine.run_cycle()
        self.assertTrue(result["dry_run"] is False)
        self.assertEqual(result["actions_generated"], 4)
        self.assertEqual(result["actions_applied"], 3)
        self.assertIsNotNone(self.engine.get_prompt("math"))
        history = self.engine.get_history()
        self.assertTrue(history[-1]["applied"])
        self.assertTrue(history[-1]["rollback_available"])
        self.assertTrue((self.dir / "evolution" / "history.jsonl").exists())
        self.assertFalse(self.engine.rollback_category("math"))

    def test_cycle_with_no_weaknesses(self):
        with mock.patch.object(se, "_detect_weaknesses", return_value=[]):
            result = self.engine.run_cycle()
        self.assertEqual(result["actions_applied"], 0)
        self.assertEqual(result["weaknesses"], [])

    def test_stats_and_history_limit(self):
        for _ in range(3):
            with mock.patch.object(se, "_detect_weaknesses", return_value=[_weakness("tool:browser")]):
                self.engine.run_cycle(dry_run=True)
        stats = self.engine.get_stats()
        self.assertEqual(stats["total_cycles"], 3)
        self.assertEqual(stats["total_weaknesses_detected"], 3)
        self.assertEqual(stats["last_cycle_actions"], 0)
        self.assertEqual(len(self.engine.get_history(limit=2)), 2)

    def test_stats_empty(self):
        stats = se.SelfEvolutionEngine().get_stats()
        self.assertEqual(stats["total_cycles"], 0)
        self.assertIsNone(stats["last_cycle"])
        self.assertEqual(stats["last_cycle_actions"], 0)

    def test_load_log(self):
        log = self.dir / "evolution" / "history.jsonl"
        log.parent.mkdir(parents=True)
        entry = {
            "timestamp": "t",
            "cycle_id": 1,
            "weaknesses_found": [],
            "actions_taken": [],
            "metrics_before": {},
        }
        log.write_text(json.dumps(entry) + "\n", encoding="utf-8")
        engine = se.SelfEvolutionEngine()
        self.assertEqual(engine.get_stats()["total_cycles"], 1)

    def test_load_log_corrupt_line_ignored(self):
        log = self.dir / "evolution" / "history.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("{bad\n", encoding="utf-8")
        self.assertEqual(se.SelfEvolutionEngine().get_stats()["total_cycles"], 0)

    def test_append_log_failure_logged(self):
        (self.dir / "evolution").write_text("x", encoding="utf-8")
        entry = se.EvolutionEntry(
            timestamp="t", cycle_id=1, weaknesses_found=[], actions_taken=[], metrics_before={}
        )
        with mock.patch.object(se.logger, "warning") as warn:
            self.engine._append_log(entry)
        warn.assert_called_once()

    def test_apply_prompt_rewrite_requires_payload(self):
        self.engine._apply_prompt_rewrite(
            se.EvolutionAction(weakness_category="accuracy:x", action_type="prompt_rewrite", description="d", payload={})
        )
        self.assertIsNone(self.engine.get_prompt(""))


class SingletonTests(Base):
    def test_singleton_cached(self):
        with mock.patch.object(se, "_engine", None):
            first = se.get_evolution_engine()
            second = se.get_evolution_engine()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
