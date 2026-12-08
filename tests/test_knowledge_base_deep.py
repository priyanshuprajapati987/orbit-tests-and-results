"""Deep tests for orbit/orbit/core/knowledge_base.py (Loop 71)."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def kbm(tmp_path, monkeypatch):
    import orbit.orbit.core.knowledge_base as kb

    monkeypatch.setattr(kb, "DATA_DIR", tmp_path / "knowledge")
    monkeypatch.setattr(kb, "_kb", None)
    return kb


def _kb(kbm, tmp_path):
    return kbm.KnowledgeBase(storage_path=tmp_path / "kb.json")


class TestPersistence:
    def test_default_path_uses_data_dir(self, kbm, tmp_path):
        path = kbm.DATA_DIR / "knowledge_base.json"
        kb = kbm.KnowledgeBase()
        assert kb._storage_path == path

    def test_load_missing(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        assert kb.get_all() == []

    def test_load_valid(self, kbm, tmp_path):
        path = tmp_path / "kb.json"
        path.write_text(
            json.dumps({"cards": [{"id": "abc", "title": "T", "content": "C", "category": "coding"}]}),
            encoding="utf-8",
        )
        kb = kbm.KnowledgeBase(storage_path=path)
        assert len(kb.get_all()) == 1

    def test_load_corrupt_json(self, kbm, tmp_path):
        path = tmp_path / "kb.json"
        path.write_text("{not json", encoding="utf-8")
        kb = kbm.KnowledgeBase(storage_path=path)
        assert kb.get_all() == []

    def test_load_wrong_shape(self, kbm, tmp_path):
        path = tmp_path / "kb.json"
        path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
        kb = kbm.KnowledgeBase(storage_path=path)
        assert kb.get_all() == []

    def test_save_failure_is_swallowed(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        # Replace path with the directory itself so os.replace raises.
        kb._storage_path = tmp_path
        kb.add("Title", "Content")
        assert kb.get_all()  # in-memory state still updated


class TestAddAndGet:
    def test_add_new(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        card_id = kb.add("Rust", "ownership and borrow checker", category="coding", confidence=0.9, tags=["lang"])
        assert len(card_id) == 12
        card = kb.get(card_id)
        assert card["title"] == "Rust"
        assert card["category"] == "coding"
        assert card["confidence"] == 0.9
        assert card["tags"] == ["lang"]

    def test_add_coerces_invalid_confidence(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        for bad in (None, "abc"):
            cid = kb.add(f"T-{bad}", "C", confidence=bad)
            assert kb.get(cid)["confidence"] == 0.5
        nan_id = kb.add("nan", "C", confidence=float("nan"))
        assert kb.get(nan_id)["confidence"] == 0.5

    def test_add_clamps_confidence(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        high = kb.add("High", "C", confidence=5)
        low = kb.add("Low", "C", confidence=-2)
        assert kb.get(high)["confidence"] == 1.0
        assert kb.get(low)["confidence"] == 0.0

    def test_add_updates_existing(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        cid = kb.add("Title", "Old", category="coding", tags=["a"])
        same = kb.add("title", "New", category="ai", confidence=0.8, tags=["b"])
        assert same == cid
        card = kb.get(cid)
        assert card["content"] == "New"
        assert card["category"] == "ai"
        assert card["tags"] == ["b"]

    def test_add_update_no_tags_keeps_old(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        cid = kb.add("Title", "Old", tags=["keep"])
        kb.add("Title", "New")
        assert kb.get(cid)["tags"] == ["keep"]

    def test_unknown_category_falls_back(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        cid = kb.add("Title", "C", category="not-a-category")
        assert kb.get(cid)["category"] == "general"

    def test_enum_category_passthrough(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        cid = kb.add("Title", "C", category=kbm.KnowledgeCategory.RESEARCH)
        assert kb.get(cid)["category"] == "research"

    def test_get_missing(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        assert kb.get("nope") is None

    def test_get_increments_access(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        cid = kb.add("Title", "C")
        first = kb.get(cid)
        second = kb.get(cid)
        assert second["access_count"] == first["access_count"] + 1

    def test_make_id_stable(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        assert kb._make_id("  Title ") == kb._make_id("title")


class TestSearch:
    def _seed(self, kb):
        kb.add("Rust Ownership", "borrow checker memory safety", category="coding", confidence=1.0)
        kb.add("Python Async", "event loop and coroutines", category="coding", confidence=0.5)
        kb.add("Travel Plans", "visit japan in spring", category="personal", confidence=0.5)
        return kb

    def test_empty_query(self, kbm, tmp_path):
        kb = self._seed(_kb(kbm, tmp_path))
        assert kb.search("") == []
        assert kb.search("   ") == []

    def test_title_substring(self, kbm, tmp_path):
        kb = self._seed(_kb(kbm, tmp_path))
        results = kb.search("rust")
        assert results
        assert results[0]["title"] == "Rust Ownership"

    def test_content_token_match(self, kbm, tmp_path):
        kb = self._seed(_kb(kbm, tmp_path))
        results = kb.search("checker")
        assert results
        assert results[0]["title"] == "Rust Ownership"

    def test_category_filter(self, kbm, tmp_path):
        kb = self._seed(_kb(kbm, tmp_path))
        coding = kb.search("the", category=kbm.KnowledgeCategory.CODING)
        personal = kb.search("the", category=kbm.KnowledgeCategory.PERSONAL)
        assert all(c["category"] == "coding" for c in coding)
        assert all(c["category"] == "personal" for c in personal)

    def test_no_match(self, kbm, tmp_path):
        kb = self._seed(_kb(kbm, tmp_path))
        assert kb.search("zzzzz") == []

    def test_limit(self, kbm, tmp_path):
        kb = self._seed(_kb(kbm, tmp_path))
        results = kb.search("and", limit=1)
        assert len(results) == 1

    def test_missing_confidence_uses_default(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        kb._cards["manual"] = {"id": "manual", "title": "Manual Entry", "content": "hello"}
        results = kb.search("manual")
        assert results[0]["id"] == "manual"
        assert results[0]["confidence"] == 0.5


class TestViews:
    def test_get_all_and_dict_defaults(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        kb._cards["manual"] = {"id": "manual", "title": "T", "content": "C"}
        cards = kb.get_all()
        card = cards[0]
        assert card["category"] == "general"
        assert card["confidence"] == 0.5
        assert card["tags"] == []
        assert card["access_count"] == 0
        assert card["created_at"] == 0
        assert card["updated_at"] == 0

    def test_stats(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        kb.add("A", "x", category="coding")
        kb.add("B", "y", category="ai")
        stats = kb.get_stats()
        assert stats["total_cards"] == 2
        assert set(stats["categories"]) == {"coding", "ai"}

    def test_stats_empty(self, kbm, tmp_path):
        kb = _kb(kbm, tmp_path)
        assert kb.get_stats()["total_cards"] == 0


class TestSingleton:
    def test_singleton(self, kbm, tmp_path, monkeypatch):
        monkeypatch.setattr(kbm, "DATA_DIR", tmp_path / "kbdata")
        first = kbm.get_knowledge_base()
        second = kbm.get_knowledge_base()
        assert first is second
        assert isinstance(first, kbm.KnowledgeBase)
