"""Deep tests for orbit/orbit/core/dep_updater.py (Loop 29/4)."""
import json, subprocess, unittest
from unittest import mock
from orbit.orbit.core import dep_updater as du

class Tests(unittest.TestCase):
    def setUp(self): self.u = du.DependencyUpdater()
    def test_check_outdated_success(self):
        result = mock.MagicMock(returncode=0, stdout='[{"name":"requests","latest_version":"2.0"}]', stderr="")
        with mock.patch("subprocess.run", return_value=result):
            r = self.u.check_outdated()
        self.assertEqual(r, [{"name": "requests", "latest_version": "2.0"}])
    def test_check_outdated_empty(self):
        result = mock.MagicMock(returncode=0, stdout="", stderr="")
        with mock.patch("subprocess.run", return_value=result):
            self.assertEqual(self.u.check_outdated(), [])
    def test_check_outdated_fail(self):
        result = mock.MagicMock(returncode=1, stdout="", stderr="err")
        with mock.patch("subprocess.run", return_value=result):
            self.assertEqual(self.u.check_outdated(), [])
    def test_check_outdated_exception(self):
        with mock.patch("subprocess.run", side_effect=Exception("boom")), \
             mock.patch.object(du, "logger") as lg:
            self.assertEqual(self.u.check_outdated(), [])
        lg.warning.assert_called()
    def test_summary(self):
        with mock.patch.object(self.u, "check_outdated", return_value=[{"name": "a"}, {"name": "b"}]):
            r = self.u.summary()
        self.assertEqual(r, {"total_outdated": 2, "packages": ["a", "b"]})
    def test_summary_empty(self):
        with mock.patch.object(self.u, "check_outdated", return_value=[]):
            r = self.u.summary()
        self.assertEqual(r, {"total_outdated": 0, "packages": []})
    def test_singleton(self):
        du._updater = None
        a = du.get_dependency_updater(); b = du.get_dependency_updater()
        self.assertIs(a, b)
        du._updater = None

if __name__ == "__main__":
    unittest.main()
