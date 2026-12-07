"""Deep tests for orbit/orbit/core/firecrawl_scraper.py (Loop 68)."""

import unittest
from unittest import mock

from orbit.orbit.core import firecrawl_scraper as fc


class ValidateUrlTests(unittest.TestCase):
    def test_public_https(self):
        self.assertTrue(fc._validate_url("https://example.com/page"))

    def test_public_ip(self):
        self.assertTrue(fc._validate_url("http://8.8.8.8/"))

    def test_non_http_scheme(self):
        self.assertFalse(fc._validate_url("ftp://example.com"))

    def test_localhost_blocked(self):
        self.assertFalse(fc._validate_url("http://localhost:3002"))

    def test_loopback_blocked(self):
        self.assertFalse(fc._validate_url("http://127.0.0.1"))

    def test_private_ip_blocked(self):
        self.assertFalse(fc._validate_url("http://10.0.0.5"))

    def test_link_local_blocked(self):
        self.assertFalse(fc._validate_url("http://169.254.1.1"))

    def test_urlparse_failure_returns_false(self):
        with mock.patch.object(fc.urllib.parse, "urlparse", side_effect=RuntimeError("bad")):
            self.assertFalse(fc._validate_url("http://example.com"))


class RateLimiterTests(unittest.TestCase):
    def test_waits_when_too_fast(self):
        rl = fc.RateLimiter(delay=1.0)
        rl._last = 100.0
        with mock.patch.object(fc.time, "time", side_effect=[100.2, 100.2]):
            with mock.patch.object(fc.time, "sleep") as sleep:
                rl.wait()
        sleep.assert_called_once()

    def test_no_wait_when_elapsed(self):
        rl = fc.RateLimiter(delay=1.0)
        rl._last = 0.0
        with mock.patch.object(fc.time, "time", side_effect=[1000.0, 1001.0]):
            with mock.patch.object(fc.time, "sleep") as sleep:
                rl.wait()
        sleep.assert_not_called()


class CacheEntryTests(unittest.TestCase):
    def test_not_expired(self):
        entry = fc.CacheEntry("k", "data", ttl=100)
        self.assertFalse(entry.expired())

    def test_expired(self):
        entry = fc.CacheEntry("k", "data", ttl=-1)
        self.assertTrue(entry.expired())


class InitTests(unittest.TestCase):
    def _patch(self, **overrides):
        base = {
            "FIRECRAWL_API_KEY": "key",
            "FIRECRAWL_URL": "http://example.com/",
            "FIRECRAWL_RATE_LIMIT_DELAY": 0.5,
            "FIRECRAWL_CACHE_TTL": 60,
        }
        base.update(overrides)
        stack = mock.patch.multiple(fc, **base)
        return stack

    def test_config_values_used(self):
        with self._patch():
            s = fc.FirecrawlScraper()
        self.assertEqual(s.api_key, "key")
        self.assertEqual(s.base_url, "http://example.com")
        self.assertEqual(s.rate_limit_delay, 0.5)
        self.assertEqual(s.cache_ttl, 60)

    def test_invalid_strings_fall_back(self):
        with self._patch(FIRECRAWL_RATE_LIMIT_DELAY="abc", FIRECRAWL_CACHE_TTL="abc"):
            s = fc.FirecrawlScraper()
        self.assertEqual(s.rate_limit_delay, 1.0)
        self.assertEqual(s.cache_ttl, 3600)

    def test_out_of_range_reset(self):
        with self._patch(FIRECRAWL_RATE_LIMIT_DELAY=100, FIRECRAWL_CACHE_TTL=-5):
            s = fc.FirecrawlScraper()
        self.assertEqual(s.rate_limit_delay, 1.0)
        self.assertEqual(s.cache_ttl, 3600)

    def test_falsy_values_use_env_helpers(self):
        with self._patch(FIRECRAWL_RATE_LIMIT_DELAY="", FIRECRAWL_CACHE_TTL=""):
            with mock.patch.object(fc, "float_env", return_value=2.0) as fe:
                with mock.patch.object(fc, "int_env", return_value=120) as ie:
                    s = fc.FirecrawlScraper()
        fe.assert_called_once()
        ie.assert_called_once()
        self.assertEqual(s.rate_limit_delay, 2.0)
        self.assertEqual(s.cache_ttl, 120)


class GetAvailableTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()
        self.s.base_url = "http://example.com"

    def test_finds_health_endpoint(self):
        def fake_get(url, timeout=0):
            if url == "http://example.com/health":
                return mock.Mock(status_code=200)
            return mock.Mock(status_code=500)

        with mock.patch("httpx.get", side_effect=fake_get):
            self.assertEqual(self.s._get_available(), "http://example.com")

    def test_all_unreachable_returns_none(self):
        with mock.patch("httpx.get", side_effect=RuntimeError("down")):
            self.assertIsNone(self.s._get_available())

    def test_skips_invalid_candidate_and_uses_v0_health(self):
        self.s.base_url = "ftp://bad"

        def fake_get(url, timeout=0):
            if url.endswith("/v0/health"):
                return mock.Mock(status_code=200)
            return mock.Mock(status_code=500)

        with mock.patch("httpx.get", side_effect=fake_get):
            self.assertEqual(self.s._get_available(), "http://localhost:3002")

    def test_loopback_candidate_allowed(self):
        self.s.base_url = "http://127.0.0.1:3002"
        with mock.patch("httpx.get", return_value=mock.Mock(status_code=200)):
            self.assertEqual(self.s._get_available(), "http://127.0.0.1:3002")

    def test_duplicate_candidate_skipped(self):
        self.s.base_url = "http://localhost:3002"
        with mock.patch("httpx.get", side_effect=RuntimeError("down")):
            self.assertIsNone(self.s._get_available())

    def test_v0_health_exception_continues(self):
        def fake_get(url, timeout=0):
            if url.endswith("/v0/health"):
                raise RuntimeError("v0 down")
            return mock.Mock(status_code=500)

        with mock.patch("httpx.get", side_effect=fake_get):
            self.assertIsNone(self.s._get_available())


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()
        self.s.cache_ttl = 100

    def test_cache_key_deterministic(self):
        self.assertEqual(self.s._cache_key("p", "a", 1), self.s._cache_key("p", "a", 1))
        self.assertNotEqual(self.s._cache_key("p", "a"), self.s._cache_key("p", "b"))

    def test_cached_hit(self):
        self.s._set_cache("k", {"v": 1})
        self.assertEqual(self.s._cached("k"), {"v": 1})
        self.assertEqual(self.s._stats["cache_hits"], 1)

    def test_cached_expired_removes(self):
        self.s._cache["k"] = fc.CacheEntry("k", {}, ttl=-1)
        self.assertIsNone(self.s._cached("k"))
        self.assertNotIn("k", self.s._cache)

    def test_trim_removes_expired_and_oldest(self):
        for i in range(600):
            ttl = -10 if i < 50 else 100
            self.s._cache[f"k{i}"] = fc.CacheEntry(f"k{i}", i, ttl=ttl)
        self.s._trim_cache(max_size=500)
        self.assertEqual(len(self.s._cache), 500)

    def test_trim_shrinks_without_overflow_after_expiry(self):
        for i in range(501):
            ttl = -10 if i == 0 else 100
            self.s._cache[f"k{i}"] = fc.CacheEntry(f"k{i}", i, ttl=ttl)
        self.s._trim_cache(max_size=500)
        self.assertEqual(len(self.s._cache), 500)

    def test_trim_noop_when_small(self):
        self.s._cache["k"] = fc.CacheEntry("k", 1, ttl=100)
        self.s._trim_cache(max_size=500)
        self.assertIn("k", self.s._cache)

    def test_clear_cache(self):
        self.s._set_cache("k", 1)
        self.s.clear_cache()
        self.assertEqual(self.s._cache, {})

    def test_get_stats(self):
        stats = self.s.get_stats()
        self.assertEqual(stats["cache_size"], 0)
        self.assertIn("total_requests", stats)


class CallTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()
        self.s.base_url = "http://example.com"
        self.s.api_key = "secret"
        self.s.rate_limiter.delay = 0

    def test_success(self):
        with mock.patch("httpx.post", return_value=mock.Mock(status_code=200, json=lambda: {"ok": 1})):
            result = self.s._call("post", "/v0/scrape", json={"url": "x"})
        self.assertEqual(result, {"ok": 1})
        self.assertEqual(self.s._stats["total_requests"], 1)
        self.assertIsNotNone(self.s._stats["last_request"])

    def test_http_error(self):
        resp = mock.Mock(status_code=500, text="boom")
        with mock.patch("httpx.post", return_value=resp):
            result = self.s._call("post", "/v0/scrape")
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "HTTP 500")
        self.assertEqual(self.s._stats["errors"], 1)

    def test_exception(self):
        with mock.patch("httpx.post", side_effect=RuntimeError("nope")):
            result = self.s._call("post", "/v0/scrape")
        self.assertFalse(result["success"])
        self.assertIn("nope", result["error"])
        self.assertEqual(self.s._stats["errors"], 1)

    def test_ssrf_blocked(self):
        self.s.base_url = "http://127.0.0.1:3002"
        with mock.patch("httpx.post") as post:
            result = self.s._call("post", "/v0/scrape")
        post.assert_not_called()
        self.assertIn("SSRF blocked", result["error"])


class ScrapeTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()
        self.s.rate_limiter.delay = 0

    def test_scrape_caches_result(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True, "data": 1}) as call:
            first = self.s.scrape("http://example.com", formats=["markdown"])
            second = self.s.scrape("http://example.com", formats=["markdown"])
        self.assertEqual(first, second)
        self.assertEqual(call.call_count, 1)
        self.assertEqual(self.s._stats["scrape_count"], 1)

    def test_scrape_failure_not_cached(self):
        with mock.patch.object(self.s, "_call", return_value={"success": False}):
            self.s.scrape("http://example.com")
        self.assertEqual(self.s._stats["scrape_count"], 0)

    def test_scrape_v1(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            result = self.s.scrape_v1("http://example.com", page_options={"onlyMainContent": True})
        self.assertEqual(result, {"success": True})
        self.assertEqual(self.s._stats["scrape_count"], 1)
        self.assertIn("pageOptions", call.call_args.kwargs["json"])

    def test_scrape_v1_failure(self):
        with mock.patch.object(self.s, "_call", return_value={"success": False}):
            self.s.scrape_v1("http://example.com")
        self.assertEqual(self.s._stats["scrape_count"], 0)

    def test_scrape_v1_without_page_options(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            self.s.scrape_v1("http://example.com")
        self.assertNotIn("pageOptions", call.call_args.kwargs["json"])

    def test_scrape_v1_cached(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            first = self.s.scrape_v1("http://example.com")
            second = self.s.scrape_v1("http://example.com")
        self.assertEqual(first, second)
        self.assertEqual(call.call_count, 1)


class CrawlTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()

    def test_crawl_without_job_id(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}):
            result = self.s.crawl("http://example.com")
        self.assertTrue(result["success"])
        self.assertEqual(self.s._stats["crawl_count"], 1)

    def test_crawl_polls_job(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True, "id": "job1"}):
            with mock.patch.object(self.s, "_poll_crawl", return_value={"success": True, "pages": 1}) as poll:
                result = self.s.crawl("http://example.com", max_pages=5)
        poll.assert_called_once_with("job1", max_pages=5)
        self.assertEqual(result["pages"], 1)

    def test_crawl_failure(self):
        with mock.patch.object(self.s, "_call", return_value={"success": False}):
            self.s.crawl("http://example.com")
        self.assertEqual(self.s._stats["crawl_count"], 0)

    def test_crawl_cached(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            first = self.s.crawl("http://example.com")
            second = self.s.crawl("http://example.com")
        self.assertEqual(first, second)
        self.assertEqual(call.call_count, 1)

    def test_poll_completed_list(self):
        with mock.patch.object(self.s, "_call", return_value={"status": "completed", "data": [1, 2]}):
            with mock.patch.object(fc.time, "sleep"):
                result = self.s._poll_crawl("job", max_pages=2)
        self.assertEqual(result["pages"], 2)

    def test_poll_completed_non_list(self):
        with mock.patch.object(self.s, "_call", return_value={"status": "completed", "data": {"a": 1}}):
            with mock.patch.object(fc.time, "sleep"):
                result = self.s._poll_crawl("job", max_pages=2, max_polls=1)
        self.assertEqual(result["pages"], 1)

    def test_poll_failed(self):
        with mock.patch.object(self.s, "_call", return_value={"status": "failed"}):
            with mock.patch.object(fc.time, "sleep"):
                result = self.s._poll_crawl("job")
        self.assertFalse(result["success"])
        self.assertIn("failed", result["error"])

    def test_poll_cancelled(self):
        with mock.patch.object(self.s, "_call", return_value={"status": "cancelled"}):
            with mock.patch.object(fc.time, "sleep"):
                result = self.s._poll_crawl("job")
        self.assertFalse(result["success"])

    def test_poll_running_exhausts_polls(self):
        with mock.patch.object(self.s, "_call", return_value={"status": "running"}):
            with mock.patch.object(fc.time, "sleep"):
                result = self.s._poll_crawl("job", max_polls=2)
        self.assertTrue(result["success"])
        self.assertEqual(result["pages"], 0)


class MapExtractTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()
        self.s.rate_limiter.delay = 0

    def test_map_with_search(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True, "links": []}) as call:
            result = self.s.map_url("http://example.com", search="docs")
        self.assertTrue(result["success"])
        self.assertEqual(self.s._stats["map_count"], 1)
        self.assertEqual(call.call_args.kwargs["json"]["search"], "docs")

    def test_map_failure(self):
        with mock.patch.object(self.s, "_call", return_value={"success": False}):
            self.s.map_url("http://example.com")
        self.assertEqual(self.s._stats["map_count"], 0)

    def test_map_cached(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            first = self.s.map_url("http://example.com")
            second = self.s.map_url("http://example.com")
        self.assertEqual(first, second)
        self.assertEqual(call.call_count, 1)

    def test_extract_with_prompt(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            result = self.s.extract(["http://example.com"], prompt="summary")
        self.assertEqual(result, {"success": True})
        self.assertEqual(call.call_args.kwargs["json"]["prompt"], "summary")

    def test_extract_failure_not_cached(self):
        with mock.patch.object(self.s, "_call", return_value={"success": False}):
            self.s.extract(["http://example.com"])
        self.assertEqual(self.s.get_stats()["cache_size"], 0)

    def test_extract_cached(self):
        with mock.patch.object(self.s, "_call", return_value={"success": True}) as call:
            first = self.s.extract(["http://example.com"])
            second = self.s.extract(["http://example.com"])
        self.assertEqual(first, second)
        self.assertEqual(call.call_count, 1)


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.s = fc.FirecrawlScraper()

    def test_is_available_true(self):
        with mock.patch.object(self.s, "_get_available", return_value="http://x"):
            self.assertTrue(self.s.is_available())

    def test_is_available_false(self):
        with mock.patch.object(self.s, "_get_available", return_value=None):
            self.assertFalse(self.s.is_available())

    def test_get_status(self):
        with mock.patch.object(self.s, "_get_available", return_value="http://x"):
            status = self.s.get_status()
        self.assertTrue(status["available"])
        self.assertEqual(status["live_url"], "http://x")
        self.assertIn("has_api_key", status)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._orig = fc._instance
        fc._instance = None
        self.addCleanup(setattr, fc, "_instance", self._orig)

    def test_get_scraper_singleton(self):
        sentinel = object()
        with mock.patch.object(fc, "FirecrawlScraper", return_value=sentinel) as ctor:
            self.assertIs(fc.get_scraper(), sentinel)
            self.assertIs(fc.get_scraper(), sentinel)
        ctor.assert_called_once()


if __name__ == "__main__":
    unittest.main()
