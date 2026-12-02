"""Deep tests for orbit/orbit/core/memory/types.py (Loop 58/2)."""

import unittest
from datetime import datetime, timedelta

from orbit.orbit.core.memory.types import (
    ContextType,
    IntentType,
    MemoryContext,
    MemoryEntry,
    MemoryMetadata,
    TaskEntry,
)


class EnumTests(unittest.TestCase):
    def test_context_and_intent_values(self):
        self.assertEqual(ContextType.CHAT.value, "chat")
        self.assertEqual(ContextType.GIRLFRIEND.value, "girlfriend")
        self.assertEqual(IntentType.WORLD_MONITOR.value, "worldmonitor")
        self.assertEqual(IntentType.USAGE.value, "usage")


class MemoryEntryTests(unittest.TestCase):
    def test_defaults_and_to_dict(self):
        entry = MemoryEntry(timestamp="t", user="u", assistant="a")
        data = entry.to_dict()
        self.assertEqual(data["context"], "chat")
        self.assertEqual(data["platform"], "desktop")
        self.assertEqual(data["agent"], "unknown")
        self.assertEqual(data["verification_status"], "unverified")
        self.assertEqual(data["review_status"], "pending")
        self.assertEqual(data["metadata"], {})
        self.assertEqual(data["timestamp"], "t")

    def test_from_dict_full(self):
        entry = MemoryEntry.from_dict({
            "timestamp": "t1", "user": "u", "assistant": "a", "context": "news",
            "platform": "web", "session_id": "s", "source": "src",
            "confidence": "0.75", "provenance": {"k": 1}, "agent": "queen",
            "verification_status": "verified", "review_status": "approved",
            "metadata": {"m": 1},
        })
        self.assertEqual(entry.context, "news")
        self.assertEqual(entry.confidence, 0.75)
        self.assertEqual(entry.provenance, {"k": 1})
        self.assertEqual(entry.session_id, "s")
        self.assertEqual(entry.metadata, {"m": 1})

    def test_from_dict_defaults(self):
        entry = MemoryEntry.from_dict({})
        self.assertEqual(entry.user, "")
        self.assertEqual(entry.assistant, "")
        self.assertIsNone(entry.session_id)
        self.assertEqual(entry.confidence, 0.0)
        self.assertEqual(entry.provenance, {"legacy": True})
        self.assertIsInstance(entry.timestamp, str)

    def test_from_dict_none_provenance_uses_legacy(self):
        entry = MemoryEntry.from_dict({"provenance": None})
        self.assertEqual(entry.provenance, {"legacy": True})


class MemoryMetadataTests(unittest.TestCase):
    def test_is_expired_false_without_expiry(self):
        meta = MemoryMetadata(created_at=datetime.now(), last_accessed=datetime.now())
        self.assertFalse(meta.is_expired())
        self.assertFalse(meta.should_cleanup())

    def test_is_expired_true_in_past(self):
        meta = MemoryMetadata(
            created_at=datetime.now(),
            last_accessed=datetime.now(),
            expires_at=datetime.now() - timedelta(seconds=1),
        )
        self.assertTrue(meta.is_expired())
        self.assertTrue(meta.should_cleanup())

    def test_is_expired_false_in_future(self):
        meta = MemoryMetadata(
            created_at=datetime.now(),
            last_accessed=datetime.now(),
            expires_at=datetime.now() + timedelta(days=1),
        )
        self.assertFalse(meta.is_expired())


class TaskEntryTests(unittest.TestCase):
    def test_defaults_and_to_dict(self):
        task = TaskEntry(id=1, title="t", description="d")
        data = task.to_dict()
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["status"], "pending")
        self.assertFalse(data["notified"])
        self.assertEqual(data["platforms"], ["desktop", "web", "mobile"])
        self.assertEqual(data["metadata"], {})
        self.assertIsInstance(data["created"], str)

    def test_from_dict_full(self):
        task = TaskEntry.from_dict({
            "id": 5, "title": "t", "description": "d", "due": "2026-01-01",
            "notes": "n", "status": "done", "created": "c", "notified": True,
            "repeat": "daily", "platforms": ["web"], "metadata": {"x": 1},
        })
        self.assertEqual(task.id, 5)
        self.assertTrue(task.notified)
        self.assertEqual(task.repeat, "daily")
        self.assertEqual(task.platforms, ["web"])

    def test_from_dict_defaults(self):
        task = TaskEntry.from_dict({})
        self.assertEqual(task.id, 0)
        self.assertEqual(task.title, "")
        self.assertEqual(task.status, "pending")
        self.assertEqual(task.platforms, ["desktop", "web", "mobile"])
        self.assertIsInstance(task.created, str)


class MemoryContextTests(unittest.TestCase):
    def _ctx(self, entries):
        return MemoryContext(
            recent_conversations=entries,
            active_tasks=[],
            user_preferences={"lang": "hi"},
            platform="desktop",
            session_id="s1",
        )

    def test_get_context_str_empty(self):
        self.assertEqual(self._ctx([]).get_context_str(), "")

    def test_get_context_str_limit(self):
        entries = [
            MemoryEntry(timestamp=str(i), user=f"u{i}", assistant=f"a{i}")
            for i in range(3)
        ]
        text = self._ctx(entries).get_context_str(limit=2)
        self.assertNotIn("u0", text)
        self.assertIn("User: u2", text)
        self.assertIn("ORBIT: a2", text)

    def test_to_dict(self):
        ctx = self._ctx([MemoryEntry(timestamp="t", user="u", assistant="a")])
        data = ctx.to_dict()
        self.assertEqual(data["platform"], "desktop")
        self.assertEqual(data["session_id"], "s1")
        self.assertEqual(data["user_preferences"], {"lang": "hi"})
        self.assertEqual(len(data["recent_conversations"]), 1)
        self.assertEqual(data["active_tasks"], [])


if __name__ == "__main__":
    unittest.main()
