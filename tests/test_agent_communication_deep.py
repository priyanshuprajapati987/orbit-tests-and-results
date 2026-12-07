"""Deep tests for orbit/orbit/core/agent_communication.py (Loop 68)."""

import unittest
from unittest import mock

from orbit.orbit.core import agent_communication as ac


class EnumAndMessageTests(unittest.TestCase):
    def test_message_type_values(self):
        self.assertEqual(ac.MessageType.DIRECT.value, "direct")
        self.assertEqual(ac.MessageType.BROADCAST.value, "broadcast")
        self.assertEqual(ac.MessageType.REQUEST.value, "request")
        self.assertEqual(ac.MessageType.RESPONSE.value, "response")
        self.assertEqual(ac.MessageType.EVENT.value, "event")
        self.assertEqual(ac.MessageType.COMMAND.value, "command")

    def test_message_priority_values(self):
        self.assertEqual(ac.MessagePriority.LOW.value, "low")
        self.assertEqual(ac.MessagePriority.NORMAL.value, "normal")
        self.assertEqual(ac.MessagePriority.HIGH.value, "high")
        self.assertEqual(ac.MessagePriority.URGENT.value, "urgent")

    def test_message_defaults(self):
        m = ac.Message(sender="a", receiver="b", content="hi")
        self.assertEqual(len(m.id), 8)
        self.assertEqual(m.msg_type, ac.MessageType.DIRECT)
        self.assertEqual(m.priority, ac.MessagePriority.NORMAL)
        self.assertFalse(m.requires_response)
        self.assertEqual(m.metadata, {})
        self.assertFalse(m.read)
        self.assertFalse(m.responded)
        self.assertIsNone(m.response)

    def test_message_custom(self):
        m = ac.Message(
            sender="a",
            receiver="b",
            content="hi",
            msg_type=ac.MessageType.EVENT,
            priority=ac.MessagePriority.URGENT,
            requires_response=True,
            metadata={"k": 1},
        )
        self.assertEqual(m.metadata, {"k": 1})
        self.assertTrue(m.requires_response)


class AgentRegistryTests(unittest.TestCase):
    def setUp(self):
        self.comm = ac.AgentCommunication()

    def test_register_and_unregister(self):
        self.comm.register_agent("a", "Alpha", ["x"])
        self.assertIn("a", self.comm.agents)
        self.assertEqual(self.comm.agents["a"]["capabilities"], ["x"])
        self.comm.unregister_agent("a")
        self.assertNotIn("a", self.comm.agents)

    def test_register_default_capabilities(self):
        self.comm.register_agent("a", "Alpha")
        self.assertEqual(self.comm.agents["a"]["capabilities"], [])

    def test_unregister_missing_is_noop(self):
        self.comm.unregister_agent("nope")
        self.assertNotIn("nope", self.comm.agents)


class SendMessageTests(unittest.TestCase):
    def setUp(self):
        self.comm = ac.AgentCommunication()

    def test_unknown_sender_warns_and_still_sends(self):
        self.comm.register_agent("b", "Bravo")
        with mock.patch.object(ac.logger, "warning") as warn:
            m = self.comm.send_message("ghost", "b", "hello")
        warn.assert_called_once()
        self.assertEqual(m.receiver, "b")
        self.assertEqual(self.comm.agents["b"]["messages_received"], 1)

    def test_sender_counters_updated(self):
        self.comm.register_agent("a", "Alpha")
        self.comm.register_agent("b", "Bravo")
        self.comm.send_message("a", "b", "hello")
        self.assertEqual(self.comm.agents["a"]["messages_sent"], 1)
        self.assertEqual(self.comm.agents["b"]["messages_received"], 1)

    def test_offline_receiver_is_queued(self):
        self.comm.register_agent("a", "Alpha")
        m = self.comm.send_message("a", "offline", "hello")
        self.assertIn(m, self.comm.message_queue)
        self.assertEqual(self.comm.get_queue_status()["queue_size"], 1)

    def test_broadcast_reaches_all_other_agents(self):
        for aid in ("a", "b", "c"):
            self.comm.register_agent(aid, aid.upper())
        seen = []
        self.comm.register_broadcast_handler(seen.append)
        self.comm.send_message("a", "broadcast", "everyone")
        self.assertEqual(len(seen), 1)
        self.assertEqual(self.comm.agents["b"]["messages_received"], 1)
        self.assertEqual(self.comm.agents["c"]["messages_received"], 1)
        # Sender should not count its own broadcast.
        self.assertEqual(self.comm.agents["a"]["messages_received"], 0)

    def test_broadcast_handler_exception_is_logged(self):
        self.comm.register_agent("a", "A")
        self.comm.register_agent("b", "B")

        def bad(_msg):
            raise RuntimeError("boom")

        self.comm.register_broadcast_handler(bad)
        with mock.patch.object(ac.logger, "error") as err:
            self.comm.send_message("a", "broadcast", "x")
        err.assert_called_once()

    def test_history_trim(self):
        self.comm.max_message_history = 2
        self.comm.register_agent("a", "A")
        self.comm.register_agent("b", "B")
        for i in range(4):
            self.comm.send_message("a", "b", str(i))
        self.assertLessEqual(len(self.comm.messages), 2)


class DirectHandlerTests(unittest.TestCase):
    def setUp(self):
        self.comm = ac.AgentCommunication()
        self.comm.register_agent("a", "A")
        self.comm.register_agent("b", "B")

    def test_handler_sets_response_when_requested(self):
        def handler(msg):
            msg.response = "pong"
            msg.responded = True
            return "pong"

        self.comm.register_handler("b", handler)
        m = self.comm.send_message("a", "b", "ping", requires_response=True)
        self.assertEqual(m.response, "pong")
        self.assertTrue(m.responded)

    def test_handler_without_requires_response_ignores_return(self):
        self.comm.register_handler("b", lambda msg: "ignored")
        m = self.comm.send_message("a", "b", "ping")
        self.assertIsNone(m.response)
        self.assertFalse(m.responded)

    def test_handler_exception_is_logged(self):
        def bad(_msg):
            raise RuntimeError("nope")

        self.comm.register_handler("b", bad)
        with mock.patch.object(ac.logger, "error") as err:
            self.comm.send_message("a", "b", "ping", requires_response=True)
        err.assert_called_once()


class QueryAndStatsTests(unittest.TestCase):
    def setUp(self):
        self.comm = ac.AgentCommunication()
        self.comm.register_agent("a", "A")
        self.comm.register_agent("b", "B")
        self.m1 = self.comm.send_message("a", "b", "one", msg_type=ac.MessageType.EVENT)
        self.m2 = self.comm.send_message("a", "b", "two")

    def test_filter_by_agent(self):
        msgs = self.comm.get_messages(agent_id="a")
        self.assertEqual(len(msgs), 2)

    def test_filter_by_type(self):
        msgs = self.comm.get_messages(msg_type=ac.MessageType.EVENT)
        self.assertEqual(len(msgs), 1)

    def test_filter_unread_only(self):
        unread = self.comm.get_messages(agent_id="b", unread_only=True)
        self.assertEqual(len(unread), 2)
        self.comm.mark_read(self.m1.id)
        unread = self.comm.get_messages(agent_id="b", unread_only=True)
        self.assertEqual(len(unread), 1)

    def test_limit(self):
        self.assertEqual(len(self.comm.get_messages(limit=1)), 1)

    def test_mark_read_unknown_id(self):
        self.comm.mark_read("does-not-exist")
        self.assertFalse(self.m1.read)

    def test_queue_status(self):
        status = self.comm.get_queue_status()
        self.assertEqual(status["agents_online"], 2)
        self.assertEqual(status["agents_total"], 2)
        self.assertEqual(status["total_messages"], 2)
        self.assertEqual(status["queue_size"], 0)

    def test_agent_stats(self):
        stats = self.comm.get_agent_stats("a")
        self.assertEqual(stats["name"], "A")
        self.assertEqual(stats["messages_sent"], 2)
        self.assertEqual(stats["messages_received"], 0)
        self.assertIn("last_seen", stats)

    def test_agent_stats_missing(self):
        self.assertIsNone(self.comm.get_agent_stats("ghost"))


class RequestResponseTests(unittest.TestCase):
    def setUp(self):
        self.comm = ac.AgentCommunication()
        self.comm.register_agent("a", "A")
        self.comm.register_agent("b", "B")

    def test_response_returned(self):
        def handler(msg):
            msg.response = "answer"
            msg.responded = True
            return "answer"

        self.comm.register_handler("b", handler)
        self.assertEqual(self.comm.request_response("a", "b", "q", timeout=1.0), "answer")

    def test_timeout_returns_none(self):
        with mock.patch.object(ac.logger, "warning") as warn:
            result = self.comm.request_response("a", "b", "q", timeout=0)
        self.assertIsNone(result)
        warn.assert_called_once()

    def test_timeout_loop_sleeps_between_polls(self):
        with mock.patch.object(ac.time, "monotonic", side_effect=[0.0, 0.5, 2.0]):
            with mock.patch.object(ac.time, "sleep") as sleep:
                result = self.comm.request_response("a", "b", "q", timeout=1.0)
        self.assertIsNone(result)
        sleep.assert_called_once()


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self._orig = ac._agent_comm
        ac._agent_comm = ac.AgentCommunication()
        self.addCleanup(setattr, ac, "_agent_comm", self._orig)

    def test_singleton(self):
        first = ac.get_agent_communication()
        second = ac.get_agent_communication()
        self.assertIs(first, second)

    def test_singleton_created_when_missing(self):
        ac._agent_comm = None
        comm = ac.get_agent_communication()
        self.assertIsInstance(comm, ac.AgentCommunication)
        self.assertIs(ac._agent_comm, comm)

    def test_module_register_send_get(self):
        ac.register_agent("a", "A")
        ac.register_agent("b", "B")
        m = ac.send_message("a", "b", "hi")
        self.assertEqual(m.content, "hi")
        msgs = ac.get_messages(agent_id="a")
        self.assertEqual(len(msgs), 1)
        self.assertEqual(ac.get_agent_stats("a")["messages_sent"], 1)

    def test_get_agent_stats_missing(self):
        self.assertIsNone(ac.get_agent_stats("ghost"))


if __name__ == "__main__":
    unittest.main()
