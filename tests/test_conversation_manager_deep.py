"""Deep tests for orbit/orbit/core/conversation_manager.py (Loop 49/3)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import conversation_manager as cm


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(cm, "DATA_DIR", self.d / "convos")
        self.patch.start()
        self.m = cm.ConversationManager()

    def tearDown(self):
        self.patch.stop()


class CreateSendTests(Base):
    def test_create_default_title(self):
        c = self.m.create()
        self.assertTrue(c["title"].startswith("Conversation"))
        self.assertEqual(c["user_id"], "local")
        self.assertEqual(self.m.get_active(), c["id"])

    def test_create_with_title(self):
        c = self.m.create(title="My chat")
        self.assertEqual(c["title"], "My chat")

    def test_create_with_first_message_auto_titles(self):
        c = self.m.create(first_message="hello world from orbit here now extra words")
        self.assertEqual(c["title"], "hello world from orbit here now")
        self.assertEqual(len(c["messages"]), 1)
        self.assertEqual(c["messages"][0]["role"], "user")

    def test_create_user_id_normalized(self):
        c = self.m.create(user_id="")
        self.assertEqual(c["user_id"], "local")

    def test_send_and_get(self):
        c = self.m.create(title="t")
        msg = self.m.send(c["id"], "assistant", "hi", agent="COD")
        self.assertEqual(msg["role"], "assistant")
        self.assertEqual(msg["agent"], "COD")
        got = self.m.get(c["id"])
        self.assertEqual(len(got["messages"]), 1)

    def test_send_auto_titles_second_message(self):
        c = self.m.create()  # "Conversation 1"
        self.m.send(c["id"], "user", "first")
        self.m.send(c["id"], "assistant", "second message becomes title maybe")
        got = self.m.get(c["id"])
        self.assertEqual(got["title"], "second message becomes title maybe")

    def test_send_not_found(self):
        self.assertIsNone(self.m.send("nope", "user", "hi"))

    def test_send_wrong_owner(self):
        c = self.m.create(user_id="alice")
        self.assertIsNone(self.m.send(c["id"], "user", "hi", user_id="bob"))

    def test_get_wrong_owner(self):
        c = self.m.create(user_id="alice")
        self.assertIsNone(self.m.get(c["id"], user_id="bob"))

    def test_get_missing(self):
        self.assertIsNone(self.m.get("missing"))


class ListDeleteRenameTests(Base):
    def test_list_filters_owner(self):
        a = self.m.create(title="a", user_id="alice")
        self.m.create(title="b", user_id="bob")
        lst = self.m.list_all(user_id="alice")
        self.assertEqual([x["id"] for x in lst], [a["id"]])
        self.assertEqual(lst[0]["message_count"], 0)

    def test_delete(self):
        c = self.m.create(title="t")
        self.assertTrue(self.m.delete(c["id"]))
        self.assertIsNone(self.m.get(c["id"]))
        self.assertIsNone(self.m.get_active())

    def test_delete_wrong_owner(self):
        c = self.m.create(user_id="alice")
        self.assertFalse(self.m.delete(c["id"], user_id="bob"))

    def test_delete_missing(self):
        self.assertFalse(self.m.delete("nope"))

    def test_rename(self):
        c = self.m.create(title="old")
        self.assertTrue(self.m.rename(c["id"], "new"))
        self.assertEqual(self.m.get(c["id"])["title"], "new")

    def test_rename_wrong_owner(self):
        c = self.m.create(user_id="alice")
        self.assertFalse(self.m.rename(c["id"], "x", user_id="bob"))

    def test_rename_missing(self):
        self.assertFalse(self.m.rename("nope", "x"))


class SearchExportTests(Base):
    def test_search_scores_and_filters(self):
        c1 = self.m.create(title="Python tips")
        self.m.send(c1["id"], "user", "how to use asyncio")
        c2 = self.m.create(title="Cooking")
        self.m.send(c2["id"], "user", "python in kitchen? no")
        self.m.create(title="Other", user_id="bob")

        r = self.m.search("python")
        ids = [x["id"] for x in r]
        self.assertIn(c1["id"], ids)
        self.assertIn(c2["id"], ids)
        self.assertEqual(r[0]["id"], c1["id"])  # title match gives +3
        self.assertNotIn("bob", str(r))

    def test_search_limit(self):
        for i in range(5):
            c = self.m.create(title=f"match {i}")
        self.assertEqual(len(self.m.search("match", limit=2)), 2)

    def test_export_markdown(self):
        c = self.m.create(title="T")
        self.m.send(c["id"], "user", "hello")
        self.m.send(c["id"], "assistant", "world", agent="COD")
        md = self.m.export_markdown(c["id"])
        self.assertIn("# T", md)
        self.assertIn("🧑 User", md)
        self.assertIn("🤖 ORBIT (COD)", md)
        self.assertIn("hello", md)

    def test_export_missing(self):
        self.assertEqual(self.m.export_markdown("nope"), "")

    def test_export_wrong_owner(self):
        c = self.m.create(user_id="alice")
        self.assertEqual(self.m.export_markdown(c["id"], user_id="bob"), "")


class InternalTests(Base):
    def test_auto_title_long(self):
        t = self.m._auto_title("abcdefghij " * 6)
        self.assertTrue(t.endswith("..."))
        self.assertLessEqual(len(t), 53)

    def test_load_all_corrupt(self):
        p = self.d / "convos" / "conversations.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{bad", encoding="utf-8")
        m2 = cm.ConversationManager()
        self.assertEqual(m2._conversations, {})

    def test_load_all_existing(self):
        c = self.m.create(title="persisted")
        m2 = cm.ConversationManager()
        self.assertIn(c["id"], m2._conversations)

    def test_save_all_failure(self):
        with mock.patch.object(cm, "atomic_write_text", side_effect=OSError("disk")):
            result = self.m._save_all()
        self.assertFalse(result)

    def test_save_single_missing_noop(self):
        self.m._save_single("nope")  # should not raise

    def test_active_set_get(self):
        c1 = self.m.create(title="a")
        c2 = self.m.create(title="b")
        self.m.set_active(c1["id"])
        self.assertEqual(self.m.get_active(), c1["id"])
        self.m.set_active("nope")
        self.assertEqual(self.m.get_active(), c1["id"])

    def test_owned_local_defaults(self):
        conv = cm.Conversation(user_id="")
        self.assertTrue(self.m._owned(conv, ""))


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(cm, "_instance", None), \
                mock.patch.object(cm, "DATA_DIR", Path(tempfile.mkdtemp()) / "c"):
            a = cm.get_conversation_manager()
            b = cm.get_conversation_manager()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
