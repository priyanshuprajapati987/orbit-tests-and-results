"""Deep tests for orbit/orbit/core/boot_report.py (Loop 41/1)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import boot_report as br

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        # redirect DATA_DIR
        br.DATA_DIR = self.d
        self.d.mkdir(parents=True, exist_ok=True)

    def test_generate_report(self):
        r = br.get_boot_report() if False else br.BootReport()
        # reset singleton not needed
        rep = r.generate_report({"modules_loaded": ["a", "b"], "timing": {"x": 1}, "errors": []})
        self.assertEqual(rep["status"], "success")
        self.assertEqual(rep["modules_count"], 2)
        self.assertEqual(rep["modules_loaded"], ["a", "b"])
        self.assertEqual(rep["timing"], {"x": 1})
        self.assertEqual(rep["errors"], [])
        self.assertTrue((br.DATA_DIR / f"{rep['id']}.json").exists())

    def test_generate_report_with_errors(self):
        r = br.BootReport()
        rep = r.generate_report({"modules_loaded": [], "errors": ["boom"]})
        self.assertEqual(rep["status"], "partial")
        self.assertEqual(rep["errors"], ["boom"])

    def test_generate_report_none(self):
        r = br.BootReport()
        rep = r.generate_report(None)
        self.assertEqual(rep["status"], "success")
        self.assertEqual(rep["modules_count"], 0)

    def test_get_latest_report(self):
        r = br.BootReport()
        rep = r.generate_report({"modules_loaded": ["a"]})
        latest = r.get_latest_report()
        self.assertEqual(latest["id"], rep["id"])

    def test_get_latest_report_empty(self):
        r = br.BootReport()
        self.assertIsNone(r.get_latest_report())

    def test_get_latest_report_corrupt(self):
        r = br.BootReport()
        p = br.DATA_DIR / "bad.json"
        p.write_text("{bad", encoding="utf-8")
        self.assertIsNone(r.get_latest_report())

    def test_get_history(self):
        r = br.BootReport()
        r.generate_report({"modules_loaded": ["a"]})
        r.generate_report({"modules_loaded": ["b"]})
        hist = r.get_history(limit=1)
        self.assertEqual(len(hist), 1)

    def test_get_history_corrupt(self):
        r = br.BootReport()
        p = br.DATA_DIR / "bad.json"
        p.write_text("{bad", encoding="utf-8")
        hist = r.get_history()
        self.assertEqual(hist, [])

    def test_persistence_failure(self):
        r = br.BootReport()
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("boom")), mock.patch.object(br, "logger") as lg:
            rep = r.generate_report({"modules_loaded": []})
        lg.error.assert_called()
        self.assertEqual(rep["status"], "success")

    def test_singleton(self):
        br._instance = None
        a = br.get_boot_report(); b = br.get_boot_report()
        self.assertIs(a, b)
        br._instance = None

    def test_adapt_startup_report_none(self):
        self.assertIsNone(br.adapt_startup_report(None))

    def test_adapt_startup_report(self):
        sr = {
            "timestamp": "2026-01-01T00:00:00",
            "elapsed_ms": 100,
            "boot_message": "ok",
            "summary": {"ready": True},
            "steps": [
                {"name": "mod1", "status": "pass", "latency_ms": 1000},
                {"name": "mod2", "status": "fail", "message": "boom", "latency_ms": 500},
                {"name": "mod3", "status": "skip", "latency_ms": 0},
            ],
        }
        r = br.adapt_startup_report(sr)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["modules_count"], 3)
        self.assertIn("mod1", r["modules_loaded"])
        self.assertIn("mod3", r["modules_loaded"])
        self.assertNotIn("mod2", r["modules_loaded"])
        self.assertEqual(r["errors"], ["mod2: boom"])
        self.assertEqual(r["source"], "startup")
        self.assertEqual(r["elapsed_ms"], 100)

    def test_adapt_startup_report_ready(self):
        sr = {
            "timestamp": "2026-01-01T00:00:00",
            "summary": {"ready": True},
            "steps": [{"name": "m", "status": "pass", "latency_ms": 100}],
        }
        r = br.adapt_startup_report(sr)
        self.assertEqual(r["status"], "success")

if __name__ == "__main__":
    unittest.main()
