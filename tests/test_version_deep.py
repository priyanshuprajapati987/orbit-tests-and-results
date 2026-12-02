"""Deep tests for orbit/orbit/core/version.py (Loop 46/2)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import version as vr

class ParseVersionTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(vr._parse_version("1.2.3"), ("1.2.3", 1, 2, 3))
    def test_invalid(self):
        self.assertEqual(vr._parse_version("abc"), ("0.0.0", 0, 0, 0))
    def test_partial(self):
        self.assertEqual(vr._parse_version("1.2"), ("0.0.0", 0, 0, 0))

class BuildStampTests(unittest.TestCase):
    def test_missing(self):
        with mock.patch.object(vr, "_BUILD_STAMP_PATH", Path("/nope")):
            self.assertEqual(vr.get_build_stamp(), {})
    def test_present(self):
        d = Path(tempfile.mkdtemp())
        p = d / "stamp.txt"
        p.write_text("version=1.0\ncommit=abc\n", encoding="utf-8")
        with mock.patch.object(vr, "_BUILD_STAMP_PATH", p):
            r = vr.get_build_stamp()
        self.assertEqual(r, {"version": "1.0", "commit": "abc"})
    def test_exception(self):
        with mock.patch.object(vr, "_BUILD_STAMP_PATH", Path("/nope")):
            # is_file False -> {}
            self.assertEqual(vr.get_build_stamp(), {})

    def test_read_error(self):
        fake = mock.MagicMock()
        fake.is_file.return_value = True
        fake.read_text.side_effect = OSError("boom")
        with mock.patch.object(vr, "_BUILD_STAMP_PATH", fake):
            self.assertEqual(vr.get_build_stamp(), {})

    def test_pkg_version_fallback(self):
        import importlib
        import orbit.orbit as pkg
        old = getattr(pkg, "__version__", None)
        if old is None:
            self.skipTest("package has no __version__")
        del pkg.__version__
        try:
            importlib.reload(vr)
            self.assertEqual(vr._PKG_VERSION, "3.7.0")
        finally:
            pkg.__version__ = old
            importlib.reload(vr)

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.v = vr.VersionSystem()
        # redirect _path
        self.p = self.d / "vh.json"
        self.v._path = lambda: self.p

    def test_load_missing(self):
        self.v._load()
        self.assertEqual(self.v._history, [])
    def test_load_corrupt(self):
        self.p.write_text("{bad", encoding="utf-8")
        self.v._load()
        self.assertEqual(self.v._history, [])
    def test_load_valid(self):
        self.p.write_text(json.dumps([{"v": 1}]), encoding="utf-8")
        self.v._load()
        self.assertEqual(self.v._history, [{"v": 1}])

    def test_get_version(self):
        with mock.patch.object(self.v, "_get_git_hash", return_value="abc123"):
            r = self.v.get_version()
        self.assertEqual(r["git_hash"], "abc123")
        self.assertIn("version", r)
        self.assertIn("major", r)

    def test_get_git_hash_success(self):
        r = mock.MagicMock(stdout="abc\n", returncode=0)
        with mock.patch("subprocess.run", return_value=r), mock.patch("orbit.orbit.core.version.app_root", return_value=Path(tempfile.mkdtemp())):
            self.assertEqual(self.v._get_git_hash(), "abc")
    def test_get_git_hash_fail(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")):
            self.assertEqual(self.v._get_git_hash(), "unknown")
    def test_get_git_hash_empty(self):
        r = mock.MagicMock(stdout="   \n", returncode=0)
        with mock.patch("subprocess.run", return_value=r), mock.patch("orbit.orbit.core.version.app_root", return_value=Path(tempfile.mkdtemp())):
            self.assertEqual(self.v._get_git_hash(), "unknown")

    def test_increment_major(self):
        with mock.patch.object(self.v, "_get_git_hash", return_value="abc"), mock.patch.object(self.v, "_save"):
            r = self.v.increment_version("major")
        self.assertEqual(r["major"], vr.MAJOR)
    def test_increment_minor(self):
        with mock.patch.object(self.v, "_get_git_hash", return_value="abc"), mock.patch.object(self.v, "_save"):
            r = self.v.increment_version("minor")
        self.assertTrue(isinstance(r, dict))
    def test_increment_patch(self):
        with mock.patch.object(self.v, "_get_git_hash", return_value="abc"), mock.patch.object(self.v, "_save"):
            r = self.v.increment_version("patch")
        self.assertTrue(isinstance(r, dict))
    def test_increment_unknown(self):
        with mock.patch.object(self.v, "_get_git_hash", return_value="abc"), mock.patch.object(self.v, "_save"):
            r = self.v.increment_version("foo")
        self.assertTrue(isinstance(r, dict))

    def test_save_failure(self):
        with mock.patch("orbit.orbit.core.runtime_paths.atomic_write_text", side_effect=OSError("boom")):
            r = self.v._save()
        self.assertFalse(r)

    def test_changelog(self):
        self.v._history = [{"v": 1}]
        self.assertEqual(self.v.get_changelog(), [{"v": 1}])

    def test_singleton(self):
        vr._instance = None
        a = vr.get_version_system(); b = vr.get_version_system()
        self.assertIs(a, b)
        vr._instance = None

if __name__ == "__main__":
    unittest.main()
