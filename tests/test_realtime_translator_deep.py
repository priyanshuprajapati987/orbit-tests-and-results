"""Deep tests for orbit/orbit/core/realtime_translator.py (Loop 29/2)."""
import unittest
from unittest import mock
from orbit.orbit.core import realtime_translator as rt

class Tests(unittest.TestCase):
    def setUp(self): self.t = rt.RealtimeTranslator()
    def test_supported(self):
        self.assertEqual(self.t.supported_languages(), rt.SUPPORTED)
    def test_translate_success(self):
        resp = mock.MagicMock()
        resp.ok = True
        resp.json.return_value = {"translatedText": "hola"}
        with mock.patch("requests.post", return_value=resp):
            r = self.t.translate("hello", "es")
        self.assertEqual(r, {"translated": "hola", "target": "es"})
    def test_translate_fail_status(self):
        resp = mock.MagicMock()
        resp.ok = False
        with mock.patch("requests.post", return_value=resp):
            r = self.t.translate("hello", "es")
        self.assertEqual(r, {"translated": "hello", "target": "es", "error": "translation unavailable"})
    def test_translate_exception(self):
        with mock.patch("requests.post", side_effect=Exception("net")):
            r = self.t.translate("hello", "es")
        self.assertEqual(r, {"translated": "hello", "target": "es", "error": "translation unavailable"})
    def test_singleton(self):
        rt._translator = None
        a = rt.get_translator(); b = rt.get_translator()
        self.assertIs(a, b)
        rt._translator = None

if __name__ == "__main__":
    unittest.main()
