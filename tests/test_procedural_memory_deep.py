"""Deep tests for orbit/orbit/core/procedural_memory.py (Loop 49/2)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import procedural_memory as pm


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.file = str(self.d / "proc.json")
        self.m = pm.ProceduralMemory(storage_file=self.file)

    def tearDown(self):
        mock.patch.stopall()


class LoadSaveTests(Base):
    def test_load_missing(self):
        self.assertEqual(self.m.procedures, {})

    def test_load_existing(self):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"proc_0001": {"name": "x"}}, f)
        m2 = pm.ProceduralMemory(storage_file=self.file)
        self.assertIn("proc_0001", m2.procedures)

    def test_load_corrupt(self):
        Path(self.file).write_text("{bad", encoding="utf-8")
        with mock.patch.object(pm.logger, "error") as err:
            m2 = pm.ProceduralMemory(storage_file=self.file)
        err.assert_called_once()
        self.assertEqual(m2.procedures, {})

    def test_save(self):
        self.m.store_procedure("Test", ["step1", "step2"])
        data = json.loads(Path(self.file).read_text(encoding="utf-8"))
        self.assertEqual(len(data), 1)

    def test_save_failure_logs(self):
        with mock.patch.object(pm.os, "replace", side_effect=OSError("disk")), \
                mock.patch.object(pm.logger, "error") as err:
            self.m.store_procedure("X", ["s"])
        err.assert_called_once()


class IdTests(Base):
    def test_first_id(self):
        self.assertEqual(self.m._next_id(), "proc_0001")

    def test_increment(self):
        self.m.procedures = {"proc_0003": {}, "proc_0001": {}}
        self.assertEqual(self.m._next_id(), "proc_0004")

    def test_malformed_ids_ignored(self):
        self.m.procedures = {"bad": {}, "proc_x": {}, "proc_0002": {}}
        self.assertEqual(self.m._next_id(), "proc_0003")


class StoreTests(Base):
    def test_store_defaults(self):
        pid = self.m.store_procedure("Deploy app", ["build", "ship"])
        self.assertEqual(pid, "proc_0001")
        p = self.m.get_procedure(pid)
        self.assertEqual(p["category"], "general")
        self.assertEqual(p["tags"], [])
        self.assertEqual(p["metadata"], {})
        self.assertEqual(p["usage_count"], 0)
        self.assertEqual(p["success_rate"], 1.0)

    def test_store_all_fields(self):
        pid = self.m.store_procedure("N", ["s"], category="ops", tags=["t"], metadata={"k": 1})
        p = self.m.get_procedure(pid)
        self.assertEqual(p["category"], "ops")
        self.assertEqual(p["tags"], ["t"])
        self.assertEqual(p["metadata"], {"k": 1})

    def test_get_missing(self):
        self.assertIsNone(self.m.get_procedure("nope"))

    def test_get_returns_copy(self):
        pid = self.m.store_procedure("N", ["s"])
        p = self.m.get_procedure(pid)
        p["name"] = "mutated"
        self.assertEqual(self.m.get_procedure(pid)["name"], "N")


class SearchTests(Base):
    def setUp(self):
        super().setUp()
        self.a = self.m.store_procedure("Backup database", ["dump sql", "compress"], category="ops", tags=["db"])
        self.b = self.m.store_procedure("Deploy web", ["build assets", "rsync"], category="ops", tags=["web"])
        self.c = self.m.store_procedure("Write report", ["collect data"], category="docs", tags=["db"])

    def test_search_name(self):
        r = self.m.search_procedures("backup")
        self.assertEqual([p["id"] for p in r], [self.a])

    def test_search_steps(self):
        r = self.m.search_procedures("rsync")
        self.assertEqual([p["id"] for p in r], [self.b])

    def test_search_case_insensitive(self):
        self.assertEqual(len(self.m.search_procedures("DEPLOY")), 1)

    def test_search_category_filter(self):
        r = self.m.search_procedures("d", category="docs")
        self.assertEqual([p["id"] for p in r], [self.c])

    def test_search_tags_filter(self):
        r = self.m.search_procedures("d", tags=["db"])
        self.assertEqual({p["id"] for p in r}, {self.a, self.c})

    def test_search_sorted_by_usage(self):
        self.m.record_usage(self.c, True)
        self.m.record_usage(self.c, True)
        r = self.m.search_procedures("d")
        self.assertEqual(r[0]["id"], self.c)

    def test_search_no_hits(self):
        self.assertEqual(self.m.search_procedures("zzz"), [])


class MutateTests(Base):
    def test_update(self):
        pid = self.m.store_procedure("Old", ["a"])
        self.assertTrue(self.m.update_procedure(pid, steps=["b"], name="New", tags=["t"]))
        p = self.m.get_procedure(pid)
        self.assertEqual(p["steps"], ["b"])
        self.assertEqual(p["name"], "New")
        self.assertEqual(p["tags"], ["t"])

    def test_update_missing(self):
        self.assertFalse(self.m.update_procedure("nope", name="x"))

    def test_update_none_fields_keep_old(self):
        pid = self.m.store_procedure("Keep", ["a"])
        self.m.update_procedure(pid)
        self.assertEqual(self.m.get_procedure(pid)["name"], "Keep")

    def test_delete(self):
        pid = self.m.store_procedure("Temp", ["a"])
        self.assertTrue(self.m.delete_procedure(pid))
        self.assertIsNone(self.m.get_procedure(pid))

    def test_delete_missing(self):
        self.assertFalse(self.m.delete_procedure("nope"))

    def test_record_usage_success_rate(self):
        pid = self.m.store_procedure("X", ["a"])
        self.m.record_usage(pid, True)
        self.assertEqual(self.m.get_procedure(pid)["usage_count"], 1)
        self.assertEqual(self.m.get_procedure(pid)["success_rate"], 1.0)
        self.m.record_usage(pid, False)
        p = self.m.get_procedure(pid)
        self.assertEqual(p["usage_count"], 2)
        self.assertAlmostEqual(p["success_rate"], 0.5)

    def test_record_usage_missing(self):
        self.m.record_usage("nope", True)


class StatsTests(Base):
    def test_empty(self):
        self.assertEqual(self.m.get_statistics(), {"total": 0, "categories": {}, "top_used": []})

    def test_stats(self):
        a = self.m.store_procedure("A", ["s"], category="ops")
        self.m.store_procedure("B", ["s"], category="docs")
        self.m.record_usage(a, True)
        st = self.m.get_statistics()
        self.assertEqual(st["total"], 2)
        self.assertEqual(st["categories"], {"ops": 1, "docs": 1})
        self.assertEqual(st["top_used"][0], {"name": "A", "uses": 1})

    def test_by_category(self):
        self.m.store_procedure("A", ["s"], category="ops")
        self.m.store_procedure("B", ["s"], category="docs")
        self.assertEqual(len(self.m.get_by_category("ops")), 1)

    def test_by_tag(self):
        self.m.store_procedure("A", ["s"], tags=["x"])
        self.assertEqual(len(self.m.get_by_tag("x")), 1)
        self.assertEqual(self.m.get_by_tag("y"), [])


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.inst = pm.ProceduralMemory(storage_file=str(self.d / "m.json"))
        self.patch = mock.patch.object(pm, "_procedural_memory", self.inst)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_wrappers(self):
        pid = pm.store_procedure("W", ["s"])
        self.assertEqual(pm.get_procedure(pid)["name"], "W")
        self.assertEqual(pm.search_procedures("w")[0]["id"], pid)
        pm.record_usage(pid, True)
        self.assertEqual(pm.get_statistics()["total"], 1)

    def test_get_singleton(self):
        with mock.patch.object(pm, "_procedural_memory", None), \
                mock.patch.object(pm.ProceduralMemory, "__init__", lambda self, storage_file=None: setattr(self, "procedures", {})):
            a = pm.get_procedural_memory()
            b = pm.get_procedural_memory()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
