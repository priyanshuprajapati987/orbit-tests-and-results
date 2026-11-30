"""Deep tests for orbit/orbit/core/incident_actions.py (Loop 35/4)."""
import unittest
from unittest import mock
from orbit.orbit.core import incident_actions as ia

class RegisterTests(unittest.TestCase):
    def test_decorator(self):
        @ia.register_action("test_act_xyz")
        def f():
            return {"ok": True}
        self.assertIn("test_act_xyz", ia.INCIDENT_ACTIONS)
        self.assertIs(ia.INCIDENT_ACTIONS["test_act_xyz"], f)
        # cleanup
        del ia.INCIDENT_ACTIONS["test_act_xyz"]

class ActionStatusTests(unittest.TestCase):
    def test_enum(self):
        self.assertEqual(ia.ActionStatus.SUCCESS.value, "success")
        self.assertEqual(ia.ActionStatus.BLOCKED.value, "blocked")
        self.assertEqual(ia.ActionStatus.ERROR.value, "error")

class IsolateDevicesTests(unittest.TestCase):
    def test_dict_input(self):
        dm = mock.MagicMock()
        dm.devices = {"d1": {}, "d2": {}}
        with mock.patch("orbit.orbit.core.device_manager.device_manager", dm):
            r = ia.isolate_devices({"device_ids": "d1,d3"})
        self.assertEqual(r, {"isolated": ["d1"], "count": 1})
        dm.revoke_device.assert_called_once_with("d1", "system", "incident_response")

    def test_string_input(self):
        dm = mock.MagicMock()
        dm.devices = {"d1": {}}
        with mock.patch("orbit.orbit.core.device_manager.device_manager", dm):
            r = ia.isolate_devices("d1")
        self.assertEqual(r, {"isolated": ["d1"], "count": 1})

    def test_devices_key(self):
        dm = mock.MagicMock()
        dm.devices = {"d1": {}}
        with mock.patch("orbit.orbit.core.device_manager.device_manager", dm):
            r = ia.isolate_devices({"devices": "d1"})
        self.assertEqual(r, {"isolated": ["d1"], "count": 1})

    def test_none(self):
        dm = mock.MagicMock()
        dm.devices = {}
        with mock.patch("orbit.orbit.core.device_manager.device_manager", dm):
            r = ia.isolate_devices(None)
        self.assertEqual(r, {"isolated": [], "count": 0})

    def test_empty_string(self):
        dm = mock.MagicMock()
        dm.devices = {"d1": {}}
        with mock.patch("orbit.orbit.core.device_manager.device_manager", dm):
            r = ia.isolate_devices("")
        self.assertEqual(r, {"isolated": [], "count": 0})

class StubTests(unittest.TestCase):
    def test_rotate(self):
        r = ia.rotate_all_api_keys()
        self.assertEqual(r["status"], "stub")
    def test_enable(self):
        r = ia.enable_full_disk_encryption()
        self.assertEqual(r["status"], "stub")
    def test_forensic(self):
        r = ia.start_forensic_capture()
        self.assertEqual(r["status"], "stub")
    def test_notify(self):
        r = ia.notify_compliance_team()
        self.assertEqual(r["status"], "stub")
    def test_block_ips(self):
        r = ia.block_ips_from_threat_feed()
        self.assertEqual(r["status"], "stub")

class RegistryTests(unittest.TestCase):
    def test_registered(self):
        for name in ["isolate_devices", "rotate_all_api_keys", "enable_full_disk_encryption",
                     "start_forensic_capture", "notify_compliance_team", "block_ips_from_threat_feed"]:
            self.assertIn(name, ia.INCIDENT_ACTIONS)

if __name__ == "__main__":
    unittest.main()
