"""Deep tests for orbit/orbit/core/weather_service.py (Loop 47/1)."""
import json
import time
import unittest
from unittest import mock

from orbit.orbit.core import weather_service as ws


def _resp(payload):
    m = mock.MagicMock()
    m.read.return_value = json.dumps(payload).encode()
    cm = mock.MagicMock()
    cm.__enter__.return_value = m
    cm.__exit__.return_value = False
    return cm


class CacheTests(unittest.TestCase):
    def setUp(self):
        ws._geocode_cache.clear()
        ws._weather_cache.clear()

    def test_get_missing(self):
        self.assertIsNone(ws._cache_get({}, "nope"))

    def test_get_fresh(self):
        store = {}
        ws._cache_set(store, "k", {"v": 1})
        self.assertEqual(ws._cache_get(store, "k"), {"v": 1})

    def test_get_expired(self):
        store = {"k": (time.time() - 9999, {"v": 1})}
        self.assertIsNone(ws._cache_get(store, "k"))
        self.assertNotIn("k", store)

    def test_set_evicts_oldest(self):
        store = {}
        old = ws._MAX_CACHE_ENTRIES
        try:
            ws._MAX_CACHE_ENTRIES = 2
            ws._cache_set(store, "a", 1)
            ws._cache_set(store, "b", 2)
            ws._cache_set(store, "c", 3)
        finally:
            ws._MAX_CACHE_ENTRIES = old
        self.assertNotIn("a", store)
        self.assertIn("c", store)


class GetWeatherTests(unittest.TestCase):
    def setUp(self):
        ws._geocode_cache.clear()
        ws._weather_cache.clear()
        self.svc = ws.WeatherService()

    def test_lat_lon_valid(self):
        with mock.patch.object(self.svc, "_fetch_weather", return_value={"ok": 1}) as f:
            self.assertEqual(self.svc.get_weather(lat=1, lon=2), {"ok": 1})
        f.assert_called_once_with(1.0, 2.0)

    def test_lat_lon_invalid(self):
        self.assertEqual(self.svc.get_weather(lat="x", lon="y"), {"error": "invalid coordinates"})

    def test_lat_lon_out_of_range(self):
        self.assertEqual(self.svc.get_weather(lat=100, lon=0), {"error": "coordinates out of range"})
        self.assertEqual(self.svc.get_weather(lat=0, lon=200), {"error": "coordinates out of range"})

    def test_city_not_str(self):
        self.assertEqual(self.svc.get_weather(city=123), {"error": "invalid city"})

    def test_city_blank(self):
        self.assertEqual(self.svc.get_weather(city="   "), {"error": "invalid city"})

    def test_city_not_found(self):
        with mock.patch.object(self.svc, "_geocode", return_value=(None, None)):
            r = self.svc.get_weather(city="Nowhere")
        self.assertEqual(r, {"error": "City 'Nowhere' not found"})

    def test_city_success_and_cache(self):
        with mock.patch.object(self.svc, "_geocode", return_value=(1.0, 2.0)), \
                mock.patch.object(self.svc, "_fetch_weather", return_value={"city": "X"}) as f:
            self.assertEqual(self.svc.get_weather(city="X"), {"city": "X"})
            self.assertEqual(self.svc.get_weather(city="x"), {"city": "X"})
        self.assertEqual(f.call_count, 1)

    def test_city_cached_hit(self):
        ws._cache_set(ws._weather_cache, "mumbai", {"cached": True})
        with mock.patch.object(self.svc, "_geocode") as g:
            self.assertEqual(self.svc.get_weather(city="Mumbai"), {"cached": True})
        g.assert_not_called()

    def test_default_delhi(self):
        with mock.patch.object(self.svc, "_fetch_weather", return_value={"d": 1}) as f:
            self.assertEqual(self.svc.get_weather(), {"d": 1})
        f.assert_called_once_with(28.6139, 77.2090, "Delhi")


class GeocodeTests(unittest.TestCase):
    def setUp(self):
        ws._geocode_cache.clear()
        self.svc = ws.WeatherService()

    def test_success(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=_resp({"results": [{"latitude": 1.5, "longitude": 2.5}]})):
            self.assertEqual(self.svc._geocode("Pune"), (1.5, 2.5))

    def test_empty_results(self):
        with mock.patch("urllib.request.urlopen", return_value=_resp({"results": []})):
            self.assertEqual(self.svc._geocode("Pune"), (None, None))

    def test_exception(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("net")):
            self.assertEqual(self.svc._geocode("Pune"), (None, None))

    def test_cached(self):
        ws._cache_set(ws._geocode_cache, "pune", (3.0, 4.0))
        with mock.patch("urllib.request.urlopen") as u:
            self.assertEqual(self.svc._geocode("Pune"), (3.0, 4.0))
        u.assert_not_called()


class FetchWeatherTests(unittest.TestCase):
    def setUp(self):
        self.svc = ws.WeatherService()

    def test_full_payload(self):
        payload = {
            "current": {
                "temperature_2m": 30,
                "apparent_temperature": 32,
                "relative_humidity_2m": 50,
                "weather_code": 61,
                "wind_speed_10m": 5,
            },
            "daily": {
                "time": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"],
                "temperature_2m_max": [31, 32, 33, 34],
                "temperature_2m_min": [20, 21, 22, 23],
                "weather_code": [0, 1, 95, 3],
            },
        }
        with mock.patch("urllib.request.urlopen", return_value=_resp(payload)):
            r = self.svc._fetch_weather(1.0, 2.0, "X")
        self.assertEqual(r["city"], "X")
        self.assertEqual(r["current"]["description"], "Slight rain")
        self.assertEqual(len(r["forecast"]), 3)
        self.assertEqual(r["forecast"][2]["description"], "Thunderstorm")

    def test_city_none_uses_coords(self):
        payload = {"current": {}, "daily": {}}
        with mock.patch("urllib.request.urlopen", return_value=_resp(payload)):
            r = self.svc._fetch_weather(1.0, 2.0)
        self.assertEqual(r["city"], "1.0,2.0")
        self.assertEqual(r["forecast"], [])
        self.assertEqual(r["current"]["description"], "Clear sky")

    def test_daily_partial(self):
        payload = {"current": {"weather_code": 999}, "daily": {"time": ["d1"]}}
        with mock.patch("urllib.request.urlopen", return_value=_resp(payload)):
            r = self.svc._fetch_weather(1.0, 2.0)
        self.assertEqual(r["current"]["description"], "Unknown")
        self.assertEqual(r["forecast"][0]["max"], None)
        self.assertEqual(r["forecast"][0]["description"], "Clear sky")

    def test_exception(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertEqual(self.svc._fetch_weather(1.0, 2.0), {"error": "down"})


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        ws._weather = None
        a = ws.get_weather_service()
        b = ws.get_weather_service()
        self.assertIs(a, b)
        ws._weather = None


if __name__ == "__main__":
    unittest.main()
