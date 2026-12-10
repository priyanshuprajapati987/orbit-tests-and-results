"""Deep tests for orbit/orbit/core/mood_detector.py (Loop 75/3)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import mood_detector as md
from orbit.orbit.core.mood_detector import EnergyLevel, InputSignal, MoodLevel


def _signal(speed=1.0, latency=30.0, length=50, errors=0.0):
    return InputSignal(
        timestamp=1.0,
        typing_speed=speed,
        message_length=length,
        response_latency=latency,
        backspace_rate=errors,
        is_user=True,
    )


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(md, "DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.detector = md.MoodDetector()

    def feed(self, *signals):
        self.detector._signals.extend(signals)

    def at_hour(self, hour="12"):
        return mock.patch.object(md.time, "strftime", return_value=hour)


class DataclassTests(unittest.TestCase):
    def test_mood_state_to_dict(self):
        state = md.MoodState("neutral", "medium", 0.3, 1, 5.0, False, "none")
        d = state.to_dict()
        self.assertEqual(d["mood"], "neutral")
        self.assertEqual(d["auto_handle_level"], "none")


class KeystrokeTests(Base):
    def test_record_keystroke_starts_timer(self):
        self.assertEqual(self.detector._typing_start, 0)
        self.detector.record_keystroke("a")
        self.assertGreater(self.detector._typing_start, 0)
        self.assertEqual(self.detector._typing_chars, 1)

    def test_record_keystroke_keeps_start(self):
        self.detector.record_keystroke("a")
        start = self.detector._typing_start
        self.detector.record_keystroke("b")
        self.assertEqual(self.detector._typing_start, start)
        self.assertEqual(self.detector._typing_chars, 2)

    def test_record_message_no_typing_start(self):
        self.detector.record_message_sent("hello")
        self.assertEqual(self.detector._session_signals, 1)
        signal = list(self.detector._signals)[-1]
        self.assertAlmostEqual(signal.typing_speed, 0.0)
        self.assertEqual(signal.response_latency, 30.0)

    def test_record_message_with_typing(self):
        self.detector.record_keystroke("a")
        self.detector.record_keystroke("b")
        self.detector.record_message_sent("ab" * 10, backspaces=3)
        signal = list(self.detector._signals)[-1]
        self.assertGreater(signal.typing_speed, 0)
        self.assertEqual(self.detector._typing_start, 0)
        self.assertEqual(self.detector._typing_chars, 0)
        self.assertAlmostEqual(signal.backspace_rate, 15.0)

    def test_record_message_clamps_latency(self):
        self.detector._last_user_input = 1.0
        with mock.patch.object(md.time, "time", return_value=1000.0):
            self.detector.record_message_sent("x" * 10, backspaces=1000)
        signal = list(self.detector._signals)[-1]
        self.assertEqual(signal.response_latency, 300.0)
        self.assertEqual(signal.backspace_rate, 100.0)

    def test_orbit_response_is_noop(self):
        self.assertIsNone(self.detector.record_orbit_response(12.5))


class MoodStateTests(Base):
    def test_get_mood(self):
        body = self.detector.get_mood()
        self.assertEqual(body["mood"], "neutral")
        self.assertEqual(body["energy"], "medium")
        self.assertFalse(body["should_handle_gently"])
        self.assertEqual(body["auto_handle_level"], "critical_only")

    def test_get_mood_gentle(self):
        self.detector._current_mood = MoodLevel.STRESSED
        body = self.detector.get_mood()
        self.assertTrue(body["should_handle_gently"])
        self.assertEqual(body["auto_handle_level"], "full")

    def test_get_stats_empty(self):
        stats = self.detector.get_stats()
        self.assertEqual(stats["avg_typing_speed"], 0.0)
        self.assertEqual(stats["avg_response_latency"], 0.0)
        self.assertEqual(stats["mood_history"], [])

    def test_get_stats_with_history(self):
        self.feed(_signal(speed=2.0), _signal(speed=4.0))
        self.detector._mood_history.append({"mood": "x"})
        stats = self.detector.get_stats()
        self.assertEqual(stats["signals_total"], 0)
        self.assertAlmostEqual(stats["avg_typing_speed"], 3.0)
        self.assertEqual(stats["mood_history"], [{"mood": "x"}])

    def test_get_history_limits(self):
        self.feed(_signal(), _signal(), _signal())
        self.assertEqual(len(self.detector.get_history(limit=2)), 2)

    def test_force_mood_valid(self):
        self.detector.force_mood("tired", energy="low")
        self.assertEqual(self.detector._current_mood, MoodLevel.TIRED)
        self.assertEqual(self.detector._current_energy, EnergyLevel.LOW)
        self.assertEqual(self.detector._mood_history[-1]["source"], "manual")

    def test_force_mood_invalid_values_ignored(self):
        self.detector.force_mood("nonsense", energy="nonsense")
        self.assertEqual(self.detector._current_mood, MoodLevel.NEUTRAL)
        self.assertEqual(self.detector._current_energy, EnergyLevel.MEDIUM)
        self.assertEqual(self.detector._mood_history[-1]["source"], "manual")

    def test_force_mood_without_energy(self):
        self.detector._current_energy = EnergyLevel.HIGH
        self.detector.force_mood("focused")
        self.assertEqual(self.detector._current_energy, EnergyLevel.HIGH)


class AdaptationRulesTests(Base):
    def _rules_for(self, mood, energy="medium"):
        self.detector._current_mood = MoodLevel(mood)
        self.detector._current_energy = EnergyLevel(energy)
        return self.detector.get_adaptation_rules()

    def test_energized(self):
        rules = self._rules_for("energized")
        self.assertEqual(rules["interrupt_frequency"], "more")
        self.assertEqual(rules["detail_level"], "detailed")

    def test_high_energy_branch(self):
        rules = self._rules_for("neutral", "high")
        self.assertEqual(rules["interrupt_frequency"], "more")

    def test_focused(self):
        rules = self._rules_for("focused")
        self.assertEqual(rules["interrupt_frequency"], "less")
        self.assertFalse(rules["proactive_alerts"])

    def test_tired(self):
        rules = self._rules_for("tired")
        self.assertTrue(rules["auto_handle_routine"])
        self.assertEqual(rules["tone"], "gentle")

    def test_stressed(self):
        rules = self._rules_for("stressed")
        self.assertEqual(rules["interrupt_frequency"], "critical_only")
        self.assertEqual(rules["tone"], "calm")

    def test_bored(self):
        rules = self._rules_for("bored")
        self.assertEqual(rules["interrupt_frequency"], "more")
        self.assertEqual(rules["detail_level"], "engaging")

    def test_neutral_default(self):
        rules = self._rules_for("neutral")
        self.assertEqual(rules["tone"], "professional")
        self.assertEqual(rules["detail_level"], "normal")


class ComputeMoodTests(Base):
    def _mood_for(self, hour, *signals):
        self.detector._signals.clear()
        self.detector._current_mood = MoodLevel.NEUTRAL
        self.feed(*signals)
        with self.at_hour(hour):
            self.detector._compute_mood()
        return self.detector._current_mood, self.detector._current_energy

    def test_needs_two_signals(self):
        self.feed(_signal(speed=5.0))
        self.detector._compute_mood()
        self.assertEqual(self.detector._current_mood, MoodLevel.NEUTRAL)

    def test_energized(self):
        mood, energy = self._mood_for("12", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        self.assertEqual(mood, MoodLevel.ENERGIZED)
        self.assertEqual(energy, EnergyLevel.HIGH)

    def test_focused(self):
        mood, energy = self._mood_for("12", _signal(2.0, 30.0, 50), _signal(2.0, 30.0, 50))
        self.assertEqual(mood, MoodLevel.FOCUSED)
        self.assertEqual(energy, EnergyLevel.MEDIUM)

    def test_neutral(self):
        mood, _ = self._mood_for("12", _signal(1.0, 40.0, 25, 10), _signal(1.0, 40.0, 25, 10))
        self.assertEqual(mood, MoodLevel.NEUTRAL)

    def test_tired(self):
        mood, energy = self._mood_for("12", _signal(0.5, 50.0, 10, 10), _signal(0.5, 50.0, 10, 10))
        self.assertEqual(mood, MoodLevel.TIRED)
        self.assertEqual(energy, EnergyLevel.LOW)

    def test_bored(self):
        mood, energy = self._mood_for("12", _signal(0.0, 120.0, 0, 100), _signal(0.0, 120.0, 0, 100))
        self.assertEqual(mood, MoodLevel.BORED)
        self.assertEqual(energy, EnergyLevel.LOW)

    def test_stressed_override(self):
        mood, energy = self._mood_for("12", _signal(5.0, 0.0, 100, 50), _signal(5.0, 0.0, 100, 50))
        self.assertEqual(mood, MoodLevel.STRESSED)
        self.assertEqual(energy, EnergyLevel.HIGH)

    def test_late_night_factor(self):
        mood, _ = self._mood_for("23", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        # 1.0 * 0.6 = 0.6 -> focused
        self.assertEqual(mood, MoodLevel.FOCUSED)

    def test_morning_factor(self):
        mood, _ = self._mood_for("06", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        self.assertEqual(mood, MoodLevel.ENERGIZED)

    def test_afternoon_factor(self):
        mood, _ = self._mood_for("14", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        self.assertEqual(mood, MoodLevel.FOCUSED)

    def test_evening_factor(self):
        mood, _ = self._mood_for("20", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        self.assertEqual(mood, MoodLevel.ENERGIZED)

    def test_confidence_capped(self):
        self.detector._session_signals = 100
        self._mood_for("12", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        self.assertEqual(self.detector._confidence, 0.95)

    def test_mood_history_on_change(self):
        self.detector._current_mood = MoodLevel.BORED
        self._mood_for("12", _signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        self.assertEqual(self.detector._mood_history[-1]["mood"], "energized")

    def test_mood_history_not_appended_without_change(self):
        self.detector._signals.clear()
        self.detector._current_mood = MoodLevel.ENERGIZED
        self.feed(_signal(5.0, 0.0, 100), _signal(5.0, 0.0, 100))
        with self.at_hour("12"):
            self.detector._compute_mood()
        self.assertEqual(list(self.detector._mood_history), [])


class AutoHandleTests(Base):
    def test_levels(self):
        cases = {
            "tired": "full",
            "stressed": "full",
            "bored": "critical_only",
            "neutral": "critical_only",
            "focused": "none",
            "energized": "none",
        }
        for mood, expected in cases.items():
            self.detector._current_mood = MoodLevel(mood)
            self.assertEqual(self.detector._auto_handle_level(), expected)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(md, "DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_save_state(self):
        detector = md.MoodDetector()
        detector._current_mood = MoodLevel.FOCUSED
        detector._current_energy = EnergyLevel.HIGH
        detector._save_state()
        saved = json.loads((self.dir / "mood_state.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["mood"], "focused")
        self.assertEqual(saved["energy"], "high")

    def test_save_state_failure(self):
        detector = md.MoodDetector()
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(md.logger, "error") as err:
            detector._save_state()
        err.assert_called_once()

    def test_load_recent_state(self):
        (self.dir / "mood_state.json").write_text(
            json.dumps(
                {"mood": "tired", "energy": "low", "confidence": 0.7, "last_update": md.time.time()}
            ),
            encoding="utf-8",
        )
        detector = md.MoodDetector()
        self.assertEqual(detector._current_mood, MoodLevel.TIRED)
        self.assertEqual(detector._current_energy, EnergyLevel.LOW)
        self.assertEqual(detector._confidence, 0.7)

    def test_load_stale_state_ignored(self):
        (self.dir / "mood_state.json").write_text(
            json.dumps({"mood": "tired", "energy": "low", "last_update": md.time.time() - 10000}),
            encoding="utf-8",
        )
        detector = md.MoodDetector()
        self.assertEqual(detector._current_mood, MoodLevel.NEUTRAL)

    def test_load_string_timestamp(self):
        (self.dir / "mood_state.json").write_text(
            json.dumps({"mood": "bored", "energy": "low", "last_update": str(md.time.time())}),
            encoding="utf-8",
        )
        detector = md.MoodDetector()
        self.assertEqual(detector._current_mood, MoodLevel.BORED)

    def test_load_corrupt_state_ignored(self):
        (self.dir / "mood_state.json").write_text("not-json", encoding="utf-8")
        detector = md.MoodDetector()
        self.assertEqual(detector._current_mood, MoodLevel.NEUTRAL)

    def test_load_invalid_enum_ignored(self):
        (self.dir / "mood_state.json").write_text(
            json.dumps({"mood": "bogus", "energy": "bogus", "last_update": md.time.time()}),
            encoding="utf-8",
        )
        detector = md.MoodDetector()
        self.assertEqual(detector._current_mood, MoodLevel.NEUTRAL)

    def test_load_no_file(self):
        detector = md.MoodDetector()
        self.assertEqual(detector._current_mood, MoodLevel.NEUTRAL)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(md, "_instance", None), \
                mock.patch.object(md.MoodDetector, "__init__", return_value=None):
            first = md.get_mood_detector()
            self.assertIs(first, md.get_mood_detector())
