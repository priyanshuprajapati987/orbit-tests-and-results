"""Deep tests for orbit/orbit/core/runtime_paths.py (Loop 47/2)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import runtime_paths as rp


class PathTests(unittest.TestCase):
    def test_dev_paths(self):
        with mock.patch.object(rp, "is_frozen", return_value=False):
            self.assertEqual(rp.app_root(), rp._REPO_ROOT)
            self.assertEqual(rp.bundle_root(), rp._REPO_ROOT)
            self.assertTrue(str(rp.orbit_data_dir()).endswith("orbit_data"))
            self.assertTrue(str(rp.data_dir()).endswith("data"))
            self.assertTrue(str(rp.frontend_dist()).endswith(os.path.join("ui_provided", "dist")))
            self.assertTrue(str(rp.env_path()).endswith(".env"))
            self.assertFalse(rp.is_env_bundled())
        self.assertEqual(rp.repo_root(), rp._REPO_ROOT)

    def test_frozen_paths(self):
        with mock.patch.object(rp, "is_frozen", return_value=True), \
                mock.patch.object(sys, "executable", r"D:\app\orbit.exe"), \
                mock.patch.object(sys, "_MEIPASS", r"D:\app\_internal", create=True):
            self.assertEqual(str(rp.app_root()), str(Path(r"D:\app").resolve()))
            self.assertEqual(str(rp.bundle_root()), str(Path(r"D:\app\_internal").resolve()))

    def test_frozen_no_meipass(self):
        with mock.patch.object(rp, "is_frozen", return_value=True), \
                mock.patch.object(sys, "executable", r"D:\app\orbit.exe"), \
                mock.patch.object(sys, "_MEIPASS", None, create=True):
            self.assertEqual(rp.bundle_root(), rp.app_root())

    def test_is_frozen_real(self):
        self.assertFalse(rp.is_frozen())

    def test_env_bundled_true(self):
        d = tempfile.mkdtemp()
        (Path(d) / ".env").write_text("X=1", encoding="utf-8")
        with mock.patch.object(rp, "is_frozen", return_value=True), \
                mock.patch.object(rp, "app_root", return_value=Path(d)):
            self.assertTrue(rp.is_env_bundled())


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_write_text(self):
        p = self.d / "sub" / "a.txt"
        rp.atomic_write_text(p, "hello")
        self.assertEqual(p.read_text(encoding="utf-8"), "hello")

    def test_write_failure_cleanup(self):
        p = self.d / "b.txt"
        with mock.patch.object(rp.os, "replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                rp.atomic_write_text(p, "x")
        self.assertFalse(p.exists())
        self.assertEqual(list(self.d.glob(".tmp_*")), [])

    def test_write_failure_unlink_oserror(self):
        p = self.d / "b2.txt"
        with mock.patch.object(rp.os, "replace", side_effect=OSError("disk")), \
                mock.patch.object(rp.os, "unlink", side_effect=OSError("nolink")):
            with self.assertRaises(OSError):
                rp.atomic_write_text(p, "x")

    def test_write_json(self):
        p = self.d / "c.json"
        rp.atomic_write_json(p, {"a": 1})
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"a": 1})

    def test_write_json_default_str(self):
        class Weird:
            def __str__(self):
                return "weird"
        p = self.d / "d.json"
        rp.atomic_write_json(p, {"o": Weird()})
        self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["o"], "weird")


class AtomicWriteBakTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_first_write_no_bak(self):
        p = self.d / "state.json"
        rp.atomic_write_text_bak(p, '{"a": 1}')
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"a": 1})
        self.assertFalse((self.d / "state.json.bak").exists())

    def test_second_write_creates_bak(self):
        p = self.d / "state.json"
        rp.atomic_write_text_bak(p, '{"a": 1}')
        rp.atomic_write_text_bak(p, '{"a": 2}')
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"a": 2})
        self.assertEqual(json.loads((self.d / "state.json.bak").read_text(encoding="utf-8")), {"a": 1})

    def test_bak_replace_failure_swallowed(self):
        p = self.d / "state.json"
        rp.atomic_write_text_bak(p, '{"a": 1}')
        real_replace = os.replace

        def fake_replace(src, dst):
            if str(dst).endswith(".bak"):
                raise OSError("bak fail")
            return real_replace(src, dst)

        with mock.patch.object(rp.os, "replace", side_effect=fake_replace):
            rp.atomic_write_text_bak(p, '{"a": 2}')
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"a": 2})
        self.assertEqual(list(self.d.glob(".tmp_bak_*")), [])

    def test_main_write_failure_cleanup(self):
        p = self.d / "state.json"
        with mock.patch.object(rp.os, "fsync", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                rp.atomic_write_text_bak(p, "x")
        self.assertFalse(p.exists())
        self.assertEqual(list(self.d.glob(".tmp_*")), [])

    def test_main_write_failure_unlink_oserror(self):
        p = self.d / "state3.json"
        with mock.patch.object(rp.os, "fsync", side_effect=OSError("disk")), \
                mock.patch.object(rp.os, "unlink", side_effect=OSError("nolink")):
            with self.assertRaises(OSError):
                rp.atomic_write_text_bak(p, "x")
        self.assertFalse(p.exists())

    def test_bak_cleanup_unlink_oserror(self):
        p = self.d / "state2.json"
        rp.atomic_write_text_bak(p, '{"a": 1}')
        real_replace = os.replace

        def fake_replace(src, dst):
            if str(dst).endswith(".bak"):
                raise OSError("bak fail")
            return real_replace(src, dst)

        with mock.patch.object(rp.os, "replace", side_effect=fake_replace), \
                mock.patch.object(rp.os, "unlink", side_effect=OSError("nolink")):
            rp.atomic_write_text_bak(p, '{"a": 2}')
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"a": 2})

    def test_bak_oserror_open_swallowed(self):
        p = self.d / "state.json"
        rp.atomic_write_text_bak(p, '{"a": 1}')
        real_open = open

        def fake_open(path, *a, **kw):
            if str(path) == str(p) and "r" in (a[0] if a else kw.get("mode", "r")):
                raise OSError("read fail")
            return real_open(path, *a, **kw)

        with mock.patch("builtins.open", side_effect=fake_open):
            rp.atomic_write_text_bak(p, '{"a": 2}')
        self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"a": 2})


class LoadJsonWithBakTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_primary_ok(self):
        p = self.d / "f.json"
        p.write_text('{"x": 1}', encoding="utf-8")
        self.assertEqual(rp.load_json_with_bak(p), {"x": 1})

    def test_bak_fallback(self):
        p = self.d / "f.json"
        p.write_text("{corrupt", encoding="utf-8")
        (self.d / "f.json.bak").write_text('{"x": 2}', encoding="utf-8")
        with mock.patch("logging.getLogger") as gl:
            self.assertEqual(rp.load_json_with_bak(p), {"x": 2})
        gl.return_value.warning.assert_called_once()

    def test_missing_returns_default(self):
        self.assertEqual(rp.load_json_with_bak(self.d / "nope.json", default={"d": 1}), {"d": 1})
        self.assertIsNone(rp.load_json_with_bak(self.d / "nope.json"))


if __name__ == "__main__":
    unittest.main()
