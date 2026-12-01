"""Deep tests for orbit/orbit/core/disk_cleanup.py (Loop 37/4)."""
import os, tempfile, time, unittest
from pathlib import Path
from orbit.orbit.core import disk_cleanup as dc

class DefaultTempDirsTests(unittest.TestCase):
    def test_returns_list(self):
        r = dc._default_temp_dirs()
        self.assertIsInstance(r, list)
        self.assertTrue(all(isinstance(p, Path) for p in r))

class ScanTests(unittest.TestCase):
    def test_scan_empty_dir(self):
        d = tempfile.mkdtemp()
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.scan()
            self.assertEqual(r["temp_files"], 0)
            self.assertEqual(r["temp_size"], 0)
            self.assertEqual(r["temp_size_mb"], 0.0)
            self.assertEqual(r["categories"], {})
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

    def test_scan_with_files(self):
        d = tempfile.mkdtemp()
        (Path(d) / "a.txt").write_text("hello", encoding="utf-8")
        (Path(d) / "b.log").write_text("world!!", encoding="utf-8")
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.scan()
            self.assertEqual(r["temp_files"], 2)
            self.assertGreater(r["temp_size"], 0)
            self.assertIn(".txt", r["categories"])
            self.assertIn(".log", r["categories"])
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

    def test_scan_nonexistent_dir(self):
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path("/nope/xyz")]
        try:
            c = dc.DiskCleanup()
            r = c.scan()
            self.assertEqual(r["temp_files"], 0)
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

class CleanTests(unittest.TestCase):
    def test_clean_dry_run(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "old.txt"
        p.write_text("x", encoding="utf-8")
        os.utime(p, (time.time() - 10 * 86400, time.time() - 10 * 86400))
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.clean(older_than_days=7, dry_run=True)
            self.assertEqual(r["removed"], 1)
            self.assertGreaterEqual(r["freed_mb"], 0)
            self.assertTrue(r["dry_run"])
            self.assertTrue(p.exists())  # not deleted
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

    def test_clean_real(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "old.txt"
        p.write_text("x", encoding="utf-8")
        os.utime(p, (time.time() - 10 * 86400, time.time() - 10 * 86400))
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.clean(older_than_days=7, dry_run=False)
            self.assertEqual(r["removed"], 1)
            self.assertFalse(p.exists())
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

    def test_clean_young_file(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "new.txt"
        p.write_text("x", encoding="utf-8")
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.clean(older_than_days=7, dry_run=True)
            self.assertEqual(r["removed"], 0)
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

    def test_clean_bad_days(self):
        d = tempfile.mkdtemp()
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.clean(older_than_days="abc", dry_run=True)
            self.assertEqual(r["older_than_days"], 7.0)
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

    def test_clean_clamp_negative(self):
        d = tempfile.mkdtemp()
        orig = dc.DiskCleanup.TEMP_DIRS
        dc.DiskCleanup.TEMP_DIRS = [Path(d)]
        try:
            c = dc.DiskCleanup()
            r = c.clean(older_than_days=0, dry_run=True)
            self.assertEqual(r["older_than_days"], 1.0)
        finally:
            dc.DiskCleanup.TEMP_DIRS = orig

class SingletonTests(unittest.TestCase):
    def test(self):
        dc._cleanup = None
        a = dc.get_cleanup(); b = dc.get_cleanup()
        self.assertIs(a, b)
        dc._cleanup = None

if __name__ == "__main__":
    unittest.main()
