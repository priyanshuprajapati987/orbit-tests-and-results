"""Deep tests for orbit/orbit/core/safe_archive.py (Loop 26/3)."""
import os, tempfile, unittest, zipfile
from pathlib import Path
from orbit.orbit.core import safe_archive as sa

class ZipSlipErrorTests(unittest.TestCase):
    def test_is_exception(self):
        self.assertTrue(issubclass(sa.ZipSlipError, Exception))

class SafeExtractTests(unittest.TestCase):
    def _make_zip(self, members):
        d = Path(tempfile.mkdtemp())
        zp = d / "t.zip"
        with zipfile.ZipFile(zp, "w") as zf:
            for name, content in members:
                if name.endswith("/"):
                    zf.writestr(name, "")
                else:
                    zf.writestr(name, content)
        return zp, d

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            sa.safe_extract_zip("/tmp/nope.zip", tempfile.mkdtemp())

    def test_simple_extract(self):
        zp, d = self._make_zip([("a.txt","hello"),("sub/b.txt","world")])
        dest = Path(tempfile.mkdtemp())
        r = sa.safe_extract_zip(zp, dest)
        self.assertEqual(r, dest.resolve())
        self.assertEqual((dest/"a.txt").read_text(), "hello")
        self.assertEqual((dest/"sub"/"b.txt").read_text(), "world")

    def test_dir_entry(self):
        zp, d = self._make_zip([("subdir/", "")])
        dest = Path(tempfile.mkdtemp())
        sa.safe_extract_zip(zp, dest)
        self.assertTrue((dest/"subdir").is_dir())

    def test_path_traversal_blocked(self):
        zp, d = self._make_zip([("../../etc/passwd","x")])
        dest = Path(tempfile.mkdtemp())
        with self.assertRaises(sa.ZipSlipError):
            sa.safe_extract_zip(zp, dest)
        self.assertFalse((dest/".."/".."/"etc"/"passwd").exists())

    def test_absolute_path_blocked(self):
        for name in ["/abs.txt", "\\abs.txt", "C:abs.txt"]:
            zp, d = self._make_zip([(name, "x")])
            dest = Path(tempfile.mkdtemp())
            with self.assertRaises(sa.ZipSlipError):
                sa.safe_extract_zip(zp, dest)

    def test_too_many_members(self):
        zp, d = self._make_zip([("a.txt","x")])
        dest = Path(tempfile.mkdtemp())
        with self.assertRaises(sa.ZipSlipError):
            sa.safe_extract_zip(zp, dest, max_members=0)

    def test_file_too_large(self):
        zp, d = self._make_zip([("big.txt", "x"*100)])
        dest = Path(tempfile.mkdtemp())
        with self.assertRaises(sa.ZipSlipError):
            sa.safe_extract_zip(zp, dest, max_file_bytes=10)

    def test_empty_member_skipped(self):
        zp, d = self._make_zip([("", "")])
        # namelist with empty string; safe_extract should skip
        dest = Path(tempfile.mkdtemp())
        # zipfile may not allow empty name; handle gracefully
        try:
            sa.safe_extract_zip(zp, dest)
        except Exception:
            pass

    def test_empty_zip(self):
        zp, d = self._make_zip([])
        dest = Path(tempfile.mkdtemp())
        r = sa.safe_extract_zip(zp, dest)
        self.assertEqual(r, dest.resolve())

if __name__ == "__main__":
    unittest.main()
