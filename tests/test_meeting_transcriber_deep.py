"""Deep tests for orbit/orbit/core/meeting_transcriber.py (Loop 29/5)."""
import unittest
from unittest import mock
from orbit.orbit.core import meeting_transcriber as mt

class Tests(unittest.TestCase):
    def test_no_whisper(self):
        with mock.patch("builtins.__import__", side_effect=ImportError("no")):
            t = mt.MeetingTranscriber()
            self.assertEqual(t.transcribe("x.wav"), {"error": "whisper not installed", "text": ""})
    def test_load_exception(self):
        # whisper import succeeds but load_model raises
        whisper = mock.MagicMock()
        whisper.load_model.side_effect = RuntimeError("boom")
        with mock.patch.dict("sys.modules", {"whisper": whisper}):
            t = mt.MeetingTranscriber()
            # _load called in transcribe
            with mock.patch.object(mt, "logger") as lg:
                r = t.transcribe("x.wav")
            self.assertEqual(r, {"error": "whisper not installed", "text": ""})
            lg.warning.assert_called()
    def test_success(self):
        whisper = mock.MagicMock()
        model = mock.MagicMock()
        model.transcribe.return_value = {"text": "hello", "segments": [1, 2]}
        whisper.load_model.return_value = model
        with mock.patch.dict("sys.modules", {"whisper": whisper}):
            t = mt.MeetingTranscriber()
            r = t.transcribe("x.wav")
        self.assertEqual(r, {"text": "hello", "segments": [1, 2]})
    def test_transcribe_exception(self):
        whisper = mock.MagicMock()
        model = mock.MagicMock()
        model.transcribe.side_effect = RuntimeError("boom")
        whisper.load_model.return_value = model
        with mock.patch.dict("sys.modules", {"whisper": whisper}):
            t = mt.MeetingTranscriber()
            r = t.transcribe("x.wav")
        self.assertEqual(r, {"error": "boom", "text": ""})
    def test_load_cached(self):
        whisper = mock.MagicMock()
        model = mock.MagicMock()
        whisper.load_model.return_value = model
        with mock.patch.dict("sys.modules", {"whisper": whisper}):
            t = mt.MeetingTranscriber()
            t._load()
            t._load()  # second call, model already set, no re-import
        self.assertEqual(whisper.load_model.call_count, 1)
    def test_singleton(self):
        mt._transcriber = None
        a = mt.get_meeting_transcriber(); b = mt.get_meeting_transcriber()
        self.assertIs(a, b)
        mt._transcriber = None

if __name__ == "__main__":
    unittest.main()
