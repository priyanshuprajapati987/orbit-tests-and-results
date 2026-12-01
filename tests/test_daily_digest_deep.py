"""Deep tests for orbit/orbit/core/daily_digest.py (Loop 43/5)."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock
from orbit.orbit.core import daily_digest as dd

class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        dd.DATA_DIR = self.d
        self.d.mkdir(parents=True, exist_ok=True)

    def test_digest_path(self):
        dd_ = dd.DailyDigest()
        p = dd_._digest_path()
        self.assertTrue(str(p).endswith(".json"))

    def test_load_digest_missing(self):
        dd_ = dd.DailyDigest()
        self.assertIsNone(dd_._load_digest(__import__("datetime").date.today()))

    def test_load_digest_corrupt(self):
        dd_ = dd.DailyDigest()
        p = dd_._digest_path()
        p.write_text("{bad", encoding="utf-8")
        self.assertIsNone(dd_._load_digest(__import__("datetime").date.today()))

    def test_save_digest(self):
        dd_ = dd.DailyDigest()
        dd_._save_digest({"date": "2026-01-01"})
        p = dd_._digest_path()
        self.assertTrue(p.exists())

    def test_save_digest_failure(self):
        dd_ = dd.DailyDigest()
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("boom")):
            r = dd_._save_digest({"date": "2026-01-01"})
        self.assertFalse(r)

    def test_gather_agent_activity(self):
        dd_ = dd.DailyDigest()
        with mock.patch("orbit.orbit.core.memory_store.get_shared_memory", side_effect=ImportError("no")):
            r = dd_._gather_agent_activity()
        self.assertEqual(r, {"total_actions": 0, "agents_used": []})

    def test_gather_agent_activity_success(self):
        dd_ = dd.DailyDigest()
        mem = mock.MagicMock()
        mem.get_stats.return_value = {"total_memories": 5, "by_agent": {"a": 1, "b": 2}}
        with mock.patch("orbit.orbit.core.memory_store.get_shared_memory", return_value=mem):
            r = dd_._gather_agent_activity()
        self.assertEqual(r["total_actions"], 5)
        self.assertEqual(r["agents_used"], ["a", "b"])

    def test_gather_goal_progress(self):
        dd_ = dd.DailyDigest()
        with mock.patch("orbit.orbit.core.goal_tracker.get_goal_tracker", side_effect=ImportError("no")):
            self.assertEqual(dd_._gather_goal_progress(), [])

    def test_gather_goal_progress_success(self):
        dd_ = dd.DailyDigest()
        tr = mock.MagicMock()
        tr.get_all.return_value = [{"title": "g1", "progress": 30}, {"title": "g2", "progress": 80}]
        with mock.patch("orbit.orbit.core.goal_tracker.get_goal_tracker", return_value=tr):
            r = dd_._gather_goal_progress()
        self.assertEqual(r, [{"title": "g1", "progress": 30}, {"title": "g2", "progress": 80}])

    def test_gather_tech_scout(self):
        dd_ = dd.DailyDigest()
        with mock.patch("orbit.orbit.core.tech_scout.get_scout", side_effect=ImportError("no")):
            self.assertEqual(dd_._gather_tech_scout(), [])
    def test_gather_tech_scout_success(self):
        dd_ = dd.DailyDigest()
        sc = mock.MagicMock()
        sc.get_latest.return_value = ["f1", "f2", "f3", "f4", "f5", "f6"]
        with mock.patch("orbit.orbit.core.tech_scout.get_scout", return_value=sc):
            r = dd_._gather_tech_scout()
        self.assertEqual(len(r), 5)
    def test_gather_tech_scout_non_list(self):
        dd_ = dd.DailyDigest()
        sc = mock.MagicMock()
        sc.get_latest.return_value = "notalist"
        with mock.patch("orbit.orbit.core.tech_scout.get_scout", return_value=sc):
            r = dd_._gather_tech_scout()
        self.assertEqual(r, [])

    def test_gather_lessons(self):
        dd_ = dd.DailyDigest()
        with mock.patch("orbit.orbit.core.knowledge_base.get_knowledge_base", side_effect=ImportError("no")):
            self.assertEqual(dd_._gather_lessons(), [])
    def test_gather_lessons_success(self):
        dd_ = dd.DailyDigest()
        kb = mock.MagicMock()
        kb.get_all.return_value = [{"title": "t1"}, {"title": "t2"}]
        with mock.patch("orbit.orbit.core.knowledge_base.get_knowledge_base", return_value=kb):
            r = dd_._gather_lessons()
        self.assertEqual(r, ["t1", "t2"])

    def test_generate_digest(self):
        dd_ = dd.DailyDigest()
        with mock.patch.object(dd_, "_gather_agent_activity", return_value={"total_actions": 0, "agents_used": []}), \
             mock.patch.object(dd_, "_gather_goal_progress", return_value=[{"title": "g", "progress": 30}]), \
             mock.patch.object(dd_, "_gather_tech_scout", return_value=[]), \
             mock.patch.object(dd_, "_gather_lessons", return_value=[]):
            r = dd_.generate_digest()
        self.assertEqual(r["tomorrows_suggestions"], ["Focus on: g (only 30% done)"])
        self.assertEqual(r["agent_activity"], {"total_actions": 0, "agents_used": []})

    def test_generate_digest_no_suggestions(self):
        dd_ = dd.DailyDigest()
        with mock.patch.object(dd_, "_gather_agent_activity", return_value={"total_actions": 0, "agents_used": []}), \
             mock.patch.object(dd_, "_gather_goal_progress", return_value=[{"title": "g", "progress": 80}]), \
             mock.patch.object(dd_, "_gather_tech_scout", return_value=[]), \
             mock.patch.object(dd_, "_gather_lessons", return_value=[]):
            r = dd_.generate_digest()
        self.assertEqual(r["tomorrows_suggestions"], ["All goals on track — keep pushing!"])

    def test_get_today_digest_existing(self):
        dd_ = dd.DailyDigest()
        existing = {"date": "2026-01-01"}
        with mock.patch.object(dd_, "_load_digest", return_value=existing):
            r = dd_.get_today_digest()
        self.assertEqual(r, existing)

    def test_get_today_digest_generate(self):
        dd_ = dd.DailyDigest()
        with mock.patch.object(dd_, "_load_digest", return_value=None), \
             mock.patch.object(dd_, "generate_digest", return_value={"date": "x"}):
            r = dd_.get_today_digest()
        self.assertEqual(r, {"date": "x"})

    def test_get_history(self):
        dd_ = dd.DailyDigest()
        p1 = self.d / "a.json"
        p2 = self.d / "b.json"
        p1.write_text(json.dumps({"a": 1}), encoding="utf-8")
        p2.write_text("{bad", encoding="utf-8")
        files = sorted(self.d.glob("*.json"), reverse=True)
        r = dd_.get_history(limit=10)
        self.assertEqual(len(r), 1)

    def test_singleton(self):
        dd._instance = None
        a = dd.get_daily_digest(); b = dd.get_daily_digest()
        self.assertIs(a, b)
        dd._instance = None

if __name__ == "__main__":
    unittest.main()
