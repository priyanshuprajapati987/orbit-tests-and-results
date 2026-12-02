"""Deep tests for orbit/orbit/core/chat_archive_bp.py (Loop 58/4)."""

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from flask import Flask

from orbit.orbit.core import chat_archive_bp as cb


def _msg(role="user", content="hi"):
    return {"role": role, "content": content}


def _json_zip(name, payload):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, json.dumps(payload))
    return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cb.chat_archive_bp)
        self.client = self.app.test_client()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stats_path = self.tmp / "chat_archive" / "stats.json"
        self._orig_stats_path = cb._stats_path
        cb._stats_path = self.stats_path
        self.addCleanup(setattr, cb, "_stats_path", self._orig_stats_path)
        manager = mock.patch.object(cb, "get_conversation_manager")
        self.manager = manager.start().return_value
        self.addCleanup(manager.stop)
        consolidator = mock.patch.object(cb, "get_memory_consolidation")
        self.consolidator = consolidator.start().return_value
        self.addCleanup(consolidator.stop)


class StatsTests(Base):
    def test_stats_file_caches(self):
        cb._stats_path = None
        fake_dir = self.tmp / "data"
        with mock.patch.object(cb, "orbit_data_dir", return_value=fake_dir):
            first = cb._stats_file()
            second = cb._stats_file()
        self.assertEqual(first, fake_dir / "chat_archive" / "stats.json")
        self.assertIs(first, second)

    def test_load_stats_missing_returns_defaults(self):
        stats = cb._load_stats()
        self.assertEqual(stats["exports"], 0)
        self.assertEqual(stats["conversations_imported"], 0)
        self.assertIsNone(stats["last_export"])

    def test_load_stats_reads_dict(self):
        self.stats_path.parent.mkdir(parents=True)
        self.stats_path.write_text(json.dumps({"exports": 3}), encoding="utf-8")
        self.assertEqual(cb._load_stats(), {"exports": 3})

    def test_load_stats_bad_json_defaults(self):
        self.stats_path.parent.mkdir(parents=True)
        self.stats_path.write_text("{bad", encoding="utf-8")
        self.assertEqual(cb._load_stats()["imports"], 0)

    def test_load_stats_non_dict_defaults(self):
        self.stats_path.parent.mkdir(parents=True)
        self.stats_path.write_text("[1, 2]", encoding="utf-8")
        self.assertEqual(cb._load_stats()["messages_imported"], 0)

    def test_bump_stats_accumulates_and_sets(self):
        cb._bump_stats(exports=1)
        stats = cb._bump_stats(exports=2, last_export="now", extra="x")
        self.assertEqual(stats["exports"], 3)
        self.assertEqual(stats["last_export"], "now")
        self.assertEqual(stats["extra"], "x")
        self.assertTrue(self.stats_path.exists())

    def test_bump_stats_persist_failure_logs(self):
        with mock.patch.object(cb, "atomic_write_json", side_effect=OSError("disk")), \
                mock.patch.object(cb.logger, "error") as err:
            stats = cb._bump_stats(exports=1)
        self.assertEqual(stats["exports"], 1)
        err.assert_called_once()


class NormalizeTests(unittest.TestCase):
    def test_norm_role(self):
        self.assertEqual(cb._norm_role("Human"), "user")
        self.assertEqual(cb._norm_role(" Claude "), "assistant")
        self.assertIsNone(cb._norm_role("system"))
        self.assertIsNone(cb._norm_role(None))

    def test_norm_message_rejects_non_dict(self):
        self.assertIsNone(cb._norm_message("hi"))

    def test_norm_message_rejects_unknown_role(self):
        self.assertIsNone(cb._norm_message({"role": "system", "content": "x"}))

    def test_norm_message_content_aliases(self):
        self.assertEqual(cb._norm_message({"role": "user", "text": "a"})["content"], "a")
        self.assertEqual(cb._norm_message({"role": "user", "message": "b"})["content"], "b")

    def test_norm_message_claude_blocks(self):
        msg = cb._norm_message({
            "role": "assistant",
            "content": [{"type": "text", "text": "one"}, {"type": "image"}, "junk"],
        })
        self.assertEqual(msg["content"], "one")

    def test_norm_message_empty_content_none(self):
        self.assertIsNone(cb._norm_message({"role": "user", "content": "   "}))
        self.assertIsNone(cb._norm_message({"role": "user", "content": [{"type": "image"}]}))

    def test_norm_message_truncates(self):
        with mock.patch.object(cb, "MAX_MESSAGE_CHARS", 5):
            msg = cb._norm_message({"role": "user", "content": "abcdefgh"})
        self.assertEqual(msg["content"], "abcde… [truncated]")

    def test_norm_message_timestamp_and_agent(self):
        msg = cb._norm_message({"role": "user", "content": "x", "created_at": "t", "agent": "queen"})
        self.assertEqual(msg["timestamp"], "t")
        self.assertEqual(msg["agent"], "queen")
        msg2 = cb._norm_message({"sender": "ai", "content": "x", "create_time": 5})
        self.assertEqual(msg2["role"], "assistant")
        self.assertEqual(msg2["timestamp"], 5)

    def test_norm_session_non_dict(self):
        self.assertIsNone(cb._norm_session("x", "T"))

    def test_norm_session_empty_messages(self):
        self.assertIsNone(cb._norm_session({"messages": []}, "T"))

    def test_norm_session_aliases_and_meta(self):
        ns = cb._norm_session({
            "chat_messages": [{"sender": "human", "text": "hi"}],
            "name": "N", "source": "claude", "updated_at": "u",
        }, "T")
        self.assertEqual(ns["title"], "N")
        self.assertEqual(ns["source"], "claude")
        self.assertEqual(ns["updated_at"], "u")
        alternate = cb._norm_session(
            {"conversation": [{"role": "user", "content": "hi"}], "subject": ""}, "Default")
        self.assertEqual(alternate["title"], "Default")

    def test_norm_session_title_truncated(self):
        ns = cb._norm_session({"messages": [_msg()], "title": "x" * 250}, "T")
        self.assertEqual(len(ns["title"]), 200)


class ChatGptNodeTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(cb._chatgpt_nodes(None), [])
        self.assertEqual(cb._chatgpt_nodes({}), [])

    def test_chain_and_cycle(self):
        mapping = {
            "a": {"parent": None, "children": ["b"]},
            "b": {"parent": "a", "children": ["a"]},
        }
        nodes = cb._chatgpt_nodes(mapping)
        self.assertEqual(len(nodes), 2)

    def test_no_root_uses_first(self):
        mapping = {"a": {"parent": "b", "children": []}, "b": {"parent": "a", "children": []}}
        self.assertEqual(len(cb._chatgpt_nodes(mapping)), 1)

    def test_non_dict_node_breaks(self):
        self.assertEqual(cb._chatgpt_nodes({"a": "nope"}), [])


class ParseChatGptTests(unittest.TestCase):
    def test_skips_non_dict_and_system(self):
        data = [
            {
                "mapping": {
                    "root": {"parent": None, "children": ["s"]},
                    "s": {"parent": "root", "children": [], "message": {"author": {"role": "system"}, "content": {"parts": ["skip"]}}},
                }
            },
            {"mapping": {"x": {"parent": None, "children": [], "message": None}}},
            "junk",
        ]
        self.assertEqual(cb.parse_chatgpt(data), [])

    def test_parts_text_fallback(self):
        data = [{
            "title": "T",
            "mapping": {
                "n1": {"parent": None, "children": ["n2"], "message": {"author": {"role": "user"}, "content": {"text": "hello"}}},
                "n2": {"parent": "n1", "children": [], "message": {"author": {"role": "assistant"}, "content": {"parts": ["line1", {"text": "line2"}, 3]}}},
            },
        }]
        sessions = cb.parse_chatgpt(data)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["source"], "chatgpt")
        self.assertEqual([m["content"] for m in sessions[0]["messages"]], ["hello", "line1\nline2"])

    def test_default_title(self):
        data = [{"mapping": {"n1": {"parent": None, "children": [], "message": {"author": {"role": "user"}, "content": {"parts": ["hi"]}}}}}]
        self.assertEqual(cb.parse_chatgpt(data)[0]["title"], "ChatGPT conversation 1")


class ParseOtherTests(unittest.TestCase):
    def test_claude_variants(self):
        conv = {"chat_messages": [{"sender": "human", "text": "hi"}]}
        self.assertEqual(cb.parse_claude({"conversations": [conv]})[0]["source"], "claude")
        self.assertEqual(cb.parse_claude({"chats": [conv]})[0]["source"], "claude")
        self.assertEqual(cb.parse_claude(conv)[0]["source"], "claude")
        self.assertEqual(cb.parse_claude([conv])[0]["source"], "claude")
        self.assertEqual(cb.parse_claude(5), [])

    def test_orbit_variants(self):
        listed = cb.parse_orbit([_msg("user", "hi")])
        self.assertEqual(listed[0]["title"], "Imported conversation")
        sessions = cb.parse_orbit({"sessions": [{"title": "T", "messages": [_msg()]}]})
        self.assertEqual(sessions[0]["title"], "T")
        plain = cb.parse_orbit({"messages": [_msg()]})
        self.assertEqual(len(plain), 1)
        self.assertEqual(cb.parse_orbit(5), [])

    def test_markdown_roles(self):
        text = "**You**: hi\ncontinues\n### Assistant yo\n**ORBIT**: bye"
        sessions = cb.parse_markdown(text, title="Chat")
        self.assertEqual(sessions[0]["source"], "markdown")
        contents = [m["content"] for m in sessions[0]["messages"]]
        self.assertEqual(contents[0], "hi\ncontinues")
        self.assertEqual(contents[1], "yo")
        self.assertEqual(contents[2], "bye")

    def test_markdown_no_roles(self):
        self.assertEqual(cb.parse_markdown("just some text"), [])

    def test_load_json_strips_bom(self):
        self.assertEqual(cb._load_json(b"\xef\xbb\xbf{\"a\": 1}"), {"a": 1})


class SessionsFromJsonTests(unittest.TestCase):
    def test_chatgpt(self):
        data = [{"mapping": {"n1": {"parent": None, "children": [], "message": {"author": {"role": "user"}, "content": {"parts": ["hi"]}}}}}]
        sessions, source = cb._sessions_from_json(data)
        self.assertEqual(source, "chatgpt")
        self.assertEqual(len(sessions), 1)

    def test_claude(self):
        data = [{"chat_messages": [{"sender": "human", "text": "hi"}]}]
        sessions, source = cb._sessions_from_json(data)
        self.assertEqual(source, "claude")

    def test_orbit(self):
        data = {"sessions": [{"title": "T", "messages": [_msg()]}]}
        sessions, source = cb._sessions_from_json(data)
        self.assertEqual(source, "orbit")

    def test_single_dict_mapping_preferred(self):
        data = {"mapping": {"n1": {"parent": None, "children": [], "message": {"author": {"role": "user"}, "content": {"parts": ["hi"]}}}}}
        sessions, source = cb._sessions_from_json(data)
        self.assertEqual(source, "chatgpt")

    def test_parse_exception_falls_through(self):
        data = [{"mapping": {}}]
        with mock.patch.object(cb, "parse_chatgpt", side_effect=RuntimeError("x")):
            sessions, source = cb._sessions_from_json(data)
        self.assertEqual((sessions, source), ([], "unknown"))

    def test_scalar_unknown(self):
        self.assertEqual(cb._sessions_from_json(5), ([], "unknown"))


class DetectParseTests(unittest.TestCase):
    def test_zip_valid(self):
        raw = _json_zip("conversations.json", {"sessions": [{"messages": [_msg()]}]})
        sessions, source = cb.detect_and_parse("export.zip", raw)
        self.assertEqual(source, "orbit")
        self.assertEqual(len(sessions), 1)

    def test_zip_without_json(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("readme.txt", "x")
        with self.assertRaisesRegex(ValueError, "No .json file inside the zip"):
            cb.detect_and_parse("x.zip", buf.getvalue())

    def test_bad_zip(self):
        with self.assertRaisesRegex(ValueError, "Invalid zip file"):
            cb.detect_and_parse("x.zip", b"PKnot-a-zip")

    def test_zip_no_conversations(self):
        raw = _json_zip("conversations.json", {"foo": 1})
        with self.assertRaisesRegex(ValueError, "No conversations found inside the zip"):
            cb.detect_and_parse("x.zip", raw)

    def test_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "Invalid JSON"):
            cb.detect_and_parse("x.json", b"{bad")

    def test_json_without_conversations(self):
        with self.assertRaisesRegex(ValueError, "No conversations found \\(supported"):
            cb.detect_and_parse("x.json", b"{\"foo\": 1}")

    def test_brace_sniff_without_ext(self):
        raw = b'{"sessions": [{"title": "T", "messages": [{"role": "user", "content": "hi"}]}]}'
        sessions, source = cb.detect_and_parse("x.bin", raw)
        self.assertEqual(source, "orbit")

    def test_markdown(self):
        sessions, source = cb.detect_and_parse("chat.txt", b"You: hi\nORBIT: hello")
        self.assertEqual(source, "markdown")
        self.assertEqual(len(sessions[0]["messages"]), 2)

    def test_markdown_without_roles(self):
        with self.assertRaisesRegex(ValueError, "No chat messages recognized"):
            cb.detect_and_parse("chat.txt", b"hello there")


class FormatTests(unittest.TestCase):
    def setUp(self):
        self.sessions = [{"title": "T", "messages": [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello", "agent": "queen"},
        ]}]

    def test_json(self):
        data = json.loads(cb.format_sessions(self.sessions, "json"))
        self.assertEqual(data["format"], "orbit-chat-archive")
        self.assertEqual(data["session_count"], 1)

    def test_md_txt_html(self):
        self.assertIn("## T", cb.format_sessions(self.sessions, "md").decode())
        txt = cb.format_sessions(self.sessions, "txt").decode()
        self.assertIn("QUEEN:", txt)
        self.assertIn("YOU:", txt)
        html = cb.format_sessions(self.sessions, "html").decode()
        self.assertIn("msg user", html)
        self.assertIn("&lt;", cb.format_sessions([{"title": "<x>", "messages": []}], "html").decode())

    def test_unknown_format(self):
        with self.assertRaisesRegex(ValueError, "Unknown format"):
            cb.format_sessions(self.sessions, "pdf")

    def test_speaker_defaults(self):
        self.assertEqual(cb._speaker({"role": "user"}), "You")
        self.assertEqual(cb._speaker({"role": "assistant"}), "ORBIT")
        self.assertEqual(cb._speaker({"role": "assistant", "agent": "queen"}), "queen")

    def test_slug(self):
        self.assertEqual(cb._slug("Hello World!"), "hello-world")
        self.assertEqual(cb._slug(""), "chat")
        self.assertEqual(len(cb._slug("x" * 100)), 48)


class ValidatePayloadTests(unittest.TestCase):
    def test_rejects_non_list_and_empty(self):
        for payload in (None, {}, []):
            with self.assertRaisesRegex(ValueError, "sessions must be a non-empty list"):
                cb._validate_export_payload(payload)

    def test_rejects_too_many_sessions(self):
        payload = [{"messages": [_msg()]}, {"messages": [_msg()]}]
        with mock.patch.object(cb, "MAX_EXPORT_SESSIONS", 1):
            with self.assertRaisesRegex(ValueError, "Too many sessions"):
                cb._validate_export_payload(payload)

    def test_rejects_too_many_messages(self):
        payload = [{"messages": [_msg(), _msg()]}]
        with mock.patch.object(cb, "MAX_EXPORT_MESSAGES", 1):
            with self.assertRaisesRegex(ValueError, "Too many messages"):
                cb._validate_export_payload(payload)

    def test_rejects_no_valid_messages(self):
        with self.assertRaisesRegex(ValueError, "No messages found in sessions"):
            cb._validate_export_payload([{"messages": []}])

    def test_normalizes(self):
        out = cb._validate_export_payload([{"title": "T", "messages": [_msg()]}])
        self.assertEqual(out[0]["title"], "T")


class DigestTests(unittest.TestCase):
    def test_per_message_truncation(self):
        session = {"title": "T", "messages": [{"role": "user", "content": "x" * 450}]}
        digest = cb._digest_for_memory(session)
        self.assertIn("…", digest)
        self.assertNotIn("x" * 450, digest)

    def test_total_truncation(self):
        session = {"title": "T", "messages": [{"role": "user", "content": "hello"}]}
        with mock.patch.object(cb, "MEMORY_DIGEST_CHARS", 10):
            digest = cb._digest_for_memory(session)
        self.assertEqual(digest, "[Imported …")


class PersistTests(Base):
    def _sessions(self, n=2, msgs=1):
        return [
            {"title": f"S{i}", "messages": [_msg(content=f"m{i}")] * msgs}
            for i in range(n)
        ]

    def test_persists_conversations_messages_memories(self):
        self.manager.create.side_effect = [{"id": "c1"}, {"id": "c2"}]
        self.manager.send.return_value = True
        result = cb._persist_sessions(self._sessions(), "markdown")
        self.assertEqual(result["conversations"], 2)
        self.assertEqual(result["messages"], 2)
        self.assertEqual(result["memories"], 2)
        self.assertEqual(result["titles"], ["S0", "S1"])
        self.assertFalse(result["truncated"])
        self.manager.send.assert_any_call("c1", role="user", content="m0", agent="import:markdown")

    def test_send_false_does_not_count(self):
        self.manager.create.return_value = {"id": "c1"}
        self.manager.send.return_value = False
        result = cb._persist_sessions(self._sessions(1), "x")
        self.assertEqual(result["messages"], 0)

    def test_empty_messages_skipped(self):
        result = cb._persist_sessions([{"title": "E", "messages": []}], "x")
        self.assertEqual(result["conversations"], 0)
        self.manager.create.assert_not_called()

    def test_total_message_cap_breaks(self):
        self.manager.create.return_value = {"id": "c1"}
        self.manager.send.return_value = True
        with mock.patch.object(cb, "MAX_TOTAL_MESSAGES", 1):
            result = cb._persist_sessions(self._sessions(2, msgs=2), "x")
        self.assertEqual(result["conversations"], 1)
        self.assertEqual(result["messages"], 1)

    def test_create_exception_continues(self):
        self.manager.create.side_effect = RuntimeError("db")
        result = cb._persist_sessions(self._sessions(1), "x")
        self.assertEqual(result["conversations"], 0)

    def test_consolidator_exception_is_swallowed(self):
        self.manager.create.return_value = {"id": "c1"}
        self.manager.send.return_value = True
        self.consolidator.add_memory.side_effect = RuntimeError("mem")
        result = cb._persist_sessions(self._sessions(1), "x")
        self.assertEqual(result["conversations"], 1)
        self.assertEqual(result["memories"], 0)

    def test_title_cap_and_truncated_flag(self):
        self.manager.create.return_value = {"id": "c1"}
        self.manager.send.return_value = True
        with mock.patch.object(cb, "MAX_SESSIONS_PER_IMPORT", 16):
            result = cb._persist_sessions(self._sessions(20), "x")
        self.assertEqual(len(result["titles"]), 15)
        self.assertTrue(result["truncated"])


class ExportRouteTests(Base):
    def test_invalid_format_400(self):
        r = self.client.post("/api/chat-archive/export", json={"format": "pdf"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("format must be one of", r.get_json()["error"])

    def test_invalid_sessions_400(self):
        r = self.client.post("/api/chat-archive/export", json={"format": "json", "sessions": []})
        self.assertEqual(r.status_code, 400)

    def test_single_session_download(self):
        r = self.client.post("/api/chat-archive/export", json={
            "format": ".json",
            "sessions": [{"title": "My Chat", "messages": [_msg()]}],
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/json")
        self.assertIn("my-chat.json", r.headers["Content-Disposition"])
        self.assertEqual(cb._load_stats()["exports"], 1)

    def test_multiple_sessions_archive_name(self):
        r = self.client.post("/api/chat-archive/export", json={
            "format": "md",
            "sessions": [
                {"title": "A", "messages": [_msg()]},
                {"title": "B", "messages": [_msg()]},
            ],
        })
        self.assertEqual(r.status_code, 200)
        self.assertIn("orbit-chat-archive-", r.headers["Content-Disposition"])
        self.assertEqual(r.mimetype, "text/markdown")


class ServerSessionsTests(Base):
    def test_list_sessions(self):
        self.manager.list_all.return_value = [{"id": "c1"}, {"id": "c2"}]
        body = self.client.get("/api/chat-archive/sessions").get_json()
        self.assertEqual(body, {"sessions": [{"id": "c1"}, {"id": "c2"}], "count": 2})

    def test_export_server_invalid_format(self):
        r = self.client.get("/api/chat-archive/export-server?format=pdf")
        self.assertEqual(r.status_code, 400)

    def test_export_server_session_not_found(self):
        self.manager.get.return_value = None
        r = self.client.get("/api/chat-archive/export-server?session=missing")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Conversation not found"})

    def test_export_server_single_session(self):
        self.manager.get.return_value = {"title": "T", "messages": [_msg()]}
        r = self.client.get("/api/chat-archive/export-server?session=c1&format=txt")
        self.assertEqual(r.status_code, 200)
        self.assertIn("orbit-t.txt", r.headers["Content-Disposition"])
        self.assertEqual(r.mimetype, "text/plain")

    def test_export_server_all_sessions(self):
        self.manager.list_all.return_value = [{"id": "c1"}, {"id": "c2"}]
        self.manager.get.side_effect = [
            {"title": "A", "messages": [_msg()]},
            {"title": "B", "messages": []},
        ]
        r = self.client.get("/api/chat-archive/export-server?format=json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("orbit-server-chats-", r.headers["Content-Disposition"])

    def test_export_server_no_sessions_404(self):
        self.manager.list_all.return_value = []
        r = self.client.get("/api/chat-archive/export-server")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "No server-side conversations yet"})

    def test_export_server_convs_without_messages_404(self):
        self.manager.list_all.return_value = [{"id": "c1"}]
        self.manager.get.return_value = {"messages": []}
        r = self.client.get("/api/chat-archive/export-server")
        self.assertEqual(r.status_code, 404)


class ImportRouteTests(Base):
    def _upload(self, data, filename):
        return self.client.post(
            "/api/chat-archive/import",
            data={"file": (io.BytesIO(data), filename)},
            content_type="multipart/form-data",
        )

    def test_no_file_400(self):
        r = self.client.post("/api/chat-archive/import", data={}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "No file provided (field 'file')"})

    def test_empty_filename_400(self):
        r = self._upload(b"hi", "")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "No file selected"})

    def test_bad_extension_400(self):
        r = self._upload(b"hi", "chat.pdf")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Unsupported type", r.get_json()["error"])

    def test_too_large_413(self):
        with mock.patch.object(cb, "MAX_IMPORT_SIZE", 1):
            r = self._upload(b"ab", "chat.txt")
        self.assertEqual(r.status_code, 413)

    def test_empty_file_400(self):
        r = self._upload(b"", "chat.txt")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "Empty file"})

    def test_invalid_json_400(self):
        r = self._upload(b"{bad", "chat.json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Invalid JSON", r.get_json()["error"])

    def test_no_sessions_400(self):
        with mock.patch.object(cb, "detect_and_parse", return_value=([], "markdown")):
            r = self._upload(b"data", "chat.txt")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "No conversations found in file"})

    def test_persist_zero_500(self):
        with mock.patch.object(cb, "detect_and_parse", return_value=([{"messages": [_msg()]}], "md")), \
                mock.patch.object(cb, "_persist_sessions", return_value={
                    "conversations": 0, "messages": 0, "memories": 0, "titles": [], "truncated": False,
                }):
            r = self._upload(b"data", "chat.txt")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "Could not save any conversation"})

    def test_successful_markdown_import(self):
        self.manager.create.return_value = {"id": "c1"}
        self.manager.send.return_value = True
        r = self._upload(b"You: hi\nORBIT: hello", "chat.txt")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["source"], "markdown")
        self.assertEqual(body["sessions_found"], 1)
        self.assertEqual(body["conversations"], 1)
        self.assertEqual(body["messages"], 2)
        self.assertEqual(body["stats"]["imports"], 1)
        self.assertIsInstance(body["stats"]["last_import"], str)


class StatusRouteTests(Base):
    def test_status(self):
        body = self.client.get("/api/chat-archive/status").get_json()
        self.assertEqual(body["formats"], ["html", "json", "md", "txt"])
        self.assertEqual(body["sources"], ["chatgpt", "claude", "orbit", "markdown"])
        self.assertEqual(body["limits"]["max_import_mb"], 25)
        self.assertIn("stats", body)


if __name__ == "__main__":
    unittest.main()
