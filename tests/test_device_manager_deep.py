"""Deep tests for orbit/orbit/core/device_manager.py (Loop 75/4)."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import device_manager as dm
from orbit.orbit.core.device_manager import DevicePermission, DeviceStatus, MobileDevice


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = str(self.dir / "devices.json")
        self.manager = dm.DeviceManager(self.path)


class DataclassTests(unittest.TestCase):
    def test_mobile_device_defaults(self):
        dev = MobileDevice(device_id="d", user_id="u", name="n")
        self.assertEqual(dev.status, DeviceStatus.ACTIVE)
        self.assertTrue(dev.session_token)
        self.assertTrue(dev.refresh_token)
        self.assertFalse(dev.compromised)
        self.assertGreater(dev.token_expires_at, dev.token_issued_at)


class PathTests(unittest.TestCase):
    def test_explicit_storage_file(self):
        manager = dm.DeviceManager("some.json")
        self.assertEqual(manager._path(), "some.json")

    def test_default_path_uses_runtime(self):
        tmp = Path(tempfile.mkdtemp())
        manager = dm.DeviceManager()
        manager._storage_file = None
        with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=tmp):
            self.assertEqual(manager._path(), str(tmp / "devices.json"))

    def test_default_path_failure_returns_none(self):
        manager = dm.DeviceManager()
        manager._storage_file = None
        with mock.patch(
            "orbit.orbit.core.runtime_paths.orbit_data_dir", side_effect=RuntimeError("boom")
        ):
            self.assertIsNone(manager._path())


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "devices.json"

    def test_no_path_returns_early(self):
        manager = dm.DeviceManager()
        manager._storage_file = None
        with mock.patch.object(manager, "_path", return_value=None):
            manager._load()
        self.assertEqual(manager.devices, {})

    def test_missing_file(self):
        manager = dm.DeviceManager(str(self.path))
        self.assertEqual(manager.devices, {})

    def test_loads_valid_device_and_falls_back_on_bad_enums(self):
        self.path.write_text(
            json.dumps(
                {
                    "devices": {
                        "good": {
                            "user_id": "u",
                            "name": "phone",
                            "status": "revoked",
                            "permissions": ["chat", "bogus"],
                            "paired_at": 1.0,
                            "last_seen": 2.0,
                            "session_token": "s",
                            "refresh_token": "r",
                            "token_issued_at": 3.0,
                            "token_expires_at": 4.0,
                            "compromised": True,
                        },
                        "bad": {
                            "status": "nonsense",
                            "permissions": ["nope"],
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        manager = dm.DeviceManager(str(self.path))
        good = manager.devices["good"]
        self.assertEqual(good.status, DeviceStatus.REVOKED)
        self.assertEqual(good.permissions, [DevicePermission.CHAT])
        self.assertTrue(good.compromised)
        self.assertEqual(good.paired_at, 1.0)
        bad = manager.devices["bad"]
        self.assertEqual(bad.status, DeviceStatus.ACTIVE)
        self.assertEqual(bad.permissions, [])
        self.assertGreater(bad.paired_at, 0)

    def test_empty_devices_value(self):
        self.path.write_text(json.dumps({"devices": None}), encoding="utf-8")
        manager = dm.DeviceManager(str(self.path))
        self.assertEqual(manager.devices, {})

    def test_corrupt_file_is_ignored(self):
        self.path.write_text("not-json", encoding="utf-8")
        manager = dm.DeviceManager(str(self.path))
        self.assertEqual(manager.devices, {})

    def test_load_fills_default_tokens_when_missing(self):
        self.path.write_text(
            json.dumps({"devices": {"d": {"session_token": None, "refresh_token": ""}}}),
            encoding="utf-8",
        )
        manager = dm.DeviceManager(str(self.path))
        self.assertEqual(manager.devices["d"].session_token, "")
        self.assertEqual(manager.devices["d"].refresh_token, "")
        self.assertEqual(manager.devices["d"].token_expires_at, 0)


class SaveTests(Base):
    def test_save_writes_file(self):
        self.manager.pair_device("u", "phone")
        data = json.loads(Path(self.path).read_text(encoding="utf-8"))
        self.assertEqual(len(data["devices"]), 1)
        record = next(iter(data["devices"].values()))
        self.assertEqual(record["permissions"], ["chat", "task_assignment", "agent_status"])
        self.assertEqual(record["status"], "active")

    def test_save_no_path_returns(self):
        manager = dm.DeviceManager()
        manager._storage_file = None
        with mock.patch.object(manager, "_path", return_value=None), \
                mock.patch("os.makedirs") as makedirs:
            manager._save()
        makedirs.assert_not_called()

    def test_save_failure_logs(self):
        with mock.patch("os.replace", side_effect=OSError("disk")), \
                mock.patch.object(dm.logger, "error") as err:
            self.manager.pair_device("u", "phone")
        err.assert_called_once()


class PairTests(Base):
    def test_pair_default(self):
        result = self.manager.pair_device("u", "phone")
        self.assertIn("device_id", result)
        self.assertEqual(
            result["permissions"], ["chat", "task_assignment", "agent_status"]
        )
        self.assertGreater(result["expires_in"], 0)
        self.assertEqual(self.manager.devices[result["device_id"]].name, "phone")

    def test_pair_premium_and_admin_and_restricted(self):
        premium = self.manager.pair_device("u", "p", device_type="premium")
        self.assertIn("start_autonomous", premium["permissions"])
        admin = self.manager.pair_device("u", "a", device_type="admin")
        self.assertIn("file_modification", admin["permissions"])
        restricted = self.manager.pair_device("u", "r", device_type="restricted")
        self.assertEqual(restricted["permissions"], ["chat", "agent_status"])

    def test_pair_unknown_type_falls_back_to_default(self):
        result = self.manager.pair_device("u", "x", device_type="ghost")
        self.assertEqual(result["permissions"], ["chat", "task_assignment", "agent_status"])

    def test_pair_expired_token_ttl_zero(self):
        dev = MobileDevice(device_id="x", user_id="u", name="p")
        dev.token_expires_at = time.time() - 10
        with mock.patch.object(dm, "MobileDevice", return_value=dev):
            result = self.manager.pair_device("u", "p")
        self.assertEqual(result["expires_in"], 0)


class RevokeTests(Base):
    def test_revoke_missing(self):
        self.assertFalse(self.manager.revoke_device("nope", "admin", "lost"))

    def test_revoke_normal(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.assertTrue(self.manager.revoke_device(dev_id, "admin", "lost"))
        dev = self.manager.devices[dev_id]
        self.assertEqual(dev.status, DeviceStatus.REVOKED)
        self.assertFalse(dev.compromised)
        self.assertEqual(dev.revoked_by, "admin")
        self.assertEqual(dev.revocation_reason, "lost")
        self.assertIsNone(dev.refresh_token)
        self.assertEqual(dev.token_expires_at, 0)
        self.assertIsNone(dev.session_token)

    def test_revoke_compromised(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.assertTrue(self.manager.revoke_device(dev_id, "sec", "compromised"))
        dev = self.manager.devices[dev_id]
        self.assertEqual(dev.status, DeviceStatus.COMPROMISED)
        self.assertTrue(dev.compromised)


class RotateTests(Base):
    def test_rotate_missing(self):
        self.assertIsNone(self.manager.rotate_device_tokens("nope"))

    def test_rotate_non_active(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.manager.revoke_device(dev_id, "admin", "lost")
        self.assertIsNone(self.manager.rotate_device_tokens(dev_id))

    def test_rotate_success(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        old = self.manager.devices[dev_id]
        old_session = old.session_token
        result = self.manager.rotate_device_tokens(dev_id)
        self.assertNotEqual(result["session_token"], old_session)
        self.assertTrue(result["refresh_token"])
        self.assertEqual(result["expires_in"], 3600)
        self.assertGreaterEqual(result["remaining_from_original"], 0)
        self.assertGreater(old.token_expires_at, time.time())


class PermissionTests(Base):
    def test_missing_device_denied(self):
        self.assertFalse(self.manager.is_action_allowed("nope", DevicePermission.CHAT))

    def test_revoked_device_denied(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.manager.revoke_device(dev_id, "admin", "lost")
        self.assertFalse(self.manager.is_action_allowed(dev_id, DevicePermission.CHAT))

    def test_allowed_and_denied(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.assertTrue(self.manager.is_action_allowed(dev_id, DevicePermission.CHAT))
        self.assertFalse(
            self.manager.is_action_allowed(dev_id, DevicePermission.FILE_MODIFICATION)
        )


class SessionTests(Base):
    def test_invalidate_locked_missing(self):
        self.assertIsNone(self.manager.invalidate_sessions_locked("nope"))

    def test_invalidate_locked_existing(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.manager.invalidate_sessions_locked(dev_id)
        dev = self.manager.devices[dev_id]
        self.assertIsNone(dev.session_token)
        self.assertIsNone(dev.refresh_token)
        self.assertEqual(dev.token_expires_at, 0)

    def test_invalidate_sessions_persists(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        self.manager.invalidate_sessions(dev_id)
        data = json.loads(Path(self.path).read_text(encoding="utf-8"))
        self.assertIsNone(data["devices"][dev_id]["revoked_at"])

    def test_get_sessions_filters_missing_tokens(self):
        dev_id = self.manager.pair_device("u", "p")["device_id"]
        sessions = self.manager._get_sessions()
        token = self.manager.devices[dev_id].session_token
        self.assertEqual(sessions[token]["device_id"], dev_id)
        self.manager.invalidate_sessions_locked(dev_id)
        self.assertEqual(self.manager._get_sessions(), {})


class ModuleSingletonTests(unittest.TestCase):
    def test_module_singleton_exists(self):
        self.assertIsInstance(dm.device_manager, dm.DeviceManager)
