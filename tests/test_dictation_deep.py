"""Deep tests for orbit/orbit/dictation.py (Loop 69)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from orbit.orbit import dictation as dt

_GLOBALS = [
    "_dictation_active",
    "_dictation_callback",
    "_audio_buffer",
    "_recording",
    "_noise_floor",
]


class _Base(unittest.TestCase):
    def setUp(self):
        self._saved = {name: getattr(dt, name) for name in _GLOBALS}
        dt._dictation_active = False
        dt._dictation_callback = None
        dt._audio_buffer = []
        dt._recording = False
        dt._noise_floor = None

    def tearDown(self):
        for name, value in self._saved.items():
            setattr(dt, name, value)


class CalibrationTests(_Base):
    def test_calibrate_success(self):
        arr = np.array([[10], [-10], [20]], dtype=np.int16)
        with mock.patch.object(dt.sd, "rec", return_value=arr):
            dt._calibrate_noise(0.1)
        self.assertAlmostEqual(dt._noise_floor, float(np.abs(arr.flatten()).mean()) * 1.5)

    def test_calibrate_failure_sets_default(self):
        with mock.patch.object(dt.sd, "rec", side_effect=RuntimeError("no mic")):
            dt._calibrate_noise()
        self.assertEqual(dt._noise_floor, 50)

    def test_adaptive_threshold_calibrates_when_missing(self):
        def fake_calibrate():
            dt._noise_floor = 70

        with mock.patch.object(dt, "_calibrate_noise", side_effect=fake_calibrate):
            self.assertEqual(dt._adaptive_threshold(), 70)

    def test_adaptive_threshold_minimum(self):
        dt._noise_floor = 30
        self.assertEqual(dt._adaptive_threshold(), 50)

    def test_adaptive_threshold_existing(self):
        dt._noise_floor = 80
        self.assertEqual(dt._adaptive_threshold(), 80)


class RecordWorkerTests(_Base):
    def _setup_sd(self, sleep_fn):
        holder = {}
        stream = mock.Mock()
        sd = mock.Mock()

        def make_stream(**kwargs):
            holder["cb"] = kwargs["callback"]
            return stream

        sd.InputStream.side_effect = make_stream
        sd.sleep.side_effect = lambda _ms: sleep_fn(holder["cb"])
        return sd, stream, holder

    def _time(self, step):
        state = {"t": 0.0}

        def now():
            state["t"] += step
            return state["t"]

        return now

    def test_empty_buffer_returns_none(self):
        sd, _stream, _ = self._setup_sd(lambda cb: None)
        fake_time = mock.Mock()
        fake_time.time.side_effect = self._time(1.0)
        with mock.patch.object(dt, "sd", sd):
            with mock.patch.object(dt, "time", fake_time):
                with mock.patch.object(dt, "_adaptive_threshold", return_value=100):
                    result = dt._record_worker(timeout=2)
        self.assertIsNone(result)

    def _run_with_audio(self, sample, threshold, timeout):
        def sleep_fn(cb):
            cb(np.full((80, 1), sample, dtype=np.int16), 80, None, None)

        sd, stream, _ = self._setup_sd(sleep_fn)
        fake_time = mock.Mock()
        fake_time.time.side_effect = self._time(1.0)
        with mock.patch.object(dt, "sd", sd):
            with mock.patch.object(dt, "time", fake_time):
                with mock.patch.object(dt, "_adaptive_threshold", return_value=threshold):
                    with mock.patch.object(dt, "_transcribe", return_value="hello") as tr:
                        result = dt._record_worker(timeout=timeout)
        stream.stop.assert_called_once()
        stream.close.assert_called_once()
        return result, tr

    def test_loud_audio_transcribed(self):
        result, tr = self._run_with_audio(1, 0, 8)
        self.assertEqual(result, "hello")
        tr.assert_called_once()

    def test_many_buffers_uses_recent_window(self):
        result, _ = self._run_with_audio(1, 0, 20)
        self.assertEqual(result, "hello")

    def test_quiet_audio_returns_none(self):
        result, tr = self._run_with_audio(0, 100, 10)
        self.assertIsNone(result)
        tr.assert_not_called()

    def test_stream_error_logged(self):
        sd = mock.Mock()
        sd.InputStream.side_effect = RuntimeError("no audio")
        with mock.patch.object(dt, "sd", sd):
            with mock.patch.object(dt, "_adaptive_threshold", return_value=50):
                with mock.patch.object(dt.logger, "error") as err:
                    result = dt._record_worker(timeout=1)
        err.assert_called_once()
        self.assertIsNone(result)


class RecordWorkerEdgeTests(_Base):
    def _run(self, script, timeout, threshold, per_sleep):
        holder = {}
        calls = {"i": 0}
        stream = mock.Mock()
        sd = mock.Mock()

        def make_stream(**kwargs):
            holder["cb"] = kwargs["callback"]
            return stream

        sd.InputStream.side_effect = make_stream

        def sleep_fn(_ms):
            sample = script[min(calls["i"], len(script) - 1)]
            calls["i"] += 1
            for _ in range(per_sleep):
                holder["cb"](np.full((80, 1), sample, dtype=np.int16), 80, None, None)

        sd.sleep.side_effect = sleep_fn
        state = {"t": 0.0}
        fake_time = mock.Mock()

        def now():
            state["t"] += 1.0
            return state["t"]

        fake_time.time.side_effect = now
        with mock.patch.object(dt, "sd", sd):
            with mock.patch.object(dt, "time", fake_time):
                with mock.patch.object(dt, "_adaptive_threshold", return_value=threshold):
                    with mock.patch.object(dt, "_transcribe", return_value="txt") as tr:
                        result = dt._record_worker(timeout=timeout)
        return result, tr

    def test_voice_then_silence_breaks_early(self):
        result, tr = self._run(script=[1, 0, 0, 0], timeout=100, threshold=0, per_sleep=1)
        self.assertEqual(result, "txt")
        tr.assert_called_once()

    def test_long_quiet_audio_returns_none_after_loop(self):
        result, tr = self._run(script=[0], timeout=100, threshold=100, per_sleep=3)
        self.assertIsNone(result)
        tr.assert_not_called()


class TranscribeTests(_Base):
    def _audio(self):
        return np.ones(160, dtype=np.int16)

    def test_google_success(self):
        import speech_recognition as sr

        with mock.patch.object(sr, "Recognizer") as rec_cls:
            rec_cls.return_value.recognize_google.return_value = "hello world"
            self.assertEqual(dt._transcribe(self._audio(), 16000), "Hello world.")

    def test_google_unknown_value_falls_through(self):
        import speech_recognition as sr

        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(sr, "Recognizer") as rec_cls:
            rec_cls.return_value.recognize_google.side_effect = sr.UnknownValueError
            with mock.patch.object(dt, "app_root", return_value=tmp):
                self.assertIsNone(dt._transcribe(self._audio(), 16000))

    def test_google_exception_warns_then_falls_through(self):
        import speech_recognition as sr

        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(sr, "Recognizer") as rec_cls:
            rec_cls.return_value.recognize_google.side_effect = RuntimeError("network")
            with mock.patch.object(dt, "app_root", return_value=tmp):
                with mock.patch.object(dt.logger, "warning") as warn:
                    self.assertIsNone(dt._transcribe(self._audio(), 16000))
        warn.assert_called_once()

    def test_sr_import_failure_uses_vosk(self):
        tmp = Path(tempfile.mkdtemp())
        model_dir = tmp / "models" / "vosk-model-small-en-us-0.15"
        model_dir.mkdir(parents=True)
        with mock.patch.dict(sys.modules, {"speech_recognition": None}):
            with mock.patch.object(dt, "app_root", return_value=tmp):
                with mock.patch("vosk.Model"):
                    with mock.patch("vosk.KaldiRecognizer") as rec_cls:
                        rec_cls.return_value.AcceptWaveform.return_value = True
                        rec_cls.return_value.Result.return_value = json.dumps({"text": "hi there"})
                        self.assertEqual(dt._transcribe(self._audio(), 16000), "Hi there.")

    def test_vosk_empty_text_returns_none(self):
        import speech_recognition as sr

        tmp = Path(tempfile.mkdtemp())
        (tmp / "models" / "vosk-model-small-en-us-0.15").mkdir(parents=True)
        with mock.patch.object(sr, "Recognizer") as rec_cls:
            rec_cls.return_value.recognize_google.side_effect = sr.UnknownValueError
            with mock.patch.object(dt, "app_root", return_value=tmp):
                with mock.patch("vosk.Model"):
                    with mock.patch("vosk.KaldiRecognizer") as rec_cls2:
                        rec_cls2.return_value.AcceptWaveform.return_value = True
                        rec_cls2.return_value.Result.return_value = json.dumps({"text": ""})
                        self.assertIsNone(dt._transcribe(self._audio(), 16000))

    def test_vosk_reject_returns_none(self):
        import speech_recognition as sr

        tmp = Path(tempfile.mkdtemp())
        (tmp / "models" / "vosk-model-small-en-us-0.15").mkdir(parents=True)
        with mock.patch.object(sr, "Recognizer") as rec_cls:
            rec_cls.return_value.recognize_google.side_effect = sr.UnknownValueError
            with mock.patch.object(dt, "app_root", return_value=tmp):
                with mock.patch("vosk.Model"):
                    with mock.patch("vosk.KaldiRecognizer") as rec_cls2:
                        rec_cls2.return_value.AcceptWaveform.return_value = False
                        self.assertIsNone(dt._transcribe(self._audio(), 16000))

    def test_vosk_exception_warns(self):
        import speech_recognition as sr

        tmp = Path(tempfile.mkdtemp())
        (tmp / "models" / "vosk-model-small-en-us-0.15").mkdir(parents=True)
        with mock.patch.object(sr, "Recognizer") as rec_cls:
            rec_cls.return_value.recognize_google.side_effect = sr.UnknownValueError
            with mock.patch.object(dt, "app_root", return_value=tmp):
                with mock.patch("vosk.Model", side_effect=RuntimeError("bad model")):
                    with mock.patch.object(dt.logger, "warning") as warn:
                        self.assertIsNone(dt._transcribe(self._audio(), 16000))
        warn.assert_called_once()


class AutoPunctuateTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(dt._auto_punctuate(""), "")

    def test_adds_period_and_capitalizes(self):
        self.assertEqual(dt._auto_punctuate("hello"), "Hello.")

    def test_keeps_existing_punctuation(self):
        self.assertEqual(dt._auto_punctuate("hello!"), "Hello!")

    def test_strips_whitespace(self):
        self.assertEqual(dt._auto_punctuate("  hi there  "), "Hi there.")


class DictationControlTests(_Base):
    def _run_start(self, worker_result, callback):
        with mock.patch.object(dt, "_calibrate_noise"):
            with mock.patch.object(dt, "_record_worker", return_value=worker_result):
                with mock.patch.object(dt.threading, "Thread") as thread_cls:
                    thread_cls.return_value.start.side_effect = lambda: thread_cls.call_args.kwargs["target"]()
                    dt.start_dictation(callback=callback)

    def test_start_invokes_callback_with_text(self):
        calls = []
        self._run_start("hello", calls.append)
        self.assertEqual(calls, ["hello"])
        self.assertFalse(dt._dictation_active)

    def test_start_invokes_callback_with_none(self):
        calls = []
        self._run_start(None, calls.append)
        self.assertEqual(calls, [None])

    def test_start_without_callback(self):
        self._run_start("hello", None)
        self.assertFalse(dt._dictation_active)

    def test_start_already_active(self):
        dt._dictation_active = True
        with mock.patch.object(dt.threading, "Thread") as thread_cls:
            dt.start_dictation()
        thread_cls.assert_not_called()

    def test_stop_and_is_dictating(self):
        dt._dictation_active = True
        self.assertTrue(dt.is_dictating())
        dt.stop_dictation()
        self.assertFalse(dt.is_dictating())


class PasteTests(_Base):
    def test_paste_success(self):
        fake_time = mock.Mock()
        with mock.patch.object(dt, "time", fake_time):
            with mock.patch("pyperclip.copy") as copy:
                with mock.patch("keyboard.press_and_release") as press:
                    self.assertTrue(dt.paste_text("hi"))
        copy.assert_called_once_with("hi")
        press.assert_called_once_with("ctrl+v")

    def test_paste_without_keyboard_module(self):
        fake_time = mock.Mock()
        with mock.patch.object(dt, "time", fake_time):
            with mock.patch("pyperclip.copy") as copy:
                with mock.patch.dict(sys.modules, {"keyboard": None}):
                    self.assertTrue(dt.paste_text("hi"))
        copy.assert_called_once_with("hi")

    def test_paste_retries_after_copy_error(self):
        fake_time = mock.Mock()
        with mock.patch.object(dt, "time", fake_time):
            with mock.patch("pyperclip.copy", side_effect=[RuntimeError("x"), None]) as copy:
                self.assertTrue(dt.paste_text("hi"))
        self.assertEqual(copy.call_count, 2)

    def test_paste_fails_when_clipboard_unavailable(self):
        fake_time = mock.Mock()
        with mock.patch.object(dt, "time", fake_time):
            with mock.patch("pyperclip.copy", side_effect=RuntimeError("no clipboard")):
                self.assertFalse(dt.paste_text("hi"))


if __name__ == "__main__":
    unittest.main()
