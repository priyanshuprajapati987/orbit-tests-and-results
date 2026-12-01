"""Deep tests for orbit/orbit/briefing.py (Loop 40/1)."""
import unittest
from unittest import mock
from orbit.orbit import briefing as bf

class GreetingTests(unittest.TestCase):
    def test_greeting(self):
        with mock.patch("orbit.orbit.briefing.datetime") as dt:
            dt.now.return_value.hour = 8
            self.assertEqual(bf._get_greeting(), "Good Morning ☀️")
            dt.now.return_value.hour = 14
            self.assertEqual(bf._get_greeting(), "Good Afternoon 🌤")
            dt.now.return_value.hour = 19
            self.assertEqual(bf._get_greeting(), "Good Evening 🌅")
            dt.now.return_value.hour = 22
            self.assertEqual(bf._get_greeting(), "Good Night 🌙")

import json as _json

class WeatherTests(unittest.TestCase):
    def test_success(self):
        ip_r = mock.MagicMock()
        ip_r.read.return_value = b"1.2.3.4"
        loc_r = mock.MagicMock()
        loc_r.read.return_value = _json.dumps({"city": "London"}).encode()
        geo_r = mock.MagicMock()
        geo_r.read.return_value = _json.dumps({"results": [{"latitude": 51.5, "longitude": -0.1}]}).encode()
        w_r = mock.MagicMock()
        w_r.read.return_value = _json.dumps({"current_weather": {"temperature": 15, "weathercode": 0}}).encode()
        with mock.patch("urllib.request.urlopen", side_effect=[ip_r, loc_r, geo_r, w_r]):
            r = bf._get_weather_summary()
        self.assertEqual(r, "☀️ 15°C in London")

    def test_no_results(self):
        ip_r = mock.MagicMock()
        ip_r.read.return_value = b"1.2.3.4"
        loc_r = mock.MagicMock()
        loc_r.read.return_value = _json.dumps({"city": "London"}).encode()
        geo_r = mock.MagicMock()
        geo_r.read.return_value = _json.dumps({"results": []}).encode()
        with mock.patch("urllib.request.urlopen", side_effect=[ip_r, loc_r, geo_r]):
            r = bf._get_weather_summary()
        self.assertEqual(r, "")

    def test_missing_lat(self):
        ip_r = mock.MagicMock()
        ip_r.read.return_value = b"1.2.3.4"
        loc_r = mock.MagicMock()
        loc_r.read.return_value = _json.dumps({"city": "London"}).encode()
        geo_r = mock.MagicMock()
        geo_r.read.return_value = _json.dumps({"results": [{"latitude": None, "longitude": -0.1}]}).encode()
        with mock.patch("urllib.request.urlopen", side_effect=[ip_r, loc_r, geo_r]):
            r = bf._get_weather_summary()
        self.assertEqual(r, "")

    def test_exception_in_weather(self):
        ip_r = mock.MagicMock()
        ip_r.read.return_value = b"1.2.3.4"
        loc_r = mock.MagicMock()
        loc_r.read.return_value = _json.dumps({"city": "London"}).encode()
        geo_r = mock.MagicMock()
        geo_r.read.return_value = _json.dumps({"results": [{"latitude": 51.5, "longitude": -0.1}]}).encode()
        w_r = mock.MagicMock()
        w_r.read.side_effect = Exception("net")
        with mock.patch("urllib.request.urlopen", side_effect=[ip_r, loc_r, geo_r, w_r]), \
             mock.patch.object(bf, "logger") as lg:
            r = bf._get_weather_summary()
        self.assertEqual(r, "")
        lg.exception.assert_called()

    def test_failure_returns_empty(self):
        with mock.patch("urllib.request.urlopen", side_effect=Exception("net")):
            self.assertEqual(bf._get_weather_summary(), "")

class FormatBriefingTests(unittest.TestCase):
    def test_basic(self):
        with mock.patch("orbit.orbit.briefing._get_weather_summary", return_value=""), \
             mock.patch("orbit.orbit.briefing.cd_mod.get_all", return_value=[]), \
             mock.patch("orbit.orbit.briefing.habits_mod.today_status", return_value=[]), \
             mock.patch("orbit.orbit.briefing.exp_mod.total_today", return_value={"count": 0, "total": 0}), \
             mock.patch("socket.gethostname", return_value="host"):
            r = bf.format_briefing()
        self.assertIn("Good", r)
        self.assertIn("System:", r)

    def test_with_events(self):
        events = [{"name": "Party", "date": "2026-12-01"}]
        with mock.patch("orbit.orbit.briefing._get_weather_summary", return_value="☀️ 20°C"), \
             mock.patch("orbit.orbit.briefing.cd_mod.get_all", return_value=events), \
             mock.patch("orbit.orbit.briefing.cd_mod.days_until", return_value=0), \
             mock.patch("orbit.orbit.briefing.habits_mod.today_status", return_value=[{"done": True}, {"done": False}]), \
             mock.patch("orbit.orbit.briefing.exp_mod.total_today", return_value={"count": 2, "total": 50}), \
             mock.patch("socket.gethostname", return_value="host"):
            r = bf.format_briefing()
        self.assertIn("Upcoming", r)
        self.assertIn("Habits:", r)
        self.assertIn("Spent Today", r)
        self.assertIn("☀️ 20°C", r)

    def test_habits(self):
        with mock.patch("orbit.orbit.briefing._get_weather_summary", return_value=""), \
             mock.patch("orbit.orbit.briefing.cd_mod.get_all", return_value=[]), \
             mock.patch("orbit.orbit.briefing.habits_mod.today_status", return_value=[{"done": True}]), \
             mock.patch("orbit.orbit.briefing.exp_mod.total_today", return_value={"count": 0, "total": 0}), \
             mock.patch("socket.gethostname", return_value="host"):
            r = bf.format_briefing()
        self.assertIn("1/1 done", r)

class ParseTextTests(unittest.TestCase):
    def test(self):
        with mock.patch("orbit.orbit.briefing.format_briefing", return_value="brief"):
            r = bf.parse_text("anything")
        self.assertEqual(r, {"type": "briefing", "result": "brief"})

if __name__ == "__main__":
    unittest.main()
