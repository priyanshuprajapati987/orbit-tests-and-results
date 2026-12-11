"""Deep tests for orbit/orbit/memory.py (Loop 78/1)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit import memory as mem


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "orbit_memory.json"
        patcher = mock.patch.object(mem, "MEMORY_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(mock.patch.stopall)

    def write(self, items):
        self.file.write_text(json.dumps(items), encoding="utf-8")
        return items

    def entry(self, user="hi", assistant="hello", days_ago=0, context=""):
        ts = (datetime.now() - timedelta(days=days_ago)).isoformat()
        return {"timestamp": ts, "user": user, "assistant": assistant, "context": context}


class SanitizeTests(Base):
    def test_user_and_assistant_cleaned(self):
        with mock.patch.object(mem, "sanitize_recalled_memory", side_effect=lambda s: f"<{s}>"):
            clean = mem._sanitize_item(self.entry(user="u", assistant="a"))
        self.assertEqual(clean["user"], "<u>")
        self.assertEqual(clean["assistant"], "<a>")

    def test_missing_fields_untouched(self):
        item = {"timestamp": "t", "user": "", "assistant": ""}
        with mock.patch.object(mem, "sanitize_recalled_memory") as sanitize:
            clean = mem._sanitize_item(item)
        sanitize.assert_not_called()
        self.assertEqual(clean, item)

    def test_returns_copy(self):
        item = self.entry(user="u")
        clean = mem._sanitize_item(item)
        self.assertIsNot(clean, item)


class LoadSaveTests(Base):
    def test_load_missing_file(self):
        self.assertEqual(mem._load(), [])

    def test_load_valid(self):
        items = self.write([self.entry()])
        self.assertEqual(mem._load(), items)

    def test_load_corrupt_json(self):
        self.file.write_text("{bad", encoding="utf-8")
        self.assertEqual(mem._load(), [])

    def test_load_oserror(self):
        self.file.write_text("[]", encoding="utf-8")
        with mock.patch("builtins.open", side_effect=OSError("denied")):
            self.assertEqual(mem._load(), [])

    def test_save_trims_to_max(self):
        items = [self.entry(user=str(i)) for i in range(5)]
        with mock.patch.object(mem, "MAX_MEMORIES", 2):
            self.assertIsNone(mem._save(items))
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual([i["user"] for i in saved], ["3", "4"])

    def test_save_failure_logged(self):
        with mock.patch("builtins.open", side_effect=OSError("disk")), \
                mock.patch.object(mem.logger, "error") as log:
            self.assertFalse(mem._save([self.entry()]))
        log.assert_called_once()


class AgeTests(Base):
    def test_old_item(self):
        self.assertTrue(mem._is_older_than(self.entry(days_ago=10), 7))

    def test_recent_item(self):
        self.assertFalse(mem._is_older_than(self.entry(days_ago=1), 7))

    def test_invalid_timestamp(self):
        self.assertFalse(mem._is_older_than({"timestamp": "not-a-date"}, 7))

    def test_missing_timestamp(self):
        self.assertFalse(mem._is_older_than({"timestamp": None}, 7))


class CleanupTests(Base):
    def setUp(self):
        super().setUp()
        self.write([self.entry(user="old", days_ago=10), self.entry(user="new", days_ago=1)])

    def test_count_pending(self):
        self.assertEqual(mem.count_pending_cleanup(), 1)

    def test_get_pending(self):
        pending = mem.get_pending_cleanup()
        self.assertEqual([p["user"] for p in pending], ["old"])

    def test_apply_cleanup_removes_old(self):
        self.assertEqual(mem.apply_cleanup(), 1)
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual([i["user"] for i in saved], ["new"])

    def test_apply_cleanup_noop(self):
        self.write([self.entry(user="fresh", days_ago=0)])
        with mock.patch.object(mem.logger, "debug") as debug:
            self.assertEqual(mem.apply_cleanup(), 0)
        debug.assert_called_once()


class ConversationTests(Base):
    def test_save_and_read(self):
        mem.save_conversation("hello", "hi there", context="chat")
        data = mem.get_all()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["user"], "hello")
        self.assertEqual(data[0]["context"], "chat")

    def test_get_recent_limits_and_sanitizes(self):
        for i in range(4):
            mem.save_conversation(f"u{i}", f"a{i}")
        recent = mem.get_recent(2)
        self.assertEqual([r["user"] for r in recent], ["u2", "u3"])

    def test_set_max_age_floor(self):
        original = mem.MAX_AGE_DAYS
        try:
            mem.set_max_age(0)
            self.assertEqual(mem.MAX_AGE_DAYS, 1)
            mem.set_max_age(14)
            self.assertEqual(mem.MAX_AGE_DAYS, 14)
        finally:
            mem.MAX_AGE_DAYS = original

    def test_search_in_user_and_assistant(self):
        mem.save_conversation("python rocks", "indeed")
        mem.save_conversation("other", "python too")
        mem.save_conversation("nothing", "here")
        results = mem.search("python")
        self.assertEqual(len(results), 2)

    def test_search_limit(self):
        for i in range(5):
            mem.save_conversation(f"python {i}", "x")
        self.assertEqual(len(mem.search("python", limit=2)), 2)

    def test_search_no_match(self):
        mem.save_conversation("abc", "def")
        self.assertEqual(mem.search("zzz"), [])

    def test_clear(self):
        mem.save_conversation("x", "y")
        mem.clear()
        self.assertEqual(mem.get_all(), [])

    def test_context_str_empty(self):
        self.assertEqual(mem.get_context_str(), "")

    def test_context_str_content(self):
        mem.save_conversation("q", "a")
        text = mem.get_context_str()
        self.assertIn("User: q", text)
        self.assertIn("ORBIT: a", text)


class ThreeLayerTests(Base):
    def setUp(self):
        super().setUp()
        mem.save_conversation("python tip", "use asyncio", context="dev")
        mem.save_conversation("unrelated", "nothing")
        mem.save_conversation("more python", "generators are lazy")

    def test_entry_id_stable(self):
        item = self.entry()
        self.assertEqual(mem._entry_id(item), mem._entry_id(dict(item)))
        self.assertEqual(len(mem._entry_id(item)), 8)

    def test_search_compact_matches(self):
        results = mem.search_compact("python")
        self.assertEqual(len(results), 2)
        self.assertIn("id", results[0])
        self.assertIn("->", results[0]["snippet"])
        self.assertIn("timestamp", results[0])

    def test_search_compact_limit(self):
        self.assertEqual(len(mem.search_compact("python", limit=1)), 1)

    def test_search_compact_no_match(self):
        self.assertEqual(mem.search_compact("zzz"), [])

    def test_timeline_pagination(self):
        first = mem.timeline(limit=2, offset=0)
        second = mem.timeline(limit=2, offset=2)
        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 1)
        self.assertEqual(first[0]["user"], "python tip")

    def test_timeline_truncates_fields(self):
        long_user = "u" * 300
        long_assistant = "a" * 300
        mem.clear()
        mem.save_conversation(long_user, long_assistant)
        page = mem.timeline()
        self.assertEqual(len(page[0]["user"]), 100)
        self.assertEqual(len(page[0]["assistant"]), 100)

    def test_get_observations_full_detail(self):
        compact = mem.search_compact("python")
        ids = [c["id"] for c in compact]
        full = mem.get_observations(ids)
        self.assertEqual(len(full), 2)
        self.assertEqual(full[0]["context"], "dev")
        self.assertEqual(full[0]["user"], "python tip")

    def test_get_observations_unknown_ids(self):
        self.assertEqual(mem.get_observations(["missing"]), [])


if __name__ == "__main__":
    unittest.main()
