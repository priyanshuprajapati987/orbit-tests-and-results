"""Deep tests for orbit/orbit/core/memory_upgrade.py (Loop 79/5)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import memory_upgrade as mu


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(mu, "PROFILE_DIR", self.dir)
        patcher.start()
        self.addCleanup(mock.patch.stopall)


class DataModelTests(unittest.TestCase):
    def test_profile_entry_defaults(self):
        e = mu.ProfileEntry()
        self.assertEqual(e.category, mu.MemoryCategory.PERSONAL)
        self.assertEqual(e.confidence, 0.5)
        self.assertEqual(e.update_count, 1)

    def test_categorized_defaults(self):
        m = mu.CategorizedMemory()
        self.assertEqual(m.importance, 5)
        self.assertEqual(m.agent, "user")
        self.assertEqual(m.metadata, {})

    def test_category_all(self):
        self.assertEqual(
            mu.MemoryCategory.ALL,
            ["personal", "technical", "project", "world"],
        )


class UserProfileTests(Base):
    def test_creates_profile_directory(self):
        mu.UserProfile()
        self.assertTrue(self.dir.exists())

    def test_missing_file_starts_empty(self):
        self.assertEqual(mu.UserProfile().get_all(), {})

    def test_loads_existing_entries(self):
        (self.dir / "profile.json").write_text(
            json.dumps({"name": {"key": "name", "value": "Alice"}}), encoding="utf-8"
        )
        profile = mu.UserProfile()
        self.assertEqual(profile.get("name"), "Alice")

    def test_corrupt_file_resets(self):
        (self.dir / "profile.json").write_text("{bad", encoding="utf-8")
        self.assertEqual(mu.UserProfile().get_all(), {})

    def test_update_new_entry(self):
        profile = mu.UserProfile()
        profile.update("name", "Alice", category=mu.MemoryCategory.PERSONAL, source="chat")
        entry = profile._profile["name"]
        self.assertEqual(entry.key, "name")
        self.assertEqual(entry.value, "Alice")
        self.assertEqual(entry.source, "chat")
        self.assertTrue(entry.first_seen)
        self.assertTrue(entry.last_updated)

    def test_update_existing_entry(self):
        profile = mu.UserProfile()
        profile.update("name", "Alice")
        first = profile._profile["name"].first_seen
        profile.update("name", "Bob")
        entry = profile._profile["name"]
        self.assertEqual(entry.value, "Bob")
        self.assertEqual(entry.update_count, 2)
        self.assertAlmostEqual(entry.confidence, 0.6)
        self.assertEqual(entry.first_seen, first)

    def test_confidence_capped(self):
        profile = mu.UserProfile()
        profile.update("k", 1)
        for _ in range(10):
            profile.update("k", 1)
        self.assertEqual(profile._profile["k"].confidence, 1.0)

    def test_get_missing(self):
        self.assertIsNone(mu.UserProfile().get("nope"))

    def test_get_by_category(self):
        profile = mu.UserProfile()
        profile.update("lang", "python", category=mu.MemoryCategory.TECHNICAL)
        profile.update("name", "Alice", category=mu.MemoryCategory.PERSONAL)
        self.assertEqual(profile.get_by_category(mu.MemoryCategory.TECHNICAL), {"lang": "python"})

    def test_get_summary(self):
        profile = mu.UserProfile()
        profile.update("lang", "python", category=mu.MemoryCategory.TECHNICAL)
        profile.update("name", "Alice")
        profile._profile["name"].confidence = 0.9
        summary = profile.get_summary()
        self.assertEqual(summary["total_entries"], 2)
        self.assertEqual(summary["categories"], {"technical": 1, "personal": 1})
        self.assertEqual(summary["high_confidence"], 1)

    def test_save_failure_returns_false(self):
        profile = mu.UserProfile()
        with mock.patch.object(mu, "atomic_write_text", side_effect=OSError("disk")), \
                mock.patch.object(mu.logger, "error") as err:
            self.assertFalse(profile._save())
        err.assert_called_once()

    def test_persistence_roundtrip(self):
        profile = mu.UserProfile()
        profile.update("lang", "python", category=mu.MemoryCategory.TECHNICAL)
        reloaded = mu.UserProfile()
        self.assertEqual(reloaded.get("lang"), "python")
        self.assertEqual(reloaded._profile["lang"].category, mu.MemoryCategory.TECHNICAL)


class ImportanceScorerTests(unittest.TestCase):
    def test_plain_short_content(self):
        self.assertEqual(mu.MemoryImportanceScorer.score("hi", mu.MemoryCategory.WORLD), 1)

    def test_length_score_capped_at_three(self):
        content = "x " * 1000
        self.assertEqual(mu.MemoryImportanceScorer.score(content, mu.MemoryCategory.WORLD), 4)

    def test_keywords_increase_score(self):
        score = mu.MemoryImportanceScorer.score("important project deadline goal", mu.MemoryCategory.WORLD)
        self.assertEqual(score, 5)

    def test_personal_category_bonus(self):
        content = "a" * 50
        personal = mu.MemoryImportanceScorer.score(content, mu.MemoryCategory.PERSONAL)
        world = mu.MemoryImportanceScorer.score(content, mu.MemoryCategory.WORLD)
        self.assertEqual(personal - world, 1)

    def test_secret_like_content_scores_one(self):
        for text in (
            "my password is hunter2",
            "api_key=abc",
            "Bearer abc.def",
            "sk-1234567890abcdefghij",
            "ghp_1234567890abc",
            "AKIA1234567890ABCDEF",
            "-----BEGIN RSA PRIVATE KEY-----",
        ):
            self.assertEqual(mu.MemoryImportanceScorer.score(text, mu.MemoryCategory.PERSONAL), 1)

    def test_score_clamped_to_ten(self):
        content = ("important favorite always never project deadline goal " * 5) + "x" * 300
        self.assertLessEqual(mu.MemoryImportanceScorer.score(content), 10)

    def test_should_delete_rules(self):
        self.assertFalse(mu.MemoryImportanceScorer.should_delete(8, 9999))
        self.assertTrue(mu.MemoryImportanceScorer.should_delete(5, 91))
        self.assertFalse(mu.MemoryImportanceScorer.should_delete(5, 90))
        self.assertTrue(mu.MemoryImportanceScorer.should_delete(3, 31))
        self.assertFalse(mu.MemoryImportanceScorer.should_delete(3, 30))


class CategorizedStoreTests(Base):
    def test_missing_file_starts_empty(self):
        self.assertEqual(mu.CategorizedMemoryStore().to_dict_list(), [])

    def test_loads_existing(self):
        (self.dir / "categorized_memories.json").write_text(
            json.dumps([{"content": "x", "category": "world"}]), encoding="utf-8"
        )
        store = mu.CategorizedMemoryStore()
        self.assertEqual(store.to_dict_list()[0]["content"], "x")

    def test_corrupt_file_resets(self):
        (self.dir / "categorized_memories.json").write_text("{bad", encoding="utf-8")
        self.assertEqual(mu.CategorizedMemoryStore().to_dict_list(), [])

    def test_add_computes_importance(self):
        store = mu.CategorizedMemoryStore()
        store.add("short")
        entry = store.to_dict_list()[0]
        self.assertEqual(entry["importance"], 2)
        self.assertEqual(entry["agent"], "user")
        self.assertEqual(entry["metadata"], {})

    def test_add_explicit_importance_and_metadata(self):
        store = mu.CategorizedMemoryStore()
        store.add("x", category=mu.MemoryCategory.TECHNICAL, importance=9,
                  agent="COD", metadata={"a": 1})
        entry = store.to_dict_list()[0]
        self.assertEqual(entry["importance"], 9)
        self.assertEqual(entry["category"], mu.MemoryCategory.TECHNICAL)
        self.assertEqual(entry["agent"], "COD")
        self.assertEqual(entry["metadata"], {"a": 1})

    def test_save_failure_returns_false(self):
        store = mu.CategorizedMemoryStore()
        with mock.patch.object(mu, "atomic_write_text", side_effect=OSError("disk")), \
                mock.patch.object(mu.logger, "error") as err:
            self.assertFalse(store._save())
        err.assert_called_once()

    def test_persistence_roundtrip(self):
        store = mu.CategorizedMemoryStore()
        store.add("remember this")
        reloaded = mu.CategorizedMemoryStore()
        self.assertEqual(len(reloaded.to_dict_list()), 1)

    def test_search_is_case_insensitive_and_newest_first(self):
        store = mu.CategorizedMemoryStore()
        store.add("First Python note")
        store.add("Second Python note")
        results = store.search("python")
        self.assertEqual([r["content"] for r in results],
                         ["Second Python note", "First Python note"])

    def test_search_category_filter(self):
        store = mu.CategorizedMemoryStore()
        store.add("python", category=mu.MemoryCategory.TECHNICAL)
        store.add("python", category=mu.MemoryCategory.PERSONAL)
        results = store.search("python", category=mu.MemoryCategory.TECHNICAL)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["category"], mu.MemoryCategory.TECHNICAL)

    def test_search_limit(self):
        store = mu.CategorizedMemoryStore()
        for i in range(5):
            store.add(f"python {i}")
        self.assertEqual(len(store.search("python", limit=2)), 2)

    def test_search_no_match(self):
        store = mu.CategorizedMemoryStore()
        store.add("python")
        self.assertEqual(store.search("rust"), [])

    def test_cleanup_removes_only_deletable(self):
        store = mu.CategorizedMemoryStore()
        old = (datetime.now() - timedelta(days=200)).isoformat()
        recent = datetime.now().isoformat()
        store._memories = [
            {"content": "old low", "importance": 3, "timestamp": old},
            {"content": "old high", "importance": 9, "timestamp": old},
            {"content": "new low", "importance": 3, "timestamp": recent},
            {"content": "bad ts", "importance": 3, "timestamp": "broken"},
        ]
        removed = store.cleanup()
        self.assertEqual(removed, 1)
        self.assertEqual([m["content"] for m in store.to_dict_list()],
                         ["old high", "new low", "bad ts"])

    def test_cleanup_missing_importance_defaults(self):
        store = mu.CategorizedMemoryStore()
        store._memories = [{"content": "x", "timestamp": "broken"}]
        self.assertEqual(store.cleanup(), 0)

    def test_stats(self):
        store = mu.CategorizedMemoryStore()
        store.add("a", category=mu.MemoryCategory.TECHNICAL, importance=4)
        store.add("b", category=mu.MemoryCategory.TECHNICAL, importance=6)
        store.add("c", category=mu.MemoryCategory.WORLD, importance=5)
        stats = store.stats()
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["by_category"], {"technical": 2, "world": 1})
        self.assertEqual(stats["avg_importance"], 5.0)

    def test_stats_empty(self):
        stats = mu.CategorizedMemoryStore().stats()
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["avg_importance"], 0.0)
        self.assertEqual(stats["by_category"], {})


class SingletonTests(Base):
    def test_get_profile_caches(self):
        with mock.patch.object(mu, "_profile", None):
            first = mu.get_profile()
            second = mu.get_profile()
        self.assertIs(first, second)

    def test_get_categorized_memory_caches(self):
        with mock.patch.object(mu, "_cat_store", None):
            first = mu.get_categorized_memory()
            second = mu.get_categorized_memory()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
