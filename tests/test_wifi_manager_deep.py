"""Deep tests for orbit/orbit/core/wifi_manager.py (Loop 43/2)."""
import unittest
from unittest import mock
from orbit.orbit.core import wifi_manager as wm

class ListNetworksTests(unittest.TestCase):
    def test_success(self):
        out = "SSID 1 : MyNet\n    Signal : 80%\n    Authentication : WPA2\n    Encryption : AES\n"
        r = mock.MagicMock(stdout=out, returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            nets = wm.WiFiManager().list_networks()
        self.assertEqual(len(nets), 1)
        self.assertEqual(nets[0]["ssid"], "MyNet")
        self.assertEqual(nets[0]["signal"], "80%")
        self.assertEqual(nets[0]["auth"], "WPA2")
        self.assertEqual(nets[0]["encryption"], "AES")

    def test_multiple(self):
        out = "SSID 1 : Net1\nSSID 2 : Net2\n"
        r = mock.MagicMock(stdout=out, returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            nets = wm.WiFiManager().list_networks()
        self.assertEqual(len(nets), 2)

    def test_exception(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")):
            r = wm.WiFiManager().list_networks()
        self.assertEqual(r, [{"error": "boom"}])

class GetStatusTests(unittest.TestCase):
    def test_connected(self):
        out = "SSID : MyNet\nState : connected\n"
        r = mock.MagicMock(stdout=out, returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            s = wm.WiFiManager().get_status()
        self.assertEqual(s, {"ssid": "MyNet", "state": "connected"})
    def test_disconnected(self):
        out = ""
        r = mock.MagicMock(stdout=out, returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            s = wm.WiFiManager().get_status()
        self.assertEqual(s, {"ssid": "", "state": "disconnected"})
    def test_exception(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")):
            s = wm.WiFiManager().get_status()
        self.assertEqual(s, {"error": "boom"})

class ConnectTests(unittest.TestCase):
    def test_invalid_ssid(self):
        w = wm.WiFiManager()
        self.assertEqual(w.connect(""), {"error": "invalid ssid"})
        self.assertEqual(w.connect(None), {"error": "invalid ssid"})
        self.assertEqual(w.connect("a" * 33), {"error": "invalid ssid"})
        self.assertEqual(w.connect(123), {"error": "invalid ssid"})

    def test_invalid_password(self):
        w = wm.WiFiManager()
        self.assertEqual(w.connect("net", password=123), {"error": "invalid password"})
        self.assertEqual(w.connect("net", password="a" * 129), {"error": "invalid password"})

    def test_success(self):
        r = mock.MagicMock(stdout="Connection request was completed successfully.\n", returncode=0)
        with mock.patch("subprocess.run", return_value=r), mock.patch("tempfile.mkstemp", return_value=(5, "/tmp/p.xml")), mock.patch("os.fdopen", mock.mock_open()), mock.patch("os.chmod"), mock.patch("os.unlink"):
            w = wm.WiFiManager()
            res = w.connect("net", password="pass")
        self.assertEqual(res, {"status": "connected", "ssid": "net"})

    def test_failed(self):
        r = mock.MagicMock(stdout="failed to connect\n", returncode=0)
        with mock.patch("subprocess.run", return_value=r), mock.patch("tempfile.mkstemp", return_value=(5, "/tmp/p.xml")), mock.patch("os.fdopen", mock.mock_open()), mock.patch("os.chmod"), mock.patch("os.unlink"):
            w = wm.WiFiManager()
            res = w.connect("net", password="pass")
        self.assertEqual(res, {"status": "failed", "error": "failed to connect"})

    def test_no_password(self):
        r = mock.MagicMock(stdout="Connection request was completed successfully.\n", returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            w = wm.WiFiManager()
            res = w.connect("net")
        self.assertEqual(res, {"status": "connected", "ssid": "net"})

    def test_exception(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")):
            w = wm.WiFiManager()
            res = w.connect("net")
        self.assertEqual(res, {"error": "boom"})

    def test_profile_write_exception(self):
        with mock.patch("tempfile.mkstemp", return_value=(5, "/tmp/p.xml")), mock.patch("os.fdopen", side_effect=OSError("boom")), mock.patch("os.unlink"):
            w = wm.WiFiManager()
            res = w.connect("net", password="pass")
        self.assertEqual(res, {"error": "boom"})

class DisconnectTests(unittest.TestCase):
    def test_success(self):
        r = mock.MagicMock(stdout="", returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            w = wm.WiFiManager()
            self.assertEqual(w.disconnect(), {"status": "disconnected"})
    def test_exception(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")):
            w = wm.WiFiManager()
            self.assertEqual(w.disconnect(), {"error": "boom"})

class SingletonTests(unittest.TestCase):
    def test(self):
        wm._wifi = None
        a = wm.get_wifi_manager(); b = wm.get_wifi_manager()
        self.assertIs(a, b)
        wm._wifi = None

if __name__ == "__main__":
    unittest.main()
