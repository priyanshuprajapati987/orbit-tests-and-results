"""Deep tests for orbit/orbit/core/a2a/handlers.py (Loop 55/1)."""
import unittest
from unittest import mock

from orbit.orbit.core.a2a import handlers as h


class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def to_dict(self):
        return self.payload


class JsonRpcTests(unittest.TestCase):
    def test_forwards_request_and_headers(self):
        with mock.patch.object(h, "get_gateway") as gg:
            gg.return_value.handle.return_value = _Resp({"ok": True})
            out = h.handle_jsonrpc({"jsonrpc": "2.0", "id": 7, "method": "task/list",
                                    "params": {"limit": 1}}, {"h": "v"})
        self.assertEqual(out, {"ok": True})
        req = gg.return_value.handle.call_args.args[0]
        self.assertEqual(req.method, "task/list")
        self.assertEqual(req.id, 7)
        self.assertEqual(gg.return_value.handle.call_args.args[1], {"h": "v"})

    def test_headers_default_none(self):
        with mock.patch.object(h, "get_gateway") as gg:
            gg.return_value.handle.return_value = _Resp({})
            h.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "task/list", "params": {}})
        self.assertIsNone(gg.return_value.handle.call_args.args[1])


class ConvenienceTests(unittest.TestCase):
    def setUp(self):
        self.gg = mock.patch.object(h, "get_gateway").start()
        self.addCleanup(mock.patch.stopall)
        self.gg.return_value.handle.return_value = _Resp({"id": 1})

    def _last_params(self):
        return self.gg.return_value.handle.call_args.args[0].params

    def test_send_message_defaults(self):
        h.handle_send_message({"role": "user"})
        params = self._last_params()
        self.assertEqual(params["message"], {"role": "user"})
        self.assertEqual(params["contextId"], "")
        self.assertEqual(params["metadata"], {})

    def test_send_message_with_context_and_metadata(self):
        h.handle_send_message({"role": "user"}, context_id="ctx", metadata={"k": 1})
        params = self._last_params()
        self.assertEqual(params["contextId"], "ctx")
        self.assertEqual(params["metadata"], {"k": 1})

    def test_get_task_forwards_headers(self):
        h.handle_get_task("t1", {"auth": "x"})
        req = self.gg.return_value.handle.call_args.args[0]
        self.assertEqual(req.method, "task/get")
        self.assertEqual(req.params, {"id": "t1"})
        self.assertEqual(self.gg.return_value.handle.call_args.args[1], {"auth": "x"})

    def test_cancel_task(self):
        h.handle_cancel_task("t2")
        req = self.gg.return_value.handle.call_args.args[0]
        self.assertEqual(req.method, "task/cancel")
        self.assertEqual(req.params, {"id": "t2"})

    def test_list_tasks_defaults(self):
        h.handle_list_tasks()
        self.assertEqual(self._last_params(), {"limit": 50})
        self.assertIsNone(self.gg.return_value.handle.call_args.args[1])

    def test_list_tasks_with_context_and_state(self):
        h.handle_list_tasks(context_id="ctx", state="working", limit=5, headers={"a": 1})
        self.assertEqual(self._last_params(),
                         {"limit": 5, "contextId": "ctx", "state": "working"})
        self.assertEqual(self.gg.return_value.handle.call_args.args[1], {"a": 1})

    def test_list_tasks_context_only(self):
        h.handle_list_tasks(context_id="ctx")
        self.assertEqual(self._last_params(), {"limit": 50, "contextId": "ctx"})

    def test_list_tasks_state_only(self):
        h.handle_list_tasks(state="done")
        self.assertEqual(self._last_params(), {"limit": 50, "state": "done"})


if __name__ == "__main__":
    unittest.main()
