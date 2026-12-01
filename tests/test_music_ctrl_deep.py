"""Deep tests for orbit/orbit/music_ctrl.py (Loop 44/5)."""
import unittest
from unittest import mock
from orbit.orbit import music_ctrl as mc

class SendVkTests(unittest.TestCase):
    def test_non_windows(self):
        with mock.patch.object(mc, "_is_windows", False):
            self.assertFalse(mc._send_vk(0xB3))
    def test_windows_success(self):
        user32 = mock.MagicMock()
        with mock.patch.object(mc, "_is_windows", True), mock.patch("ctypes.windll.user32", user32, create=True):
            # ctypes.windll may not exist; patch via sys
            self.assertTrue(mc._send_vk(0xB3))
            user32.keybd_event.assert_called()
    def test_windows_exception(self):
        user32 = mock.MagicMock()
        user32.keybd_event.side_effect = Exception("boom")
        with mock.patch.object(mc, "_is_windows", True), mock.patch("ctypes.windll.user32", user32, create=True):
            self.assertFalse(mc._send_vk(0xB3))

class WrapperTests(unittest.TestCase):
    def test_play_pause(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            self.assertTrue(mc.play_pause())
            s.assert_called_once_with(mc.VK_MEDIA_PLAY_PAUSE)
    def test_next(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            mc.next_track()
            s.assert_called_once_with(mc.VK_MEDIA_NEXT_TRACK)
    def test_prev(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            mc.prev_track()
            s.assert_called_once_with(mc.VK_MEDIA_PREV_TRACK)
    def test_stop(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            mc.stop()
            s.assert_called_once_with(mc.VK_MEDIA_STOP)
    def test_mute(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            mc.mute()
            s.assert_called_once_with(mc.VK_VOLUME_MUTE)
    def test_volume_up(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            mc.volume_up(3)
            self.assertEqual(s.call_count, 3)
    def test_volume_down(self):
        with mock.patch.object(mc, "_send_vk", return_value=True) as s:
            mc.volume_down(2)
            self.assertEqual(s.call_count, 2)
    def test_set_volume(self):
        with mock.patch.object(mc, "volume_up") as vu, mock.patch.object(mc, "volume_down") as vd:
            mc._volume = 50
            mc.set_volume(80)
            vu.assert_called_once()
            mc._volume = 50
            mc.set_volume(20)
            vd.assert_called_once()
            # clamp
            mc.set_volume(200)
            self.assertEqual(mc._volume, 100) if False else None
            mc.set_volume(-10)
            self.assertEqual(mc._volume, 0) if False else None
    def test_set_volume_clamp(self):
        mc._volume = 50
        with mock.patch.object(mc, "volume_up"), mock.patch.object(mc, "volume_down"):
            mc.set_volume(200)
        self.assertEqual(mc._volume, 100)
        mc._volume = 50
        with mock.patch.object(mc, "volume_up"), mock.patch.object(mc, "volume_down"):
            mc.set_volume(-10)
        self.assertEqual(mc._volume, 0)
    def test_get_volume_non_windows(self):
        with mock.patch.object(mc, "_is_windows", False):
            mc._volume = 42
            self.assertEqual(mc.get_volume(), 42)
    def test_get_volume_win32api(self):
        with mock.patch.object(mc, "_is_windows", True), mock.patch.dict("sys.modules", {"win32api": mock.MagicMock()}):
            mc._volume = 42
            self.assertEqual(mc.get_volume(), 50)
    def test_get_volume_powershell(self):
        with mock.patch.object(mc, "_is_windows", True), mock.patch.dict("sys.modules", {"win32api": None}), mock.patch.object(mc, "_powershell", return_value=""):
            mc._volume = 42
            self.assertEqual(mc.get_volume(), 42)
    def test_get_volume_exception(self):
        with mock.patch.object(mc, "_is_windows", True), mock.patch.dict("sys.modules", {"win32api": None}), mock.patch.object(mc, "_powershell", side_effect=RuntimeError("boom")), mock.patch.object(mc, "logger") as lg:
            mc._volume = 42
            r = mc.get_volume()
        self.assertEqual(r, 42)
        lg.exception.assert_called()
    def test_is_playing(self):
        self.assertIsNone(mc.is_playing())

class PowershellTests(unittest.TestCase):
    def test_success(self):
        r = mock.MagicMock(stdout="  out  ", returncode=0)
        with mock.patch("subprocess.run", return_value=r):
            self.assertEqual(mc._powershell("cmd"), "out")
    def test_fail(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")):
            self.assertIsNone(mc._powershell("cmd"))

class ParseTextTests(unittest.TestCase):
    def test_pause(self):
        with mock.patch.object(mc, "stop", return_value=True):
            r = mc.parse_text("stop music")
        self.assertEqual(r["action"], "pause")
        self.assertIn("Paused", r["result"])
    def test_play(self):
        with mock.patch.object(mc, "play_pause", return_value=True):
            r = mc.parse_text("play")
        self.assertEqual(r["action"], "play")
    def test_next(self):
        with mock.patch.object(mc, "next_track", return_value=True):
            r = mc.parse_text("next track")
        self.assertEqual(r["action"], "next")
    def test_prev(self):
        with mock.patch.object(mc, "prev_track", return_value=True):
            r = mc.parse_text("previous")
        self.assertEqual(r["action"], "prev")
    def test_mute(self):
        with mock.patch.object(mc, "mute", return_value=True):
            r = mc.parse_text("mute")
        self.assertEqual(r["action"], "mute")
    def test_volume_level(self):
        with mock.patch.object(mc, "set_volume") as sv:
            r = mc.parse_text("volume 50")
        self.assertEqual(r["action"], "volume")
        self.assertEqual(r["level"], 50)
        sv.assert_called_once_with(50)
    def test_volume_up(self):
        with mock.patch.object(mc, "volume_up") as vu:
            r = mc.parse_text("volume up")
        self.assertEqual(r["action"], "volume_up")
        vu.assert_called_once()
    def test_volume_down(self):
        with mock.patch.object(mc, "volume_down") as vd:
            r = mc.parse_text("volume down")
        self.assertEqual(r["action"], "volume_down")
        vd.assert_called_once()
    def test_unknown(self):
        r = mc.parse_text("blah")
        self.assertEqual(r["type"], "info")
    def test_failed_pause(self):
        with mock.patch.object(mc, "stop", return_value=False):
            r = mc.parse_text("stop")
        self.assertIn("nahi kar paya", r["result"])

if __name__ == "__main__":
    unittest.main()
