"""Deep tests for orbit/orbit/core/llm_cache.py (Loop 80/6)."""

import asyncio
import threading
import time
import unittest
from unittest import mock

from orbit.core import llm_cache as lc
from orbit.core.llm.router import LLMRequest, LLMResponse


def make_response(content="answer", success=True):
    return LLMResponse(content=content, provider="p", model="m", latency_ms=1, success=success)


class CategoryTests(unittest.TestCase):
    def test_cacheable_categories(self):
        self.assertTrue(lc.is_cacheable("facts"))
        self.assertTrue(lc.is_cacheable("chat"))
        self.assertFalse(lc.is_cacheable("code"))
        self.assertFalse(lc.is_cacheable("reasoning"))

    def test_none_category_not_cacheable(self):
        self.assertFalse(lc.is_cacheable(None))
        self.assertFalse(lc.is_cacheable("unknown"))


class KeyTests(unittest.TestCase):
    def test_key_is_stable(self):
        cache = lc.LLMResponseCache()
        a = cache._make_key(LLMRequest(prompt="hello", model="m"))
        b = cache._make_key(LLMRequest(prompt="hello", model="m"))
        self.assertEqual(a, b)

    def test_key_cache_hit_skips_rehash(self):
        cache = lc.LLMResponseCache()
        req = LLMRequest(prompt="hello")
        first = cache._make_key(req)
        with mock.patch.object(lc.hashlib, "sha256") as sha:
            second = cache._make_key(req)
        sha.assert_not_called()
        self.assertEqual(first, second)

    def test_key_cache_not_populated_when_full(self):
        cache = lc.LLMResponseCache()
        cache._key_cache_max = 0
        cache._make_key(LLMRequest(prompt="a"))
        self.assertEqual(cache._key_cache, {})


class GetSetTests(unittest.TestCase):
    def setUp(self):
        self.cache = lc.LLMResponseCache()
        self.req = LLMRequest(prompt="my unique prompt")
        self.resp = make_response()

    def test_seed_hit(self):
        result = self.cache.get(LLMRequest(prompt="  Capital of France "))
        self.assertEqual(result.content, "Paris")
        self.assertEqual(result.provider, "seed")
        self.assertEqual(self.cache.get_stats()["seed_hits"], 1)

    def test_seed_skipped_with_history(self):
        self.assertIsNone(self.cache.get(LLMRequest(prompt="capital of france", history=[{"role": "user"}])))

    def test_seed_skipped_with_extra_context(self):
        self.assertIsNone(self.cache.get(LLMRequest(prompt="capital of france", extra_context="ctx")))

    def test_seed_skipped_for_empty_prompt(self):
        self.assertIsNone(self.cache.get(LLMRequest(prompt="")))

    def test_seed_unknown_prompt_misses(self):
        self.assertIsNone(self.cache.get(LLMRequest(prompt="something not seeded")))

    def test_miss_then_set_then_hit(self):
        self.assertIsNone(self.cache.get(self.req))
        self.cache.set(self.req, self.resp)
        self.assertIs(self.cache.get(self.req), self.resp)
        stats = self.cache.get_stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)

    def test_expired_entry_evicted(self):
        self.cache.set(self.req, self.resp)
        key = self.cache._make_key(self.req)
        self.cache._cache[key].timestamp = time.time() - 10_000
        self.assertIsNone(self.cache.get(self.req))
        self.assertNotIn(key, self.cache._cache)

    def test_miss_set_pruned(self):
        self.cache._miss_set_max = 2
        for i in range(3):
            self.cache.get(LLMRequest(prompt=f"miss {i}"))
        self.assertLessEqual(len(self.cache._miss_set), 2)

    def test_set_failure_not_cached(self):
        self.cache.set(self.req, make_response(success=False))
        self.assertEqual(self.cache.get_stats()["size"], 0)

    def test_set_evicts_oldest(self):
        cache = lc.LLMResponseCache(max_size=1)
        cache.set(LLMRequest(prompt="one"), make_response("1"))
        cache.set(LLMRequest(prompt="two"), make_response("2"))
        self.assertEqual(cache.get_stats()["size"], 1)

    def test_set_wakes_inflight_waiter(self):
        key = self.cache._make_key(self.req)
        event = threading.Event()
        self.cache._inflight[key] = (0, event, time.time())
        self.cache.set(self.req, self.resp)
        self.assertTrue(event.is_set())
        self.assertNotIn(key, self.cache._inflight)

    def test_invalidate(self):
        self.cache.set(self.req, self.resp)
        self.cache.invalidate(self.req)
        self.assertEqual(self.cache.get_stats()["size"], 0)

    def test_clear_resets_stats_and_wakes(self):
        self.cache.set(self.req, self.resp)
        self.cache.get(self.req)
        event = threading.Event()
        self.cache._inflight["k"] = (0, event, time.time())
        self.cache.clear()
        self.assertTrue(event.is_set())
        stats = self.cache.get_stats()
        self.assertEqual(stats["hits"], 0)
        self.assertEqual(stats["size"], 0)
        self.assertEqual(stats["miss_set_size"], 0)

    def test_clear_swallows_broken_event(self):
        broken = mock.Mock()
        broken.set.side_effect = RuntimeError("broken")
        self.cache._inflight["k"] = (0, broken, time.time())
        self.cache.clear()
        self.assertEqual(self.cache._inflight, {})

    def test_hit_rate_zero_when_empty(self):
        self.assertEqual(self.cache.get_stats()["hit_rate_pct"], 0)


class BeginMissTests(unittest.TestCase):
    def setUp(self):
        self.cache = lc.LLMResponseCache()
        self.req = LLMRequest(prompt="single flight prompt")

    def test_first_caller_is_owner(self):
        owner, resp = self.cache.begin_miss(self.req)
        self.assertTrue(owner)
        self.assertIsNone(resp)

    def test_waiter_receives_cached_response(self):
        owner, _ = self.cache.begin_miss(self.req)
        self.assertTrue(owner)
        result = {}

        def wait():
            result["value"] = self.cache.begin_miss(self.req, timeout=5.0)

        thread = threading.Thread(target=wait)
        thread.start()
        time.sleep(0.05)
        resp = make_response("shared")
        self.cache.set(self.req, resp)
        thread.join(timeout=5.0)
        self.assertFalse(result["value"][0])
        self.assertIs(result["value"][1], resp)

    def test_waiter_timeout_returns_none(self):
        self.cache.begin_miss(self.req)
        owner, resp = self.cache.begin_miss(self.req, timeout=0.01)
        self.assertFalse(owner)
        self.assertIsNone(resp)

    def test_stale_owner_evicted(self):
        key = self.cache._make_key(self.req)
        self.cache._inflight[key] = (0, threading.Event(), time.time() - 200)
        owner, resp = self.cache.begin_miss(self.req)
        self.assertTrue(owner)
        self.assertIsNone(resp)

    def test_waiter_wakes_without_cache_entry(self):
        key = self.cache._make_key(self.req)
        event = threading.Event()
        self.cache._inflight[key] = (0, event, time.time())
        result = {}
        thread = threading.Thread(target=lambda: result.update(v=self.cache.begin_miss(self.req, timeout=5.0)))
        thread.start()
        time.sleep(0.05)
        event.set()
        thread.join(timeout=5.0)
        self.assertEqual(result["v"], (False, None))

    def test_waiter_wakes_with_expired_entry(self):
        cache = lc.LLMResponseCache(default_ttl=0.01)
        self.cache = cache
        key = cache._make_key(self.req)
        event = threading.Event()
        cache._inflight[key] = (0, event, time.time())
        cache._cache[key] = lc.CacheEntry(response=make_response(), timestamp=time.time() - 100)
        result = {}
        thread = threading.Thread(target=lambda: result.update(v=cache.begin_miss(self.req, timeout=5.0)))
        thread.start()
        time.sleep(0.05)
        event.set()
        thread.join(timeout=5.0)
        self.assertEqual(result["v"], (False, None))


class AsyncClaimTests(unittest.TestCase):
    def setUp(self):
        self.cache = lc.LLMResponseCache()
        self.req = LLMRequest(prompt="async single flight")

    def test_owner(self):
        async def run():
            return await self.cache.aclaim_miss(self.req)

        owner, resp = asyncio.run(run())
        self.assertTrue(owner)
        self.assertIsNone(resp)

    def test_waiter_receives_response(self):
        async def run():
            owner, _ = await self.cache.aclaim_miss(self.req)
            self.assertTrue(owner)
            resp = make_response("shared")
            waiter = asyncio.create_task(self.cache.aclaim_miss(self.req, timeout=5.0))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.cache.set(self.req, resp)
            return await waiter

        is_owner, resp = asyncio.run(run())
        self.assertFalse(is_owner)
        self.assertEqual(resp.content, "shared")

    def test_waiter_timeout(self):
        async def run():
            await self.cache.aclaim_miss(self.req)
            return await self.cache.aclaim_miss(self.req, timeout=0.01)

        owner, resp = asyncio.run(run())
        self.assertFalse(owner)
        self.assertIsNone(resp)

    def test_stale_owner_evicted(self):
        async def run():
            key = self.cache._make_key(self.req)
            self.cache._inflight[key] = (0, asyncio.Event(), time.time() - 200)
            return await self.cache.aclaim_miss(self.req)

        owner, resp = asyncio.run(run())
        self.assertTrue(owner)
        self.assertIsNone(resp)

    def test_waiter_wakes_without_entry(self):
        async def run():
            key = self.cache._make_key(self.req)
            event = asyncio.Event()
            self.cache._inflight[key] = (0, event, time.time())
            waiter = asyncio.create_task(self.cache.aclaim_miss(self.req, timeout=5.0))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            with self.cache._lock:
                self.cache._finish_inflight_locked(key)
            return await waiter

        self.assertEqual(asyncio.run(run()), (False, None))


class SingletonTests(unittest.TestCase):
    def test_singleton_cached(self):
        with mock.patch.object(lc, "_cache", None):
            first = lc.get_cache()
            second = lc.get_cache()
        self.assertIs(first, second)


if __name__ == "__main__":
    unittest.main()
