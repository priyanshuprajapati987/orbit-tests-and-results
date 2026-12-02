"""Deep tests for orbit/orbit/tools/github_bp.py (Loop 51/2)."""
import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.tools import github_bp as gb


class Base(unittest.TestCase):
    def setUp(self):
        self.tool = mock.MagicMock()
        self.p = mock.patch.object(gb, "_tool", self.tool)
        self.p.start()
        self.app = Flask(__name__)
        self.app.register_blueprint(gb.github_bp)
        self.client = self.app.test_client()

    def tearDown(self):
        self.p.stop()


class JsonApiTests(Base):
    def test_wraps_name(self):
        @gb.json_api
        def sample():
            return "x"

        self.assertEqual(sample.__name__, "sample")

    def test_error_returns_500(self):
        self.tool.get_status.side_effect = RuntimeError("boom")
        r = self.client.get("/api/github/status")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"], "boom")


class RepoTests(Base):
    def test_status(self):
        self.tool.get_status.return_value = {"ok": True}
        self.assertEqual(self.client.get("/api/github/status").get_json(), {"ok": True})

    def test_list_repos(self):
        self.client.get("/api/github/repos?sort=stars&limit=5")
        self.tool.list_repos.assert_called_once_with(sort="stars", limit=5)

    def test_list_repos_defaults(self):
        self.client.get("/api/github/repos")
        self.tool.list_repos.assert_called_once_with(sort="updated", limit=20)

    def test_get_repo_path_segments(self):
        self.client.get("/api/github/repos/owner/name")
        self.tool.get_repo.assert_called_once_with("owner/name")

    def test_create_repo(self):
        self.client.post("/api/github/repos/create", json={
            "name": "n", "description": "d", "private": True,
        })
        self.tool.create_repo.assert_called_once_with("n", description="d", private=True)

    def test_create_repo_defaults(self):
        self.client.post("/api/github/repos/create", json={})
        self.tool.create_repo.assert_called_once_with("", description="", private=False)

    def test_fork(self):
        self.client.post("/api/github/repos/fork", json={"full_name": "a/b"})
        self.tool.fork_repo.assert_called_once_with("a/b")

    def test_delete(self):
        self.client.post("/api/github/repos/a/b/delete")
        self.tool.delete_repo.assert_called_once_with("a/b")

    def test_search(self):
        self.client.get("/api/github/repos/search?q=x&limit=3")
        self.tool.search_repos.assert_called_once_with("x", limit=3)


class IssueTests(Base):
    def test_list_issues(self):
        self.client.get("/api/github/issues/a/b?state=closed&limit=7")
        self.tool.list_issues.assert_called_once_with("a/b", state="closed", limit=7)

    def test_create_issue(self):
        self.client.post("/api/github/issues/a/b/create", json={
            "title": "T", "body": "B", "labels": ["l"], "assignees": ["u"],
        })
        self.tool.create_issue.assert_called_once_with(
            "a/b", title="T", body="B", labels=["l"], assignees=["u"]
        )

    def test_create_issue_defaults(self):
        self.client.post("/api/github/issues/a/b/create", json={})
        self.tool.create_issue.assert_called_once_with(
            "a/b", title="", body="", labels=None, assignees=None
        )

    def test_close(self):
        self.client.post("/api/github/issues/a/b/3/close")
        self.tool.close_issue.assert_called_once_with("a/b", 3)

    def test_reopen(self):
        self.client.post("/api/github/issues/a/b/3/reopen")
        self.tool.reopen_issue.assert_called_once_with("a/b", 3)

    def test_label(self):
        self.client.post("/api/github/issues/a/b/3/label", json={"labels": ["bug"]})
        self.tool.add_label.assert_called_once_with("a/b", 3, ["bug"])

    def test_comment(self):
        self.client.post("/api/github/issues/a/b/3/comment", json={"body": "hi"})
        self.tool.comment_issue.assert_called_once_with("a/b", 3, "hi")


class PRTests(Base):
    def test_list(self):
        self.client.get("/api/github/prs/a/b?state=all&limit=4")
        self.tool.list_prs.assert_called_once_with("a/b", state="all", limit=4)

    def test_create(self):
        self.client.post("/api/github/prs/a/b/create", json={
            "title": "T", "body": "B", "head": "feat", "base": "dev",
        })
        self.tool.create_pr.assert_called_once_with(
            "a/b", title="T", body="B", head="feat", base="dev"
        )

    def test_create_defaults(self):
        self.client.post("/api/github/prs/a/b/create", json={})
        self.tool.create_pr.assert_called_once_with(
            "a/b", title="", body="", head="", base="main"
        )

    def test_merge(self):
        self.client.post("/api/github/prs/a/b/5/merge", json={"commit_message": "m"})
        self.tool.merge_pr.assert_called_once_with("a/b", 5, "m")

    def test_review(self):
        self.client.post("/api/github/prs/a/b/5/review", json={"event": "APPROVE", "body": "lgtm"})
        self.tool.review_pr.assert_called_once_with("a/b", 5, "APPROVE", "lgtm")

    def test_review_defaults(self):
        self.client.post("/api/github/prs/a/b/5/review", json={})
        self.tool.review_pr.assert_called_once_with("a/b", 5, "COMMENT", "")

    def test_files(self):
        self.client.get("/api/github/prs/a/b/5/files")
        self.tool.get_pr_files.assert_called_once_with("a/b", 5)


class BranchCommitTests(Base):
    def test_list_branches(self):
        self.client.get("/api/github/branches/a/b")
        self.tool.list_branches.assert_called_once_with("a/b")

    def test_create_branch(self):
        self.client.post("/api/github/branches/a/b/create", json={"name": "x", "from": "dev"})
        self.tool.create_branch.assert_called_once_with("a/b", "x", "dev")

    def test_create_branch_defaults(self):
        self.client.post("/api/github/branches/a/b/create", json={})
        self.tool.create_branch.assert_called_once_with("a/b", "", "main")

    def test_delete_branch(self):
        self.client.post("/api/github/branches/a/b/delete", json={"name": "x"})
        self.tool.delete_branch.assert_called_once_with("a/b", "x")

    def test_list_commits(self):
        self.client.get("/api/github/commits/a/b?sha=dev&limit=3")
        self.tool.list_commits.assert_called_once_with("a/b", sha="dev", limit=3)


class UserSearchTests(Base):
    def test_user_with_username(self):
        self.client.get("/api/github/user?username=octo")
        self.tool.get_user_info.assert_called_once_with("octo")

    def test_user_without_username(self):
        self.client.get("/api/github/user")
        self.tool.get_user_info.assert_called_once_with(None)

    def test_starred(self):
        self.client.get("/api/github/user/starred?limit=2")
        self.tool.list_starred.assert_called_once_with(limit=2)

    def test_search_code(self):
        self.client.get("/api/github/search/code?q=foo&limit=6")
        self.tool.search_code.assert_called_once_with("foo", limit=6)

    def test_search_issues(self):
        self.client.get("/api/github/search/issues?q=bar")
        self.tool.search_issues.assert_called_once_with("bar", limit=10)


class ActionTests(Base):
    def test_list_workflows(self):
        self.client.get("/api/github/actions/a/b")
        self.tool.list_workflows.assert_called_once_with("a/b")

    def test_trigger(self):
        self.client.post("/api/github/actions/a/b/trigger", json={"workflow_id": "12", "ref": "dev"})
        self.tool.trigger_workflow.assert_called_once_with("a/b", 12, "dev")

    def test_runs_with_id(self):
        self.client.get("/api/github/actions/a/b/runs?workflow_id=9&limit=2")
        self.tool.list_workflow_runs.assert_called_once_with("a/b", 9, limit=2)

    def test_runs_without_id(self):
        self.client.get("/api/github/actions/a/b/runs")
        self.tool.list_workflow_runs.assert_called_once_with("a/b", None, limit=10)


class GitTests(Base):
    def test_status(self):
        self.client.get("/api/github/git/status")
        self.tool.git_status.assert_called_once()

    def test_log(self):
        self.client.get("/api/github/git/log?limit=4")
        self.tool.git_log.assert_called_once_with(4)

    def test_diff(self):
        self.client.get("/api/github/git/diff")
        self.tool.git_diff.assert_called_once()

    def test_pull(self):
        self.client.post("/api/github/git/pull")
        self.tool.git_pull.assert_called_once()

    def test_push(self):
        self.client.post("/api/github/git/push", json={"branch": "dev"})
        self.tool.git_push.assert_called_once_with("dev")

    def test_add(self):
        self.client.post("/api/github/git/add", json={"files": ["a.py"]})
        self.tool.git_add.assert_called_once_with(["a.py"])

    def test_commit(self):
        self.client.post("/api/github/git/commit", json={"message": "m"})
        self.tool.git_commit.assert_called_once_with("m")

    def test_natural(self):
        self.client.post("/api/github/natural", json={"text": "open prs"})
        self.tool.handle_natural.assert_called_once_with("open prs")

    def test_natural_default(self):
        self.client.post("/api/github/natural", json={})
        self.tool.handle_natural.assert_called_once_with("")


if __name__ == "__main__":
    unittest.main()
