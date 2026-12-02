"""Deep tests for orbit/orbit/core/voice_personality_bp.py (Loop 53/2)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import voice_personality_bp as vb


class VoicePersonalityBpTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(vb.personality_bp)
        self.client = self.app.test_client()

    def test_blueprint_and_routes(self):
        self.assertEqual(vb.personality_bp.name, "voice_personality")
        self.assertEqual(vb.personality_bp.url_prefix, "/api/voice/personality")
        rules = [r.rule for r in self.app.url_map.iter_rules()]
        for p in ("/api/voice/personality/status", "/api/voice/personality/emotion",
                  "/api/voice/personality/detect", "/api/voice/personality/history",
                  "/api/voice/personality/reset"):
            self.assertIn(p, rules)

    def test_status(self):
        with mock.patch.object(vb, "get_voice_personality") as g:
            g.return_value.is_enabled.return_value = True
            g.return_value._current_emotion = "happy"
            g.return_value.get_stats.return_value = {"n": 1}
            body = self.client.get("/api/voice/personality/status").get_json()
        self.assertEqual(body, {"enabled": True, "current_emotion": "happy", "stats": {"n": 1}})

    def test_set_emotion(self):
        with mock.patch.object(vb, "get_voice_personality") as g:
            g.return_value.set_emotion.return_value = {"emotion": "sad"}
            self.assertEqual(self.client.post("/api/voice/personality/emotion",
                                              json={"emotion": "sad"}).get_json(), {"emotion": "sad"})
            g.return_value.set_emotion.assert_called_once_with("sad")
            self.client.post("/api/voice/personality/emotion", json={})
            g.return_value.set_emotion.assert_called_with("default")
            self.client.post("/api/voice/personality/emotion")
            g.return_value.set_emotion.assert_called_with("default")

    def test_detect(self):
        with mock.patch.object(vb, "get_voice_personality") as g:
            g.return_value.detect_emotion.return_value = "happy"
            g.return_value.get_voice_config.return_value = {"pitch": 1.2}
            body = self.client.post("/api/voice/personality/detect", json={"text": "yay"}).get_json()
            g.return_value.detect_emotion.assert_called_once_with("yay")
            self.client.post("/api/voice/personality/detect", json={})
            g.return_value.detect_emotion.assert_called_with("")
        self.assertEqual(body, {"emotion": "happy", "voice_config": {"pitch": 1.2}})

    def test_history(self):
        with mock.patch.object(vb, "get_voice_personality") as g:
            g.return_value.get_history.return_value = [{"e": "x"}]
            self.assertEqual(self.client.get("/api/voice/personality/history?limit=5").get_json(),
                             {"history": [{"e": "x"}]})
            self.client.get("/api/voice/personality/history")
            self.client.get("/api/voice/personality/history?limit=500")
        self.assertEqual([c.args[0] for c in g.return_value.get_history.call_args_list], [5, 20, 200])

    def test_history_non_int_400(self):
        fake = mock.MagicMock()
        fake.args.get.return_value = "bad"
        with mock.patch.object(vb, "request", fake), self.app.test_request_context():
            resp, status = vb.personality_history()
        self.assertEqual(status, 400)
        self.assertIn("error", resp.get_json())

    def test_reset(self):
        with mock.patch.object(vb, "get_voice_personality") as g:
            body = self.client.post("/api/voice/personality/reset").get_json()
        self.assertEqual(body, {"success": True, "message": "Voice personality reset"})
        g.return_value.reset.assert_called_once()


if __name__ == "__main__":
    unittest.main()
