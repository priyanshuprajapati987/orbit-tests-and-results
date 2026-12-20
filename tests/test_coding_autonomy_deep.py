"""Deep tests for guarded coding autonomy (Task 4).

Covers: path confinement, diff preview with no write, fail-closed apply,
explicit approval recording, snapshot + rollback, safe pytest argv handling,
kill-switch cancel, and store list/get/update edge cases.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from orbit.core import coding_autonomy as ca
from orbit.core.coding_autonomy import (
    CodingAutonomy,
    PendingEditStore,
    _decision_dict,
    _safe_root,
    _unified_diff,
)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Confine all path checks to tmp_path + an isolated temp sandbox."""
    monkeypatch.setattr(ca, "PROJECT_ROOT", str(tmp_path))
    temp_root = tmp_path / "tmp_root"
    temp_root.mkdir()
    monkeypatch.setattr(ca.tempfile, "gettempdir", lambda: str(temp_root))
    store = PendingEditStore(path=tmp_path / "store.json")
    return tmp_path, CodingAutonomy(store=store)


class _Decision:
    def __init__(self, allowed=True, reason="ok"):
        self.allowed = allowed
        self.reason = reason

    def to_dict(self):
        return {"allowed": self.allowed, "reason": self.reason}


# ---------- helpers ----------

def test_decision_dict_with_and_without_to_dict():
    assert _decision_dict(_Decision(False, "blocked")) == {"allowed": False, "reason": "blocked"}

    class Bare:
        allowed = True
        reason = "bare"

    assert _decision_dict(Bare())["allowed"] is True


def test_safe_root_allows_child_and_denies_system(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "PROJECT_ROOT", str(tmp_path))
    child = tmp_path / "sub"
    child.mkdir()
    assert _safe_root(str(child)) == child
    assert _safe_root(None) == tmp_path.resolve()
    # anchor / system dirs fall back to project root
    assert _safe_root(str(Path(tmp_path.anchor))).resolve() == tmp_path.resolve()
    # an existing unrelated dir is the last-resort fallback
    other = tmp_path.parent / "existing_outside_safe_root"
    other.mkdir(exist_ok=True)
    assert _safe_root(str(other)) == other
    # non-existent dir outside allowed roots -> fallback to project root
    missing = Path("Z:/nope_dir_does_not_exist_zz")
    assert _safe_root(str(missing)) == tmp_path.resolve()


def test_unified_diff_preview_contains_change_and_caps_lines():
    diff = _unified_diff("a.py", "old\n", "new\n")
    assert "-old" in diff and "+new" in diff
    huge = _unified_diff("a.py", "", "x\n" * 500)
    assert "diff lines truncated" in huge


# ---------- store ----------

def test_store_put_get_update_list_and_missing(sandbox):
    _, ctrl = sandbox
    store = ctrl.store
    assert store.get("missing")["ok"] is False
    store.put({"id": "e1", "created_at": "2026-01-01", "status": "pending", "v": 1})
    assert store.get("e1")["edit"]["v"] == 1
    assert store.update("e1", {"status": "applied"})["edit"]["status"] == "applied"
    assert store.update("nope", {})["ok"] is False
    assert store.list(limit=1)["edits"][0]["id"] == "e1"
    # malformed store file -> empty
    store.path.write_text("{bad json", encoding="utf-8")
    assert store.list()["edits"] == []


def test_store_prunes_to_200(sandbox):
    _, ctrl = sandbox
    for i in range(205):
        ctrl.store.put({"id": f"e{i:03d}", "created_at": f"2026-01-01T00:{i:02d}:00", "status": "pending"})
    edits = ctrl.store.list(limit=200)["edits"]
    assert len(edits) == 200
    assert "e000" not in {e["id"] for e in edits}


# ---------- scan / read ----------

def test_scan_repo_skips_junk_and_caps(sandbox):
    root, ctrl = sandbox
    (root / "keep.py").write_text("print(1)", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "bad.py").write_text("x", encoding="utf-8")
    res = ctrl.scan_repo(root=str(root), max_files=10)
    assert res["ok"] and res["count"] == 1
    assert res["files"][0]["rel"] == "keep.py"
    assert ctrl.scan_repo(root=str(root / "missing"))["ok"] is False


def test_scan_repo_catches_errors(sandbox, monkeypatch):
    _, ctrl = sandbox
    monkeypatch.setattr(ca.Path, "rglob", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert ctrl.scan_repo()["ok"] is False


def test_read_file_confined_and_errors(sandbox, tmp_path):
    root, ctrl = sandbox
    good = root / "f.txt"
    good.write_text("hello", encoding="utf-8")
    assert ctrl.read_file(str(good))["content"] == "hello"
    assert ctrl.read_file("")["ok"] is False
    assert ctrl.read_file(str(root / "nope.txt"))["ok"] is False
    # outside allowed roots -> denied
    outsider = tmp_path.parent / "outside_read.txt"
    assert ctrl.read_file(str(outsider))["ok"] is False


# ---------- propose (no side effects) ----------

def test_propose_preview_has_no_side_effects(sandbox):
    root, ctrl = sandbox
    target = root / "code.py"
    target.write_text("before\n", encoding="utf-8")
    res = ctrl.propose_edit(str(target), "after\n", old_text="before\n", note="test")
    assert res["ok"] and res["edit"]["status"] == "pending"
    assert "-before" in res["edit"]["diff"] and "+after" in res["edit"]["diff"]
    assert "new_text" not in res["edit"] and "old_text" not in res["edit"]
    assert target.read_text(encoding="utf-8") == "before\n"  # no write


def test_propose_validation_and_path_escape(sandbox, tmp_path):
    root, ctrl = sandbox
    assert ctrl.propose_edit("", "x")["ok"] is False
    assert ctrl.propose_edit(str(root / "f.txt"), None)["ok"] is False
    assert ctrl.propose_edit(str(tmp_path.parent / "evil.py"), "x")["ok"] is False
    missing = root / "missing.py"
    assert ctrl.propose_edit(str(missing), "x", old_text="nope")["ok"] is False
    # new file allowed when no old_text
    assert ctrl.propose_edit(str(missing), "x")["ok"] is True


def test_propose_blocked_on_symlink_escape(sandbox, tmp_path, monkeypatch):
    root, ctrl = sandbox
    # real file outside allowed roots
    outside = tmp_path.parent / "symlink_target_outside.py"
    outside.write_text("secret\n", encoding="utf-8")
    # symlink inside allowed root -> points outside
    link = root / "escape_link.py"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation not supported in this environment")
    res = ctrl.propose_edit(str(link), "replaced\n", old_text="secret\n")
    assert res["ok"] is False
    assert "outside allowed roots" in res.get("error", "")


def test_propose_catches_unexpected_error(sandbox, monkeypatch):
    _, ctrl = sandbox
    monkeypatch.setattr(ca, "_unified_diff", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert ctrl.propose_edit("f.py", "x")["ok"] is False


# ---------- apply (fail-closed, snapshot, rollback) ----------

def test_apply_overwrite_and_rollback(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "app.py"
    target.write_text("v1", encoding="utf-8")
    # avoid touching the real global rollback manager in this unit test
    snap = {"point_id": "snap-123"}
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: _FakeRB(snap))
    edit = ctrl.propose_edit(str(target), "v2")["edit"]
    applied = ctrl.apply_edit(edit["id"])
    assert applied["ok"] and target.read_text(encoding="utf-8") == "v2"
    assert applied["snapshot"] == snap

    class _RR:
        success = True
        detail = "restored"

    rb = _FakeRB(snap, restore=_RR())
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: rb)
    rolled = ctrl.rollback_edit(edit["id"])
    assert rolled["ok"] and rb.restored == ["snap-123"]
    assert ctrl.store.get(edit["id"])["edit"]["status"] == "rolled_back"
    assert ctrl.apply_edit(edit["id"])["ok"] is True  # reopened after rollback
    assert ctrl.rollback_edit("missing")["ok"] is False


class _FakeRB:
    def __init__(self, snap, restore=None):
        self._snap = snap
        self._restore = restore
        self.restored = []

    def snapshot_file(self, path, label=""):
        outer = self._snap

        class P:
            def to_dict(self):
                return dict(outer)

        return P()

    def restore_file(self, point_id):
        self.restored.append(point_id)
        return self._restore


def test_apply_replace_once_and_stale_text(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "x.py"
    target.write_text("one\ntwo\n", encoding="utf-8")
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: _FakeRB({"point_id": "s"}))
    eid = ctrl.propose_edit(str(target), "ONE", old_text="one")["edit"]["id"]
    assert ctrl.apply_edit(eid)["ok"] and target.read_text(encoding="utf-8") == "ONE\ntwo\n"
    # stale old_text at apply time (file changed after proposal) -> failure recorded
    eid2 = ctrl.propose_edit(str(target), "X", old_text="two")["edit"]["id"]
    target.write_text("ONE\nchanged\n", encoding="utf-8")
    res = ctrl.apply_edit(eid2)
    assert res["ok"] is False and target.read_text(encoding="utf-8") == "ONE\nchanged\n"
    assert ctrl.store.get(eid2)["edit"]["status"] == "failed"


def test_apply_fail_closed_on_blocked_and_denied(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "blocked.py"
    target.write_text("x", encoding="utf-8")
    eid = ctrl.propose_edit(str(target), "y")["edit"]["id"]
    # path outside roots at apply time -> blocked, no write
    ctrl.store.update(eid, {"path": str(Path(ctrl.store.path.anchor) / "evil.py")})
    assert ctrl.apply_edit(eid)["ok"] is False
    assert target.read_text(encoding="utf-8") == "x"
    # policy deny (not approved) -> blocked
    ctrl.store.update(eid, {"path": str(target)})
    monkeypatch.setattr(ca, "check_tool", lambda *a, **k: _Decision(False, "strict_mode_requires_approval"))
    denied = ctrl.apply_edit(eid)
    assert denied["ok"] is False and "policy blocked" in denied["error"]
    assert target.read_text(encoding="utf-8") == "x"


def test_apply_blocked_on_symlink_escape(sandbox, tmp_path, monkeypatch):
    root, ctrl = sandbox
    target = root / "real.py"
    target.write_text("x", encoding="utf-8")
    eid = ctrl.propose_edit(str(target), "y")["edit"]["id"]
    # symlink inside allowed root pointing outside allowed roots
    outside = tmp_path.parent / "symlink_apply_target.py"
    outside.write_text("secret\n", encoding="utf-8")
    link = root / "escape_link.py"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation not supported in this environment")
    ctrl.store.update(eid, {"path": str(link)})
    res = ctrl.apply_edit(eid)
    assert res["ok"] is False
    assert target.read_text(encoding="utf-8") == "x"


def test_apply_explicit_approval_records_path(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "approved.py"
    target.write_text("a", encoding="utf-8")
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: _FakeRB({"point_id": "s"}))
    approved = []
    monkeypatch.setattr(ca, "approve_path", lambda p: approved.append(p) or True)
    eid = ctrl.propose_edit(str(target), "b")["edit"]["id"]
    assert ctrl.apply_edit(eid, approved=True)["ok"]
    assert approved == [str(target.resolve())]


def test_apply_snapshot_failure_aborts(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "s.py"
    target.write_text("1", encoding="utf-8")
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: _raise_snapshot())
    eid = ctrl.propose_edit(str(target), "2")["edit"]["id"]
    res = ctrl.apply_edit(eid)
    assert res["ok"] is False and "snapshot failed" in res["error"]
    assert target.read_text(encoding="utf-8") == "1"


def _raise_snapshot():
    class RB:
        def snapshot_file(self, *a, **k):
            raise RuntimeError("disk full")

    return RB()


def test_rollback_missing_snapshot_and_catches_error(sandbox, monkeypatch):
    root, ctrl = sandbox
    empty = ctrl.propose_edit(str(root / "new.py"), "x")["edit"]["id"]
    assert ctrl.rollback_edit(empty)["ok"] is False
    ctrl.store.update(empty, {"snapshot": {"point_id": "s"}})

    def boom(*a, **k):
        raise RuntimeError("rb down")

    monkeypatch.setattr(ca, "get_rollback_manager", boom)
    assert ctrl.rollback_edit(empty)["ok"] is False


def test_apply_catches_unexpected_error_and_restores(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "u.py"
    target.write_text("old", encoding="utf-8")
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: _FakeRB({"point_id": "s"}, restore=object()))
    eid = ctrl.propose_edit(str(target), "new", old_text="old")["edit"]["id"]
    # patch only the apply-time content read; keep store I/O intact
    real_read = ca.Path.read_text

    def boom(self, *a, **k):
        if str(self) == str(target.resolve()):
            raise RuntimeError("read boom")
        return real_read(self, *a, **k)

    monkeypatch.setattr(ca.Path, "read_text", boom)
    res = ctrl.apply_edit(eid)
    assert res["ok"] is False
    assert ctrl.store.get(eid)["edit"]["status"] == "failed"


# ---------- tests runner ----------

def test_run_tests_sanitizes_args_and_handles_timeout(sandbox, monkeypatch):
    _, ctrl = sandbox
    assert ctrl.run_tests(pytest_args=["-c", "evil.ini"])["ok"] is False
    assert ctrl.run_tests(pytest_args=["-q; rm -rf /"])["ok"] is False
    assert ctrl.run_tests(pytest_args=[123])["ok"] is False

    def timeout(*a, **k):
        raise subprocess.TimeoutExpired(cmd="pytest", timeout=1)

    monkeypatch.setattr(ca.subprocess, "run", timeout)
    res = ctrl.run_tests(timeout=1)
    assert res["ok"] is False and res["exit_code"] == 124


def test_run_tests_respects_kill_switch(sandbox, monkeypatch):
    _, ctrl = sandbox
    monkeypatch.setattr("orbit.core.kill_switch.get_kill_switch", lambda: _KS(True))
    res = ctrl.run_tests()
    assert res["ok"] is False and "cancelled" in res["error"]


class _KS:
    def __init__(self, active):
        self._active = active

    def is_active(self):
        return self._active


def test_run_tests_mocked_success_and_failure(sandbox, monkeypatch):
    root, ctrl = sandbox

    class Proc:
        def __init__(self, code):
            self.returncode = code
            self.stdout = "line1\nline2\n"
            self.stderr = "warn"

    monkeypatch.setattr(ca.subprocess, "run", lambda *a, **k: Proc(0))
    ok = ctrl.run_tests(cwd=str(root), pytest_args=["-q"], timeout=20)
    assert ok["ok"] and ok["exit_code"] == 0
    assert ok["output_tail"] == "line1\nline2\n\nwarn"
    assert isinstance(ok["cmd"], list) and ok["cmd"][1:] == ["-m", "pytest", "-q"]

    monkeypatch.setattr(ca.subprocess, "run", lambda *a, **k: Proc(1))
    bad = ctrl.run_tests(cwd=str(root), pytest_args=["-q"], timeout=20)
    assert bad["ok"] is False and bad["exit_code"] == 1

    # generic exception branch
    monkeypatch.setattr(ca.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("run boom")))
    assert ctrl.run_tests(cwd=str(root), pytest_args=["-q"])["ok"] is False


# ---------- git / singleton ----------

def test_git_wrappers_and_singleton(sandbox, monkeypatch):
    _, ctrl = sandbox
    monkeypatch.setattr(ctrl.git, "git_status", lambda: {"ok": True, "branch": "main"})
    monkeypatch.setattr(ctrl.git, "git_diff", lambda: {"files": []})
    assert ctrl.git_status()["branch"] == "main"
    assert ctrl.git_diff()["ok"] is True

    def boom():
        raise RuntimeError("git boom")

    monkeypatch.setattr(ctrl.git, "git_status", boom)
    monkeypatch.setattr(ctrl.git, "git_diff", boom)
    assert ctrl.git_status()["ok"] is False
    assert ctrl.git_diff()["ok"] is False

    monkeypatch.setattr(ca, "_controller", None)
    a = ca.get_coding_autonomy()
    b = ca.get_coding_autonomy()
    assert a is b


# ---------- remaining defensive branches ----------

def test_scan_repo_break_nonfile_and_stat_failure(sandbox, monkeypatch):
    root, ctrl = sandbox
    (root / "a.py").write_text("a", encoding="utf-8")
    (root / "b.py").write_text("b", encoding="utf-8")
    (root / "dir.py").mkdir()  # matches pattern but is not a file
    assert ctrl.scan_repo(root=str(root), max_files=1)["count"] == 1  # break

    class Bad:
        name = "a.py"
        parts = ("a.py",)
        def is_file(self): return True
        def stat(self): raise RuntimeError("stat boom")
        def relative_to(self, base): return "a.py"
        def __str__(self): return str(root / "a.py")

    class Good:
        name = "b.py"
        parts = ("b.py",)
        def is_file(self): return True
        def stat(self): return os.stat(root / "b.py")
        def relative_to(self, base): return "b.py"
        def __str__(self): return str(root / "b.py")

    class DirLike:
        name = "dir.py"
        parts = ("dir.py",)
        def is_file(self): return False

    monkeypatch.setattr(ca.Path, "rglob", lambda self, pattern: [Bad(), DirLike(), Good()])
    res = ctrl.scan_repo(root=str(root), max_files=10)
    assert res["ok"] and res["count"] == 1  # bad skipped, dir skipped, good kept


def test_read_file_catches_unexpected_error(sandbox, monkeypatch):
    _, ctrl = sandbox
    monkeypatch.setattr(ca.Path, "resolve", lambda self, *a, **k: (_ for _ in ()).throw(RuntimeError("resolve boom")))
    assert ctrl.read_file("f.py")["ok"] is False


def test_propose_old_text_missing_and_preview_bytes(sandbox):
    root, ctrl = sandbox
    target = root / "p.py"
    target.write_text("abc", encoding="utf-8")
    res = ctrl.propose_edit(str(target), "x", old_text="zzz")
    assert res["ok"] is False and "old_text not found" in res["error"]
    ok = ctrl.propose_edit(str(target), "x", old_text="abc")
    assert ok["edit"]["preview"] == {"before_bytes": 3, "after_bytes": 1}


def test_apply_already_applied_and_catches_outer_error(sandbox, monkeypatch):
    root, ctrl = sandbox
    target = root / "z.py"
    target.write_text("z", encoding="utf-8")
    monkeypatch.setattr(ca, "get_rollback_manager", lambda: _FakeRB({"point_id": "s"}))
    eid = ctrl.propose_edit(str(target), "z2")["edit"]["id"]
    assert ctrl.apply_edit(eid)["ok"]
    assert ctrl.apply_edit(eid)["ok"] is False  # already applied branch

    monkeypatch.setattr(ctrl.store, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("store boom")))
    assert ctrl.apply_edit("x")["ok"] is False
    assert ctrl.rollback_edit("x")["ok"] is False
    monkeypatch.setattr(ctrl.store, "list", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("list boom")))
    assert ctrl.list_pending()["ok"] is False
