"""Deep tests for orbit/orbit/core/multi_language.py (Loop 40/2)."""
import os, unittest
from unittest import mock
from orbit.orbit.core import multi_language as ml

class Tests(unittest.TestCase):
    def test_languages(self):
        self.assertIn("en", ml.LANGUAGES)
        self.assertIn("hinglish", ml.LANGUAGES)
        self.assertEqual(len(ml.LANGUAGES), 6)

    def test_default_env(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            # ORBIT_LANGUAGE unset -> hinglish
            m = ml.MultiLanguage()
        self.assertEqual(m.get_language()["code"], "hinglish")

    def test_env_unsupported(self):
        with mock.patch.dict(os.environ, {"ORBIT_LANGUAGE": "xx"}):
            with mock.patch.object(ml, "logger") as lg:
                m = ml.MultiLanguage()
            lg.warning.assert_called()
            self.assertEqual(m.get_language()["code"], "hinglish")

    def test_env_supported(self):
        with mock.patch.dict(os.environ, {"ORBIT_LANGUAGE": "ta"}):
            m = ml.MultiLanguage()
        self.assertEqual(m.get_language()["code"], "ta")

    def test_set_language(self):
        m = ml.MultiLanguage()
        r = m.set_language("en")
        self.assertEqual(r, {"status": "changed", "language": "English", "code": "en"})
        self.assertEqual(m.get_language()["code"], "en")
        self.assertEqual(m.get_system_prompt(), ml.LANGUAGES["en"]["system_prompt"])
        self.assertEqual(m.get_greeting(), "Hello")

    def test_set_unsupported(self):
        m = ml.MultiLanguage()
        r = m.set_language("xx")
        self.assertIn("error", r)

    def test_history_cap(self):
        m = ml.MultiLanguage()
        for i in range(105):
            m.set_language("en" if i % 2 == 0 else "hi")
        self.assertEqual(len(m._history), 100)

    def test_get_available(self):
        m = ml.MultiLanguage()
        av = m.get_available()
        self.assertEqual(len(av), 6)
        self.assertIn({"code": "en", "name": "English"}, av)

    def test_get_stats(self):
        m = ml.MultiLanguage()
        m.set_language("en")
        s = m.get_stats()
        self.assertEqual(s["current"], "en")
        self.assertEqual(s["available"], 6)
        self.assertEqual(s["switches"], 1)

    def test_singleton(self):
        ml._ml = None
        a = ml.get_multi_language(); b = ml.get_multi_language()
        self.assertIs(a, b)
        ml._ml = None

if __name__ == "__main__":
    unittest.main()
