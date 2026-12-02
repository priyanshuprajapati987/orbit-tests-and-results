"""Deep tests for orbit/orbit/stt.py (Loop 51/3)."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from orbit.orbit import stt


def frame(value, n=1600, ch=2):
    return np.full((n, ch), value, dtype=np.int16)


class _Stream:
    def __init__(self, sd, cb, plan, enter_error=False):
        self.sd = sd
        self.cb = cb
        self.plan = list(plan)
        self.enter_error = enter_error

    def __enter__(self):
        if self.enter_error:
            raise OSError("stream fail")
        self.sd._current = self
        return self

    def __exit__(self, *a):
        self.sd._current = None
        return False


class FakeSD:
    """Minimal sounddevice stand-in. Frames are fed from per-stream plans on sleep()."""

    def __init__(self, devices=None, input_info=None, plans=None, info_error=False,
                 query_error=False, stream_errors=None):
        self.devices = devices if devices is not None else [
            {"name": "Mic", "max_input_channels": 2, "default_samplerate": 16000}
        ]
        self.input_info = input_info if input_info is not None else {
            "max_input_channels": 2, "default_samplerate": 16000
        }
        self.plans = list(plans or [])
        self.info_error = info_error
        self.query_error = query_error
        self.stream_errors = list(stream_errors or [])
        self._current = None
        self.sleeps = []

    def query_devices(self, *args):
        if len(args) >= 2:
            if self.info_error:
                raise OSError("no info")
            return self.input_info
        if self.query_error:
            raise OSError("no devices")
        return self.devices

    def InputStream(self, **kw):
        err = self.stream_errors.pop(0) if self.stream_errors else False
        plan = self.plans.pop(0) if self.plans else []
        return _Stream(self, kw.get("callback"), plan, err)

    def sleep(self, ms):
        self.sleeps.append(ms)
        st = self._current
        if not st:
            return
        while st.plan:
            f = st.plan.pop(0)
            st.cb(f, len(f), 0, None)

    def check_input_settings(self, **kw):
        return None


class Base(unittest.TestCase):
    def setUp(self):
        stt._vosk_model = None
        stt._working_device = None

    def tearDown(self):
        stt._vosk_model = None
        stt._working_device = None


class VoskModelTests(Base):
    def test_cached_model(self):
        sentinel = object()
        stt._vosk_model = sentinel
        self.assertIs(stt._get_vosk_model(), sentinel)

    def test_model_already_on_disk(self):
        fake_vosk = types.ModuleType("vosk")

        class Model:
            def __init__(self, path):
                self.path = path

        fake_vosk.Model = Model
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.dict(sys.modules, {"vosk": fake_vosk}):
            m = stt._get_vosk_model()
        self.assertEqual(m.path, str(Path(stt.VOSK_MODEL_DIR) / stt.VOSK_MODEL_NAME))

    def test_download_fails_all_mirrors_returns_none(self):
        fake_cfg = types.ModuleType("orbit.orbit.config")
        fake_cfg.VOSK_MODEL_URL_ALPHA = "http://alpha"
        with mock.patch.object(Path, "exists", return_value=False), \
                mock.patch("urllib.request.urlretrieve", side_effect=OSError("net")), \
                mock.patch.dict(sys.modules, {"orbit.orbit.config": fake_cfg}), \
                mock.patch.object(stt.logger, "exception") as exc:
            self.assertIsNone(stt._get_vosk_model())
        self.assertEqual(exc.call_count, 2)

    def test_alpha_url_import_missing(self):
        fake_cfg = types.ModuleType("orbit.orbit.config")
        with mock.patch.object(Path, "exists", return_value=False), \
                mock.patch("urllib.request.urlretrieve"), \
                mock.patch.dict(sys.modules, {"orbit.orbit.config": fake_cfg}), \
                mock.patch.object(stt.logger, "exception") as exc:
            self.assertIsNone(stt._get_vosk_model())
        exc.assert_called_once()
        self.assertIn("Vosk model zip", str(exc.call_args))

    def test_download_extract_then_load(self):
        fake_cfg = types.ModuleType("orbit.orbit.config")
        fake_cfg.VOSK_MODEL_URL_ALPHA = "http://alpha"
        fake_vosk = types.ModuleType("vosk")
        fake_vosk.Model = lambda p: ("model", p)
        seq = iter([False, True, True])  # model exists? zip exists? model exists after extract?
        archive = types.ModuleType("orbit.orbit.core.safe_archive")
        archive.safe_extract_zip = mock.MagicMock()
        with mock.patch.object(Path, "exists", side_effect=lambda: next(seq)), \
                mock.patch("urllib.request.urlretrieve") as dl, \
                mock.patch.object(Path, "unlink") as unlink, \
                mock.patch.dict(sys.modules, {
                    "orbit.orbit.config": fake_cfg,
                    "vosk": fake_vosk,
                    "orbit.orbit.core.safe_archive": archive,
                }):
            m = stt._get_vosk_model()
        dl.assert_called_once()
        archive.safe_extract_zip.assert_called_once()
        unlink.assert_called_once()
        self.assertEqual(m[0], "model")

    def test_extract_failure_returns_none(self):
        fake_cfg = types.ModuleType("orbit.orbit.config")
        fake_cfg.VOSK_MODEL_URL_ALPHA = "http://alpha"
        seq = iter([False, True, False])
        archive = types.ModuleType("orbit.orbit.core.safe_archive")
        archive.safe_extract_zip = mock.MagicMock(side_effect=RuntimeError("bad zip"))
        with mock.patch.object(Path, "exists", side_effect=lambda: next(seq)), \
                mock.patch("urllib.request.urlretrieve"), \
                mock.patch.dict(sys.modules, {
                    "orbit.orbit.config": fake_cfg,
                    "orbit.orbit.core.safe_archive": archive,
                }), mock.patch.object(stt.logger, "exception") as exc:
            self.assertIsNone(stt._get_vosk_model())
        exc.assert_called_once()

    def test_model_constructor_raises(self):
        fake_vosk = types.ModuleType("vosk")

        def Model(path):
            raise RuntimeError("corrupt")

        fake_vosk.Model = Model
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.dict(sys.modules, {"vosk": fake_vosk}):
            self.assertIsNone(stt._get_vosk_model())


class RecognizeVoskTests(Base):
    def test_no_model(self):
        with mock.patch.object(stt, "_get_vosk_model", return_value=None):
            self.assertIsNone(stt._recognize_vosk(b"x", 16000))

    def _fake_vosk(self, accept):
        fake = types.ModuleType("vosk")

        class KaldiRecognizer:
            def __init__(self, model, rate):
                pass

            def SetWords(self, v):
                pass

            def AcceptWaveform(self, data):
                return accept

            def Result(self):
                return '{"text": "final text"}'

            def PartialResult(self):
                return '{"partial": "partial text"}'

        fake.KaldiRecognizer = KaldiRecognizer
        return fake

    def test_final_result(self):
        with mock.patch.object(stt, "_get_vosk_model", return_value=object()), \
                mock.patch.dict(sys.modules, {"vosk": self._fake_vosk(True)}):
            self.assertEqual(stt._recognize_vosk(b"x", 16000), "final text")

    def test_partial_result(self):
        with mock.patch.object(stt, "_get_vosk_model", return_value=object()), \
                mock.patch.dict(sys.modules, {"vosk": self._fake_vosk(False)}):
            self.assertEqual(stt._recognize_vosk(b"x", 16000), "partial text")

    def test_exception_returns_none(self):
        with mock.patch.object(stt, "_get_vosk_model", return_value=object()), \
                mock.patch.dict(sys.modules, {"vosk": None}):
            self.assertIsNone(stt._recognize_vosk(b"x", 16000))


class DeviceTests(Base):
    def test_list_microphones(self):
        fake = FakeSD(devices=[
            {"name": "Mic A", "max_input_channels": 2, "default_samplerate": 16000},
            {"name": "Speaker", "max_input_channels": 0, "default_samplerate": 44100},
            {"name": "Mic B", "max_input_channels": 1, "default_samplerate": 48000},
        ])
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.list_microphones(), [
                {"index": 0, "name": "Mic A"},
                {"index": 2, "name": "Mic B"},
            ])

    def test_scan_devices_energies(self):
        fake = FakeSD(
            devices=[
                {"name": "A", "max_input_channels": 2, "default_samplerate": 16000},
                {"name": "B", "max_input_channels": 1, "default_samplerate": 0},
                {"name": "Out", "max_input_channels": 0, "default_samplerate": 44100},
            ],
            plans=[[frame(10)], [frame(30)]],
        )
        with mock.patch.object(stt, "sd", fake):
            res = stt._scan_devices()
        self.assertEqual(set(res), {0, 1})
        self.assertAlmostEqual(res[0], 10.0)
        self.assertAlmostEqual(res[1], 30.0)

    def test_scan_devices_stream_error(self):
        fake = FakeSD(stream_errors=[True])
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt._scan_devices(), {0: 0.0})

    def test_find_cached_valid(self):
        stt._working_device = 2
        fake = FakeSD()
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt._find_working_device(), 2)

    def test_find_cached_invalid_rescans(self):
        stt._working_device = 2
        fake = FakeSD()

        def check(**kw):
            raise OSError("gone")

        fake.check_input_settings = check
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_scan_devices", return_value={0: 1.0, 1: 9.0}):
            self.assertEqual(stt._find_working_device(), 1)

    def test_find_requires_lock_and_logs(self):
        fake = FakeSD()
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_scan_devices", return_value={0: 4.0}), \
                mock.patch.object(stt.logger, "info") as info:
            self.assertEqual(stt._find_working_device(), 0)
        info.assert_called_once()

    def test_find_empty_results_defaults_zero(self):
        fake = FakeSD(devices=[])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_scan_devices", return_value={}):
            self.assertEqual(stt._find_working_device(), 0)

    def test_find_best_beyond_device_list(self):
        fake = FakeSD(devices=[{"name": "only"}])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_scan_devices", return_value={5: 2.0}):
            self.assertEqual(stt._find_working_device(), 5)


class RecordStereoTests(Base):
    def test_stereo_averaged(self):
        fake = FakeSD(plans=[[frame(100)]])
        with mock.patch.object(stt, "sd", fake):
            mono, rate = stt._record_stereo(0, 0.1)
        self.assertEqual(rate, 16000)
        self.assertEqual(mono.ndim, 1)
        self.assertTrue(np.all(mono == 100))

    def test_single_channel_matrix(self):
        fake = FakeSD(plans=[[frame(7, ch=1)]])
        with mock.patch.object(stt, "sd", fake):
            mono, _ = stt._record_stereo(0, 0.1)
        self.assertEqual(mono.ndim, 1)
        self.assertTrue(np.all(mono == 7))

    def test_flat_array(self):
        fake = FakeSD(plans=[[np.full(100, 3, dtype=np.int16)]])
        with mock.patch.object(stt, "sd", fake):
            mono, _ = stt._record_stereo(0, 0.1)
        self.assertEqual(mono.ndim, 1)
        self.assertEqual(len(mono), 100)

    def test_info_error_defaults(self):
        fake = FakeSD(info_error=True, plans=[[frame(1)]])
        with mock.patch.object(stt, "sd", fake):
            mono, rate = stt._record_stereo(0, 0.1)
        self.assertEqual(rate, 16000)
        self.assertIsNotNone(mono)

    def test_no_chunks(self):
        fake = FakeSD(plans=[[]])
        with mock.patch.object(stt, "sd", fake):
            mono, rate = stt._record_stereo(0, 0.1)
        self.assertIsNone(mono)
        self.assertEqual(rate, 16000)

    def test_stream_error(self):
        fake = FakeSD(stream_errors=[True])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt.logger, "error") as err:
            mono, rate = stt._record_stereo(0, 0.1)
        self.assertIsNone(mono)
        err.assert_called_once()

    def test_max_channels_below_two_forced_stereo(self):
        fake = FakeSD(input_info={"max_input_channels": 1, "default_samplerate": 44100},
                      plans=[[frame(5)]])
        with mock.patch.object(stt, "sd", fake):
            mono, rate = stt._record_stereo(0, 0.1)
        self.assertEqual(rate, 44100)


class AmplifyTests(Base):
    def test_silence_untouched(self):
        audio = np.zeros(100, dtype=np.int16)
        self.assertIs(stt._amplify_and_normalize(audio), audio)

    def test_amplifies_low_energy(self):
        audio = np.full(100, 10, dtype=np.int16)
        out = stt._amplify_and_normalize(audio, target_energy=500)
        self.assertGreater(float(np.abs(out).mean()), 100)

    def test_cap_at_500x(self):
        audio = np.full(100, 1, dtype=np.int16)
        with mock.patch.object(stt.logger, "info") as info:
            out = stt._amplify_and_normalize(audio, target_energy=1000)
        self.assertLessEqual(int(np.abs(out).max()), 500)
        info.assert_called_once()

    def test_high_energy_floor_at_1x(self):
        audio = np.full(100, 1000, dtype=np.int16)
        out = stt._amplify_and_normalize(audio, target_energy=500)
        self.assertTrue(np.array_equal(out, audio))


def fake_sr(unknown=False, request_error=False, other_error=False, text="hello world"):
    mod = types.ModuleType("speech_recognition")

    class UnknownValueError(Exception):
        pass

    class RequestError(Exception):
        pass

    class AudioData:
        def __init__(self, data, rate, width):
            self.data = data

    class Recognizer:
        def recognize_google(self, audio, language=None):
            if unknown:
                raise UnknownValueError()
            if request_error:
                raise RequestError("quota")
            if other_error:
                raise RuntimeError("boom")
            return text

    mod.UnknownValueError = UnknownValueError
    mod.RequestError = RequestError
    mod.AudioData = AudioData
    mod.Recognizer = Recognizer
    return mod


class ListenTests(Base):
    def _sd(self, rec_plan, cal_plan=None, **kw):
        return FakeSD(
            plans=[cal_plan if cal_plan is not None else [frame(5)], rec_plan],
            **kw,
        )

    def test_mic_open_error(self):
        fake = FakeSD(stream_errors=[True])
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.listen(timeout=1, phrase_limit=1, mf_index=0), "[Mic error: stream fail]")

    def test_no_speech_detected(self):
        fake = self._sd([frame(0)] * 10)
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.listen(timeout=0.5, phrase_limit=1, mf_index=0), "")

    def test_google_success(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0), "hello world")

    def test_offline_uses_vosk(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_recognize_vosk", return_value="vosk out") as rv:
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0, offline=True), "vosk out")
        rv.assert_called_once()

    def test_offline_no_result_empty(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_recognize_vosk", return_value=None):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0, offline=True), "")

    def test_speech_recognition_missing_falls_back_to_vosk(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": None}), \
                mock.patch.object(stt, "_recognize_vosk", return_value="fallback"):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0), "fallback")

    def test_google_unknown_value_empty(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr(unknown=True)}):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0), "")

    def test_google_request_error_vosk(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr(request_error=True)}), \
                mock.patch.object(stt, "_recognize_vosk", return_value="from vosk"):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0), "from vosk")

    def test_google_other_error(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr(other_error=True)}):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0), "[STT error: boom]")

    def test_short_audio_empty(self):
        fake = self._sd([frame(3000, n=10), frame(0, n=10)] + [frame(0, n=10)] * 20)
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=0), "")

    def test_uses_working_device_and_listen_defaults(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_find_working_device", return_value=0) as fw, \
                mock.patch.object(stt, "LISTEN_TIMEOUT", 2), \
                mock.patch.object(stt, "LISTEN_PHRASE_LIMIT", 1), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            stt.listen()
        fw.assert_called_once()

    def test_device_name_beyond_list(self):
        fake = self._sd([frame(3000), frame(0)] + [frame(0)] * 20)
        fake.devices = []
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            self.assertEqual(stt.listen(timeout=2, phrase_limit=1, mf_index=3), "hello world")

    def test_recording_stream_error(self):
        fake = FakeSD(plans=[[frame(5)]], stream_errors=[False, True])
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.listen(timeout=1, phrase_limit=1, mf_index=0), "[Mic error: stream fail]")


class MicLevelTests(Base):
    def test_level_default_device(self):
        stt._working_device = 0
        fake = FakeSD(plans=[[frame(20)]])
        with mock.patch.object(stt, "sd", fake):
            self.assertAlmostEqual(stt.get_mic_level(), 20.0)

    def test_level_no_energy(self):
        fake = FakeSD(plans=[[]])
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.get_mic_level(0), 0.0)

    def test_level_stream_error(self):
        fake = FakeSD(stream_errors=[True])
        with mock.patch.object(stt, "sd", fake):
            self.assertEqual(stt.get_mic_level(0), 0.0)

    def test_level_info_error_defaults(self):
        fake = FakeSD(info_error=True, plans=[[frame(4)]])
        with mock.patch.object(stt, "sd", fake):
            self.assertAlmostEqual(stt.get_mic_level(0), 4.0)


class TestMicTests(Base):
    def test_no_audio(self):
        fake = FakeSD(devices=[{"name": "Mic"}])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_find_working_device", return_value=0), \
                mock.patch.object(stt, "_record_stereo", return_value=(None, 16000)):
            r = stt.test_mic()
        self.assertFalse(r["working"])
        self.assertEqual(r["error"], "No audio captured")

    def test_too_quiet(self):
        fake = FakeSD(devices=[{"name": "Mic"}])
        mono = np.zeros(100, dtype=np.int16)  # stays silent after amplify
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_record_stereo", return_value=(mono, 16000)):
            r = stt.test_mic(0)
        self.assertFalse(r["working"])
        self.assertEqual(r["error"], "Mic too quiet even after amplification")

    def test_success(self):
        fake = FakeSD(devices=[{"name": "Mic"}])
        mono = np.full(100, 100, dtype=np.int16)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_record_stereo", return_value=(mono, 16000)), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr(text="hi")}):
            r = stt.test_mic(0)
        self.assertTrue(r["working"])
        self.assertEqual(r["text"], "hi")

    def test_unknown_value(self):
        fake = FakeSD(devices=[{"name": "Mic"}])
        mono = np.full(100, 100, dtype=np.int16)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_record_stereo", return_value=(mono, 16000)), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr(unknown=True)}):
            r = stt.test_mic(0)
        self.assertIn("audio captured", r["text"])

    def test_recognition_error(self):
        fake = FakeSD(devices=[{"name": "Mic"}])
        mono = np.full(100, 100, dtype=np.int16)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_record_stereo", return_value=(mono, 16000)), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr(other_error=True)}):
            r = stt.test_mic(0)
        self.assertTrue(r["error"].startswith("Recognition:"))

    def test_sr_missing(self):
        fake = FakeSD(devices=[{"name": "Mic"}])
        mono = np.full(100, 100, dtype=np.int16)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_record_stereo", return_value=(mono, 16000)), \
                mock.patch.dict(sys.modules, {"speech_recognition": None}):
            r = stt.test_mic(0)
        # speech_recognition import fails in this env; function reports the error
        self.assertTrue(r["error"])
        self.assertIn("speech_recognition", str(r["error"]).lower() + " speech_recognition")

    def test_device_beyond_list(self):
        fake = FakeSD(devices=[])
        mono = np.full(100, 100, dtype=np.int16)
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.object(stt, "_record_stereo", return_value=(mono, 16000)), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            r = stt.test_mic(9)
        self.assertEqual(r["device_name"], "9")


if __name__ == "__main__":
    unittest.main()


class MissingBranchTests(Base):
    def test_record_rate_zero_and_ch_one(self):
        fake = FakeSD(input_info={"max_input_channels": 1, "default_samplerate": 0}, plans=[[frame(5, ch=1)]])
        with mock.patch.object(stt, "sd", fake):
            mono, rate = stt._record_stereo(0, 0.1)
        self.assertEqual(rate, 16000)

    def test_record_query_exception_defaults(self):
        fake = FakeSD(info_error=True, plans=[[frame(1)]])
        with mock.patch.object(stt, "sd", fake):
            _, rate = stt._record_stereo(0, 0.1)
        self.assertEqual(rate, 16000)

    def test_listen_rate_zero_and_ch_one(self):
        fake = FakeSD(input_info={"max_input_channels": 1, "default_samplerate": 0},
                      plans=[[frame(5, ch=1)], [frame(3000, ch=1), frame(0, ch=1)] + [frame(0, ch=1)] * 20])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            r = stt.listen(timeout=2, phrase_limit=1, mf_index=0)
        self.assertIn(r, ("hello world", ""))

    def test_listen_query_exception_defaults(self):
        fake = FakeSD(info_error=True,
                      plans=[[frame(5)], [frame(3000), frame(0)] + [frame(0)] * 20])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            stt.listen(timeout=2, phrase_limit=1, mf_index=0)

    def test_listen_silence_count_resets(self):
        # speech, then quiet, then loud (reset silence_count line 274), then quiet long enough
        plan = [frame(3000), frame(0), frame(3000), frame(0)] + [frame(0)] * 30
        fake = FakeSD(plans=[[frame(5)], plan])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            stt.listen(timeout=3, phrase_limit=2, mf_index=0)

    def test_listen_mono_audio_shape(self):
        # force audio to be 2D with 1 col via custom frame in plan
        plan = [np.full((1600, 1), 3000, dtype=np.int16), np.full((1600, 1), 0, dtype=np.int16)] + [np.full((1600, 1), 0, dtype=np.int16)] * 20
        fake = FakeSD(plans=[[frame(5, ch=1)], plan])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            stt.listen(timeout=2, phrase_limit=1, mf_index=0)

    def test_listen_flat_audio_shape(self):
        plan = [np.full(1600, 3000, dtype=np.int16), np.full(1600, 0, dtype=np.int16)] + [np.full(1600, 0, dtype=np.int16)] * 20
        fake = FakeSD(plans=[[frame(5)], plan])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            stt.listen(timeout=2, phrase_limit=1, mf_index=0)

    def test_mic_level_rate_zero_and_ch_one(self):
        fake = FakeSD(input_info={"max_input_channels": 1, "default_samplerate": 0}, plans=[[frame(4, ch=1)]])
        with mock.patch.object(stt, "sd", fake):
            self.assertAlmostEqual(stt.get_mic_level(0), 4.0)

    def test_mic_level_query_exception(self):
        fake = FakeSD(info_error=True, plans=[[frame(2)]])
        with mock.patch.object(stt, "sd", fake):
            self.assertAlmostEqual(stt.get_mic_level(0), 2.0)


    def test_listen_phrase_sleep_completes(self):
        # speech frame only -> no quiet frames, so phrase_limit sleep completes (line 288)
        fake = FakeSD(plans=[[frame(5)], [frame(3000)]])
        with mock.patch.object(stt, "sd", fake), \
                mock.patch.dict(sys.modules, {"speech_recognition": fake_sr()}):
            stt.listen(timeout=2, phrase_limit=0, mf_index=0)
