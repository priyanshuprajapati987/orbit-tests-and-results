"""Gap coverage for orbit/orbit/core/event_bus.py (Loop 67)."""

import queue
import unittest
from unittest import mock

import orbit.orbit.core.event_bus as eb


class EventBusGapTests(unittest.TestCase):
    def test_process_async_queue_empty_then_event(self):
        bus = eb.EventBus()
        calls = []
        bus.subscribe("evt", lambda e: calls.append(e.data))

        events = [queue.Empty(), eb.Event("evt", {"x": 1}, "src"), RuntimeError("stop")]
        marks = []

        class FakeQ:
            def get(self, timeout=0.5):
                v = events.pop(0)
                if isinstance(v, Exception):
                    raise v
                return v
            def task_done(self):
                marks.append("done")

        bus._async_queue = FakeQ()  # type: ignore[assignment]
        with self.assertRaises(RuntimeError):
            bus._process_async_queue()
        self.assertEqual(calls, [{"x": 1}])
        self.assertEqual(marks, ["done"])

    def test_publish_async_and_ensure_worker_starts_once(self):
        bus = eb.EventBus()
        started = []

        class FakeThread:
            def __init__(self, target=None, daemon=None):
                started.append((target, daemon))
            def start(self):
                started.append("started")

        with mock.patch("orbit.orbit.core.event_bus.threading.Thread", FakeThread):
            bus.publish_async("a", {"k": 1}, source="t")
            bus._ensure_worker()  # no-op second time
        self.assertEqual(len([x for x in started if x == "started"]), 1)
        evt = bus._async_queue.get_nowait()
        self.assertEqual(evt.event_type, "a")

if __name__ == "__main__":
    unittest.main()
