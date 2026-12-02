"""Deep tests for orbit/orbit/core/conversation_bp.py (Loop 59/3)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import conversation_bp as cb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(cb.conversation_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(cb, "get_conversation_manager")
        self.mgr = p.start().return_value
        self.addCleanup(p.stop)


class RequestUserIdTests(unittest.TestCase):
    def test_valid_user(self):
        fake = mock.MagicMock()
        fake.current_user.return_value = {"id": "u1"}
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.auth.guards": fake}):
            self.assertEqual(cb._request_user_id(), "u1")
        fake.current_user.assert_called_once()

    def test_empty_id_falls_back_local(self):
        fake = mock.MagicMock()
        fake.current_user.return_value = {}
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.auth.guards": fake}):
            self.assertEqual(cb._request_user_id(), "local")

    def test_exception_falls_back_local(self):
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.auth.guards": None}):
            self.assertEqual(cb._request_user_id(), "local")


class ListTests(Base):
    def test_list_uses_user_id(self):
        with mock.patch.object(cb, "_request_user_id", return_value="u1"):
            self.mgr.list_all.return_value = [{"id": "c1"}]
            r = self.client.get("/api/conversations")
        self.assertEqual(r.get_json(), {"conversations": [{"id": "c1"}]})
        self.mgr.list_all.assert_called_once_with(user_id="u1")

    def test_error_handler_returns_json(self):
        self.mgr.list_all.side_effect = RuntimeError("db down")
        r = self.client.get("/api/conversations")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["route"], "list_conversations")


class NewTests(Base):
    def test_json_body_creates(self):
        self.mgr.create.return_value = {"id": "c1"}
        r = self.client.post("/api/conversations/new", json={"title": "T", "message": "hi"})
        self.assertEqual(r.get_json(), {"status": "ok", "conversation": {"id": "c1"}})
        self.mgr.create.assert_called_once_with(title="T", first_message="hi", user_id=mock.ANY)

    def test_non_json_body_defaults(self):
        self.mgr.create.return_value = {"id": "c2"}
        r = self.client.post("/api/conversations/new", data="text", content_type="text/plain")
        self.assertEqual(r.status_code, 200)
        self.mgr.create.assert_called_once_with(title="", first_message="", user_id=mock.ANY)

    def test_bad_json_body(self):
        self.mgr.create.return_value = {"id": "c3"}
        r = self.client.post("/api/conversations/new", data="{bad", content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.mgr.create.assert_called_once_with(title="", first_message="", user_id=mock.ANY)


class GetDeleteRenameTests(Base):
    def test_get_found(self):
        self.mgr.get.return_value = {"id": "c1"}
        r = self.client.get("/api/conversations/c1")
        self.assertEqual(r.get_json(), {"id": "c1"})
        self.mgr.get.assert_called_once_with("c1", user_id=mock.ANY)

    def test_get_missing_404(self):
        self.mgr.get.return_value = None
        r = self.client.get("/api/conversations/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})

    def test_delete_ok(self):
        self.mgr.delete.return_value = True
        r = self.client.delete("/api/conversations/c1")
        self.assertEqual(r.get_json(), {"status": "ok"})

    def test_delete_missing_404(self):
        self.mgr.delete.return_value = False
        r = self.client.delete("/api/conversations/x")
        self.assertEqual(r.status_code, 404)

    def test_rename_requires_title(self):
        r = self.client.post("/api/conversations/c1/rename", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "title required"})

    def test_rename_ok(self):
        self.mgr.rename.return_value = True
        r = self.client.post("/api/conversations/c1/rename", json={"title": "New"})
        self.assertEqual(r.get_json(), {"status": "ok"})
        self.mgr.rename.assert_called_once_with("c1", "New", user_id=mock.ANY)

    def test_rename_missing_404(self):
        self.mgr.rename.return_value = False
        r = self.client.post("/api/conversations/x/rename", json={"title": "New"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "conversation not found"})

    def test_rename_bad_body(self):
        self.mgr.rename.return_value = True
        r = self.client.post("/api/conversations/c1/rename", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)


class SendTests(Base):
    def test_content_required(self):
        r = self.client.post("/api/conversations/c1/send", json={"role": "user"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "content required"})

    def test_send_ok_defaults(self):
        self.mgr.send.return_value = {"id": "m1"}
        r = self.client.post("/api/conversations/c1/send", json={"content": "hi"})
        self.assertEqual(r.get_json(), {"status": "ok", "message": {"id": "m1"}})
        self.mgr.send.assert_called_once_with("c1", "user", "hi", "", user_id=mock.ANY)

    def test_send_with_all_fields(self):
        self.mgr.send.return_value = {"id": "m2"}
        r = self.client.post("/api/conversations/c1/send", json={
            "role": "assistant", "content": "yo", "agent": "queen",
        })
        self.assertEqual(r.status_code, 200)
        self.mgr.send.assert_called_once_with("c1", "assistant", "yo", "queen", user_id=mock.ANY)

    def test_send_missing_conversation_404(self):
        self.mgr.send.return_value = None
        r = self.client.post("/api/conversations/x/send", json={"content": "hi"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Conversation not found"})

    def test_send_bad_body(self):
        r = self.client.post("/api/conversations/c1/send", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)


class SearchExportTests(Base):
    def test_search_requires_q(self):
        r = self.client.get("/api/conversations/search")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "q parameter required"})

    def test_search_results(self):
        self.mgr.search.return_value = [{"id": "c1"}]
        r = self.client.get("/api/conversations/search?q=hello")
        self.assertEqual(r.get_json(), {"results": [{"id": "c1"}], "count": 1})
        self.mgr.search.assert_called_once_with("hello", user_id=mock.ANY)

    def test_export_found(self):
        self.mgr.export_markdown.return_value = "# Chat"
        r = self.client.get("/api/conversations/c1/export")
        self.assertEqual(r.get_json(), {"markdown": "# Chat"})

    def test_export_missing_404(self):
        self.mgr.export_markdown.return_value = None
        r = self.client.get("/api/conversations/x/export")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})


if __name__ == "__main__":
    unittest.main()
