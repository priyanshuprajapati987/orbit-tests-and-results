"""Deep tests for orbit/orbit/meeting.py (Loop 65/2)."""

import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit import meeting as mt


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.meeting_file = self.dir / "orbit_meetings.json"
        self.sched_file = self.dir / "orbit_meeting_schedule.json"
        patches = [
            mock.patch.object(mt, "MEETING_FILE", self.meeting_file),
            mock.patch.object(mt, "SCHEDULED_FILE", self.sched_file),
            mock.patch.object(mt, "_active_recorder", None),
            mock.patch.object(mt, "_active_url", None),
            mock.patch.object(mt, "_active_title", None),
            mock.patch.object(mt, "_active_start_time", None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def write_meetings(self, rows):
        self.meeting_file.write_text(json.dumps(rows), encoding="utf-8")

    def write_sched(self, rows):
        self.sched_file.write_text(json.dumps(rows), encoding="utf-8")

    def sample_meeting(self, mid=1, **over):
        row = {
            "id": mid,
            "title": "Standup",
            "url": "https://meet.example/x",
            "date": "2026-01-02T10:00:00",
            "transcript": ["[10:00:00] Speaker: hello"],
            "summary": "We discussed the roadmap.",
            "action_items": ["Tony: ship it"],
        }
        row.update(over)
        return row


class RecorderTests(Base):
    def _fake_sr(self):
        mod = types.ModuleType("speech_recognition")
        mod.Recognizer = mock.MagicMock()
        mod.Microphone = mock.MagicMock()
        mod.WaitTimeoutError = type("WaitTimeoutError", (Exception,), {})
        patcher = mock.patch.dict(sys.modules, {"speech_recognition": mod})
        patcher.start()
        self.addCleanup(patcher.stop)
        return mod

    def _recorder_with_audio(self):
        sr = self._fake_sr()
        audio = mock.MagicMock()
        audio.sample_rate = 16000
        audio.get_raw_data.return_value = b"raw"
        sr.Microphone.return_value.__enter__.return_value = mock.MagicMock()
        sr.Microphone.return_value.__exit__.return_value = False
        return sr, audio, mt.MeetingRecorder()

    def test_mic_init_failure(self):
        sr = self._fake_sr()
        sr.Microphone.side_effect = RuntimeError("no mic")
        rec = mt.MeetingRecorder()
        rec.run()
        self.assertFalse(rec.active)
        self.assertIn("Mic initialization failed", rec.transcript[0])

    def test_successful_google_recognition_then_stop(self):
        sr, audio, rec = self._recorder_with_audio()

        def listen(*a, **k):
            rec.active = False
            return audio

        sr.Recognizer.return_value.listen.side_effect = listen
        sr.Recognizer.return_value.recognize_google.return_value = "hello team"
        rec.run()
        self.assertEqual(len(rec.transcript), 1)
        self.assertIn("Speaker: hello team", rec.transcript[0])

    def test_google_fails_vosk_fallback(self):
        sr, audio, rec = self._recorder_with_audio()

        def listen(*a, **k):
            rec.active = False
            return audio

        sr.Recognizer.return_value.listen.side_effect = listen
        sr.Recognizer.return_value.recognize_google.side_effect = RuntimeError("no net")
        with mock.patch.dict(
            sys.modules, {"orbit.orbit.stt": types.SimpleNamespace(_recognize_vosk=lambda a, b: "vosk text")}
        ):
            rec.run()
        self.assertIn("Speaker: vosk text", rec.transcript[0])

    def test_empty_and_wait_timeout_paths(self):
        sr, audio, rec = self._recorder_with_audio()
        calls = {"n": 0}

        def listen(*a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise sr.WaitTimeoutError()
            if calls["n"] == 2:
                return audio
            rec.active = False
            raise RuntimeError("boom")

        sr.Recognizer.return_value.listen.side_effect = listen
        sr.Recognizer.return_value.recognize_google.return_value = "   "
        with mock.patch.object(mt.time, "sleep"):
            rec.run()
        self.assertEqual(rec.transcript, [])
        self.assertEqual(calls["n"], 3)

    def test_vosk_failure_swallowed(self):
        sr, audio, rec = self._recorder_with_audio()

        def listen(*a, **k):
            rec.active = False
            return audio

        sr.Recognizer.return_value.listen.side_effect = listen
        sr.Recognizer.return_value.recognize_google.side_effect = RuntimeError("no")
        with mock.patch.dict(sys.modules, {"orbit.orbit.stt": None}):
            rec.run()
        self.assertEqual(rec.transcript, [])

    def test_outer_crash_marks_inactive(self):
        sr = self._fake_sr()
        sr.Microphone.return_value.__enter__.side_effect = RuntimeError("crash")
        rec = mt.MeetingRecorder()
        rec.run()
        self.assertFalse(rec.active)

    def test_stop_sets_inactive(self):
        rec = mt.MeetingRecorder()
        rec.active = True
        rec.stop()
        self.assertFalse(rec.active)


class PersistenceTests(Base):
    def test_load_missing(self):
        self.assertEqual(mt._load(), [])

    def test_load_corrupt(self):
        self.meeting_file.write_text("{bad", encoding="utf-8")
        self.assertEqual(mt._load(), [])

    def test_save_and_load(self):
        self.assertTrue(mt._save([{"id": 1}]) is not False)
        self.assertEqual(mt._load(), [{"id": 1}])

    def test_save_failure(self):
        with mock.patch.object(mt.json, "dumps", side_effect=RuntimeError("x")):
            self.assertFalse(mt._save([{"id": 1}]))

    def test_load_scheduled(self):
        self.assertEqual(mt._load_scheduled(), [])
        self.sched_file.write_text("{bad", encoding="utf-8")
        self.assertEqual(mt._load_scheduled(), [])
        self.write_sched([{"id": 1}])
        self.assertEqual(mt._load_scheduled(), [{"id": 1}])

    def test_save_scheduled_failure(self):
        with mock.patch.object(mt.json, "dumps", side_effect=RuntimeError("x")):
            self.assertFalse(mt._save_scheduled([]))


class JoinStartStatusTests(Base):
    def test_join_meeting_adds_scheme(self):
        with mock.patch.object(mt.webbrowser, "open") as opener:
            self.assertTrue(mt.join_meeting("meet.google.com/abc", "Standup"))
        opener.assert_called_once_with("https://meet.google.com/abc")
        self.assertEqual(mt._active_title, "Standup")

    def test_join_meeting_existing_scheme(self):
        with mock.patch.object(mt.webbrowser, "open") as opener:
            self.assertTrue(mt.join_meeting("http://x/y"))
        opener.assert_called_once_with("http://x/y")

    def test_join_meeting_failure(self):
        with mock.patch.object(mt.webbrowser, "open", side_effect=RuntimeError("boom")):
            self.assertFalse(mt.join_meeting("https://x"))

    def _fake_recorder(self, active=False):
        rec = mock.MagicMock()
        rec.active = active
        rec.transcript = []
        rec.lock = mock.MagicMock()
        return rec

    def test_start_meeting_when_active(self):
        active = self._fake_recorder(active=True)
        mt._active_recorder = active
        self.assertFalse(mt.start_meeting()["success"])

    def test_start_meeting_creates_recorder(self):
        rec = self._fake_recorder()
        with mock.patch.object(mt, "MeetingRecorder", return_value=rec) as ctor:
            out = mt.start_meeting(title="Sync", url="https://x", device_index=2)
        ctor.assert_called_once_with(device_index=2)
        rec.start.assert_called_once()
        self.assertTrue(out["success"])
        self.assertEqual(out["title"], "Sync")
        self.assertEqual(out["url"], "https://x")

    def test_start_meeting_defaults(self):
        rec = self._fake_recorder()
        with mock.patch.object(mt, "MeetingRecorder", return_value=rec):
            out = mt.start_meeting()
        self.assertIn("Meeting", out["title"])
        self.assertEqual(out["url"], "")

    def test_get_status_inactive(self):
        self.assertEqual(mt.get_status(), {"active": False})

    def test_get_status_active(self):
        rec = self._fake_recorder(active=True)
        rec.transcript = ["a", "b"]
        mt._active_recorder = rec
        mt._active_title = "Sync"
        status = mt.get_status()
        self.assertTrue(status["active"])
        self.assertEqual(status["transcript_count"], 2)
        self.assertEqual(status["recent_transcript"], ["a", "b"])

    def test_get_status_active_empty_transcript(self):
        rec = self._fake_recorder(active=True)
        mt._active_recorder = rec
        self.assertEqual(mt.get_status()["recent_transcript"], [])

    def test_stop_meeting_no_recorder(self):
        self.assertFalse(mt.stop_meeting()["success"])

    def test_stop_meeting_empty_transcript(self):
        rec = self._fake_recorder()
        rec.transcript = []
        mt._active_recorder = rec
        out = mt.stop_meeting()
        self.assertTrue(out["success"])
        self.assertEqual(out["transcript"], [])
        rec.stop.assert_called_once()

    def test_stop_meeting_saves_summary(self):
        rec = self._fake_recorder()
        rec.transcript = ["[10:00] A: hi"]
        mt._active_recorder = rec
        mt._active_title = "Sync"
        mt._active_url = "https://x"
        mt._active_start_time = "2026-01-01T10:00:00"
        with mock.patch.object(
            mt, "generate_summary_and_actions", return_value={"summary": "s", "action_items": ["a"]}
        ):
            out = mt.stop_meeting()
        self.assertTrue(out["success"])
        self.assertEqual(out["meeting"]["summary"], "s")
        self.assertEqual(len(mt._load()), 1)


class SimulateTests(Base):
    def test_simulate_with_timestamped_lines(self):
        text = "[10:00:00] Tony: hi\nrandom line"
        with mock.patch.object(mt.llm_router, "generate", return_value=text), mock.patch.object(
            mt, "generate_summary_and_actions", return_value={"summary": "s", "action_items": []}
        ):
            out = mt.simulate_meeting("roadmap")
        self.assertTrue(out["success"])
        self.assertEqual(len(out["meeting"]["transcript"]), 2)
        self.assertEqual(out["meeting"]["transcript"][1].split("] ")[1], "random line")

    def test_simulate_offline_fallback(self):
        with mock.patch.object(mt.llm_router, "generate", return_value="[Error offline]"), mock.patch.object(
            mt, "generate_summary_and_actions", return_value={"summary": "s", "action_items": []}
        ):
            out = mt.simulate_meeting("roadmap")
        self.assertTrue(out["success"])
        self.assertGreaterEqual(len(out["meeting"]["transcript"]), 9)

    def test_simulate_llm_returns_empty(self):
        with mock.patch.object(mt.llm_router, "generate", return_value=""), mock.patch.object(
            mt, "generate_summary_and_actions", return_value={"summary": "s", "action_items": []}
        ):
            out = mt.simulate_meeting("x")
        self.assertTrue(out["success"])

    def test_simulate_exception(self):
        with mock.patch.object(mt.llm_router, "generate", side_effect=RuntimeError("boom")):
            out = mt.simulate_meeting("x")
        self.assertFalse(out["success"])
        self.assertIn("boom", out["error"])


class SummaryTests(Base):
    def test_plain_json(self):
        payload = json.dumps({"summary": "s", "action_items": ["a"]})
        with mock.patch.object(mt.llm_router, "generate", return_value=payload):
            self.assertEqual(mt.generate_summary_and_actions(["x"]), {"summary": "s", "action_items": ["a"]})

    def test_json_fence(self):
        payload = '```json\n{"summary": "s", "action_items": []}\n```'
        with mock.patch.object(mt.llm_router, "generate", return_value=payload):
            self.assertEqual(mt.generate_summary_and_actions(["x"])["summary"], "s")

    def test_plain_fence(self):
        payload = '```\n{"summary": "s", "action_items": []}\n```'
        with mock.patch.object(mt.llm_router, "generate", return_value=payload):
            self.assertEqual(mt.generate_summary_and_actions(["x"])["summary"], "s")

    def test_non_dict_json_falls_back(self):
        with mock.patch.object(mt.llm_router, "generate", return_value="[1,2]"):
            out = mt.generate_summary_and_actions(["x"])
        self.assertIn("Meeting discussion completed", out["summary"])

    def test_invalid_json_falls_back(self):
        with mock.patch.object(mt.llm_router, "generate", return_value="not json"):
            out = mt.generate_summary_and_actions(["x"])
        self.assertIn("Review transcript", out["action_items"][0])

    def test_empty_response_falls_back(self):
        with mock.patch.object(mt.llm_router, "generate", return_value=""):
            out = mt.generate_summary_and_actions(["x"])
        self.assertIn("Meeting discussion completed", out["summary"])


class QueryTests(Base):
    def test_coerce_id(self):
        self.assertIsNone(mt._coerce_id(True))
        self.assertEqual(mt._coerce_id(5), 5)
        self.assertEqual(mt._coerce_id(" #42 "), 42)
        self.assertEqual(mt._coerce_id("-7"), -7)
        self.assertIsNone(mt._coerce_id("abc"))
        self.assertIsNone(mt._coerce_id(object()))

    def test_coerce_id_string_conversion_failure(self):
        class Bad:
            def __str__(self):
                raise RuntimeError("nope")

        self.assertIsNone(mt._coerce_id(Bad()))

    def test_list_get_delete(self):
        self.write_meetings([self.sample_meeting(1), self.sample_meeting(2)])
        self.assertEqual(len(mt.list_meetings()), 2)
        self.assertEqual(mt.get_meeting(1)["title"], "Standup")
        self.assertIsNone(mt.get_meeting(99))
        self.assertIsNone(mt.get_meeting("abc"))
        self.assertTrue(mt.delete_meeting("#1"))
        self.assertFalse(mt.delete_meeting(1))
        self.assertFalse(mt.delete_meeting("abc"))
        self.assertEqual(len(mt.list_meetings()), 1)

    def test_format_meetings_empty(self):
        self.assertIn("Koi meetings log nahi", mt.format_meetings([]))

    def test_format_meetings_rows(self):
        rows = [
            self.sample_meeting(1, action_item_done=[True]),
            self.sample_meeting(2, date="bad-date", summary="", action_items=[], action_item_done=[True]),
        ]
        out = mt.format_meetings(rows)
        self.assertIn("#1", out)
        self.assertIn("✅ 1/1", out)
        self.assertIn("bad-date", out)

    def test_format_meetings_done_length_mismatch(self):
        row = self.sample_meeting(1, action_item_done=[True, False, False])
        out = mt.format_meetings([row])
        self.assertIn("✅ 0/1", out)

    def test_format_meeting_detail_missing(self):
        self.assertIn("nahi mila", mt.format_meeting_detail(1))

    def test_format_meeting_detail_full(self):
        row = self.sample_meeting(1, action_item_done=[True])
        self.write_meetings([row])
        out = mt.format_meeting_detail(1)
        self.assertIn("Meeting #1", out)
        self.assertIn("✅", out)
        self.assertIn("Transcript (1 lines)", out)

    def test_format_meeting_detail_invalid_date_and_no_actions(self):
        row = self.sample_meeting(1, date="bad", action_items=[], summary="", transcript=[])
        self.write_meetings([row])
        out = mt.format_meeting_detail(1)
        self.assertIn("bad", out)
        self.assertNotIn("Action Items", out)

    def test_format_meeting_detail_done_shorter(self):
        row = self.sample_meeting(1, action_items=["a", "b"], action_item_done=[True])
        self.write_meetings([row])
        out = mt.format_meeting_detail(1)
        self.assertIn("✅ a", out)
        self.assertIn("⬜ b", out)

    def test_search(self):
        self.write_meetings([self.sample_meeting(1)])
        self.assertEqual(mt.search_meetings(""), [])
        self.assertEqual(len(mt.search_meetings("ROADMAP")), 1)
        self.assertEqual(len(mt.search_meetings("ship it")), 1)
        self.assertEqual(mt.search_meetings("absent"), [])

    def test_export_meeting(self):
        row = self.sample_meeting(1, action_item_done=[True])
        self.write_meetings([row])
        md = mt.export_meeting(1)
        self.assertIn("# Standup", md)
        self.assertIn("- [x] Tony: ship it", md)
        self.assertIsNone(mt.export_meeting(99))

    def test_export_meeting_minimal(self):
        row = self.sample_meeting(1, date="bad", url="", summary="", action_items=[], transcript=[])
        self.write_meetings([row])
        md = mt.export_meeting(1)
        self.assertIn("_No summary._", md)
        self.assertIn("bad", md)

    def test_export_meeting_done_shorter(self):
        row = self.sample_meeting(1, action_items=["a", "b"], action_item_done=[True])
        self.write_meetings([row])
        self.assertIn("- [ ] b", mt.export_meeting(1))

    def test_search_missing_fields(self):
        self.write_meetings([{"id": 1}])
        self.assertEqual(mt.search_meetings("x"), [])

    def test_export_all_meetings(self):
        self.assertEqual(mt.export_all_meetings(), "# Meeting Notes\n\n_No meetings logged yet._")
        self.write_meetings([self.sample_meeting(1)])
        self.assertIn("All Meeting Notes", mt.export_all_meetings())

    def test_get_stats(self):
        self.assertEqual(mt.get_stats()["total"], 0)
        self.write_meetings([self.sample_meeting(1), self.sample_meeting(2, date="2027-01-01")])
        stats = mt.get_stats()
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["total_action_items"], 2)
        self.assertEqual(stats["last_meeting"], "Standup")

    def test_get_stats_bad_date_falls_back(self):
        self.write_meetings([{"id": 1}, {"id": 2, "date": "2027-01-01", "title": "B"}])
        self.assertEqual(mt.get_stats()["last_meeting"], "B")

    def test_get_stats_mixed_date_types(self):
        self.write_meetings([{"id": 1, "date": 123}, {"id": 2, "date": "x"}])
        self.assertIsNone(mt.get_stats()["last_meeting"])


class ActionTaskNoteTests(Base):
    def test_add_action_items_no_meeting(self):
        self.assertFalse(mt.add_action_items_to_tasks(1)["success"])

    def test_add_action_items_none(self):
        self.write_meetings([self.sample_meeting(1, action_items=[])])
        out = mt.add_action_items_to_tasks(1)
        self.assertTrue(out["success"])
        self.assertEqual(out["created"], [])

    def test_add_action_items_creates_tasks(self):
        self.write_meetings(
            [self.sample_meeting(1, action_items=["Tony: ship it", "", "Just do it", "a b c d e: long left"])]
        )
        scheduler = types.SimpleNamespace(
            create_task=mock.MagicMock(return_value={"id": "t1"})
        )
        with mock.patch.dict(sys.modules, {"orbit.orbit.scheduler": scheduler}):
            out = mt.add_action_items_to_tasks(1)
        self.assertTrue(out["success"])
        self.assertEqual(len(out["created"]), 3)
        self.assertEqual(out["created"][0]["assignee"], "Tony")
        self.assertEqual(out["created"][1]["assignee"], "")
        scheduler.create_task.assert_any_call(title="ship it", notes="From meeting #1 (Standup) | Assignee: Tony")

    def test_save_meeting_to_notes_missing(self):
        self.assertFalse(mt.save_meeting_to_notes(1)["success"])

    def test_save_meeting_to_notes(self):
        self.write_meetings([self.sample_meeting(1)])
        notes = types.SimpleNamespace(add=mock.MagicMock(return_value={"id": "n1"}))
        with mock.patch.dict(sys.modules, {"orbit.orbit.notes": notes}):
            out = mt.save_meeting_to_notes(1)
        self.assertTrue(out["success"])
        self.assertEqual(out["note_id"], "n1")
        body = notes.add.call_args[0][1]
        self.assertIn("Action Items", body)

    def test_save_meeting_to_notes_bad_date(self):
        self.write_meetings([self.sample_meeting(1, date="bad")])
        notes = types.SimpleNamespace(add=mock.MagicMock(return_value={"id": "n1"}))
        with mock.patch.dict(sys.modules, {"orbit.orbit.notes": notes}):
            self.assertTrue(mt.save_meeting_to_notes(1)["success"])


class ParseTimeTests(unittest.TestCase):
    def test_empty(self):
        self.assertIsNone(mt._parse_meeting_time(""))

    def test_today(self):
        out = datetime.fromisoformat(mt._parse_meeting_time("today"))
        self.assertEqual((out.hour, out.minute), (20, 0))

    def test_tomorrow_and_kal(self):
        for text in ("tomorrow", "kal"):
            out = datetime.fromisoformat(mt._parse_meeting_time(text))
            self.assertEqual((out.hour, out.minute), (9, 0))

    def test_minutes_and_hours(self):
        now = datetime.now()
        mins = datetime.fromisoformat(mt._parse_meeting_time("10 minutes later"))
        self.assertGreaterEqual(mins, now + timedelta(minutes=9))
        hours = datetime.fromisoformat(mt._parse_meeting_time("2 hrs"))
        self.assertGreaterEqual(hours, now + timedelta(hours=1, minutes=59))

    def test_explicit_datetime(self):
        out = mt._parse_meeting_time("2026-01-02 14:30")
        self.assertEqual(out, "2026-01-02T14:30:00")

    def test_explicit_datetime_invalid(self):
        self.assertIsNone(mt._parse_meeting_time("2026-01-02 99:99"))

    def test_am_pm_with_minutes(self):
        out = datetime.fromisoformat(mt._parse_meeting_time("12:15 am"))
        self.assertEqual(out.hour, 0)
        out = datetime.fromisoformat(mt._parse_meeting_time("5:30 pm"))
        self.assertEqual(out.hour, 17)
        self.assertGreater(out, datetime.now().replace(microsecond=0))

    def test_am_pm_invalid_minutes(self):
        self.assertIsNone(mt._parse_meeting_time("99:01 zz"))

    def test_plain_am_pm(self):
        out = datetime.fromisoformat(mt._parse_meeting_time("12 pm"))
        self.assertEqual(out.hour, 12)
        out = datetime.fromisoformat(mt._parse_meeting_time("12 am"))
        self.assertEqual(out.hour, 0)
        out = datetime.fromisoformat(mt._parse_meeting_time("7 pm"))
        self.assertEqual(out.hour, 19)

    def test_past_time_rolls_to_tomorrow(self):
        now = datetime.now()
        if now.hour < 23:
            text = f"{now.hour + 1:02d} am"
        else:
            text = "1 am"
        out = datetime.fromisoformat(mt._parse_meeting_time(text))
        self.assertGreater(out, now)

    def test_unknown(self):
        self.assertIsNone(mt._parse_meeting_time("sometime soon"))

    def test_plain_am_pm_past_rollover(self):
        now = datetime.now()
        with mock.patch.object(mt, "datetime") as fake:
            fake.now.return_value = now
            fake.fromisoformat = datetime.fromisoformat
            out = mt._parse_meeting_time("1 am")
            target = datetime(now.year, now.month, now.day, 1, 0, 0)
        if target < now:
            target += timedelta(days=1)
        self.assertEqual(datetime.fromisoformat(out).replace(microsecond=0), target)


class ScheduleTests(Base):
    def test_schedule_invalid_time(self):
        self.assertFalse(mt.schedule_meeting("Standup", "whenever")["success"])

    def test_schedule_and_list_and_delete(self):
        out = mt.schedule_meeting("Standup", "tomorrow", "https://x")
        self.assertTrue(out["success"])
        self.assertEqual(out["meeting"]["id"], 1)
        self.assertEqual(len(mt.list_scheduled_meetings()), 1)
        self.assertFalse(mt.delete_scheduled_meeting(99))
        self.assertTrue(mt.delete_scheduled_meeting(1))
        self.assertEqual(mt.list_scheduled_meetings(), [])

    def test_schedule_increments_existing_max(self):
        self.write_sched([{"id": 7, "when": "2020-01-01"}])
        out = mt.schedule_meeting("X", "today")
        self.assertEqual(out["meeting"]["id"], 8)

    def test_list_scheduled_sorted(self):
        self.write_sched([{"id": 2, "when": "2027"}, {"id": 1, "when": "2026"}])
        self.assertEqual([s["id"] for s in mt.list_scheduled_meetings()], [1, 2])

    def test_get_due_marks_notified(self):
        self.write_sched(
            [
                {"id": 1, "when": "2020-01-01T00:00:00", "notified": False},
                {"id": 2, "when": "2099-01-01T00:00:00", "notified": False},
                {"id": 3, "when": "bad", "notified": False},
                {"id": 4, "when": "2020-01-01T00:00:00", "notified": True},
            ]
        )
        due = mt.get_due_scheduled_meetings()
        self.assertEqual([d["id"] for d in due], [1])
        saved = mt._load_scheduled()
        self.assertTrue(saved[0]["notified"])

    def test_get_due_no_changes_skips_save(self):
        self.write_sched([{"id": 1, "when": "2099-01-01T00:00:00", "notified": False}])
        with mock.patch.object(mt, "_save_scheduled") as save:
            self.assertEqual(mt.get_due_scheduled_meetings(), [])
        save.assert_not_called()

    def test_format_scheduled_empty(self):
        self.assertIn("Koi scheduled meetings nahi", mt.format_scheduled_meetings())

    def test_format_scheduled_rows(self):
        self.write_sched(
            [
                {"id": 1, "title": "Standup", "when": "2026-01-01T10:00:00", "notified": True},
                {"id": 2, "title": "Bad", "when": "garbage", "notified": False},
            ]
        )
        out = mt.format_scheduled_meetings()
        self.assertIn("notified", out)
        self.assertIn("garbage", out)


class ExportFileTests(Base):
    def test_export_single_to_file(self):
        self.write_meetings([self.sample_meeting(1)])
        folder = self.dir / "exp"
        out = mt.export_meeting_to_file(1, str(folder))
        self.assertTrue(out["success"])
        self.assertTrue(Path(out["path"]).exists())

    def test_export_single_invalid_id(self):
        self.assertFalse(mt.export_meeting_to_file("abc")["success"])

    def test_export_single_missing(self):
        self.assertFalse(mt.export_meeting_to_file(99)["success"])

    def test_export_single_write_failure(self):
        self.write_meetings([self.sample_meeting(1)])
        with mock.patch.object(mt, "_exports_dir", side_effect=RuntimeError("boom")):
            out = mt.export_meeting_to_file(1)
        self.assertFalse(out["success"])

    def test_export_all_to_file(self):
        self.write_meetings([self.sample_meeting(1)])
        out = mt.export_all_meetings_to_file(str(self.dir / "exp"))
        self.assertTrue(out["success"])
        self.assertEqual(out["count"], 1)

    def test_export_all_write_failure(self):
        with mock.patch.object(mt, "_exports_dir", side_effect=RuntimeError("boom")):
            out = mt.export_all_meetings_to_file()
        self.assertFalse(out["success"])

    def test_exports_dir_default(self):
        with mock.patch.object(mt, "orbit_data_dir", return_value=self.dir / "data"):
            path = mt._exports_dir()
        self.assertEqual(path, self.dir / "data" / "orbit_meeting_exports")
        self.assertTrue(path.exists())


class ToggleTests(Base):
    def test_toggle_invalid_id(self):
        self.assertFalse(mt.toggle_action_item("abc", 0)["success"])

    def test_toggle_missing_meeting(self):
        self.assertFalse(mt.toggle_action_item(1, 0)["success"])

    def test_toggle_invalid_index(self):
        self.write_meetings([self.sample_meeting(1)])
        self.assertFalse(mt.toggle_action_item(1, -1)["success"])
        self.assertFalse(mt.toggle_action_item(1, 5)["success"])

    def test_toggle_roundtrip_extends_done(self):
        self.write_meetings([self.sample_meeting(1, action_items=["a", "b"], action_item_done=[True])])
        out = mt.toggle_action_item(1, 1)
        self.assertTrue(out["success"])
        self.assertTrue(out["done"])
        self.assertEqual(mt.get_meeting(1)["action_item_done"], [True, True])
        out = mt.toggle_action_item(1, 1)
        self.assertFalse(out["done"])

    def test_toggle_no_done_list(self):
        row = self.sample_meeting(1)
        row.pop("action_item_done", None)
        self.write_meetings([row])
        out = mt.toggle_action_item(1, 0)
        self.assertTrue(out["success"])
        self.assertTrue(out["done"])


class BriefTests(Base):
    def test_brief_success(self):
        with mock.patch.object(mt.llm_router, "generate", return_value="  agenda  "):
            out = mt.generate_meeting_brief("roadmap")
        self.assertTrue(out["success"])
        self.assertEqual(out["brief"], "agenda")

    def test_brief_offline(self):
        with mock.patch.object(mt.llm_router, "generate", return_value="[Error offline]"):
            out = mt.generate_meeting_brief("roadmap")
        self.assertFalse(out["success"])

    def test_brief_exception(self):
        with mock.patch.object(mt.llm_router, "generate", side_effect=RuntimeError("boom")):
            out = mt.generate_meeting_brief("roadmap")
        self.assertFalse(out["success"])


if __name__ == "__main__":
    unittest.main()
