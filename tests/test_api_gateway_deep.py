"""Deep tests for orbit/orbit/core/api_gateway.py (Loop 68)."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from orbit.orbit.core import api_gateway as ag


def _make_gateway():
    tmp = Path(tempfile.mkdtemp())
    return ag.APIGateway(storage_file=str(tmp / "gw.json")), tmp


class APIEndpointTests(unittest.TestCase):
    def test_init_defaults(self):
        ep = ag.APIEndpoint(path="/x", method="get", handler=lambda d: d)
        self.assertEqual(ep.method, "GET")
        self.assertEqual(ep.call_count, 0)
        self.assertIsNone(ep.last_called)
        self.assertEqual(ep.avg_response_time, 0)


class InitAndStorageTests(unittest.TestCase):
    def test_creates_storage_dir(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "nested" / "gw.json"
        gw = ag.APIGateway(storage_file=str(target))
        self.assertTrue(target.parent.exists())
        self.assertEqual(gw.endpoints, {})
        self.assertEqual(gw.api_keys, {})

    def test_loads_existing_keys(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "gw.json"
        target.write_text(json.dumps({"api_keys": {"abc": {"active": True}}}), encoding="utf-8")
        gw = ag.APIGateway(storage_file=str(target))
        self.assertIn("abc", gw.api_keys)

    def test_load_corrupt_file_logs(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "gw.json"
        target.write_text("not-json", encoding="utf-8")
        with mock.patch.object(ag.logger, "error") as err:
            gw = ag.APIGateway(storage_file=str(target))
        err.assert_called_once()
        self.assertEqual(gw.api_keys, {})

    def test_save_error_logs(self):
        gw, _ = _make_gateway()
        with mock.patch("builtins.open", side_effect=OSError("disk")):
            with mock.patch.object(ag.logger, "error") as err:
                gw._save_data()
        err.assert_called_once()


class RegisterEndpointTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()

    def test_valid_rate_limit(self):
        self.assertTrue(self.gw.register_endpoint("/a", "post", lambda d: d, rate_limit="10"))
        self.assertEqual(self.gw.endpoints["POST:/a"].rate_limit, 10)

    def test_invalid_rate_limit_string(self):
        self.gw.register_endpoint("/a", "get", lambda d: d, rate_limit="abc")
        self.assertIsNone(self.gw.endpoints["GET:/a"].rate_limit)

    def test_non_positive_rate_limit(self):
        self.gw.register_endpoint("/a", "get", lambda d: d, rate_limit=0)
        self.assertIsNone(self.gw.endpoints["GET:/a"].rate_limit)

    def test_none_rate_limit(self):
        self.gw.register_endpoint("/a", "get", lambda d: d)
        self.assertIsNone(self.gw.endpoints["GET:/a"].rate_limit)


class MiddlewareTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()

    def test_middleware_transforms(self):
        self.gw.add_middleware(lambda r: {**r, "seen": True})
        out = self.gw._apply_middleware({"a": 1})
        self.assertTrue(out["seen"])

    def test_middleware_blocks(self):
        self.gw.add_middleware(lambda r: None)
        self.assertIsNone(self.gw._apply_middleware({"a": 1}))

    def test_middleware_exception_logged(self):
        def bad(_r):
            raise RuntimeError("boom")

        self.gw.add_middleware(bad)
        with mock.patch.object(ag.logger, "error") as err:
            out = self.gw._apply_middleware({"a": 1})
        err.assert_called_once()
        self.assertEqual(out, {"a": 1})


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()

    def test_unknown_key(self):
        self.assertFalse(self.gw._check_auth("missing"))

    def test_inactive_key(self):
        self.gw.api_keys["k"] = {"active": False}
        self.assertFalse(self.gw._check_auth("k"))

    def test_expired_key(self):
        past = (datetime.now() - timedelta(days=1)).isoformat()
        self.gw.api_keys["k"] = {"active": True, "expires_at": past}
        self.assertFalse(self.gw._check_auth("k"))

    def test_invalid_expiry(self):
        self.gw.api_keys["k"] = {"active": True, "expires_at": "not-a-date"}
        self.assertFalse(self.gw._check_auth("k"))

    def test_valid_key(self):
        future = (datetime.now() + timedelta(days=1)).isoformat()
        self.gw.api_keys["k"] = {"active": True, "expires_at": future}
        self.assertTrue(self.gw._check_auth("k"))

    def test_valid_key_without_expiry(self):
        self.gw.api_keys["k"] = {}
        self.assertTrue(self.gw._check_auth("k"))


class HandleRequestTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()

    def test_not_found(self):
        result = self.gw.handle_request("GET", "/missing")
        self.assertEqual(result["status_code"], 404)

    def test_middleware_blocked(self):
        self.gw.register_endpoint("/a", "get", lambda d: d)
        self.gw.add_middleware(lambda r: None)
        result = self.gw.handle_request("GET", "/a")
        self.assertEqual(result["status_code"], 403)

    def test_unauthorized(self):
        self.gw.register_endpoint("/a", "get", lambda d: d, auth_required=True)
        result = self.gw.handle_request("GET", "/a")
        self.assertEqual(result["status_code"], 401)

    def test_authorized(self):
        self.gw.register_endpoint("/a", "get", lambda d: d, auth_required=True)
        self.gw.api_keys["key"] = {"active": True}
        result = self.gw.handle_request("GET", "/a", headers={"X-API-Key": "key"})
        self.assertEqual(result["status_code"], 200)

    def test_success(self):
        self.gw.register_endpoint("/echo", "post", lambda d: {"echo": d})
        result = self.gw.handle_request("POST", "/echo", data={"a": 1}, client_ip="1.2.3.4")
        self.assertEqual(result["status_code"], 200)
        self.assertEqual(result["data"], {"echo": {"a": 1}})
        self.assertEqual(self.gw.endpoints["POST:/echo"].call_count, 1)

    def test_avg_response_time_updated(self):
        self.gw.register_endpoint("/echo", "post", lambda d: d)
        self.gw.handle_request("POST", "/echo")
        ep = self.gw.endpoints["POST:/echo"]
        ep.avg_response_time = 10
        ep.call_count = 1
        self.gw.handle_request("POST", "/echo")
        self.assertEqual(ep.call_count, 2)
        self.assertGreater(ep.avg_response_time, 0)

    def test_handler_exception_returns_500(self):
        def boom(_d):
            raise RuntimeError("bad")

        self.gw.register_endpoint("/boom", "get", boom)
        with mock.patch.object(ag.logger, "exception"):
            result = self.gw.handle_request("GET", "/boom")
        self.assertEqual(result["status_code"], 500)
        self.assertEqual(self.gw.request_log[-1]["status_code"], 500)

    def test_request_log_trim(self):
        self.gw.request_log = [{}] * 1000
        self.gw._log_request("GET:/x", {}, {"status_code": 200}, 5)
        self.assertEqual(len(self.gw.request_log), 1000)


class ApiKeyTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()

    def test_generate_and_revoke(self):
        key = self.gw.generate_api_key("svc", permissions=["read"])
        self.assertIn(key, self.gw.api_keys)
        self.assertTrue(self.gw.api_keys[key]["active"])
        self.assertTrue(self.gw.revoke_api_key(key))
        self.assertFalse(self.gw.api_keys[key]["active"])

    def test_revoke_missing(self):
        self.assertFalse(self.gw.revoke_api_key("missing"))

    def test_generated_key_persisted(self):
        self.gw.generate_api_key("svc")
        data = json.loads(Path(self.gw.storage_file).read_text(encoding="utf-8"))
        self.assertEqual(len(data["api_keys"]), 1)


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()

    def test_endpoint_stats_filters(self):
        self.gw.register_endpoint("/a", "get", lambda d: d)
        self.gw.register_endpoint("/b", "post", lambda d: d)
        self.assertEqual(len(self.gw.get_endpoint_stats()), 2)
        self.assertEqual(len(self.gw.get_endpoint_stats(path="/a")), 1)
        self.assertEqual(len(self.gw.get_endpoint_stats(method="post")), 1)

    def test_request_log_limit(self):
        for i in range(5):
            self.gw._log_request("k", {}, {}, i)
        self.assertEqual(len(self.gw.get_request_log(limit=2)), 2)

    def test_statistics_empty(self):
        stats = self.gw.get_statistics()
        self.assertEqual(stats["total_endpoints"], 0)
        self.assertEqual(stats["avg_response_time"], 0)

    def test_statistics_populated(self):
        self.gw.register_endpoint("/a", "get", lambda d: d)
        self.gw.api_keys["k"] = {"active": True}
        self.gw.api_keys["off"] = {"active": False}
        stats = self.gw.get_statistics()
        self.assertEqual(stats["total_endpoints"], 1)
        self.assertEqual(stats["active_api_keys"], 1)


class ModuleFunctionTests(unittest.TestCase):
    def setUp(self):
        self.gw, _ = _make_gateway()
        self._orig = ag._api_gateway
        ag._api_gateway = self.gw
        self.addCleanup(setattr, ag, "_api_gateway", self._orig)

    def test_get_api_gateway(self):
        self.assertIs(ag.get_api_gateway(), self.gw)

    def test_module_register_and_handle(self):
        self.assertTrue(ag.register_endpoint("/x", "get", lambda d: {"ok": True}))
        result = ag.handle_request("GET", "/x")
        self.assertEqual(result["data"], {"ok": True})

    def test_module_generate_and_stats(self):
        self.assertTrue(ag.generate_api_key("svc"))
        self.assertEqual(ag.get_statistics()["total_api_keys"], 1)

    def test_lazy_get_api_gateway(self):
        sentinel = object()
        self.addCleanup(setattr, ag, "_api_gateway", self._orig)
        ag._api_gateway = None
        with mock.patch.object(ag, "APIGateway", return_value=sentinel) as ctor:
            self.assertIs(ag.get_api_gateway(), sentinel)
            self.assertIs(ag.get_api_gateway(), sentinel)
        ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
