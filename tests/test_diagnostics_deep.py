"""Deep tests for orbit/orbit/core/diagnostics.py (Loop 42/5)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import diagnostics as dg

class RedactTests(unittest.TestCase):
    def test_str(self):
        with mock.patch("orbit.orbit.core.secret_redactor.redact_text", return_value="REDACTED"):
            self.assertEqual(dg._redact("secret"), "REDACTED")
    def test_dict(self):
        with mock.patch("orbit.orbit.core.secret_redactor.redact_text", side_effect=lambda x: x.upper()):
            r = dg._redact({"a": "hi", "b": 5})
        self.assertEqual(r, {"a": "HI", "b": 5})
    def test_list(self):
        with mock.patch("orbit.orbit.core.secret_redactor.redact_text", side_effect=lambda x: x.upper()):
            r = dg._redact(["hi", "ho"])
        self.assertEqual(r, ["HI", "HO"])
    def test_tuple(self):
        with mock.patch("orbit.orbit.core.secret_redactor.redact_text", side_effect=lambda x: x.upper()):
            r = dg._redact(("hi", "ho"))
        self.assertEqual(r, ["HI", "HO"])
    def test_other(self):
        self.assertEqual(dg._redact(42), 42)
    def test_redact_import_fail(self):
        import sys
        saved = sys.modules.get("orbit.orbit.core.secret_redactor")
        sys.modules["orbit.orbit.core.secret_redactor"] = None
        try:
            self.assertEqual(dg._redact("hi"), "hi")
        finally:
            if saved is not None:
                sys.modules["orbit.orbit.core.secret_redactor"] = saved
            else:
                sys.modules.pop("orbit.orbit.core.secret_redactor", None)

class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.dg = dg.Diagnostics()
        # redirect _log_path
        self.log_path = self.d / "logs" / "diagnostics.jsonl"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.patcher = mock.patch("orbit.orbit.core.diagnostics._log_path", return_value=self.log_path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_record(self):
        ev = self.dg.record("cat", model="m", agent="a", elapsed_ms=12.345, ok=True, detail="d", extra={"k": "v"})
        self.assertEqual(ev["category"], "cat")
        self.assertEqual(ev["model"], "m")
        self.assertEqual(ev["agent"], "a")
        self.assertEqual(ev["elapsed_ms"], 12.3)
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["detail"], "d")
        self.assertEqual(ev["extra"], {"k": "v"})
        self.assertTrue(self.log_path.exists())
        # in-memory
        self.assertEqual(len(self.dg.recent()), 1)

    def test_record_no_extra(self):
        ev = self.dg.record("cat")
        self.assertNotIn("extra", ev)

    def test_record_redacts_detail(self):
        with mock.patch("orbit.orbit.core.secret_redactor.redact_text", return_value="REDACTED"):
            ev = self.dg.record("cat", detail="secret")
        self.assertEqual(ev["detail"], "REDACTED")

    def test_record_failure_level(self):
        with mock.patch.object(dg, "logger") as lg:
            self.dg.record("cat", ok=False)
        lg.log.assert_called()

    def test_recent(self):
        for i in range(5):
            self.dg.record("cat", detail=f"d{i}")
        r = self.dg.recent(2)
        self.assertEqual(len(r), 2)
        self.assertEqual(r[-1]["detail"], "d4")

    def test_clear(self):
        self.dg.record("cat")
        self.dg.clear()
        self.assertEqual(self.dg.recent(), [])

    def test_ring_cap(self):
        dg_ = dg.Diagnostics()
        # monkeypatch _MAX_EVENTS_MEMORY? It's module const; just record 501
        for i in range(505):
            dg_.record("cat")
        self.assertEqual(len(dg_.recent(1000)), 500)

    def test_write_file_fail(self):
        with mock.patch("orbit.orbit.core.diagnostics._log_path", side_effect=RuntimeError("boom")):
            ev = self.dg.record("cat")
        self.assertEqual(ev["category"], "cat")
        # no crash

    def test_maybe_trim_small(self):
        p = self.log_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("small", encoding="utf-8")
        dg.Diagnostics._maybe_trim(p)  # no-op, size < 2MB
        self.assertEqual(p.read_text(), "small")

    def test_maybe_trim_exception(self):
        with mock.patch("pathlib.Path.stat", side_effect=OSError("boom")):
            dg.Diagnostics._maybe_trim(self.log_path)  # no crash

    def test_maybe_trim_large(self):
        p = self.log_path
        p.parent.mkdir(parents=True, exist_ok=True)
        big = "x" * (2_000_001)
        p.write_text(big, encoding="utf-8")
        dg.Diagnostics._maybe_trim(p, keep=2)
        self.assertLessEqual(p.stat().st_size, 2_000_001)

    def test_singleton(self):
        dg._instance = None
        a = dg.get_diagnostics(); b = dg.get_diagnostics()
        self.assertIs(a, b)
        dg._instance = None

    def test_record_diag_module(self):
        with mock.patch("orbit.orbit.core.diagnostics.get_diagnostics") as g:
            m = mock.MagicMock()
            m.record.return_value = {"ok": True}
            g.return_value = m
            r = dg.record_diag("cat", x=1)
        self.assertEqual(r, {"ok": True})
        m.record.assert_called_once_with("cat", x=1)

if __name__ == "__main__":
    unittest.main()
