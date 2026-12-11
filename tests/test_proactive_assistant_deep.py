"""Deep tests for orbit/orbit/core/proactive_assistant.py (Loop 77/4)."""

import types
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from orbit.orbit.core import proactive_assistant as pa


class Base(unittest.TestCase):
    def setUp(self):
        self.assistant = pa.ProactiveAssistant()
        self.addCleanup(mock.patch.stopall)


class StartStopTests(Base):
    def test_start_spawns_thread(self):
        thread = mock.Mock()
        with mock.patch.object(pa.threading, "Thread", return_value=thread) as cls:
            self.assistant.start(mock.Mock())
        self.assertTrue(self.assistant._running)
        cls.assert_called_once_with(target=self.assistant._loop, daemon=True)
        thread.start.assert_called_once()
        self.assertIsNotNone(self.assistant._callback)

    def test_start_is_idempotent(self):
        self.assistant._running = True
        with mock.patch.object(pa.threading, "Thread") as cls:
            self.assistant.start(mock.Mock())
        cls.assert_not_called()

    def test_stop_joins_thread(self):
        thread = mock.Mock()
        self.assistant._thread = thread
        self.assistant._running = True
        self.assistant.stop()
        self.assertFalse(self.assistant._running)
        self.assertTrue(self.assistant._stop_event.is_set())
        thread.join.assert_called_once_with(timeout=5)

    def test_stop_without_thread(self):
        self.assistant.stop()
        self.assertFalse(self.assistant._running)


class CanProactTests(Base):
    def test_first_time_allowed(self):
        self.assertTrue(self.assistant._can_proact())

    def test_recent_proactive_blocked(self):
        self.assistant._last_proactive = datetime.now()
        self.assertFalse(self.assistant._can_proact())

    def test_after_cooldown_allowed(self):
        self.assistant._last_proactive = datetime.now() - timedelta(seconds=pa.COOLDOWN_SEC + 5)
        self.assertTrue(self.assistant._can_proact())


class LoopTests(Base):
    def _run(self, generate):
        self.assistant._running = True
        state = {"waits": 0}

        def fake_wait(_timeout):
            state["waits"] += 1
            if state["waits"] >= 2:
                self.assistant._running = False

        with mock.patch.object(self.assistant._stop_event, "wait", side_effect=fake_wait), \
                mock.patch.object(self.assistant, "_generate_reminder", side_effect=generate):
            self.assistant._loop()

    def test_reminder_dispatched_to_callback(self):
        callback = mock.Mock()
        self.assistant._callback = callback
        self._run(lambda: {"type": "idle", "message": "hi"})
        callback.assert_called_once()
        self.assertEqual(self.assistant._reminder_count, 1)
        self.assertIsNotNone(self.assistant._last_proactive)
        self.assertEqual(self.assistant._reminders[-1]["type"], "idle")

    def test_callback_exception_logged(self):
        self.assistant._callback = mock.Mock(side_effect=RuntimeError("bad"))
        with mock.patch.object(pa.logger, "error") as log:
            self._run(lambda: {"type": "news"})
        log.assert_called_once()

    def test_no_reminder_generated(self):
        callback = mock.Mock()
        self.assistant._callback = callback
        self._run(lambda: None)
        callback.assert_not_called()
        self.assertEqual(self.assistant._reminder_count, 0)

    def test_max_reminders_skips(self):
        self.assistant._reminder_count = pa.MAX_REMINDERS_PER_SESSION
        with mock.patch.object(self.assistant, "_generate_reminder") as gen:
            self._run(lambda: None)
        gen.assert_not_called()

    def test_cooldown_skips(self):
        self.assistant._last_proactive = datetime.now()
        with mock.patch.object(self.assistant, "_generate_reminder") as gen:
            self._run(lambda: None)
        gen.assert_not_called()


class GenerateReminderTests(Base):
    def _with_getters(self, **truthy):
        names = [
            "_get_system_message",
            "_get_news_message",
            "_get_task_message",
            "_get_work_session_message",
            "_get_error_followup_message",
            "_get_time_message",
            "_get_idle_message",
        ]
        patchers = []
        for name in names:
            value = "msg" if name in truthy else None
            patcher = mock.patch.object(self.assistant, name, return_value=value)
            patchers.append(patcher)
            patcher.start()
        return patchers

    def test_priority_order(self):
        expected = [
            ("_get_system_message", "system_alert", "high"),
            ("_get_news_message", "news", "medium"),
            ("_get_task_message", "task_reminder", "medium"),
            ("_get_work_session_message", "work_session", "medium"),
            ("_get_error_followup_message", "error_followup", "medium"),
            ("_get_time_message", "time_based", "low"),
            ("_get_idle_message", "idle", "low"),
        ]
        for getter, rtype, priority in expected:
            mock.patch.stopall()
            self._with_getters(**{getter: True})
            reminder = self.assistant._generate_reminder()
            self.assertEqual(reminder["type"], rtype)
            self.assertEqual(reminder["priority"], priority)
            self.assertIn("timestamp", reminder)

    def test_nothing_to_report(self):
        self._with_getters()
        self.assertIsNone(self.assistant._generate_reminder())


class SystemMessageTests(Base):
    def _psutil(self, battery=None, cpu=10.0, mem=None):
        psutil = types.ModuleType("psutil")
        psutil.sensors_battery = mock.Mock(return_value=battery)
        psutil.cpu_percent = mock.Mock(return_value=cpu)
        psutil.virtual_memory = mock.Mock(
            return_value=mem or SimpleNamespace(percent=50.0, used=4 * 1024**3, total=16 * 1024**3)
        )
        return mock.patch.dict("sys.modules", {"psutil": psutil})

    def test_battery_critical(self):
        with self._psutil(battery=SimpleNamespace(power_plugged=False, percent=15)):
            self.assertIn("battery sirf 15%", self.assistant._get_system_message())

    def test_battery_low(self):
        with self._psutil(battery=SimpleNamespace(power_plugged=False, percent=25)):
            self.assertIn("Charger laga lo", self.assistant._get_system_message())

    def test_battery_ok_but_cpu_high(self):
        with self._psutil(battery=SimpleNamespace(power_plugged=False, percent=80), cpu=92.0):
            self.assertIn("CPU 92.0%", self.assistant._get_system_message())

    def test_battery_plugged_cpu_ok_mem_high(self):
        mem = SimpleNamespace(percent=90.0, used=14 * 1024**3, total=16 * 1024**3)
        with self._psutil(battery=SimpleNamespace(power_plugged=True, percent=50), mem=mem):
            self.assertIn("RAM 90.0% full", self.assistant._get_system_message())

    def test_all_healthy_returns_none(self):
        with self._psutil(battery=None):
            self.assertIsNone(self.assistant._get_system_message())

    def test_import_failure_swallowed(self):
        with mock.patch.dict("sys.modules", {"psutil": None}):
            self.assertIsNone(self.assistant._get_system_message())


class NewsMessageTests(Base):
    def test_fresh_cache_used(self):
        self.assistant._news_cache = [{"title": "Cached story"}]
        self.assistant._news_cache_time = datetime.now()
        with mock.patch("orbit.orbit.tools.news.NewsTool") as news_cls:
            self.assertEqual(self.assistant._get_news_message(), "Breaking: Cached story")
        news_cls.assert_not_called()

    def test_fetches_and_fills_cache(self):
        tool = mock.Mock()
        tool.fetch_rss.return_value = {"articles": [{"title": "Fresh story " * 10}]}
        with mock.patch("orbit.orbit.tools.news.NewsTool", return_value=tool):
            message = self.assistant._get_news_message()
        self.assertTrue(message.startswith("Breaking: Fresh"))
        self.assertLessEqual(len(message), len("Breaking: ") + 100)
        self.assertEqual(self.assistant._news_cache_time is not None, True)

    def test_fetch_failure_returns_none(self):
        with mock.patch("orbit.orbit.tools.news.NewsTool", side_effect=RuntimeError("offline")):
            self.assertIsNone(self.assistant._get_news_message())

    def test_empty_title_returns_none(self):
        tool = mock.Mock()
        tool.fetch_rss.return_value = {"articles": [{"title": ""}]}
        with mock.patch("orbit.orbit.tools.news.NewsTool", return_value=tool):
            self.assertIsNone(self.assistant._get_news_message())

    def test_cache_miss_without_fetch_results(self):
        tool = mock.Mock()
        tool.fetch_rss.return_value = {}
        with mock.patch("orbit.orbit.tools.news.NewsTool", return_value=tool):
            self.assertIsNone(self.assistant._get_news_message())


class TaskMessageTests(Base):
    def test_due_task_marked_and_returned(self):
        with mock.patch("orbit.orbit.scheduler.get_due_tasks", return_value=[{"id": 7, "title": "Standup"}]), \
                mock.patch("orbit.orbit.scheduler.mark_notified") as mark:
            self.assertIn("Standup", self.assistant._get_task_message())
        mark.assert_called_once_with(7)

    def test_no_due_tasks(self):
        with mock.patch("orbit.orbit.scheduler.get_due_tasks", return_value=[]):
            self.assertIsNone(self.assistant._get_task_message())

    def test_exception_swallowed(self):
        with mock.patch("orbit.orbit.scheduler.get_due_tasks", side_effect=RuntimeError("db")):
            self.assertIsNone(self.assistant._get_task_message())


class TimeMessageTests(Base):
    def test_morning(self):
        with mock.patch.object(pa.random, "choice", return_value="morning"):
            self.assertEqual(self.assistant._get_time_message(7), "morning")

    def test_late_night(self):
        with mock.patch.object(pa.random, "choice", return_value="night"):
            self.assertEqual(self.assistant._get_time_message(23), "night")

    def test_afternoon(self):
        with mock.patch.object(pa.random, "choice", return_value="lunch"):
            self.assertEqual(self.assistant._get_time_message(14), "lunch")

    def test_ordinary_hour(self):
        self.assertIsNone(self.assistant._get_time_message(11))


class IdleMessageTests(Base):
    def test_long_usage_break_suggestion(self):
        with mock.patch("orbit.orbit.usage_tracker.get_today_stats", return_value={"total_minutes": 75}):
            self.assertIn("75 minute", self.assistant._get_idle_message())

    def test_usage_below_threshold_falls_through(self):
        with mock.patch("orbit.orbit.usage_tracker.get_today_stats", return_value={"total_minutes": 5}), \
                mock.patch("orbit.orbit.core.smart_memory.SmartMemory.get_preferred_topic", return_value="python"):
            self.assertIn("python", self.assistant._get_idle_message())

    def test_usage_error_then_memory_topic(self):
        with mock.patch("orbit.orbit.usage_tracker.get_today_stats", side_effect=RuntimeError("x")), \
                mock.patch("orbit.orbit.core.smart_memory.SmartMemory.get_preferred_topic", return_value="orbit"):
            self.assertIn("orbit", self.assistant._get_idle_message())

    def test_memory_error_uses_curious_prompts(self):
        with mock.patch("orbit.orbit.usage_tracker.get_today_stats", side_effect=RuntimeError("x")), \
                mock.patch("orbit.orbit.core.smart_memory.SmartMemory.get_preferred_topic", side_effect=RuntimeError("y")), \
                mock.patch.object(pa.random, "choice", return_value="curious prompt"):
            self.assertEqual(self.assistant._get_idle_message(), "curious prompt")


class StatusReminderTests(Base):
    def test_status(self):
        self.assistant._reminder_count = 3
        status = self.assistant.get_status()
        self.assertEqual(status["reminders_sent"], 3)
        self.assertIsNone(status["last_reminder"])
        self.assertEqual(status["max_per_session"], pa.MAX_REMINDERS_PER_SESSION)

    def test_status_with_last_reminder(self):
        self.assistant._last_reminder_time = datetime(2026, 1, 1, 10, 0, 0)
        self.assertEqual(
            self.assistant.get_status()["last_reminder"], "2026-01-01T10:00:00"
        )

    def test_get_reminders_capped(self):
        self.assistant._reminders = list(range(60))
        self.assertEqual(len(self.assistant.get_reminders()), 50)


class TopicTrackingTests(Base):
    def test_records_and_caps_sessions(self):
        for i in range(25):
            self.assistant.record_topic(f"topic-{i}")
        self.assertEqual(len(self.assistant._work_sessions), 20)
        self.assertEqual(self.assistant._current_topic, "topic-24")

    def test_first_topic_no_session(self):
        self.assistant.record_topic("first")
        self.assertEqual(self.assistant._work_sessions, [])

    def test_work_session_60_minutes(self):
        self.assistant._current_topic = "refactor"
        self.assistant._topic_start = datetime.now() - timedelta(minutes=61)
        self.assertIn("Break lelo", self.assistant._get_work_session_message())

    def test_work_session_30_minutes(self):
        self.assistant._current_topic = "refactor"
        self.assistant._topic_start = datetime.now() - timedelta(minutes=31)
        self.assertIn("Koi aur help chahiye", self.assistant._get_work_session_message())

    def test_work_session_short_returns_none(self):
        self.assistant._current_topic = "refactor"
        self.assistant._topic_start = datetime.now() - timedelta(minutes=5)
        self.assertIsNone(self.assistant._get_work_session_message())

    def test_work_session_without_topic_start(self):
        self.assertIsNone(self.assistant._get_work_session_message())


class ErrorLogTests(Base):
    def test_record_error_capped(self):
        for i in range(55):
            self.assistant.record_error(f"err-{i}")
        self.assertEqual(len(self.assistant._error_log), 50)

    def test_mark_error_resolved(self):
        self.assistant.record_error("boom")
        self.assistant.mark_error_resolved("boom")
        self.assertTrue(self.assistant._error_log[0][2])

    def test_mark_unknown_error_noop(self):
        self.assistant.record_error("boom")
        self.assistant.mark_error_resolved("other")
        self.assertFalse(self.assistant._error_log[0][2])

    def test_followup_old_error(self):
        self.assistant._error_log = [("boom", datetime.now() - timedelta(minutes=10), False)]
        self.assertIn("boom", self.assistant._get_error_followup_message())

    def test_followup_recent_error_returns_none(self):
        self.assistant._error_log = [("boom", datetime.now(), False)]
        self.assertIsNone(self.assistant._get_error_followup_message())

    def test_followup_no_unresolved(self):
        self.assistant._error_log = [("boom", datetime.now() - timedelta(minutes=10), True)]
        self.assertIsNone(self.assistant._get_error_followup_message())


class ResetTests(Base):
    def test_reset_clears_session_state(self):
        self.assistant._reminder_count = 5
        self.assistant._reminders = [{"a": 1}]
        self.assistant._last_reminder_time = datetime.now()
        self.assistant._last_proactive = datetime.now()
        self.assistant.reset_session()
        self.assertEqual(self.assistant._reminder_count, 0)
        self.assertEqual(self.assistant._reminders, [])
        self.assertIsNone(self.assistant._last_reminder_time)
        self.assertIsNone(self.assistant._last_proactive)


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        with mock.patch.object(pa, "_proactive", None):
            first = pa.get_proactive_assistant()
            second = pa.get_proactive_assistant()
        self.assertIs(first, second)

    def test_singleton_creates_once(self):
        with mock.patch.object(pa, "_proactive", None), \
                mock.patch.object(pa, "ProactiveAssistant") as cls:
            cls.return_value = "singleton"
            self.assertEqual(pa.get_proactive_assistant(), "singleton")
            cls.assert_called_once()


if __name__ == "__main__":
    unittest.main()
