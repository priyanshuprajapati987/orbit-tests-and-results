"""Deep tests for orbit/orbit/emotions.py (Loop 44/1)."""
import unittest
from orbit.orbit import emotions as em

class Tests(unittest.TestCase):
    def test_get_emotion_known(self):
        self.assertEqual(em.get_emotion("greeting"), "😊")
    def test_get_emotion_unknown(self):
        self.assertEqual(em.get_emotion("nope"), "")
    def test_add_emotion(self):
        self.assertEqual(em.add_emotion("hello", "greeting"), "😊 hello")
        # text starts with [ -> not prepended
        self.assertEqual(em.add_emotion("[x]", "greeting"), "[x]")
        # unknown key -> no emoji -> text unchanged
        self.assertEqual(em.add_emotion("hello", "nope"), "hello")
    def test_emotion_for_intent(self):
        self.assertEqual(em.emotion_for_intent("computer"), "computer")
        self.assertEqual(em.emotion_for_intent("chat"), "chat")
        self.assertEqual(em.emotion_for_intent("foo"), "chat")
    def test_detect_sentiment(self):
        self.assertEqual(em.detect_sentiment("I love this, amazing!"), "excited")
        self.assertEqual(em.detect_sentiment("urgent alert now"), "serious")
        self.assertEqual(em.detect_sentiment("sad and lonely"), "sad")
        self.assertEqual(em.detect_sentiment("happy love nice"), "happy")
        self.assertEqual(em.detect_sentiment("fuck this"), "angry")
        self.assertEqual(em.detect_sentiment("ok fine sure"), "calm")
        self.assertEqual(em.detect_sentiment("hello world"), "neutral")
    def test_detect_sentiment_tie(self):
        # two sentiments with equal score -> max returns first in dict order
        r = em.detect_sentiment("wow sad")
        self.assertIn(r, ("excited", "sad"))
    def test_get_tts_params_known(self):
        self.assertEqual(em.get_tts_params("excited"), {"rate_delta": "+30%", "pitch_delta": "+10Hz"})
    def test_get_tts_params_unknown(self):
        self.assertEqual(em.get_tts_params("foo"), {"rate_delta": "+0%", "pitch_delta": "+0Hz"})
    def test_agent_label(self):
        self.assertEqual(em.agent_label_for_intent("computer"), "TAS")
        self.assertEqual(em.agent_label_for_intent("news"), "RES")
        self.assertEqual(em.agent_label_for_intent("foo"), "TAS")
    def test_emotions_dict(self):
        self.assertIn("greeting", em.EMOTIONS)
    def test_sentiment_keywords(self):
        self.assertIn("excited", em.SENTIMENT_KEYWORDS)

if __name__ == "__main__":
    unittest.main()
