"""Deep tests for orbit/orbit/core/file_organizer.py (Loop 74/2)."""

import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import file_organizer as fo


class CategorizeTests(unittest.TestCase):
    def test_known_categories(self):
        org = fo.FileOrganizer(base_dir=".")
        for name, expected in [
            ("a.pdf", "Documents"),
            ("a.jpg", "Images"),
            ("a.mp4", "Videos"),
            ("a.mp3", "Audio"),
            ("a.py", "Code"),
            ("a.zip", "Archives"),
            ("a.exe", "Installers"),
            ("a.ttf", "Fonts"),
            ("a.unknown", "Other"),
            ("noext", "Other"),
        ]:
            self.assertEqual(org._categorize(Path(name)), expected, name)

    def test_suffix_is_case_insensitive(self):
        org = fo.FileOrganizer(base_dir=".")
        self.assertEqual(org._categorize(Path("PHOTO.JPG")), "Images")


class DateFolderTests(unittest.TestCase):
    DAY = 86400

    def _age(self, org, days):
        now = 1_700_000_000.0
        with mock.patch.object(fo.os.path, "getmtime", return_value=now - days * self.DAY), \
                mock.patch.object(fo.time, "time", return_value=now):
            return org._date_folder(Path("x.txt"))

    def test_thresholds(self):
        org = fo.FileOrganizer(base_dir=".")
        self.assertEqual(self._age(org, 5), "This Month")
        self.assertEqual(self._age(org, 60), "Last 3 Months")
        self.assertEqual(self._age(org, 120), "Last 6 Months")
        self.assertEqual(self._age(org, 300), "This Year")
        self.assertEqual(self._age(org, 400), "Older")

    def test_error_returns_older(self):
        org = fo.FileOrganizer(base_dir=".")
        with mock.patch.object(fo.os.path, "getmtime", side_effect=OSError("denied")):
            self.assertEqual(org._date_folder(Path("x.txt")), "Older")


class OrganizeTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.base = Path(tempfile.mkdtemp())
        self.org = fo.FileOrganizer(base_dir=str(self.base))

    def test_moves_files_into_categories(self):
        (self.base / "doc.pdf").write_text("x", encoding="utf-8")
        (self.base / "pic.png").write_text("y", encoding="utf-8")
        (self.base / ".hidden").write_text("z", encoding="utf-8")
        (self.base / "subdir").mkdir()

        results = self.org.organize()
        actions = {Path(r.source).name: r.action for r in results}
        self.assertEqual(actions["doc.pdf"], "moved")
        self.assertEqual(actions["pic.png"], "moved")
        self.assertNotIn(".hidden", actions)
        self.assertTrue((self.base / "Documents" / "doc.pdf").exists())
        self.assertTrue((self.base / "Images" / "pic.png").exists())

    def test_dry_run_does_not_move(self):
        (self.base / "d.pdf").write_text("x", encoding="utf-8")
        self.org.set_dry_run(True)
        results = self.org.organize()
        self.assertEqual(results[0].action, "dry-run")
        self.assertTrue((self.base / "d.pdf").exists())
        self.assertFalse((self.base / "Documents" / "d.pdf").exists())

    def test_destination_exists_skipped(self):
        (self.base / "d.pdf").write_text("src", encoding="utf-8")
        dest_dir = self.base / "Documents"
        dest_dir.mkdir()
        (dest_dir / "d.pdf").write_text("existing", encoding="utf-8")
        results = self.org.organize()
        self.assertEqual(results[0].action, "skipped")
        self.assertEqual(results[0].reason, "destination exists")

    def test_source_not_a_directory(self):
        f = self.base / "plain.txt"
        f.write_text("x", encoding="utf-8")
        self.assertEqual(self.org.organize(str(f)), [])

    def test_is_dir_oserror(self):
        with mock.patch.object(Path, "is_dir", side_effect=OSError("boom")):
            self.assertEqual(self.org.organize(), [])

    def test_by_date_folder(self):
        (self.base / "old.jpg").write_text("x", encoding="utf-8")
        now = fo.time.time()
        with mock.patch.object(fo.os.path, "getmtime", return_value=now):
            results = self.org.organize(by_date=True)
        self.assertEqual(results[0].category, "Images")
        self.assertTrue(Path(results[0].destination).parent.name, "This Month")

    def test_self_move_is_skipped(self):
        (self.base / "self.txt").write_text("x", encoding="utf-8")
        with mock.patch.object(Path, "resolve", return_value=Path("same")):
            self.assertEqual(self.org.organize(), [])

    def test_history_is_capped(self):
        (self.base / "a.pdf").write_text("x", encoding="utf-8")
        (self.base / "b.pdf").write_text("y", encoding="utf-8")
        self.org.MAX_HISTORY = 1
        self.org.organize()
        self.assertEqual(len(self.org._history), 1)

    def test_set_base_dir(self):
        other = self.base / "other"
        other.mkdir()
        (other / "c.pdf").write_text("x", encoding="utf-8")
        self.org.set_base_dir(str(other))
        results = self.org.organize()
        self.assertEqual(Path(results[0].source).name, "c.pdf")


class DuplicateTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.base = Path(tempfile.mkdtemp())
        self.org = fo.FileOrganizer(base_dir=str(self.base))

    def test_finds_duplicates(self):
        (self.base / "one.txt").write_text("same", encoding="utf-8")
        (self.base / "two.txt").write_text("same", encoding="utf-8")
        (self.base / "three.txt").write_text("diff", encoding="utf-8")
        dups = self.org.find_duplicates()
        self.assertEqual(len(dups), 1)
        self.assertEqual(len(dups[0]["files"]), 2)
        self.assertEqual(dups[0]["size"], 4)

    def test_no_duplicates(self):
        (self.base / "a.txt").write_text("aaa", encoding="utf-8")
        self.assertEqual(self.org.find_duplicates(), [])

    def test_missing_directory(self):
        self.assertEqual(self.org.find_duplicates(str(self.base / "nope")), [])

    def test_rglob_stat_failure_skipped(self):
        bad = mock.MagicMock()
        bad.is_file.return_value = True
        bad.stat.side_effect = OSError("denied")
        with mock.patch.object(Path, "rglob", return_value=[bad]):
            self.assertEqual(self.org.find_duplicates(), [])

    def test_is_dir_oserror(self):
        with mock.patch.object(Path, "is_dir", side_effect=OSError("boom")):
            self.assertEqual(self.org.find_duplicates(), [])

    def test_hash_failure_skipped(self):
        (self.base / "a.txt").write_text("same", encoding="utf-8")
        (self.base / "b.txt").write_text("same", encoding="utf-8")
        with mock.patch.object(fo.FileOrganizer, "_chunked_sha256", side_effect=OSError("denied")):
            self.assertEqual(self.org.find_duplicates(), [])

    def test_chunked_sha256(self):
        p = self.base / "h.bin"
        p.write_bytes(b"abc" * 100)
        h1 = self.org._chunked_sha256(p, chunk_size=7)
        h2 = self.org._chunked_sha256(p, chunk_size=1024)
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)


class StatsTests(unittest.TestCase):
    def test_stats_missing_dir(self):
        org = fo.FileOrganizer(base_dir=str(Path("does-not-exist-xyz")))
        self.assertEqual(org.get_stats(), {"error": "directory not found"})

    def test_stats_counts(self):
        import tempfile

        base = Path(tempfile.mkdtemp())
        (base / "a.pdf").write_text("x", encoding="utf-8")
        (base / "b.unknown").write_text("y", encoding="utf-8")
        (base / "noext").write_text("z", encoding="utf-8")
        (base / "sub").mkdir()
        (base / "sub" / "c.png").write_text("w", encoding="utf-8")
        stats = fo.FileOrganizer(base_dir=str(base)).get_stats()
        self.assertEqual(stats["total_files"], 4)
        self.assertEqual(stats["by_category"]["Documents"], 1)
        self.assertEqual(stats["by_category"]["Images"], 1)
        self.assertEqual(stats["top_extensions"][".png"], 1)
        self.assertEqual(stats["history_count"], 0)
        self.assertLessEqual(len(stats["top_extensions"]), 10)


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        with mock.patch.object(fo, "_organizer", None):
            first = fo.get_organizer()
            self.assertIs(first, fo.get_organizer())

    def test_per_request_instance_with_base_dir(self):
        inst = fo.get_organizer(base_dir="C:/tmp")
        self.assertEqual(Path(inst._base), Path("C:/tmp"))
        self.assertFalse(inst._dry_run)

    def test_per_request_instance_with_dry_run(self):
        inst = fo.get_organizer(dry_run=True)
        self.assertTrue(inst._dry_run)
