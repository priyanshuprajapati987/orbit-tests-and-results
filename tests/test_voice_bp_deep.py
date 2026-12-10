"""Deep tests for orbit/orbit/core/voice_bp.py (Loop 74/6)."""

import base64
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy  # noqa: F401  (keep a real reference so sys.modules patches restore)
from flask import Flask

from orbit.orbit.core import voice_bp as vb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(vb.voice_bp)
        self.client = self.app.test_client()

    def _fake_pydub(self, wav=b"RIFF" + b"0" * 200):
        seg = mock.MagicMock()
        seg.set_frame_rate.return_value = seg
        seg.set_channels.return_value = seg
        seg.set_sample_width.return_value = seg

        def _export(buf, format):
            buf.write(wav)

        seg.export.side_effect = _export
        AudioSegment = mock.MagicMock()
        AudioSegment.from_file.return_value = seg
        pydub = mock.MagicMock()
        pydub.AudioSegment = AudioSegment
        utils = mock.MagicMock()
        utils.which.return_value = "ffmpeg"
        return pydub, utils, AudioSegment


class StatusTests(Base):
    def test_status_ok(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.get_status.return_value = {"running": True}
            body = self.client.get("/api/voice/status").get_json()
        self.assertEqual(body, {"running": True})

    def test_status_error(self):
        with mock.patch.object(vb, "get_voice_pipeline", side_effect=RuntimeError("x")):
            r = self.client.get("/api/voice/status")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Failed to get voice status"})


class ConfigureTests(Base):
    def test_configure_ok(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.configure.return_value = {"tts": "x"}
            body = self.client.post("/api/voice/configure", json={"tts_engine": "e"}).get_json()
            g.return_value.configure.assert_called_once_with(
                tts_engine="e", tts_voice=None, stt_engine=None, wake_word=None
            )
        self.assertEqual(body, {"status": "ok", "config": {"tts": "x"}})

    def test_configure_value_error(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.configure.side_effect = ValueError("bad")
            r = self.client.post("/api/voice/configure", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "bad"})

    def test_configure_generic_error(self):
        with mock.patch.object(vb, "get_voice_pipeline", side_effect=RuntimeError("x")):
            r = self.client.post("/api/voice/configure")
        self.assertEqual(r.status_code, 500)


class SpeakTests(Base):
    def test_speak_requires_text(self):
        r = self.client.post("/api/voice/speak", json={"text": "   "})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "text required"})

    def test_speak_too_long(self):
        r = self.client.post("/api/voice/speak", json={"text": "a" * (vb.MAX_SPEAK_CHARS + 1)})
        self.assertEqual(r.status_code, 400)

    def test_speak_success_with_audio(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g, mock.patch(
            "orbit.orbit.tts.generate_audio", return_value=(b"abc", "audio/mp3")
        ):
            g.return_value._status.tts_voice = "v1"
            body = self.client.post("/api/voice/speak", json={"text": "hello"}).get_json()
            g.return_value._log_history.assert_called_once()
        self.assertEqual(body["engine"], "edge-tts")
        self.assertEqual(body["voice"], "v1")
        self.assertEqual(base64.b64decode(body["audio_base64"]), b"abc")
        self.assertEqual(body["audio_mime"], "audio/mp3")

    def test_speak_success_without_audio(self):
        with mock.patch.object(vb, "get_voice_pipeline"), mock.patch(
            "orbit.orbit.tts.generate_audio", return_value=(b"", "")
        ):
            body = self.client.post("/api/voice/speak", json={"text": "hi", "voice": "v2", "speed": 1}).get_json()
        self.assertNotIn("audio_base64", body)
        self.assertEqual(body["voice"], "v2")

    def test_speak_failure(self):
        with mock.patch.object(vb, "get_voice_pipeline"), mock.patch(
            "orbit.orbit.tts.generate_audio", side_effect=RuntimeError("tts down")
        ):
            r = self.client.post("/api/voice/speak", json={"text": "hi"})
        self.assertEqual(r.status_code, 500)


class SpeakStreamTests(Base):
    def test_stream_success(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g, mock.patch(
            "orbit.orbit.tts.generate_audio_stream", return_value=iter([b"aa", b""])
        ):
            g.return_value._status.tts_voice = "v1"
            resp = self.client.post("/api/voice/speak/stream", json={"text": "hi"})
            data = resp.get_data(as_text=True)
            g.return_value._log_history.assert_called_once()
        self.assertEqual(resp.mimetype, "text/event-stream")
        self.assertIn("data: ", data)
        self.assertIn('"done": true', data)

    def test_stream_validation(self):
        self.assertEqual(self.client.post("/api/voice/speak/stream", json={"text": ""}).status_code, 400)
        long_text = "a" * (vb.MAX_SPEAK_CHARS + 1)
        self.assertEqual(self.client.post("/api/voice/speak/stream", json={"text": long_text}).status_code, 400)

    def test_stream_failure(self):
        with mock.patch.object(vb, "get_voice_pipeline", side_effect=RuntimeError("x")):
            r = self.client.post("/api/voice/speak/stream", json={"text": "hi"})
        self.assertEqual(r.status_code, 500)


class ListenTests(Base):
    def test_listen_defaults(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.listen.return_value = {"text": None}
            body = self.client.post("/api/voice/listen", json={}).get_json()
            g.return_value.listen.assert_called_once_with(timeout=5, phrase_limit=15, mf_index=None)
        self.assertEqual(body["text"], "")

    def test_listen_clamps_and_passes_index(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.listen.return_value = {"text": "hi"}
            body = self.client.post(
                "/api/voice/listen", json={"timeout": 999, "phrase_limit": 1, "device_index": 3}
            ).get_json()
            g.return_value.listen.assert_called_once_with(timeout=30, phrase_limit=1, mf_index=3)
        self.assertEqual(body["text"], "hi")

    def test_listen_invalid_type(self):
        r = self.client.post("/api/voice/listen", json={"timeout": "abc"})
        self.assertEqual(r.status_code, 400)

    def test_listen_failure(self):
        with mock.patch.object(vb, "get_voice_pipeline", side_effect=RuntimeError("x")):
            r = self.client.post("/api/voice/listen")
        self.assertEqual(r.status_code, 500)


class DeviceTests(Base):
    def test_devices_ok(self):
        with mock.patch("orbit.orbit.stt.list_microphones", return_value=[{"id": 1}]):
            body = self.client.get("/api/voice/devices").get_json()
        self.assertEqual(body, {"devices": [{"id": 1}]})

    def test_devices_error(self):
        with mock.patch("orbit.orbit.stt.list_microphones", side_effect=RuntimeError("x")):
            r = self.client.get("/api/voice/devices")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["devices"], [])

    def test_test_mic(self):
        with mock.patch("orbit.orbit.stt.test_mic", return_value={"ok": True}) as m:
            body = self.client.post("/api/voice/test-mic", json={"device_index": 2}).get_json()
        self.assertEqual(body, {"ok": True})
        m.assert_called_once_with(device_index=2)

    def test_test_mic_error(self):
        with mock.patch("orbit.orbit.stt.test_mic", side_effect=RuntimeError("x")):
            r = self.client.post("/api/voice/test-mic")
        self.assertEqual(r.status_code, 500)

    def test_voices(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.list_voices.return_value = ["a"]
            body = self.client.get("/api/voice/voices").get_json()
        self.assertEqual(body, {"voices": ["a"]})

    def test_voices_error(self):
        with mock.patch.object(vb, "get_voice_pipeline", side_effect=RuntimeError("x")):
            r = self.client.get("/api/voice/voices")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["voices"], [])


class TranscribeTests(Base):
    def _post(self, data, filename="a.wav"):
        return self.client.post("/api/voice/transcribe", data={"audio": (io.BytesIO(data), filename)})

    def test_no_file(self):
        r = self.client.post("/api/voice/transcribe", data={})
        self.assertEqual(r.status_code, 400)

    def test_too_large(self):
        with mock.patch.object(vb, "MAX_AUDIO_BYTES", 10):
            r = self._post(b"x" * 50)
        self.assertEqual(r.status_code, 400)

    def test_too_small(self):
        r = self._post(b"x" * 50)
        self.assertEqual(r.status_code, 400)

    def test_unsupported_format(self):
        r = self._post(b"x" * 200, filename="a.xyz")
        self.assertEqual(r.status_code, 400)

    def test_wav_google_success(self):
        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hello"
        with mock.patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            r = self._post(b"RIFF" + b"0" * 200)
        self.assertEqual(r.get_json(), {"status": "ok", "text": "hello", "engine": "google"})

    def test_wav_vosk_success(self):
        with mock.patch.dict(sys.modules, {"speech_recognition": None}), mock.patch(
            "orbit.orbit.stt._recognize_vosk", return_value="vtext"
        ):
            r = self._post(b"RIFF" + b"0" * 200)
        self.assertEqual(r.get_json(), {"status": "ok", "text": "vtext", "engine": "vosk"})

    def test_wav_vosk_empty(self):
        with mock.patch.dict(sys.modules, {"speech_recognition": None}), mock.patch(
            "orbit.orbit.stt._recognize_vosk", return_value=""
        ):
            r = self._post(b"0" * 200)
        self.assertEqual(r.get_json()["engine"], "none")

    def test_google_failure_falls_back(self):
        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.side_effect = RuntimeError("net")
        with mock.patch.dict(sys.modules, {"speech_recognition": fake_sr}), mock.patch(
            "orbit.orbit.stt._recognize_vosk", return_value="vtext"
        ):
            r = self._post(b"RIFF" + b"0" * 200)
        self.assertEqual(r.get_json()["engine"], "vosk")

    def test_vosk_failure_returns_none(self):
        with mock.patch.dict(sys.modules, {"speech_recognition": None}), mock.patch(
            "orbit.orbit.stt._recognize_vosk", side_effect=RuntimeError("x")
        ):
            r = self._post(b"0" * 200)
        self.assertEqual(r.get_json()["engine"], "none")

    def test_numpy_import_failure_returns_500(self):
        with mock.patch.dict(sys.modules, {"numpy": None}):
            r = self._post(b"x" * 200)
        self.assertEqual(r.status_code, 500)

    def test_nonwav_pydub_success(self):
        pydub, utils, _ = self._fake_pydub()
        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(
            sys.modules, {"pydub": pydub, "pydub.utils": utils, "speech_recognition": fake_sr}
        ):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")

    def test_nonwav_imageio_ffmpeg_converter(self):
        pydub, utils, AudioSegment = self._fake_pydub()
        utils.which.return_value = None
        fake_imageio = mock.MagicMock()
        fake_imageio.get_ffmpeg_exe.return_value = "ffmpeg-exe"
        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(
            sys.modules,
            {
                "pydub": pydub,
                "pydub.utils": utils,
                "imageio_ffmpeg": fake_imageio,
                "speech_recognition": fake_sr,
            },
        ):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")
        self.assertEqual(AudioSegment.converter, "ffmpeg-exe")

    def test_pydub_conversion_error_falls_back_to_ffmpeg(self):
        pydub, utils, AudioSegment = self._fake_pydub()
        AudioSegment.from_file.side_effect = RuntimeError("bad audio")

        def fake_run(cmd, **kw):
            Path(cmd[-1]).write_bytes(b"RIFF" + b"0" * 200)

        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(
            sys.modules, {"pydub": pydub, "pydub.utils": utils, "speech_recognition": fake_sr}
        ), mock.patch("subprocess.run", side_effect=fake_run):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")

    def test_pydub_which_raises_is_ignored(self):
        pydub, utils, _ = self._fake_pydub()
        utils.which.side_effect = RuntimeError("no which")
        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(
            sys.modules, {"pydub": pydub, "pydub.utils": utils, "speech_recognition": fake_sr}
        ):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")

    def test_ffmpeg_fallback_uses_imageio(self):
        pydub, utils, AudioSegment = self._fake_pydub()
        AudioSegment.from_file.side_effect = RuntimeError("bad audio")
        utils.which.return_value = None
        fake_imageio = mock.MagicMock()
        fake_imageio.get_ffmpeg_exe.return_value = "ffmpeg-exe"

        def fake_run(cmd, **kw):
            Path(cmd[-1]).write_bytes(b"RIFF" + b"0" * 200)

        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(
            sys.modules,
            {"pydub": pydub, "pydub.utils": utils, "imageio_ffmpeg": fake_imageio,
             "speech_recognition": fake_sr},
        ), mock.patch("subprocess.run", side_effect=fake_run):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")

    def test_ffmpeg_which_raises_is_ignored(self):
        pydub, utils, AudioSegment = self._fake_pydub()
        AudioSegment.from_file.side_effect = RuntimeError("bad audio")
        utils.which.side_effect = RuntimeError("no which")

        def fake_run(cmd, **kw):
            Path(cmd[-1]).write_bytes(b"RIFF" + b"0" * 200)

        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(
            sys.modules, {"pydub": pydub, "pydub.utils": utils, "speech_recognition": fake_sr}
        ), mock.patch("subprocess.run", side_effect=fake_run):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")

    def test_ffmpeg_fallback_success(self):
        def fake_run(cmd, **kw):
            Path(cmd[-1]).write_bytes(b"RIFF" + b"0" * 200)

        fake_sr = mock.MagicMock()
        fake_sr.Recognizer.return_value.recognize_google.return_value = "hi"
        with mock.patch.dict(sys.modules, {"pydub": None, "speech_recognition": fake_sr}), mock.patch(
            "subprocess.run", side_effect=fake_run
        ):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.get_json()["engine"], "google")

    def test_ffmpeg_failure_returns_400(self):
        with mock.patch.dict(sys.modules, {"pydub": None}), mock.patch(
            "subprocess.run", side_effect=OSError("no ffmpeg")
        ), mock.patch.object(vb, "logger"):
            r = self._post(b"x" * 300, filename="a.ogg")
        self.assertEqual(r.status_code, 400)


class HistoryTests(Base):
    def test_history(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.get_history.return_value = [1]
            body = self.client.get("/api/voice/history?limit=5").get_json()
            g.return_value.get_history.assert_called_with(5)
        self.assertEqual(body, {"history": [1]})

    def test_history_unparseable_uses_default(self):
        with mock.patch.object(vb, "get_voice_pipeline") as g:
            g.return_value.get_history.return_value = []
            body = self.client.get("/api/voice/history?limit=abc").get_json()
            g.return_value.get_history.assert_called_with(20)
        self.assertEqual(body, {"history": []})

    def test_history_none_limit_returns_400(self):
        fake = mock.MagicMock()
        fake.args.get.return_value = None
        with self.app.app_context(), mock.patch.object(vb, "request", fake):
            resp, status = vb.voice_history()
        self.assertEqual(status, 400)
        self.assertIn("error", resp.get_json())

    def test_history_error(self):
        with mock.patch.object(vb, "get_voice_pipeline", side_effect=RuntimeError("x")):
            r = self.client.get("/api/voice/history")
        self.assertEqual(r.status_code, 500)


class WakeWordTests(Base):
    def test_train(self):
        with mock.patch("orbit.orbit.wake_word.generate_wake_word_data", return_value={"ok": 1}) as m:
            body = self.client.post(
                "/api/voice/wake-word/train", json={"wake_phrase": "hey", "num_samples": 5}
            ).get_json()
        self.assertEqual(body, {"ok": 1})
        m.assert_called_once_with(wake_phrase="hey", num_samples=5)

    def test_train_bad_num(self):
        with mock.patch("orbit.orbit.wake_word.generate_wake_word_data"):
            r = self.client.post("/api/voice/wake-word/train", json={"num_samples": "bad"})
        self.assertEqual(r.status_code, 400)

    def test_train_error(self):
        with mock.patch("orbit.orbit.wake_word.generate_wake_word_data", side_effect=RuntimeError("x")):
            r = self.client.post("/api/voice/wake-word/train", json={})
        self.assertEqual(r.status_code, 500)

    def test_status(self):
        with mock.patch("orbit.orbit.wake_word.get_training_data_info", return_value={"n": 1}):
            self.assertEqual(self.client.get("/api/voice/wake-word/status").get_json(), {"n": 1})

    def test_status_error(self):
        with mock.patch("orbit.orbit.wake_word.get_training_data_info", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.get("/api/voice/wake-word/status").status_code, 500)


class CloneTests(Base):
    def test_analyze_requires_path(self):
        with mock.patch("orbit.orbit.xtts.analyze_reference_audio"):
            r = self.client.post("/api/voice/clone/analyze", json={})
        self.assertEqual(r.status_code, 400)

    def test_analyze_denied(self):
        with mock.patch("orbit.orbit.xtts.analyze_reference_audio"), mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(False, "no")
        ):
            r = self.client.post("/api/voice/clone/analyze", json={"path": "x"})
        self.assertEqual(r.status_code, 400)

    def test_analyze_success(self):
        with mock.patch("orbit.orbit.xtts.analyze_reference_audio", return_value={"q": 1}), mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")
        ):
            body = self.client.post("/api/voice/clone/analyze", json={"path": "x"}).get_json()
        self.assertEqual(body, {"q": 1})

    def test_analyze_error(self):
        with mock.patch("orbit.orbit.xtts.analyze_reference_audio", side_effect=RuntimeError("x")), mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(True, "ok")
        ):
            r = self.client.post("/api/voice/clone/analyze", json={"path": "x"})
        self.assertEqual(r.status_code, 500)

    def test_analyze_all(self):
        with mock.patch("orbit.orbit.xtts.analyze_all_references", return_value={"a": 1}):
            self.assertEqual(self.client.get("/api/voice/clone/analyze-all").get_json(), {"a": 1})

    def test_analyze_all_error(self):
        with mock.patch("orbit.orbit.xtts.analyze_all_references", side_effect=RuntimeError("x")):
            self.assertEqual(self.client.get("/api/voice/clone/analyze-all").status_code, 500)
