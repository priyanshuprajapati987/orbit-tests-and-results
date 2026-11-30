"""Deep tests for orbit/orbit/core/dead_hand_destroy.py (Loop 34/1)."""
import os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import dead_hand_destroy as dd

class Tests(unittest.TestCase):
    def test_not_frozen(self):
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=False):
            r = dd.execute_destroy(confirm=dd.CONFIRM_PHRASE, reason="r")
        self.assertEqual(r, {"ok": False, "error": "destroy requires a frozen build (unavailable in dev/test)"})

    def test_env_gate_missing(self):
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=True), \
             mock.patch.dict(os.environ, {}, clear=True):
            r = dd.execute_destroy(confirm=dd.CONFIRM_PHRASE)
        self.assertEqual(r, {"ok": False, "error": "ORBIT_ALLOW_DESTROY=1 required"})

    def test_confirm_mismatch(self):
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=True), \
             mock.patch.dict(os.environ, {"ORBIT_ALLOW_DESTROY": "1"}):
            r = dd.execute_destroy(confirm="wrong")
        self.assertEqual(r, {"ok": False, "error": "confirm phrase mismatch"})

    def test_execute_success(self):
        d = Path(tempfile.mkdtemp())
        (d / "a.py").write_text("x", encoding="utf-8")
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=True), \
             mock.patch.dict(os.environ, {"ORBIT_ALLOW_DESTROY": "1"}), \
             mock.patch("orbit.orbit.core.dead_hand.get_dead_hand") as gdh, \
             mock.patch("orbit.orbit.core.dead_hand._iter_code_files", return_value=[d / "a.py"]):
            gdh.return_value._audit_op = mock.MagicMock()
            r = dd.execute_destroy(confirm=dd.CONFIRM_PHRASE, code_root=d)
        self.assertTrue(r["ok"])
        self.assertEqual(r["deleted"], 1)
        self.assertEqual(r["failed"], 0)
        self.assertFalse((d / "a.py").exists())

    def test_execute_failure_rename(self):
        d = Path(tempfile.mkdtemp())
        p = d / "a.py"
        p.write_text("x", encoding="utf-8")
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=True), \
             mock.patch.dict(os.environ, {"ORBIT_ALLOW_DESTROY": "1"}), \
             mock.patch("orbit.orbit.core.dead_hand.get_dead_hand") as gdh, \
             mock.patch("orbit.orbit.core.dead_hand._iter_code_files", return_value=[p]), \
             mock.patch.object(Path, "unlink", side_effect=OSError("no")), \
             mock.patch.object(Path, "rename", side_effect=OSError("no2")):
            gdh.return_value._audit_op = mock.MagicMock()
            r = dd.execute_destroy(confirm=dd.CONFIRM_PHRASE, code_root=d)
        self.assertTrue(r["ok"])
        self.assertEqual(r["failed"], 1)
        self.assertEqual(r["deleted"], 0)

    def test_audit_exception_swallowed(self):
        d = Path(tempfile.mkdtemp())
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=True), \
             mock.patch.dict(os.environ, {"ORBIT_ALLOW_DESTROY": "1"}), \
             mock.patch("orbit.orbit.core.dead_hand.get_dead_hand", side_effect=RuntimeError("boom")), \
             mock.patch("orbit.orbit.core.dead_hand._iter_code_files", return_value=[]):
            r = dd.execute_destroy(confirm=dd.CONFIRM_PHRASE, code_root=d)
        self.assertTrue(r["ok"])

    def test_rename_success(self):
        import os as _os, tempfile as _tf
        from pathlib import Path as _P
        d = _P(_tf.mkdtemp())
        p = d / "a.py"
        p.write_text("x", encoding="utf-8")
        with mock.patch("orbit.orbit.core.runtime_paths.is_frozen", return_value=True), \
             mock.patch.dict(_os.environ, {"ORBIT_ALLOW_DESTROY": "1"}), \
             mock.patch("orbit.orbit.core.dead_hand.get_dead_hand") as gdh, \
             mock.patch("orbit.orbit.core.dead_hand._iter_code_files", return_value=[p]), \
             mock.patch.object(_P, "unlink", side_effect=OSError("no")):
            gdh.return_value._audit_op = mock.MagicMock()
            r = dd.execute_destroy(confirm=dd.CONFIRM_PHRASE, code_root=d)
        self.assertTrue(r["ok"])
        self.assertEqual(r["deleted"], 1)

if __name__ == "__main__":
    unittest.main()
