"""Deep tests for orbit/orbit/network.py (Loop 41/5)."""
import platform, socket, subprocess, unittest
from unittest import mock
from orbit.orbit import network as nw

class HostnameTests(unittest.TestCase):
    def test(self):
        with mock.patch("socket.gethostname", return_value="myhost"):
            self.assertEqual(nw.get_hostname(), "myhost")

class LocalIpTests(unittest.TestCase):
    def test_success(self):
        s = mock.MagicMock()
        s.getsockname.return_value = ("192.168.1.5", 1234)
        with mock.patch("socket.socket", return_value=s):
            self.assertEqual(nw.get_local_ip(), "192.168.1.5")
    def test_failure(self):
        with mock.patch("socket.socket", side_effect=Exception("boom")):
            self.assertEqual(nw.get_local_ip(), "127.0.0.1")

class PublicIpTests(unittest.TestCase):
    def test_success(self):
        resp = mock.MagicMock()
        resp.read.return_value = b"  1.2.3.4  \n"
        ctx = mock.MagicMock()
        ctx.__enter__ = mock.MagicMock(return_value=resp)
        ctx.__exit__ = mock.MagicMock(return_value=False)
        with mock.patch("urllib.request.urlopen", return_value=ctx):
            self.assertEqual(nw.get_public_ip(), "1.2.3.4")
    def test_failure(self):
        with mock.patch("urllib.request.urlopen", side_effect=Exception("net")):
            self.assertIsNone(nw.get_public_ip())

class GatewayTests(unittest.TestCase):
    def test_non_windows(self):
        with mock.patch("platform.system", return_value="Linux"):
            self.assertEqual(nw.get_gateway(), "")
    def test_windows_success(self):
        r = mock.MagicMock(stdout="192.168.1.1\n", returncode=0)
        with mock.patch("platform.system", return_value="Windows"), mock.patch("subprocess.run", return_value=r):
            self.assertEqual(nw.get_gateway(), "192.168.1.1")
    def test_windows_fail(self):
        with mock.patch("platform.system", return_value="Windows"), mock.patch("subprocess.run", side_effect=Exception("boom")):
            self.assertEqual(nw.get_gateway(), "")

class DnsTests(unittest.TestCase):
    def test_non_windows(self):
        with mock.patch("platform.system", return_value="Linux"):
            self.assertEqual(nw.get_dns(), [])
    def test_windows_success(self):
        r = mock.MagicMock(stdout="8.8.8.8\n8.8.4.4\n1.1.1.1\n9.9.9.9\n", returncode=0)
        with mock.patch("platform.system", return_value="Windows"), mock.patch("subprocess.run", return_value=r):
            self.assertEqual(nw.get_dns(), ["8.8.8.8", "8.8.4.4", "1.1.1.1"])
    def test_windows_fail(self):
        with mock.patch("platform.system", return_value="Windows"), mock.patch("subprocess.run", side_effect=Exception("boom")):
            self.assertEqual(nw.get_dns(), [])

class InterfacesTests(unittest.TestCase):
    def test_psutil_success(self):
        psutil = mock.MagicMock()
        addr = mock.MagicMock()
        addr.family = socket.AF_INET
        addr.address = "192.168.1.5"
        addr.netmask = "255.255.255.0"
        addr.broadcast = "192.168.1.255"
        psutil.net_if_addrs.return_value = {"eth0": [addr]}
        stat = mock.MagicMock()
        stat.isup = True
        psutil.net_if_stats.return_value = {"eth0": stat}
        with mock.patch.dict("sys.modules", {"psutil": psutil}):
            r = nw.get_network_interfaces()
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["name"], "eth0")
        self.assertEqual(r[0]["ip"], "192.168.1.5")
        self.assertTrue(r[0]["up"])

    def test_psutil_import_error_fallback(self):
        # psutil not available, platform Windows, ipconfig
        r_out = mock.MagicMock(stdout="   IPv4 Address. . . . . . . . . . . : 10.0.0.5\n", returncode=0)
        with mock.patch.dict("sys.modules", {"psutil": None}), mock.patch("platform.system", return_value="Windows"), mock.patch("subprocess.run", return_value=r_out):
            r = nw.get_network_interfaces()
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["ip"], "10.0.0.5")

    def test_psutil_import_error_non_windows(self):
        with mock.patch.dict("sys.modules", {"psutil": None}), mock.patch("platform.system", return_value="Linux"):
            r = nw.get_network_interfaces()
        self.assertEqual(r, [])

    def test_psutil_no_stat(self):
        psutil = mock.MagicMock()
        addr = mock.MagicMock()
        addr.family = socket.AF_INET
        addr.address = "192.168.1.5"
        addr.netmask = "255.255.255.0"
        addr.broadcast = "192.168.1.255"
        psutil.net_if_addrs.return_value = {"eth0": [addr]}
        psutil.net_if_stats.return_value = {}
        with mock.patch.dict("sys.modules", {"psutil": psutil}):
            r = nw.get_network_interfaces()
        self.assertEqual(r[0]["up"], False)

class GetInfoTests(unittest.TestCase):
    def test(self):
        with mock.patch("orbit.orbit.network.get_hostname", return_value="h"), \
             mock.patch("orbit.orbit.network.get_local_ip", return_value="1.2.3.4"), \
             mock.patch("orbit.orbit.network.get_public_ip", return_value="5.6.7.8"), \
             mock.patch("orbit.orbit.network.get_gateway", return_value="gw"), \
             mock.patch("orbit.orbit.network.get_dns", return_value=["8.8.8.8"]), \
             mock.patch("orbit.orbit.network.get_network_interfaces", return_value=[{"name": "e", "ip": "1.2.3.4", "up": True}]):
            r = nw.get_info()
        self.assertEqual(r["hostname"], "h")
        self.assertEqual(r["local_ip"], "1.2.3.4")
        self.assertEqual(r["public_ip"], "5.6.7.8")
        self.assertEqual(r["gateway"], "gw")
        self.assertEqual(r["dns"], ["8.8.8.8"])

class FormatInfoTests(unittest.TestCase):
    def test(self):
        with mock.patch("orbit.orbit.network.get_info", return_value={
            "hostname": "h", "local_ip": "1.2.3.4", "public_ip": "5.6.7.8",
            "gateway": "gw", "dns": ["8.8.8.8"], "platform": "Windows", "release": "10",
            "interfaces": [{"name": "eth0", "ip": "1.2.3.4", "up": True}],
        }):
            r = nw.format_info()
        self.assertIn("Network Information:", r)
        self.assertIn("Hostname: h", r)
        self.assertIn("Public IP: 5.6.7.8", r)
        self.assertIn("Gateway: gw", r)
        self.assertIn("DNS: 8.8.8.8", r)
        self.assertIn("Interfaces:", r)
        self.assertIn("🟢", r)

    def test_no_public(self):
        with mock.patch("orbit.orbit.network.get_info", return_value={
            "hostname": "h", "local_ip": "1.2.3.4", "public_ip": None,
            "gateway": "", "dns": [], "platform": "Windows", "release": "10",
            "interfaces": [],
        }):
            r = nw.format_info()
        self.assertNotIn("Public IP", r)

class ParseTextTests(unittest.TestCase):
    def test(self):
        with mock.patch("orbit.orbit.network.format_info", return_value="info"):
            r = nw.parse_text("anything")
        self.assertEqual(r, {"type": "info", "result": "info"})

if __name__ == "__main__":
    unittest.main()
