"""Deep tests for orbit/orbit/core/mobile_api.py (Loop 74/4)."""

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import mobile_api as ma


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        p = mock.patch.object(ma, "DATA_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.api = ma.MobileAPI()

    def register(self, name="Pixel", platform="android", push=""):
        return self.api.register_device(name, platform, push)


class LoadSaveTests(Base):
    def test_load_corrupt_file_resets(self):
        (self.dir / "devices.json").write_text("not-json", encoding="utf-8")
        api = ma.MobileAPI()
        self.assertEqual(api._devices, {})

    def test_load_skips_unknown_fields(self):
        (self.dir / "devices.json").write_text(
            json.dumps([{"id": "d1", "name": "n", "platform": "p", "junk": 1}]),
            encoding="utf-8",
        )
        api = ma.MobileAPI()
        self.assertIn("d1", api._devices)
        self.assertFalse(hasattr(api._devices["d1"], "junk"))

    def test_save_failure_returns_false(self):
        self.register()
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(ma, "logger") as lg:
            self.assertFalse(self.api._save_devices())
        lg.error.assert_called()

    def test_devices_persist_across_reload(self):
        dev = self.register()
        api2 = ma.MobileAPI()
        self.assertIn(dev["device_id"], api2._devices)


class SessionTests(Base):
    def test_authenticate_missing_token(self):
        self.assertIsNone(self.api.authenticate("nope"))

    def test_authenticate_session_without_device(self):
        tok = self.register()["session_token"]
        self.api._devices.clear()
        self.assertIsNone(self.api.authenticate(tok))

    def test_authenticate_updates_last_active(self):
        dev = self.register()
        info = self.api.authenticate(dev["session_token"])
        self.assertEqual(info["device_id"], dev["device_id"])
        self.assertTrue(self.api._devices[dev["device_id"]].last_active)

    def test_prune_expired_sessions(self):
        tok = self.register()["session_token"]
        old = datetime.now().timestamp() - self.api.SESSION_TTL_SECONDS - 10
        self.api._sessions[tok]["created"] = old
        self.api._prune_sessions_locked()
        self.assertNotIn(tok, self.api._sessions)

    def test_heartbeat(self):
        dev = self.register()
        self.assertTrue(self.api.heartbeat(dev["device_id"]))
        self.assertFalse(self.api.heartbeat("missing"))


class ConnectionStatusTests(Base):
    def test_online_offline_and_bad_timestamp(self):
        a = self.register("A")["device_id"]
        b = self.register("B")["device_id"]
        self.api._devices[a].last_heartbeat = datetime.now().isoformat()
        self.api._devices[b].last_heartbeat = "garbage"
        status = self.api.get_connection_status()
        by_id = {d["id"]: d for d in status["devices"]}
        self.assertTrue(by_id[a]["online"])
        self.assertFalse(by_id[b]["online"])
        self.assertEqual(status["total"], 2)
        self.assertEqual(status["online"], 1)

    def test_stale_heartbeat_offline(self):
        dev = self.register()["device_id"]
        old = (datetime.now() - timedelta(minutes=5)).isoformat()
        self.api._devices[dev].last_heartbeat = old
        self.assertFalse(self.api._is_device_online(self.api._devices[dev]))


class VerificationTests(Base):
    def test_verify_unknown(self):
        self.assertFalse(self.api.verify_device("nope", "code"))

    def test_verify_wrong_code(self):
        dev = self.register()["device_id"]
        self.assertFalse(self.api.verify_device(dev, "orbit-wrong"))

    def test_verify_without_generated_code(self):
        dev = self.register()["device_id"]
        self.assertFalse(self.api.verify_device(dev, "anything"))

    def test_verify_success_clears_code(self):
        dev = self.register()["device_id"]
        code = self.api.generate_pairing_code(dev)
        self.assertTrue(code.startswith("orbit-"))
        self.assertTrue(self.api.verify_device(dev, code))
        self.assertTrue(self.api._devices[dev].is_verified)
        self.assertEqual(self.api._devices[dev].pairing_code, "")

    def test_generate_pairing_code_unknown(self):
        self.assertIsNone(self.api.generate_pairing_code("nope"))

    def test_find_by_name(self):
        dev = self.register("Pixel 9", "android")["device_id"]
        self.assertEqual(self.api.find_device_by_name("pixel 9")["id"], dev)
        self.assertIsNone(self.api.find_device_by_name("pixel 9", "ios"))
        self.assertEqual(self.api.find_device_by_name("PIXEL 9", "ANDROID")["id"], dev)
        self.assertIsNone(self.api.find_device_by_name("zzz"))


class DeviceViewTests(Base):
    def test_get_device(self):
        dev = self.register()["device_id"]
        self.assertEqual(self.api.get_device(dev)["id"], dev)
        self.assertIsNone(self.api.get_device("missing"))

    def test_list_devices(self):
        self.register("One")
        self.register("Two")
        self.assertEqual(len(self.api.list_devices()), 2)

    def test_update_preferences(self):
        dev = self.register()["device_id"]
        self.assertTrue(self.api.update_preferences(dev, {"theme": "dark"}))
        self.assertEqual(self.api._devices[dev].preferences["theme"], "dark")
        self.assertFalse(self.api.update_preferences("missing", {}))

    def test_set_platform_preference(self):
        dev = self.register()["device_id"]
        self.assertTrue(self.api.set_platform_preference(dev, "coding", "pc-first"))
        self.assertEqual(self.api._devices[dev].platform_preferences["coding"], "pc-first")
        self.assertFalse(self.api.set_platform_preference("missing", "x", "y"))


class LightweightTests(Base):
    def test_chat_lightweight(self):
        with mock.patch("orbit.orbit.memory.get_recent", return_value=[{"user": "hi"}, {"assistant": "yo"}]):
            out = self.api.get_chat_lightweight(2)
        self.assertEqual(out[0], {"role": "user", "text": "hi"})
        self.assertEqual(out[1], {"role": "assistant", "text": "yo"})

    def test_chat_lightweight_error(self):
        with mock.patch("orbit.orbit.memory.get_recent", side_effect=RuntimeError("x")):
            self.assertEqual(self.api.get_chat_lightweight(), [])

    def test_status_lightweight(self):
        self.assertEqual(self.api.get_status_lightweight()["status"], "ok")

    def test_status_lightweight_version_import_failure(self):
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.version": None}):
            out = self.api.get_status_lightweight()
        self.assertEqual(out["version"], "3.7.0")

    def test_offline_cache(self):
        self.api.cache_for_offline("k", {"v": 1})
        self.assertEqual(self.api.get_offline_cache("k"), {"v": 1})
        self.assertIsNone(self.api.get_offline_cache("missing"))

    def test_agents_lightweight(self):
        class A:
            pass

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {"TAS": A}):
            self.assertEqual(self.api.get_agents_lightweight(), [{"label": "TAS", "name": "A"}])

    def test_agents_lightweight_error(self):
        class BoomRegistry:
            def items(self):
                raise RuntimeError("x")

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", BoomRegistry()):
            self.assertEqual(self.api.get_agents_lightweight(), [])


class TaskTests(Base):
    def _verified(self):
        dev = self.register()["device_id"]
        code = self.api.generate_pairing_code(dev)
        self.api.verify_device(dev, code)
        return dev

    def test_assign_task_unknown_device(self):
        self.assertIsNone(self.api.assign_task("missing", "do it"))

    def test_assign_task_unverified(self):
        dev = self.register()["device_id"]
        self.assertIsNone(self.api.assign_task(dev, "do it"))

    def test_assign_task_success(self):
        dev = self._verified()

        class FakeTC:
            def __init__(self):
                self.calls = []

            def start_task(self, description, steps=None):
                self.calls.append(("start", description, steps))
                return "task-1"

            def add_context(self, task_id, key, value):
                self.calls.append(("ctx", task_id, key, value))

        with mock.patch("orbit.orbit.core.task_continuity.TaskContinuity", FakeTC):
            tid = self.api.assign_task(dev, "research", "study")
        self.assertEqual(tid, "task-1")

    def test_pending_tasks_invalid_id(self):
        self.assertEqual(self.api.get_pending_tasks("../evil"), [])

    def test_pending_tasks_missing_and_valid(self):
        self.assertEqual(self.api.get_pending_tasks("dev1"), [])
        (self.dir / "tasks_dev1.json").write_text(json.dumps([{"id": "t"}]), encoding="utf-8")
        self.assertEqual(self.api.get_pending_tasks("dev1"), [{"id": "t"}])

    def test_pending_tasks_corrupt(self):
        (self.dir / "tasks_dev1.json").write_text("nope", encoding="utf-8")
        self.assertEqual(self.api.get_pending_tasks("dev1"), [])

    def test_submit_task_output_validation(self):
        self.assertFalse(self.api.submit_task_output("../x", "t", 1))
        self.assertFalse(self.api.submit_task_output("d", "../t", 1))

    def test_submit_task_output_success_and_read(self):
        self.assertTrue(self.api.submit_task_output("dev1", "task1", {"answer": 42}))
        self.assertEqual(self.api.get_task_output("task1")["output"], {"answer": 42})

    def test_submit_task_output_oserror(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")):
            self.assertFalse(self.api.submit_task_output("dev1", "task1", 1))

    def test_get_task_output_no_dir(self):
        self.assertIsNone(self.api.get_task_output("x"))

    def test_get_task_output_corrupt_then_none(self):
        out_dir = self.dir / "task_outputs"
        out_dir.mkdir()
        (out_dir / "t1_dev.json").write_text("bad", encoding="utf-8")
        self.assertIsNone(self.api.get_task_output("t1"))


class NotificationTests(Base):
    def test_queue_notification_unknown(self):
        self.assertFalse(self.api.queue_notification("missing", "t", "b"))

    def test_queue_notification_disabled(self):
        dev = self.register()["device_id"]
        self.api._devices[dev].notification_enabled = False
        self.assertFalse(self.api.queue_notification(dev, "t", "b"))

    def test_queue_notification_success(self):
        dev = self.register()["device_id"]
        with mock.patch.object(self.api, "_queue_sync_change") as q:
            self.assertTrue(self.api.queue_notification(dev, "t", "b", {"k": 1}))
        q.assert_called_once()

    def test_queue_sync_change_success(self):
        with mock.patch("orbit.orbit.core.cross_device_sync.get_cross_device_sync") as getter:
            self.api._queue_sync_change("x", {})
        getter.return_value.queue_change.assert_called_once_with("x", {})

    def test_queue_sync_change_failure_logs(self):
        with mock.patch("orbit.orbit.core.cross_device_sync.get_cross_device_sync", side_effect=RuntimeError("x")), \
                mock.patch.object(ma, "logger") as lg:
            self.api._queue_sync_change("x", {})
        lg.warning.assert_called()


class ExecuteCommandTests(Base):
    def _verified(self):
        dev = self.register()["device_id"]
        self.api.verify_device(dev, self.api.generate_pairing_code(dev))
        return dev

    def test_unknown_device(self):
        self.assertEqual(self.api.execute_command("x", "list_agents"), {"error": "device_not_registered"})

    def test_unverified(self):
        dev = self.register()["device_id"]
        self.assertEqual(self.api.execute_command(dev, "list_agents"), {"error": "device_not_verified"})

    def test_list_agents(self):
        dev = self._verified()

        class A:
            pass

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", {"TAS": A}):
            out = self.api.execute_command(dev, "list_agents")
        self.assertEqual(out["agents"], [{"label": "TAS", "name": "A"}])

    def test_start_autonomous(self):
        dev = self._verified()
        with mock.patch(
            "orbit.orbit.core.autonomous_chat.start_autonomous_with_notification",
            return_value={"session_id": "s1"},
        ):
            out = self.api.execute_command(dev, "start_autonomous", {"goal": "g"})
        self.assertEqual(out, {"session_id": "s1", "status": "started"})

    def test_start_autonomous_battle(self):
        dev = self._verified()
        with mock.patch(
            "orbit.orbit.core.autonomous_chat.start_autonomous_battle",
            return_value={"session_id": "s2"},
        ):
            out = self.api.execute_command(dev, "start_autonomous_battle")
        self.assertEqual(out, {"session_id": "s2", "status": "started"})

    def test_stop_autonomous(self):
        dev = self._verified()
        runner = mock.MagicMock()
        runner.stop.return_value = True
        with mock.patch("orbit.orbit.core.autonomous_chat.get_autonomous", return_value=runner):
            out = self.api.execute_command(dev, "stop_autonomous", {"session_id": "s1"})
        self.assertEqual(out, {"status": "stopped"})

    def test_stop_autonomous_not_found(self):
        dev = self._verified()
        runner = mock.MagicMock()
        runner.stop.return_value = False
        with mock.patch("orbit.orbit.core.autonomous_chat.get_autonomous", return_value=runner):
            out = self.api.execute_command(dev, "stop_autonomous")
        self.assertEqual(out, {"status": "not_found"})

    def test_unknown_command(self):
        dev = self._verified()
        out = self.api.execute_command(dev, "wat")
        self.assertIn("Unknown command", out["error"])

    def test_exception(self):
        dev = self._verified()

        class BoomRegistry:
            def items(self):
                raise RuntimeError("boom")

        with mock.patch("orbit.orbit.agents.AGENT_REGISTRY", BoomRegistry()), \
                mock.patch.object(ma, "logger") as lg:
            out = self.api.execute_command(dev, "list_agents")
        self.assertEqual(out, {"error": "boom"})
        lg.error.assert_called()


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(ma, "_instance", None), \
                mock.patch.object(ma, "DATA_DIR", Path(tempfile.mkdtemp())):
            first = ma.get_mobile_api()
            self.assertIs(first, ma.get_mobile_api())
