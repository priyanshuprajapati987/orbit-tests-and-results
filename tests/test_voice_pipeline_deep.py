"""Deep tests for orbit/orbit/core/voice_pipeline.py (Loop 48/1)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import voice_pipeline as vp


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(vp, "DATA_DIR", self.d / "voice")
        self.patch.start()
        self.p = vp.VoicePipeline()

    def tearDown(self):
        self.patch.stop()


class SpeakTests(Base):
    def test_speak_ok(self):
        with mock.patch("orbit.orbit.tts.set_engine") as se, \
                mock.patch("orbit.orbit.tts.speak") as sp:
            r = self.p.speak("hello world")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["engine"], "edge-tts")
        self.assertEqual(r["voice"], "en-GB-RyanNeural")
        self.assertIn("latency_ms", r)
        se.assert_called_once_with("edge-tts")
        sp.assert_called_once()
        self.assertEqual(self.p._status.last_spoken, "hello world")

    def test_speak_pyttsx3(self):
        self.p._status.tts_engine = "pyttsx3"
        with mock.patch("orbit.orbit.tts.set_engine") as se, \
                mock.patch("orbit.orbit.tts.speak"):
            self.p.speak("x", voice="v", speed=1, sentiment="happy")
        se.assert_called_once_with("pyttsx3")

    def test_speak_xtts_no_engine_switch(self):
        self.p._status.tts_engine = "xtts"
        with mock.patch("orbit.orbit.tts.set_engine") as se, \
                mock.patch("orbit.orbit.tts.speak"):
            self.p.speak("x")
        se.assert_not_called()

    def test_speak_error(self):
        with mock.patch("orbit.orbit.tts.speak", side_effect=RuntimeError("no audio")):
            r = self.p.speak("hello")
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error"], "no audio")
        self.assertFalse(self.p._status.speaking)

    def test_speak_truncates_last_spoken(self):
        with mock.patch("orbit.orbit.tts.speak"):
            self.p.speak("a" * 500)
        self.assertEqual(len(self.p._status.last_spoken), 200)

    def test_speak_history(self):
        with mock.patch("orbit.orbit.tts.speak"):
            self.p.speak("hi")
        h = self.p.get_history()
        self.assertEqual(h[0]["action"], "speak")
        self.assertEqual(h[0]["engine"], "edge-tts")


class ListenTests(Base):
    def test_listen_ok(self):
        with mock.patch("orbit.orbit.stt.listen", return_value="hello there") as ls:
            r = self.p.listen(timeout=3, phrase_limit=10, mf_index=0)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["text"], "hello there")
        self.assertEqual(self.p._status.last_heard, "hello there")
        ls.assert_called_once_with(timeout=3, phrase_limit=10, mf_index=0)
        self.assertFalse(self.p._status.listening)

    def test_listen_error(self):
        with mock.patch("orbit.orbit.stt.listen", side_effect=OSError("mic")):
            r = self.p.listen()
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error"], "mic")


class StatusConfigTests(Base):
    def test_get_status(self):
        s = self.p.get_status()
        self.assertEqual(s["tts_engine"], "edge-tts")
        self.assertEqual(s["history_count"], 0)
        self.assertGreaterEqual(s["uptime_seconds"], 0)

    def test_configure_all(self):
        s = self.p.configure(tts_engine="pyttsx3", tts_voice=" en-US-A ",
                             stt_engine="vosk", wake_word=" hey ")
        self.assertEqual(s["tts_engine"], "pyttsx3")
        self.assertEqual(s["tts_voice"], "en-US-A")
        self.assertEqual(s["stt_engine"], "vosk")
        self.assertEqual(s["wake_word"], "hey")

    def test_configure_empty_values_ignored(self):
        s = self.p.configure(tts_engine="", tts_voice="", stt_engine="", wake_word="")
        self.assertEqual(s["tts_engine"], "edge-tts")

    def test_configure_bad_tts_engine(self):
        with self.assertRaises(ValueError):
            self.p.configure(tts_engine="evil; rm -rf")

    def test_configure_bad_voice(self):
        with self.assertRaises(ValueError):
            self.p.configure(tts_voice="   ")
        with self.assertRaises(ValueError):
            self.p.configure(tts_voice="v" * 130)
        with self.assertRaises(ValueError):
            self.p.configure(tts_voice=123)

    def test_configure_bad_stt_engine(self):
        with self.assertRaises(ValueError):
            self.p.configure(stt_engine="sphinx")

    def test_configure_bad_wake_word(self):
        with self.assertRaises(ValueError):
            self.p.configure(wake_word="  ")
        with self.assertRaises(ValueError):
            self.p.configure(wake_word="w" * 100)
        with self.assertRaises(ValueError):
            self.p.configure(wake_word=42)


class HistoryTests(Base):
    def test_limit_coercion(self):
        for i in range(5):
            self.p._log_history("speak", f"t{i}", 1.0, "edge-tts")
        self.assertEqual(len(self.p.get_history("bad")), 5)
        self.assertEqual(len(self.p.get_history(None)), 5)
        self.assertEqual(len(self.p.get_history(0)), 1)
        self.assertEqual(len(self.p.get_history(9999)), 5)

    def test_history_capped(self):
        for i in range(250):
            self.p._log_history("speak", "x", 1, "e")
        self.assertEqual(len(self.p._history), 200)

    def test_log_history_empty_text(self):
        self.p._log_history("listen", "", 1, "google")
        self.assertEqual(self.p._history[-1]["text"], "")

    def test_log_history_truncates(self):
        self.p._log_history("listen", "b" * 500, 1, "google")
        self.assertEqual(len(self.p._history[-1]["text"]), 200)


class VoicesTests(Base):
    def test_list_voices(self):
        with mock.patch("orbit.orbit.config.TTS_VOICES", {"A": "a1"}):
            self.assertEqual(self.p.list_voices(), [{"label": "A", "id": "a1"}])

    def test_list_voices_error(self):
        with mock.patch.dict("sys.modules", {"orbit.orbit.config": None}):
            self.assertEqual(self.p.list_voices(), [])


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(vp, "DATA_DIR", Path(tempfile.mkdtemp())), \
                mock.patch.object(vp, "_instance", None):
            a = vp.get_voice_pipeline()
            b = vp.get_voice_pipeline()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
