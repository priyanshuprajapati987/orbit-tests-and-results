"""Deep tests for orbit/orbit/core/_security_utils.py (Loop 70)."""

import os
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import _security_utils as su


class PathValidationTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path("D:\\safe_root")

    def _patch_workspace(self, workspace=None):
        patcher = mock.patch.object(su, "_get_workspace", return_value=workspace or self.workspace)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empty_path(self):
        self.assertEqual(su.validate_path(""), (False, "empty_path"))

    def test_resolve_failure(self):
        with mock.patch.object(su.os.path, "realpath", side_effect=RuntimeError("bad")):
            self.assertEqual(su.validate_path("D:\\x"), (False, "path_resolve_failed"))

    def test_blocked_system_directory(self):
        self.assertEqual(
            su.validate_path("C:\\Windows\\System32\\drivers\\x.sys"), (False, "blocked_system_directory")
        )

    def test_blocked_appdata_directory(self):
        self.assertEqual(su.validate_path("C:\\Users\\a\\AppData\\Local\\x"), (False, "blocked_system_directory"))

    def test_read_outside_workspace_allowed(self):
        self.assertEqual(su.validate_path("D:\\elsewhere\\notes.md"), (True, "read_allowed"))

    def test_mutation_inside_workspace(self):
        self._patch_workspace()
        self.assertEqual(
            su.validate_path("D:\\safe_root\\sub\\file.txt", mutate=True), (True, "inside_workspace")
        )

    def test_mutation_workspace_root_itself(self):
        self._patch_workspace()
        self.assertEqual(su.validate_path("D:\\safe_root", mutate=True), (True, "inside_workspace"))

    def test_mutation_outside_workspace(self):
        self._patch_workspace()
        self.assertEqual(su.validate_path("D:\\elsewhere\\file.txt", mutate=True), (False, "outside_workspace"))

    def test_mutation_inside_extra_workspace(self):
        self._patch_workspace()
        with mock.patch.dict(os.environ, {"ORBIT_EXTRA_WORKSPACES": " ; D:\\extra_root ; "}):
            self.assertEqual(
                su.validate_path("D:\\extra_root\\file.txt", mutate=True), (True, "inside_extra_workspace")
            )

    def test_extra_workspace_resolve_failure_continues(self):
        self._patch_workspace()
        real_path = su.Path

        class RaisingPath(real_path):
            def resolve(self):
                if str(self).startswith("BROKEN"):
                    raise RuntimeError("cannot resolve")
                return real_path(self).resolve()

        with mock.patch.object(su, "Path", RaisingPath):
            with mock.patch.dict(os.environ, {"ORBIT_EXTRA_WORKSPACES": "BROKEN;D:\\extra_root"}):
                self.assertEqual(
                    su.validate_path("D:\\extra_root\\file.txt", mutate=True), (True, "inside_extra_workspace")
                )

    def test_workspace_comparison_error_is_swallowed(self):
        class BadWorkspace:
            def __eq__(self, other):
                raise RuntimeError("bad workspace")

            def __hash__(self):
                return 1

        self._patch_workspace(BadWorkspace())
        self.assertEqual(su.validate_path("D:\\elsewhere\\f.txt", mutate=True), (False, "outside_workspace"))


class SanitizeTests(unittest.TestCase):
    def test_empty(self):
        self.assertIsNone(su.sanitize_filepath(""))

    def test_traversal_forward_slash(self):
        self.assertIsNone(su.sanitize_filepath("a/../b"))

    def test_traversal_backslash(self):
        self.assertIsNone(su.sanitize_filepath("a\\..\\b"))

    def test_clean_path_preserved(self):
        self.assertEqual(su.sanitize_filepath("dir/file.txt"), "dir/file.txt")


class WorkspaceResolverTests(unittest.TestCase):
    def test_get_workspace_delegates_to_policy_engine(self):
        import sys

        fake = mock.Mock()
        fake.get_workspace_root.return_value = Path("D:\\safe_root")
        with mock.patch.dict(sys.modules, {"orbit.orbit.core.policy_engine": fake}):
            self.assertEqual(su._get_workspace(), Path("D:\\safe_root"))


class ConfineResultPathTests(unittest.TestCase):
    def setUp(self):
        self.default = Path("D:\\safe_root\\default.json")
        self._patch_workspace()

    def _patch_workspace(self):
        patcher = mock.patch.object(su, "_get_workspace", return_value=Path("D:\\safe_root"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_default_when_missing(self):
        self.assertEqual(su.confine_result_path(None, self.default), self.default)
        self.assertEqual(su.confine_result_path("", self.default), self.default)

    def test_traversal_refused(self):
        self.assertIsNone(su.confine_result_path("../escape.json", self.default))

    def test_inside_workspace_allowed(self):
        result = su.confine_result_path("D:\\safe_root\\out.json", self.default)
        self.assertEqual(result, Path("D:\\safe_root\\out.json"))

    def test_inside_temp_allowed(self):
        with mock.patch("tempfile.gettempdir", return_value="D:\\safe_temp"):
            result = su.confine_result_path("D:\\safe_temp\\out.json", self.default)
        self.assertEqual(result, Path("D:\\safe_temp\\out.json"))

    def test_outside_workspace_and_temp_refused(self):
        with mock.patch("tempfile.gettempdir", return_value="D:\\safe_temp"):
            self.assertIsNone(su.confine_result_path("D:\\other\\out.json", self.default))

    def test_resolve_failure_refused(self):
        real_path = su.Path

        class RaisingPath(real_path):
            def resolve(self):
                raise RuntimeError("cannot resolve")

        with mock.patch.object(su, "Path", RaisingPath):
            self.assertIsNone(su.confine_result_path("D:\\safe_root\\out.json", self.default))

    def test_temp_resolve_failure_refused(self):
        real_path = su.Path

        class RaisingPath(real_path):
            def resolve(self):
                if str(self).startswith("BROKEN"):
                    raise RuntimeError("cannot resolve temp")
                return real_path(self).resolve()

        with mock.patch.object(su, "Path", RaisingPath):
            with mock.patch("tempfile.gettempdir", return_value="BROKEN"):
                self.assertIsNone(su.confine_result_path("D:\\other\\out.json", self.default))


class UrlValidationTests(unittest.TestCase):
    def test_empty_url(self):
        self.assertEqual(su.validate_url(""), (False, "empty_url"))

    def test_parse_failure(self):
        with mock.patch.object(su, "urlparse", side_effect=RuntimeError("bad url")):
            self.assertEqual(su.validate_url("http://x"), (False, "url_parse_failed"))

    def test_blocked_scheme(self):
        self.assertEqual(su.validate_url("file:///etc/passwd"), (False, "blocked_scheme_file"))
        self.assertEqual(su.validate_url("javascript:alert(1)"), (False, "blocked_scheme_javascript"))

    def test_non_http_scheme(self):
        self.assertEqual(su.validate_url("ws://example.com"), (False, "only_http_https_allowed"))

    def test_missing_hostname(self):
        self.assertEqual(su.validate_url("http://"), (False, "no_hostname"))

    def test_blocked_host(self):
        self.assertEqual(su.validate_url("http://localhost/x"), (False, "blocked_host"))
        self.assertEqual(su.validate_url("http://169.254.169.254/latest"), (False, "blocked_host"))
        self.assertEqual(su.validate_url("http://[::1]/x"), (False, "blocked_host"))

    def test_private_network_ip(self):
        self.assertEqual(su.validate_url("http://10.0.0.5/x"), (False, "private_network_ip"))
        self.assertEqual(su.validate_url("http://192.168.1.10/x"), (False, "private_network_ip"))

    def test_private_allowed_when_requested(self):
        self.assertEqual(su.validate_url("http://10.0.0.5/x", allow_private=True), (True, "url_allowed"))

    def test_internal_domains(self):
        self.assertEqual(su.validate_url("http://router.local/x"), (False, "internal_domain"))
        self.assertEqual(su.validate_url("http://metadata.internal/x"), (False, "internal_domain"))

    def test_public_url_allowed(self):
        self.assertEqual(su.validate_url("https://example.com/path"), (True, "url_allowed"))


class CommandValidationTests(unittest.TestCase):
    def test_empty_command(self):
        self.assertEqual(su.validate_command(""), (False, "empty_command"))

    def test_default_allowlist(self):
        self.assertEqual(su.validate_command("status"), (True, "command_allowed"))
        self.assertEqual(su.validate_command("  SCREENSHOT  "), (True, "command_allowed"))

    def test_default_denied(self):
        self.assertEqual(su.validate_command("rm -rf"), (False, "command_not_allowed_rm -rf"))

    def test_custom_allowlist(self):
        self.assertEqual(su.validate_command("PING", allowed_commands={"ping"}), (True, "command_allowed"))
        self.assertEqual(
            su.validate_command("shutdown", allowed_commands={"ping"}), (False, "command_not_allowed_shutdown")
        )


if __name__ == "__main__":
    unittest.main()
