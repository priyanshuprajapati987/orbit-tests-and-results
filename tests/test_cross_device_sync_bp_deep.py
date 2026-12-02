"""Deep tests for orbit/orbit/core/cross_device_sync_bp.py (Loop 50/5)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from flask import Flask

from orbit.orbit.core import cross_device_sync_bp as bp


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.hub = self.d / "hub"
        self.hub.mkdir()
        self.p = mock.patch.object(bp, "HUB_DIR", self.hub)
        self.p.start()
        self.app = Flask(__name__)
        self.app.register_blueprint(bp.sync_bp)
        self.client = self.app.test_client()

    def tearDown(self):
        self.p.stop()

    def test_helpers(self):
        self.assertEqual(bp._device_changes_file("abc"), self.hub / "abc_changes.json")
        self.assertEqual(bp._device_state_file("abc"), self.hub / "abc_state.json")


class PushTests(Base):
    def test_invalid_device_id(self):
        r = self.client.post("/api/sync/push", json={"device_id": "../evil", "kind": "change", "payload": {}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "invalid_device_id")

    def test_missing_device_id(self):
        r = self.client.post("/api/sync/push", json={"kind": "change", "payload": {}})
        self.assertEqual(r.status_code, 400)

    def test_invalid_kind(self):
        r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "nope", "payload": {}})
        self.assertEqual(r.get_json()["error"], "invalid_payload")

    def test_missing_payload(self):
        r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "change"})
        self.assertEqual(r.get_json()["error"], "invalid_payload")

    def test_empty_body(self):
        r = self.client.post("/api/sync/push", data="", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_state_write(self):
        r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "state", "payload": {"a": 1}})
        self.assertEqual(r.get_json(), {"ok": True, "kind": "state"})
        self.assertEqual(json.loads((self.hub / "dev1_state.json").read_text()), {"a": 1})

    def test_state_write_failure(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("ro")):
            r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "state", "payload": {}})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"], "write_failed")

    def test_change_appends(self):
        for i in range(3):
            self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "change", "payload": {"i": i}})
        data = json.loads((self.hub / "dev1_changes.json").read_text())
        self.assertEqual(len(data), 3)
        self.assertEqual(data[-1], {"i": 2})

    def test_change_existing_corrupt_file_reset(self):
        (self.hub / "dev1_changes.json").write_text("{bad", encoding="utf-8")
        r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "change", "payload": {"i": 9}})
        self.assertEqual(r.get_json()["count"], 1)

    def test_change_capped_at_max(self):
        existing = [{"i": i} for i in range(bp._MAX_CHANGES)]
        (self.hub / "dev1_changes.json").write_text(json.dumps(existing), encoding="utf-8")
        r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "change", "payload": {"i": "new"}})
        self.assertEqual(r.get_json()["count"], bp._MAX_CHANGES)
        data = json.loads((self.hub / "dev1_changes.json").read_text())
        self.assertEqual(data[-1], {"i": "new"})

    def test_change_write_failure(self):
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("ro")):
            r = self.client.post("/api/sync/push", json={"device_id": "dev1", "kind": "change", "payload": {}})
        self.assertEqual(r.status_code, 500)


class PullPeersTests(Base):
    def test_pull_invalid(self):
        r = self.client.get("/api/sync/pull/bad id")
        self.assertEqual(r.status_code, 400)

    def test_pull_excludes_self_and_reads_others(self):
        (self.hub / "me_changes.json").write_text(json.dumps([{"x": "self"}]))
        (self.hub / "other_changes.json").write_text(json.dumps([{"x": "other"}]))
        (self.hub / "me_state.json").write_text(json.dumps({"me": 1}))
        (self.hub / "other_state.json").write_text(json.dumps({"other": 1}))
        r = self.client.get("/api/sync/pull/me")
        data = r.get_json()
        self.assertEqual(data["changes"], [{"x": "other"}])
        self.assertEqual(data["states"], [{"other": 1}])

    def test_pull_skips_corrupt(self):
        (self.hub / "other_changes.json").write_text("{bad")
        (self.hub / "other_state.json").write_text("{bad")
        r = self.client.get("/api/sync/pull/me")
        self.assertEqual(r.get_json(), {"changes": [], "states": []})

    def test_peers(self):
        (self.hub / "a_changes.json").write_text("[]")
        (self.hub / "b_state.json").write_text("{}")
        (self.hub / "ignore.txt").write_text("x")
        r = self.client.get("/api/sync/peers")
        self.assertEqual(r.get_json()["peers"], ["a", "b"])


class SyncControlTests(Base):
    def setUp(self):
        super().setUp()
        self.sync = mock.MagicMock()
        self.p2 = mock.patch.object(bp, "get_cross_device_sync", return_value=self.sync)
        self.p2.start()

    def tearDown(self):
        self.p2.stop()
        super().tearDown()

    def test_status(self):
        self.sync.get_status.return_value = {"running": True}
        r = self.client.get("/api/sync/status")
        self.assertEqual(r.get_json(), {"running": True})

    def test_start_invokes_callback(self):
        r = self.client.post("/api/sync/start")
        self.assertEqual(r.get_json()["success"], True)
        callback = self.sync.start.call_args[0][0]
        with mock.patch.object(bp.logger, "info") as info:
            callback({"type": "file"})
        info.assert_called_once()

    def test_start_callback_error(self):
        self.client.post("/api/sync/start")
        callback = self.sync.start.call_args[0][0]
        with mock.patch.object(bp.logger, "error") as err:
            callback(object())  # .get raises
        err.assert_called_once()

    def test_stop(self):
        r = self.client.post("/api/sync/stop")
        self.assertEqual(r.get_json()["success"], True)
        self.sync.stop.assert_called_once()

    def test_queue(self):
        r = self.client.post("/api/sync/queue", json={"type": "task", "data": {"a": 1}})
        self.assertEqual(r.get_json()["success"], True)
        self.sync.queue_change.assert_called_once_with("task", {"a": 1})

    def test_queue_defaults(self):
        self.client.post("/api/sync/queue", json={})
        self.sync.queue_change.assert_called_once_with("manual", {})

    def test_history(self):
        self.sync.get_sync_history.return_value = [1, 2]
        r = self.client.get("/api/sync/history?limit=5")
        self.assertEqual(r.get_json(), [1, 2])
        self.sync.get_sync_history.assert_called_once_with(5)

    def test_reset(self):
        r = self.client.post("/api/sync/reset")
        self.assertEqual(r.get_json()["success"], True)
        self.sync.reset.assert_called_once()

    def test_broadcast_notification(self):
        r = self.client.post("/api/sync/broadcast/notification", json={"title": "T", "body": "B", "data": {"k": 1}})
        self.assertEqual(r.get_json()["success"], True)
        self.sync.broadcast_notification.assert_called_once_with("T", "B", {"k": 1})

    def test_broadcast_notification_defaults(self):
        self.client.post("/api/sync/broadcast/notification", json={})
        self.sync.broadcast_notification.assert_called_once_with("ORBIT", "", {})

    def test_broadcast_task_update(self):
        r = self.client.post("/api/sync/broadcast/task/t42", json={"data": {"progress": 50}})
        self.assertEqual(r.get_json()["message"], "Task t42 update broadcast")
        self.sync.broadcast_task_update.assert_called_once_with("t42", {"progress": 50})


if __name__ == "__main__":
    unittest.main()
