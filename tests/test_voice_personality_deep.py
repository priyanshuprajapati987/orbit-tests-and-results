"""Deep tests for orbit/orbit/core/voice_personality.py (Loop 46/3)."""
import os, unittest
from unittest import mock
from orbit.orbit.core import voice_personality as vp

class Tests(unittest.TestCase):
    def setUp(self):
        with mock.patch.dict(os.environ, {"VOICE_PERSONALITY": "1"}):
            self.v = vp.VoicePersonality()

    def test_disabled_env(self):
        with mock.patch.dict(os.environ, {"VOICE_PERSONALITY": "0"}):
            v = vp.VoicePersonality()
        self.assertFalse(v.is_enabled())
        with mock.patch.dict(os.environ, {"VOICE_PERSONALITY": "false"}):
            v = vp.VoicePersonality()
        self.assertFalse(v.is_enabled())
        with mock.patch.dict(os.environ, {"VOICE_PERSONALITY": "no"}):
            v = vp.VoicePersonality()
        self.assertFalse(v.is_enabled())

    def test_detect_emotion_empty(self):
        self.assertEqual(self.v.detect_emotion(""), "default")
        self.assertEqual(self.v.detect_emotion(None), "default")
        self.assertEqual(self.v.detect_emotion("   "), "default")

    def test_detect_emotion(self):
        self.assertEqual(self.v.detect_emotion("excited wow"), "excited")
        self.assertEqual(self.v.detect_emotion("urgent critical alert"), "serious")
        self.assertEqual(self.v.detect_emotion("calm relax peace"), "calm")
        self.assertEqual(self.v.detect_emotion("sad sorry hurt"), "sad")
        self.assertEqual(self.v.detect_emotion("angry furious mad"), "angry")
        self.assertEqual(self.v.detect_emotion("hello thanks welcome"), "friendly")
        self.assertEqual(self.v.detect_emotion("achieve goal success"), "motivational")
        self.assertEqual(self.v.detect_emotion("sorry understand feel"), "empathetic")
        self.assertEqual(self.v.detect_emotion("hello world"), "default")  # score 1 < 2

    def test_detect_emotion_no_keywords(self):
        with mock.patch.object(vp, "EMOTION_KEYWORDS", {}):
            self.assertEqual(self.v.detect_emotion("anything at all"), "default")

    def test_history_trim_loop(self):
        self.v._max_history = 2
        try:
            for emo in ("happy", "sad", "calm"):
                self.v.set_emotion(emo)
            self.assertEqual(len(self.v._tone_history), 2)
        finally:
            self.v._max_history = 50

    def test_adapt_tone_trim_loop(self):
        self.v._max_history = 2
        try:
            for txt in ("happy happy", "sad sad", "calm calm"):
                self.v.adapt_tone(txt, "resp")
            self.assertEqual(len(self.v._tone_history), 2)
        finally:
            self.v._max_history = 50

    def test_get_voice_config(self):
        cfg = self.v.get_voice_config("happy")
        self.assertEqual(cfg["emotion"], "happy")
        self.assertEqual(cfg["engine"], "edge-tts")
        self.assertEqual(cfg["voice"], "en-US-JennyNeural")
        self.assertEqual(cfg["speed"], 1.1)
        # default current
        self.v.set_emotion("calm")
        cfg2 = self.v.get_voice_config()
        self.assertEqual(cfg2["emotion"], "calm")

    def test_get_voice_config_unknown(self):
        cfg = self.v.get_voice_config("nope")
        self.assertEqual(cfg["emotion"], "nope")
        self.assertEqual(cfg["engine"], "edge-tts")
        self.assertEqual(cfg["voice"], "en-GB-RyanNeural")

    def test_set_emotion(self):
        r = self.v.set_emotion("happy")
        self.assertTrue(r["success"])
        self.assertEqual(r["emotion"], "happy")
        self.assertIn("config", r)
        # unknown
        r2 = self.v.set_emotion("nope")
        self.assertFalse(r2["success"])
        self.assertIn("error", r2)
        # non-str
        r3 = self.v.set_emotion(123)
        self.assertFalse(r3["success"])

    def test_set_emotion_history_cap(self):
        for i in range(55):
            self.v.set_emotion("happy")
        self.assertEqual(len(self.v._tone_history), 50)

    def test_adapt_tone(self):
        r = self.v.adapt_tone("excited wow", "response text")
        self.assertEqual(r["emotion"], "excited")
        self.assertIn("voice_config", r)
        self.assertEqual(r["response"], "response text")
        self.assertEqual(self.v._current_emotion, "excited")

    def test_adapt_tone_non_str(self):
        r = self.v.adapt_tone(None, "resp")
        self.assertEqual(r["emotion"], "default")
        # safe_text = str(None or "") = ""
        self.assertEqual(self.v._tone_history[-1]["input_text"], "")

    def test_get_history(self):
        self.v.set_emotion("happy")
        self.v.set_emotion("sad")
        h = self.v.get_history(limit=1)
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["emotion"], "sad")
    def test_get_history_bad_limit(self):
        self.v.set_emotion("happy")
        h = self.v.get_history(limit="abc")
        self.assertEqual(len(h), 1)
        h2 = self.v.get_history(limit=0)
        self.assertEqual(len(h2), 1)
        h3 = self.v.get_history(limit=1000)
        self.assertEqual(len(h3), 1)

    def test_get_stats(self):
        self.v.set_emotion("happy")
        self.v.set_emotion("happy")
        s = self.v.get_stats()
        self.assertTrue(s["enabled"])
        self.assertEqual(s["total_interactions"], 2)
        self.assertEqual(s["emotion_distribution"]["happy"], 2)
        self.assertEqual(s["most_common"], "happy")
    def test_get_stats_empty(self):
        s = self.v.get_stats()
        self.assertEqual(s["total_interactions"], 0)
        self.assertEqual(s["most_common"], "default")

    def test_reset(self):
        self.v.set_emotion("happy")
        with mock.patch.object(vp, "logger") as lg:
            self.v.reset()
        self.assertEqual(self.v._current_emotion, "default")
        self.assertEqual(self.v._tone_history, [])
        lg.info.assert_called()

    def test_singleton(self):
        vp._personality = None
        a = vp.get_voice_personality(); b = vp.get_voice_personality()
        self.assertIs(a, b)
        vp._personality = None

if __name__ == "__main__":
    unittest.main()
