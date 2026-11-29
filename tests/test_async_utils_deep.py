"""Deep tests for orbit/orbit/core/async_utils.py (Loop 25/1)."""
import asyncio, types, unittest
from unittest import mock
from orbit.orbit.core import async_utils as au

class RunLlmSyncTests(unittest.TestCase):
    def test_plain_value(self):
        self.assertEqual(au.run_llm_sync(42), 42)
        self.assertEqual(au.run_llm_sync("hi"), "hi")
        self.assertIsNone(au.run_llm_sync(None))

    def test_coroutine_no_loop(self):
        async def coro():
            return "result"
        r = au.run_llm_sync(coro())
        self.assertEqual(r, "result")

    def test_coroutine_runtime_error(self):
        async def coro():
            await asyncio.sleep(0)
            return "x"
        c = coro()
        with mock.patch("asyncio.run", side_effect=RuntimeError("loop")):
            r = au.run_llm_sync(c)
        self.assertIsNone(r)

    def test_coroutine_close_exception_swallowed(self):
        async def coro():
            await asyncio.sleep(0)
            return "x"
        c = coro()
        # monkeypatch close on the coroutine object via __dict__? coroutine close is slot; instead use a generator
        def gen():
            yield
            return "x"
        g = gen()
        # make inspect.isawaitable True by making it a coroutine? generators are awaitable via __await__? Actually generator has __await__? No.
        # Use a custom awaitable object instead.
        class FakeAw:
            def __await__(self):
                # delegate to a coroutine
                async def inner():
                    return "x"
                return inner().__await__()
            def close(self):
                raise Exception("boom")
        with mock.patch("asyncio.run", side_effect=RuntimeError("loop")), \
             mock.patch("inspect.isawaitable", return_value=True):
            r = au.run_llm_sync(FakeAw())
        self.assertIsNone(r)

if __name__ == "__main__":
    unittest.main()
