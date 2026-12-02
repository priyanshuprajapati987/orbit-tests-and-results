"""Deep tests for orbit/orbit/core/plugin_store_bp.py (Loop 60/1)."""

import unittest
from unittest import mock

from flask import Flask

from orbit.orbit.core import plugin_store_bp as pb


class Base(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.register_blueprint(pb.plugin_store_bp)
        self.client = self.app.test_client()
        p = mock.patch.object(pb, "get_plugin_store")
        self.store = p.start().return_value
        self.addCleanup(p.stop)


class ListTests(Base):
    def test_list_all(self):
        self.store.list_plugins.return_value = [{"id": "p1"}]
        r = self.client.get("/api/plugin-store/list")
        self.assertEqual(r.get_json(), {"plugins": [{"id": "p1"}], "count": 1})
        self.store.list_plugins.assert_called_once_with(category=None)

    def test_list_by_category(self):
        self.store.list_plugins.return_value = []
        r = self.client.get("/api/plugin-store/list?category=utils")
        self.assertEqual(r.get_json(), {"plugins": [], "count": 0})
        self.store.list_plugins.assert_called_once_with(category="utils")

    def test_list_error_500(self):
        self.store.list_plugins.side_effect = RuntimeError("boom")
        r = self.client.get("/api/plugin-store/list")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})

    def test_featured(self):
        self.store.get_featured.return_value = [{"id": "p1"}]
        r = self.client.get("/api/plugin-store/featured")
        self.assertEqual(r.get_json(), {"plugins": [{"id": "p1"}], "count": 1})

    def test_featured_error_500(self):
        self.store.get_featured.side_effect = RuntimeError("boom")
        r = self.client.get("/api/plugin-store/featured")
        self.assertEqual(r.status_code, 500)

    def test_categories(self):
        self.store.get_categories.return_value = ["a", "b"]
        r = self.client.get("/api/plugin-store/categories")
        self.assertEqual(r.get_json(), {"categories": ["a", "b"]})

    def test_categories_error_500(self):
        self.store.get_categories.side_effect = RuntimeError("boom")
        r = self.client.get("/api/plugin-store/categories")
        self.assertEqual(r.status_code, 500)


class InstallTests(Base):
    def test_install_ok_logs(self):
        self.store.install_plugin.return_value = {"id": "p1", "installed": True}
        with mock.patch.object(pb.logger, "info") as info:
            r = self.client.post("/api/plugin-store/install/p1")
        self.assertEqual(r.get_json(), {"success": True, "plugin": {"id": "p1", "installed": True}})
        self.store.install_plugin.assert_called_once_with("p1")
        info.assert_called_once()

    def test_install_not_found_404(self):
        self.store.install_plugin.return_value = None
        r = self.client.post("/api/plugin-store/install/x")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Plugin not found", "plugin_id": "x"})

    def test_install_error_500(self):
        self.store.install_plugin.side_effect = RuntimeError("boom")
        r = self.client.post("/api/plugin-store/install/p1")
        self.assertEqual(r.status_code, 500)

    def test_uninstall_ok_logs(self):
        self.store.uninstall_plugin.return_value = {"id": "p1"}
        with mock.patch.object(pb.logger, "info") as info:
            r = self.client.post("/api/plugin-store/uninstall/p1")
        self.assertEqual(r.get_json(), {"success": True, "plugin": {"id": "p1"}})
        self.store.uninstall_plugin.assert_called_once_with("p1")
        info.assert_called_once()

    def test_uninstall_not_found_404(self):
        self.store.uninstall_plugin.return_value = None
        r = self.client.post("/api/plugin-store/uninstall/x")
        self.assertEqual(r.status_code, 404)

    def test_uninstall_error_500(self):
        self.store.uninstall_plugin.side_effect = RuntimeError("boom")
        r = self.client.post("/api/plugin-store/uninstall/p1")
        self.assertEqual(r.status_code, 500)


class RateTests(Base):
    def test_missing_rating_400(self):
        r = self.client.post("/api/plugin-store/rate/p1", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "rating is required"})

    def test_non_numeric_rating_400(self):
        r = self.client.post("/api/plugin-store/rate/p1", json={"rating": "abc"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "rating must be a number"})

    def test_value_error_from_store_400(self):
        self.store.rate_plugin.side_effect = ValueError("rating out of range")
        r = self.client.post("/api/plugin-store/rate/p1", json={"rating": 7, "review": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "rating out of range"})
        self.store.rate_plugin.assert_called_once_with("p1", 7.0, review="x")

    def test_plugin_missing_404(self):
        self.store.rate_plugin.return_value = None
        r = self.client.post("/api/plugin-store/rate/x", json={"rating": 4})
        self.assertEqual(r.status_code, 404)

    def test_success_logs_formatted(self):
        self.store.rate_plugin.return_value = {"id": "p1", "rating": 4.5}
        with mock.patch.object(pb.logger, "info") as info:
            r = self.client.post("/api/plugin-store/rate/p1", json={"rating": "4.5", "review": "nice"})
        self.assertEqual(r.get_json(), {"success": True, "plugin": {"id": "p1", "rating": 4.5}})
        info.assert_called_once()

    def test_bad_body_uses_empty(self):
        r = self.client.post("/api/plugin-store/rate/p1", data="junk", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "rating is required"})

    def test_unexpected_error_500(self):
        self.store.rate_plugin.side_effect = RuntimeError("boom")
        r = self.client.post("/api/plugin-store/rate/p1", json={"rating": 4})
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json(), {"error": "internal error"})


class SearchTests(Base):
    def test_empty_query_400(self):
        r = self.client.get("/api/plugin-store/search")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json(), {"error": "q parameter is required"})

    def test_whitespace_query_400(self):
        r = self.client.get("/api/plugin-store/search?q=%20%20")
        self.assertEqual(r.status_code, 400)

    def test_found(self):
        self.store.search_plugins.return_value = [{"id": "p1"}]
        r = self.client.get("/api/plugin-store/search?q=json")
        self.assertEqual(r.get_json(), {"plugins": [{"id": "p1"}], "count": 1, "query": "json"})

    def test_error_500(self):
        self.store.search_plugins.side_effect = RuntimeError("boom")
        r = self.client.get("/api/plugin-store/search?q=json")
        self.assertEqual(r.status_code, 500)


if __name__ == "__main__":
    unittest.main()
