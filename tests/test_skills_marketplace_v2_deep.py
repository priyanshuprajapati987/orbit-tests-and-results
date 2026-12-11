"""Deep tests for orbit/orbit/core/skills_marketplace_v2.py (Loop 76/3)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import skills_marketplace_v2 as smv2
from orbit.orbit.core.skills_marketplace_v2 import MarketplaceSkill


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = str(self.dir / "marketplace.json")
        self.mp = smv2.SkillsMarketplace(self.storage)


class DataclassTests(unittest.TestCase):
    def test_defaults(self):
        s = MarketplaceSkill()
        self.assertTrue(s.id)
        self.assertEqual(s.author, "community")
        self.assertEqual(s.version, "1.0.0")
        self.assertEqual(s.category, "general")
        self.assertEqual(s.source_hub, "local")
        self.assertFalse(s.featured)
        self.assertFalse(s.verified)


class SeedTests(Base):
    def test_seeds_five_featured(self):
        self.assertEqual(len(self.mp._skills), 5)
        self.assertEqual(sum(1 for s in self.mp._skills.values() if s.featured), 5)
        self.assertTrue(Path(self.storage).exists())

    def test_seed_is_skipped_when_featured_present(self):
        before = dict(self.mp._skills)
        self.mp._seed_featured()
        self.assertEqual(set(before), set(self.mp._skills))

    def test_seed_skips_existing_name(self):
        existing = MarketplaceSkill(name="web-research", description="mine")
        data = {
            "skills": [smv2.asdict(existing)],
            "installed": {},
            "hubs": [{"name": "local", "url": "local", "type": "local"}],
        }
        Path(self.storage).write_text(json.dumps(data), encoding="utf-8")
        mp = smv2.SkillsMarketplace(self.storage)
        matches = [s for s in mp._skills.values() if s.name == "web-research"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].description, "mine")
        self.assertEqual(len(mp._skills), 5)


class LoadSaveTests(Base):
    def test_load_restores_state(self):
        skill = MarketplaceSkill(name="custom", description="d")
        data = {
            "skills": [smv2.asdict(skill)],
            "installed": {skill.id: "2026-01-01T00:00:00"},
            "hubs": [{"name": "local", "url": "local", "type": "local"},
                     {"name": "hub2", "url": "http://h2", "type": "community"}],
        }
        Path(self.storage).write_text(json.dumps(data), encoding="utf-8")
        mp = smv2.SkillsMarketplace(self.storage)
        self.assertIn(skill.id, mp._skills)
        self.assertEqual(mp._installed, {skill.id: "2026-01-01T00:00:00"})
        self.assertEqual(len(mp._hubs), 2)

    def test_load_invalid_json_logs(self):
        Path(self.storage).write_text("not-json", encoding="utf-8")
        with mock.patch.object(smv2.logger, "error") as err:
            mp = smv2.SkillsMarketplace(self.storage)
        err.assert_called_once()
        self.assertEqual(len(mp._skills), 5)  # seeded anyway

    def test_load_bad_skill_entry_skipped(self):
        data = {"skills": [{"id": "good", "name": "good"}], "installed": {}, "hubs": []}
        Path(self.storage).write_text(json.dumps(data), encoding="utf-8")
        real_init = smv2.MarketplaceSkill.__init__

        def fake_init(self, *args, **kwargs):
            if kwargs.get("id") == "good":
                raise TypeError("bad entry")
            real_init(self, *args, **kwargs)

        with mock.patch.object(smv2.MarketplaceSkill, "__init__", fake_init):
            mp = smv2.SkillsMarketplace(self.storage)
        self.assertNotIn("good", {s.id for s in mp._skills.values()})

    def test_save_failure_logs(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(smv2.logger, "error") as err:
            self.mp._save()
        err.assert_called_once()

    def test_default_storage_uses_data_dir(self):
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(smv2, "data_dir", return_value=tmp):
            mp = smv2.SkillsMarketplace()
        self.assertEqual(Path(mp.storage_file), tmp / "skills_marketplace.json")


class PublishInstallTests(Base):
    def test_publish(self):
        sid = self.mp.publish("my-skill", "desc", {"steps": ["a"]}, tags=["x"], category="test")
        self.assertIn(sid, self.mp._skills)
        skill = self.mp._skills[sid]
        self.assertEqual(skill.tags, ["x"])
        self.assertEqual(skill.category, "test")
        self.assertEqual(skill.checksum, smv2.hashlib.sha256(
            json.dumps({"steps": ["a"]}, sort_keys=True).encode()).hexdigest()[:16])

    def test_publish_defaults(self):
        sid = self.mp.publish("my-skill", "desc", {})
        skill = self.mp._skills[sid]
        self.assertEqual(skill.tags, [])
        self.assertEqual(skill.author, "user")
        self.assertEqual(skill.source_hub, "local")

    def test_install_success(self):
        sid = self.mp.publish("s", "d", {"a": 1})
        data = self.mp.install(sid)
        self.assertEqual(data, {"a": 1})
        self.assertEqual(self.mp._skills[sid].install_count, 1)
        self.assertIn(sid, self.mp._installed)

    def test_install_missing(self):
        self.assertIsNone(self.mp.install("nope"))

    def test_uninstall(self):
        sid = self.mp.publish("s", "d", {})
        self.mp.install(sid)
        self.assertTrue(self.mp.uninstall(sid))
        self.assertFalse(self.mp.uninstall(sid))


class RateTests(Base):
    def test_invalid_rating(self):
        sid = self.mp.publish("s", "d", {})
        self.assertFalse(self.mp.rate(sid, 0.5))
        self.assertFalse(self.mp.rate(sid, 5.5))

    def test_missing_skill(self):
        self.assertFalse(self.mp.rate("nope", 4.0))

    def test_rate_updates_weighted_average(self):
        sid = self.mp.publish("s", "d", {})
        skill = self.mp._skills[sid]
        skill.rating = 4.0
        skill.rating_count = 1
        self.assertTrue(self.mp.rate(sid, 5.0))
        self.assertEqual(skill.rating_count, 2)
        self.assertEqual(skill.rating, 4.5)


class SearchTests(Base):
    def test_search_all(self):
        results = self.mp.search()
        self.assertEqual(len(results), 5)
        self.assertTrue(results[0]["featured"])

    def test_search_featured_only(self):
        sid = self.mp.publish("plain", "plain skill", {})
        results = self.mp.search(featured_only=True)
        self.assertNotIn(sid, [r["id"] for r in results])

    def test_search_category(self):
        results = self.mp.search(category="research")
        self.assertTrue(all(r["category"] == "research" for r in results))

    def test_search_query_match(self):
        results = self.mp.search("email")
        self.assertTrue(any(r["name"] == "email-drafter" for r in results))

    def test_search_query_no_match(self):
        self.assertEqual(self.mp.search("zzzznothing"), [])

    def test_search_limit(self):
        self.assertEqual(len(self.mp.search(limit=2)), 2)

    def test_get(self):
        sid = self.mp.publish("s", "d", {})
        self.assertEqual(self.mp.get(sid)["name"], "s")
        self.assertIsNone(self.mp.get("nope"))

    def test_get_by_name(self):
        self.assertIsNotNone(self.mp.get_by_name("WEB-RESEARCH"))
        self.assertIsNone(self.mp.get_by_name("nope"))

    def test_get_featured(self):
        featured = self.mp.get_featured()
        self.assertEqual(len(featured), 5)
        self.assertTrue(all(f["featured"] for f in featured))

    def test_get_installed(self):
        sid = self.mp.publish("s", "d", {})
        self.mp.install(sid)
        installed = self.mp.get_installed()
        self.assertEqual(len(installed), 1)
        self.assertIn("installed_at", installed[0])

    def test_get_installed_skips_missing_skill(self):
        self.mp._installed["ghost"] = "now"
        self.assertEqual(self.mp.get_installed(), [])


class HubStatsTests(Base):
    def test_add_hub(self):
        self.assertTrue(self.mp.add_hub("community", "http://hub"))
        self.assertFalse(self.mp.add_hub("community again", "http://hub"))
        self.assertEqual(len(self.mp.get_hubs()), 2)

    def test_stats(self):
        sid = self.mp.publish("s", "d", {}, category="research")
        self.mp.install(sid)
        stats = self.mp.get_stats()
        self.assertEqual(stats["total_skills"], 6)
        self.assertEqual(stats["installed_count"], 1)
        self.assertEqual(stats["featured_count"], 5)
        self.assertEqual(stats["verified_count"], 5)
        self.assertEqual(stats["categories"]["research"], 2)
        self.assertEqual(stats["hubs"], 1)
        self.assertGreater(stats["avg_rating"], 0)

    def test_stats_empty_ratings(self):
        mp = smv2.SkillsMarketplace(str(Path(tempfile.mkdtemp()) / "empty.json"))
        for skill in mp._skills.values():
            skill.rating = 0.0
        self.assertEqual(mp.get_stats()["avg_rating"], 0)


class ModuleHelpersTests(unittest.TestCase):
    def test_get_marketplace_singleton(self):
        with mock.patch.object(smv2, "_marketplace", None), \
                mock.patch.object(smv2.SkillsMarketplace, "__init__", return_value=None):
            first = smv2.get_marketplace()
            self.assertIs(first, smv2.get_marketplace())

    def test_module_level_helpers(self):
        fake = mock.MagicMock()
        fake.publish.return_value = "sid"
        fake.install.return_value = {"a": 1}
        fake.search.return_value = [{"id": "x"}]
        with mock.patch.object(smv2, "get_marketplace", return_value=fake):
            self.assertEqual(smv2.publish_skill("n", "d", {}), "sid")
            self.assertEqual(smv2.install_skill("sid"), {"a": 1})
            self.assertEqual(smv2.search_skills("q", limit=3), [{"id": "x"}])
        fake.search.assert_called_once_with("q", limit=3)
