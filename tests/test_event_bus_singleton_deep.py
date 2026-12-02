"""Deep tests for orbit/orbit/core/event_bus.py singleton DCL (Loop 57/1)."""

import unittest
from unittest import mock

from orbit.orbit.core import event_bus as eb


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._orig = eb._event_bus
        eb._event_bus = None

    def tearDown(self):
        eb._event_bus = self._orig

    def test_double_checked_locking_returns_singleton(self):
        first = eb.get_event_bus()
        second = eb.get_event_bus()
        self.assertIs(first, second)
        self.assertIsInstance(first, eb.EventBus)

    def test_singleton_created_through_lock_once(self):
        with mock.patch.object(eb, "_event_bus_lock") as lock:
            lock.__enter__.return_value = None
            lock.__exit__.return_value = False
            bus = eb.get_event_bus()
        lock.__enter__.assert_called_once()
        self.assertIsInstance(bus, eb.EventBus)


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self._orig = eb._event_bus
        eb._event_bus = None
        self.addCleanup(setattr, eb, "_event_bus", self._orig)

    def test_module_wrappers_delegate(self):
        seen = []
        eb.subscribe("unit.test", lambda e: seen.append(e.event_type))
        eb.subscribe_all(lambda e: seen.append("all:" + e.event_type))
        event = eb.publish("unit.test", {"n": 1}, source="pytest")
        self.assertEqual(event.event_type, "unit.test")
        self.assertIn("unit.test", seen)
        self.assertIn("all:unit.test", seen)
        history = eb.get_history("unit.test", limit=1)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["source"], "pytest")
        stats = eb.get_stats()
        self.assertGreaterEqual(stats["total_subscribers"], 1)
        self.assertGreaterEqual(stats["wildcard_subscribers"], 1)


if __name__ == "__main__":
    unittest.main()
