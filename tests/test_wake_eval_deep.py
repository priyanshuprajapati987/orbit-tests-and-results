"""Deep tests for orbit/orbit/core/wake_eval.py (Loop 48/4)."""
import math
import sys
import unittest
from unittest import mock

from orbit.orbit.core import wake_eval as we


class SignalTests(unittest.TestCase):
    def test_sine_wave(self):
        s = we._sine_wave(440, 30, amplitude=0.5)
        self.assertEqual(len(s), int(we.SAMPLE_RATE * 30 / 1000))
        self.assertTrue(all(isinstance(x, int) for x in s))
        self.assertLessEqual(max(abs(x) for x in s), 32767)

    def test_noise_deterministic(self):
        a = we._noise(30, amplitude=0.3)
        b = we._noise(30, amplitude=0.3)
        self.assertEqual(a, b)
        self.assertEqual(len(a), int(we.SAMPLE_RATE * 30 / 1000))

    def test_silence(self):
        s = we._silence(30)
        self.assertEqual(len(s), int(we.SAMPLE_RATE * 30 / 1000))
        self.assertTrue(all(v == 0 for v in s))

    def test_speech_like(self):
        s = we._speech_like(60)
        self.assertEqual(len(s), int(we.SAMPLE_RATE * 60 / 1000))
        self.assertTrue(any(v != 0 for v in s))


class FrameTests(unittest.TestCase):
    def test_to_frames(self):
        frames = we._to_frames(list(range(960)), frame_size=480)
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0], list(range(480)))

    def test_to_frames_too_short(self):
        self.assertEqual(we._to_frames([1, 2, 3], frame_size=480), [])

    def test_frame_energy_empty(self):
        self.assertEqual(we._frame_energy([]), 0.0)

    def test_frame_energy(self):
        self.assertEqual(we._frame_energy([3, 4]), 3.5355339059327378)
        self.assertAlmostEqual(we._frame_energy([0, 0, 0]), 0.0)

    def test_confidence_empty(self):
        self.assertEqual(we._compute_confidence([], 100), 0.0)

    def test_confidence_all_above(self):
        frames = [[1000] * 480, [1000] * 480]
        c = we._compute_confidence(frames, 200)
        self.assertGreater(c, 0.9)

    def test_confidence_none_above(self):
        frames = [[0] * 480]
        c = we._compute_confidence(frames, 5000)
        self.assertEqual(c, 0.0)


class EvalTests(unittest.TestCase):
    def test_default_sweep(self):
        r = we.run_far_frr_eval()
        self.assertEqual(r["n_positive"], 8)
        self.assertEqual(r["n_negative"], 4)
        self.assertEqual(len(r["sweep_results"]), 7 * 7)
        self.assertIsNotNone(r["best_operating_point"])
        self.assertIsNone(r["default_point"])
        self.assertIn("Best EER=", r["summary"])

    def test_custom_thresholds(self):
        r = we.run_far_frr_eval(energy_thresholds=[300], confidence_thresholds=[0.5])
        self.assertEqual(len(r["sweep_results"]), 1)
        self.assertIsNone(r["default_point"])
        self.assertEqual(r["best_operating_point"]["energy_threshold"], 300)

    def test_empty_sweep_summary(self):
        r = we.run_far_frr_eval(energy_thresholds=[], confidence_thresholds=[0.5])
        self.assertIsNone(r["best_operating_point"])
        self.assertEqual(r["summary"], "no results")

    def test_result_keys(self):
        r = we.run_far_frr_eval(energy_thresholds=[500], confidence_thresholds=[0.7])
        entry = r["sweep_results"][0]
        self.assertEqual(set(entry), {"energy_threshold", "confidence_threshold", "far", "frr", "eer"})
        self.assertIsNotNone(r["default_point"])


class ConfigTests(unittest.TestCase):
    def test_current_config(self):
        cfg = we.get_current_config()
        self.assertIn("energy_threshold", cfg)
        self.assertIn("oww_threshold", cfg)

    def test_config_import_error(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.wake_word": None}):
            self.assertEqual(we.get_current_config(), {})


if __name__ == "__main__":
    unittest.main()
