"""Deep tests for orbit/orbit/launcher/setup_jarvis_voice.py (Loop 50/4)."""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from orbit.launcher import setup_jarvis_voice as sv


class CheckDepsTests(unittest.TestCase):
    def _fake(self, name, version="1.0"):
        m = types.ModuleType(name)
        m.__version__ = version
        return m

    def test_both_installed(self):
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"kokoro": self._fake("kokoro", "0.9"), "torch": self._fake("torch", "2.1")}), \
                contextlib.redirect_stdout(buf):
            sv.check_deps()
        out = buf.getvalue()
        self.assertIn("Kokoro TTS 0.9 installed", out)
        self.assertIn("PyTorch 2.1 installed", out)

    def test_both_missing_install_ok(self):
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"kokoro": None, "torch": None}), \
                mock.patch("subprocess.check_call") as cc, \
                contextlib.redirect_stdout(buf):
            sv.check_deps()
        self.assertEqual(cc.call_count, 2)
        out = buf.getvalue()
        self.assertIn("Kokoro TTS installed", out)
        self.assertIn("PyTorch installed", out)

    def test_install_timeout_and_error(self):
        import subprocess

        buf = io.StringIO()
        side = [subprocess.TimeoutExpired("pip", 1), subprocess.CalledProcessError(1, "pip")]
        with mock.patch.dict(sys.modules, {"kokoro": None, "torch": None}), \
                mock.patch("subprocess.check_call", side_effect=side), \
                contextlib.redirect_stdout(buf):
            sv.check_deps()
        out = buf.getvalue()
        self.assertIn("Kokoro install failed", out)
        self.assertIn("PyTorch install failed", out)


class TestKokoroTests(unittest.TestCase):
    def test_success(self):
        fake = types.ModuleType("kokoro")

        class KPipeline:
            def __init__(self, lang_code=None):
                self.lang_code = lang_code

            def __call__(self, text, voice=None, speed=None):
                yield ("gs", "ps", [0] * 10)

        fake.KPipeline = KPipeline
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"kokoro": fake}), contextlib.redirect_stdout(buf):
            self.assertTrue(sv.test_kokoro())
        self.assertIn("Kokoro generated 10 samples", buf.getvalue())

    def test_failure(self):
        fake = types.ModuleType("kokoro")

        class KPipeline:
            def __init__(self, lang_code=None):
                raise RuntimeError("no model")

        fake.KPipeline = KPipeline
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"kokoro": fake}), contextlib.redirect_stdout(buf):
            self.assertFalse(sv.test_kokoro())
        self.assertIn("Kokoro test failed: no model", buf.getvalue())


class EnableKokoroTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.prefs = self.d / "orbit_prefs.json"
        self.patch = mock.patch.object(sv, "PREFS_FILE", self.prefs)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_creates_prefs(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertTrue(sv.enable_kokoro())
        data = json.loads(self.prefs.read_text(encoding="utf-8"))
        self.assertEqual(data["tts_engine"], "xtts")
        self.assertEqual(data["kokoro_voice"], "bm_george")
        self.assertIn("set as default voice", buf.getvalue())

    def test_merges_existing(self):
        self.prefs.write_text(json.dumps({"keep": True}), encoding="utf-8")
        self.assertTrue(sv.enable_kokoro())
        data = json.loads(self.prefs.read_text(encoding="utf-8"))
        self.assertTrue(data["keep"])

    def test_corrupt_existing_ignored(self):
        self.prefs.write_text("{bad", encoding="utf-8")
        self.assertTrue(sv.enable_kokoro())
        data = json.loads(self.prefs.read_text(encoding="utf-8"))
        self.assertNotIn("keep", data)

    def test_save_failure(self):
        buf = io.StringIO()
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("ro")), \
                contextlib.redirect_stdout(buf):
            self.assertFalse(sv.enable_kokoro())
        self.assertIn("Failed to save voice prefs", buf.getvalue())


class GuideTests(unittest.TestCase):
    def test_guide_prints(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sv.guide()
        out = buf.getvalue()
        self.assertIn("ORBIT Voice Setup Complete", out)
        self.assertIn("bm_george", out)


class MainGuardTests(unittest.TestCase):
    def _fake_kokoro(self, ok=True):
        fake = types.ModuleType("kokoro")
        fake.__version__ = "0.9"

        class KPipeline:
            def __init__(self, lang_code=None):
                if not ok:
                    raise RuntimeError("nope")

            def __call__(self, text, voice=None, speed=None):
                yield ("gs", "ps", [0] * 10)

        fake.KPipeline = KPipeline
        return fake

    def _fake_torch(self):
        fake = types.ModuleType("torch")
        fake.__version__ = "2.1"
        return fake

    def test_main_flow_success(self):
        src = Path(sv.__file__)
        code = compile(src.read_text(encoding="utf-8"), str(src), "exec")
        tmp = Path(tempfile.mkdtemp()) / "setup_jarvis_voice.py"
        glb = {"__name__": "__main__", "__file__": str(tmp)}
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"kokoro": self._fake_kokoro(True), "torch": self._fake_torch()}), \
                contextlib.redirect_stdout(buf):
            exec(code, glb)
        self.assertIn("ORBIT Voice Setup Complete", buf.getvalue())
        prefs = tmp.with_name("orbit_prefs.json")
        self.assertTrue(prefs.exists())
        self.assertEqual(json.loads(prefs.read_text(encoding="utf-8"))["tts_engine"], "xtts")

    def test_main_flow_kokoro_fails(self):
        src = Path(sv.__file__)
        code = compile(src.read_text(encoding="utf-8"), str(src), "exec")
        tmp = Path(tempfile.mkdtemp()) / "setup_jarvis_voice.py"
        glb = {"__name__": "__main__", "__file__": str(tmp)}
        buf = io.StringIO()
        with mock.patch.dict(sys.modules, {"kokoro": self._fake_kokoro(False), "torch": self._fake_torch()}), \
                contextlib.redirect_stdout(buf):
            exec(code, glb)
        self.assertIn("Kokoro test failed", buf.getvalue())
        self.assertFalse(tmp.with_name("orbit_prefs.json").exists())


if __name__ == "__main__":
    unittest.main()
