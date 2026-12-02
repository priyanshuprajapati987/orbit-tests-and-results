"""Deep tests for orbit/orbit/core/multi_tier_memory_bp.py (Loop 59/5)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import multi_tier_memory_bp as mbp


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(mbp.multi_tier_memory_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(mbp, "get_multi_tier_memory")
        self.mem = p.start().return_value
        self.addCleanup(p.stop)


class StatsTiersTests(Base):
    def test_stats(self):
        self.mem.stats.return_value = {"count": 3}
        r = self.client.get("/api/multi-tier-memory/stats")
        self.assertEqual(r.get_json(), {"count": 3})

    def test_tiers(self):
        self.mem.get_tier_names.return_value = ["short", "long"]
        r = self.client.get("/api/multi-tier-memory/tiers")
        self.assertEqual(r.get_json(), ["short", "long"])


class StoreTests(Base):
    def test_key_required(self):
        r = self.client.post("/api/multi-tier-memory/store", json={"value": "v"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "key required"})

    def test_store_defaults(self):
        self.mem.store.return_value = "short"
        r = self.client.post("/api/multi-tier-memory/store", json={"key": "k", "value": "v"})
        self.assertEqual(r.get_json(), {"status": "ok", "key": "k", "tier": "short"})
        self.mem.store.assert_called_once_with(
            "k", "v", tier=None, importance=0.5, source="user", metadata={},
        )

    def test_store_all_options(self):
        self.mem.store.return_value = "long"
        r = self.client.post("/api/multi-tier-memory/store", json={
            "key": "k", "value": "v", "tier": "long", "importance": 0.9,
            "source": "system", "metadata": {"a": 1},
        })
        self.assertEqual(r.status_code, 200)
        self.mem.store.assert_called_once_with(
            "k", "v", tier="long", importance=0.9, source="system", metadata={"a": 1},
        )

    def test_store_bad_body(self):
        self.mem.store.return_value = "short"
        r = self.client.post("/api/multi-tier-memory/store", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "key required"})


class RetrieveTests(Base):
    def test_key_required(self):
        r = self.client.get("/api/multi-tier-memory/retrieve")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "key required"})

    def test_not_found_404(self):
        self.mem.retrieve.return_value = (None, None)
        r = self.client.get("/api/multi-tier-memory/retrieve?key=k")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"found": False, "tier": None})

    def test_found_truncates_value(self):
        self.mem.retrieve.return_value = ("x" * 2000, "short")
        r = self.client.get("/api/multi-tier-memory/retrieve?key=k")
        body = r.get_json()
        self.assertTrue(body["found"])
        self.assertEqual(len(body["value"]), 1000)
        self.assertEqual(body["tier"], "short")

    def test_cascade_default_true(self):
        self.mem.retrieve.return_value = ("v", "long")
        r = self.client.get("/api/multi-tier-memory/retrieve?key=k")
        self.assertEqual(r.status_code, 200)
        self.mem.retrieve.assert_called_once_with("k", cascade=True)

    def test_cascade_false(self):
        self.mem.retrieve.return_value = ("v", "long")
        r = self.client.get("/api/multi-tier-memory/retrieve?key=k&cascade=FALSE")
        self.assertEqual(r.status_code, 200)
        self.mem.retrieve.assert_called_once_with("k", cascade=False)


class SearchTests(Base):
    def test_q_required(self):
        r = self.client.get("/api/multi-tier-memory/search")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "q parameter required"})

    def test_default_limit(self):
        self.mem.search.return_value = ["a"]
        r = self.client.get("/api/multi-tier-memory/search?q=x")
        self.assertEqual(r.get_json(), {"results": ["a"], "count": 1})
        self.mem.search.assert_called_once_with("x", limit=10)

    def test_custom_limit(self):
        self.mem.search.return_value = []
        r = self.client.get("/api/multi-tier-memory/search?q=x&limit=3")
        self.assertEqual(r.status_code, 200)
        self.mem.search.assert_called_once_with("x", limit=3)


class PromoteDemoteTests(Base):
    def test_promote_key_required(self):
        r = self.client.post("/api/multi-tier-memory/promote", json={})
        self.assertEqual(r.status_code, 400)

    def test_promote_ok(self):
        self.mem.promote.return_value = True
        r = self.client.post("/api/multi-tier-memory/promote", json={"key": "k"})
        self.assertEqual(r.get_json(), {"status": "ok", "promoted": True})

    def test_promote_not_found(self):
        self.mem.promote.return_value = False
        r = self.client.post("/api/multi-tier-memory/promote", json={"key": "k"})
        self.assertEqual(r.get_json(), {"status": "not_found", "promoted": False})

    def test_demote_key_required(self):
        r = self.client.post("/api/multi-tier-memory/demote", json={})
        self.assertEqual(r.status_code, 400)

    def test_demote_ok(self):
        self.mem.demote.return_value = True
        r = self.client.post("/api/multi-tier-memory/demote", json={"key": "k"})
        self.assertEqual(r.get_json(), {"status": "ok", "demoted": True})

    def test_demote_not_found(self):
        self.mem.demote.return_value = False
        r = self.client.post("/api/multi-tier-memory/demote", json={"key": "k"})
        self.assertEqual(r.get_json(), {"status": "not_found", "demoted": False})


class ConsolidateResetTests(Base):
    def test_consolidate(self):
        self.mem.consolidate.return_value = {"merged": 2}
        r = self.client.post("/api/multi-tier-memory/consolidate")
        self.assertEqual(r.get_json(), {"status": "ok", "result": {"merged": 2}})

    def test_reset_all(self):
        r = self.client.post("/api/multi-tier-memory/reset", json={})
        self.assertEqual(r.get_json(), {"status": "ok", "reset_tier": None})
        self.mem.reset.assert_called_once_with(tier=None)

    def test_reset_tier(self):
        r = self.client.post("/api/multi-tier-memory/reset", json={"tier": "long"})
        self.assertEqual(r.get_json(), {"status": "ok", "reset_tier": "long"})
        self.mem.reset.assert_called_once_with(tier="long")

    def test_reset_bad_body(self):
        r = self.client.post("/api/multi-tier-memory/reset", data="junk", content_type="application/json")
        self.assertEqual(r.get_json(), {"status": "ok", "reset_tier": None})


if __name__ == "__main__":
    unittest.main()
