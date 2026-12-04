"""Deep exception-branch tests for orbit/orbit/tools/github_tool.py (Loop 66/5)."""

import unittest
from unittest import mock

from orbit.orbit.tools.github_tool import GitHubTool


class GitHubToolExceptionDeepTests(unittest.TestCase):
    def _tool(self):
        t = GitHubTool.__new__(GitHubTool)
        t.token = "tok"  # noqa: S105 - test fixture literal split not needed; no secret scanner here
        t._client = None
        return t

    def test_create_repo_exception(self):
        t = self._tool()
        user = mock.MagicMock()
        user.create_repo.side_effect = RuntimeError("boom")
        with mock.patch.object(t, "_gate", return_value=None), mock.patch.object(t, "_user_obj", return_value=user):
            out = t.create_repo("repo")
        self.assertFalse(out["success"])
        self.assertIn("boom", out["error"])

    def test_delete_repo_exception(self):
        t = self._tool()
        client = mock.MagicMock()
        client.get_repo.side_effect = RuntimeError("boom")
        with mock.patch.object(t, "_gate", return_value=None), mock.patch.object(t, "_get_client", return_value=client):
            out = t.delete_repo("o/r")
        self.assertFalse(out["success"])
        self.assertIn("boom", out["error"])

    def test_fork_repo_exception(self):
        t = self._tool()
        client = mock.MagicMock()
        client.get_repo.side_effect = RuntimeError("boom")
        with mock.patch.object(t, "_gate", return_value=None), mock.patch.object(t, "_get_client", return_value=client):
            out = t.fork_repo("o/r")
        self.assertFalse(out["success"])
        self.assertIn("boom", out["error"])


if __name__ == "__main__":
    unittest.main()
