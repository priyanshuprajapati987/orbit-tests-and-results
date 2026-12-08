"""Deep tests for orbit/orbit/core/event_bus.py (Loop 70)."""

import queue
import unittest
from unittest import mock

from orbit.orbit.core import event_bus as eb


class EventTests(unittest.TestCase):
    def test_event_fields(self):
        event = eb.Event("test.event", {"k": 1}, source="unit")
        self.assertTrue(event.id.startswith("test.event_"))
        self.assertEqual(event.event_type, "test.event")
        self.assertEqual(event.data, {"k": 1})
        self.assertEqual(event.source, "unit")
        self.assertFalse(event.handled)
        self.assertIsNotNone(event.timestamp)

    def test_event_ids_are_unique(self):
        ids = {eb.Event("burst").id for _ in range(50)}
        self.assertEqual(len(ids), 50)


class SubscribeTests(unittest.TestCase):
    def setUp(self):
        self.bus = eb.EventBus()

    def test_subscribe_and_get_subscribers(self):
        handler = mock.Mock()
        self.bus.subscribe("a", handler)
        self.assertEqual(self.bus.get_subscribers("a"), {"a": 1})
        self.assertEqual(self.bus.get_subscribers(), {"a": 1})

    def test_get_subscribers_unknown_type(self):
        self.assertEqual(self.bus.get_subscribers("missing"), {"missing": 0})

    def test_subscribe_all(self):
        handler = mock.Mock()
        self.bus.subscribe_all(handler)
        self.assertEqual(self.bus.get_stats()["wildcard_subscribers"], 1)

    def test_unsubscribe(self):
        handler = mock.Mock()
        self.bus.subscribe("a", handler)
        self.bus.unsubscribe("a", handler)
        self.assertEqual(self.bus.get_subscribers("a"), {"a": 0})

    def test_unsubscribe_unknown_type_is_noop(self):
        self.bus.unsubscribe("nope", mock.Mock())

    def test_unsubscribe_handler_not_registered(self):
        self.bus.subscribe("a", mock.Mock())
        self.bus.unsubscribe("a", mock.Mock())
        self.assertEqual(self.bus.get_subscribers("a"), {"a": 1})

    def test_unsubscribe_all(self):
        handler = mock.Mock()
        self.bus.subscribe("a", handler)
        self.bus.subscribe("b", handler)
        self.bus.subscribe_all(handler)
        self.bus.unsubscribe_all(handler)
        self.assertEqual(self.bus.wildcard_subscribers, [])
        self.assertEqual(self.bus.subscribers["a"], [])
        self.assertEqual(self.bus.subscribers["b"], [])


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.bus = eb.EventBus()

    def test_publish_calls_handlers(self):
        seen = []
        self.bus.subscribe("ping", seen.append)
        event = self.bus.publish("ping", {"x": 1}, source="unit")
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0], event)
        self.assertTrue(event.handled)
        self.assertEqual(event.source, "unit")

    def test_publish_handler_error_is_logged(self):
        self.bus.subscribe("ping", mock.Mock(side_effect=RuntimeError("handler blew up")))
        with mock.patch.object(eb.logger, "error") as err:
            self.bus.publish("ping")
        err.assert_called_once()

    def test_publish_wildcard_handler(self):
        seen = []
        self.bus.subscribe_all(seen.append)
        event = self.bus.publish("anything")
        self.assertEqual(seen, [event])
        self.assertFalse(event.handled)

    def test_publish_wildcard_error_is_logged(self):
        self.bus.subscribe_all(mock.Mock(side_effect=RuntimeError("wildcard blew up")))
        with mock.patch.object(eb.logger, "error") as err:
            self.bus.publish("x")
        err.assert_called_once()

    def test_publish_records_history(self):
        self.bus.publish("alpha", {"note": "hello"}, source="unit")
        history = self.bus.get_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["event_type"], "alpha")
        self.assertEqual(history[0]["source"], "unit")
        self.assertEqual(history[0]["data"], "{'note': 'hello'}")

    def test_history_data_none_when_falsy(self):
        self.bus.publish("empty", None)
        self.assertIsNone(self.bus.get_history()[0]["data"])

    def test_history_truncated_to_max(self):
        self.bus.max_history = 3
        for i in range(5):
            self.bus.publish("evt", i)
        history = self.bus.get_history()
        self.assertEqual(len(history), 3)

    def test_get_history_filters_type_and_limit(self):
        self.bus.publish("a", 1)
        self.bus.publish("b", 2)
        self.bus.publish("a", 3)
        self.assertEqual(len(self.bus.get_history("a")), 2)
        self.assertEqual(len(self.bus.get_history("a", limit=1)), 1)
        self.assertEqual(len(self.bus.get_history()), 3)

    def test_get_stats(self):
        self.bus.subscribe("a", mock.Mock())
        self.bus.subscribe("a", mock.Mock())
        self.bus.subscribe_all(mock.Mock())
        self.bus.publish("a")
        stats = self.bus.get_stats()
        self.assertEqual(stats["total_events"], 1)
        self.assertEqual(stats["total_subscribers"], 2)
        self.assertEqual(stats["wildcard_subscribers"], 1)
        self.assertEqual(stats["event_types"], ["a"])
        self.assertEqual(stats["async_queue_size"], 0)


class AsyncTests(unittest.TestCase):
    def setUp(self):
        self.bus = eb.EventBus()

    def test_publish_async_queues_and_starts_worker(self):
        with mock.patch.object(self.bus, "_ensure_worker") as ensure:
            self.bus.publish_async("evt", {"a": 1}, source="unit")
        ensure.assert_called_once()
        self.assertEqual(self.bus._async_queue.qsize(), 1)

    def test_ensure_worker_only_starts_once(self):
        with mock.patch.object(eb.threading, "Thread") as thread_cls:
            self.bus._ensure_worker()
            self.bus._ensure_worker()
        thread_cls.assert_called_once()
        self.assertTrue(self.bus._worker_started)

    def test_process_async_queue_publishes_then_task_done(self):
        event = eb.Event("queued", {"n": 1}, source="src")
        script = [queue.Empty(), event, RuntimeError("stop")]

        def fake_get(timeout=None):
            item = script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with mock.patch.object(self.bus._async_queue, "get", side_effect=fake_get):
            with mock.patch.object(self.bus._async_queue, "task_done") as done:
                with mock.patch.object(self.bus, "publish") as publish:
                    with self.assertRaises(RuntimeError):
                        self.bus._process_async_queue()
        publish.assert_called_once_with("queued", {"n": 1}, "src")
        done.assert_called_once()


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = eb._event_bus
        eb._event_bus = None
        self.addCleanup(setattr, eb, "_event_bus", self._saved)

    def test_get_event_bus_singleton(self):
        first = eb.get_event_bus()
        second = eb.get_event_bus()
        self.assertIs(first, second)
        self.assertIsInstance(first, eb.EventBus)

    def test_module_wrappers(self):
        bus = eb.get_event_bus()
        handler = mock.Mock()
        eb.subscribe("wrap", handler)
        self.assertIn(handler, bus.subscribers["wrap"])

        all_handler = mock.Mock()
        eb.subscribe_all(all_handler)
        self.assertIn(all_handler, bus.wildcard_subscribers)

        event = eb.publish("wrap", {"k": 1})
        handler.assert_called_once_with(event)
        self.assertEqual(eb.get_history("wrap")[-1]["id"], event.id)
        self.assertGreaterEqual(eb.get_stats()["total_events"], 1)

    def test_publish_async_wrapper(self):
        bus = eb.get_event_bus()
        with mock.patch.object(bus, "_ensure_worker") as ensure:
            eb.publish_async("wrap.async", {"k": 1})
        ensure.assert_called_once()
        self.assertEqual(bus._async_queue.qsize(), 1)


if __name__ == "__main__":
    unittest.main()
