"""Deep tests for orbit/orbit/core/connection_pool.py (Loop 70)."""

import unittest
from datetime import datetime, timedelta
from unittest import mock

from orbit.orbit.core import connection_pool as cp


class FakeConn:
    def __init__(self, close_raises=False):
        self.closed = False
        self.close_raises = close_raises
        self.close_calls = 0

    def close(self):
        self.close_calls += 1
        if self.close_raises:
            raise RuntimeError("close boom")
        self.closed = True


def _creator(**kwargs):
    return FakeConn()


class ConnectionTests(unittest.TestCase):
    def test_connect_caches_backend(self):
        creator = mock.Mock(return_value=FakeConn())
        conn = cp.Connection("c1", creator, host="x")
        first = conn.connect()
        second = conn.connect()
        self.assertIs(first, second)
        creator.assert_called_once_with(host="x")

    def test_close_resets_backend(self):
        conn = cp.Connection("c1", _creator)
        backend = conn.connect()
        conn.close()
        self.assertTrue(backend.closed)
        self.assertIsNone(conn.conn)

    def test_close_without_close_method(self):
        conn = cp.Connection("c1", lambda: object())
        conn.connect()
        conn.close()
        self.assertIsNone(conn.conn)

    def test_close_swallows_errors(self):
        conn = cp.Connection("c1", lambda: FakeConn(close_raises=True))
        conn.connect()
        conn.close()
        self.assertIsNone(conn.conn)

    def test_close_noop_when_not_connected(self):
        conn = cp.Connection("c1", _creator)
        conn.close()
        self.assertIsNone(conn.conn)


class PoolInitTests(unittest.TestCase):
    def test_initializes_min_size_connections(self):
        pool = cp.ConnectionPool("db", _creator, min_size=3, max_size=5)
        self.assertEqual(len(pool.connections), 3)
        self.assertEqual(pool.stats["created"], 3)
        self.assertEqual(pool.stats["failed"], 0)

    def test_initialization_failure_is_counted(self):
        def bad_creator(**kwargs):
            raise RuntimeError("cannot connect")

        with mock.patch.object(cp.logger, "error") as err:
            pool = cp.ConnectionPool("db", bad_creator, min_size=2, max_size=5)
        self.assertEqual(len(pool.connections), 0)
        self.assertEqual(pool.stats["failed"], 2)
        self.assertEqual(err.call_count, 2)


class AcquireReleaseTests(unittest.TestCase):
    def test_acquire_reuses_pooled_connection(self):
        pool = cp.ConnectionPool("db", _creator, min_size=1, max_size=5)
        conn = pool.acquire(timeout=1)
        self.assertIsNotNone(conn)
        self.assertTrue(conn.in_use)
        self.assertEqual(pool.stats["reused"], 1)
        self.assertEqual(len(pool.connections), 0)
        self.assertEqual(pool.in_use[conn.conn_id], conn)

    def test_acquire_expired_connection_creates_replacement(self):
        pool = cp.ConnectionPool("db", _creator, min_size=1, max_size=5)
        stale = pool.connections[0]
        with mock.patch.object(pool, "_is_connection_valid", side_effect=[False, True]):
            conn = pool.acquire(timeout=1)
        self.assertIsNone(stale.conn)
        self.assertEqual(pool.stats["expired"], 1)
        self.assertIsNot(conn, stale)
        self.assertEqual(pool.stats["created"], 2)

    def test_acquire_creates_new_when_empty(self):
        pool = cp.ConnectionPool("db", _creator, min_size=0, max_size=5)
        conn = pool.acquire(timeout=1)
        self.assertIsNotNone(conn)
        self.assertEqual(pool.stats["created"], 1)

    def test_acquire_returns_none_when_creation_fails(self):
        def bad_creator(**kwargs):
            raise RuntimeError("nope")

        pool = cp.ConnectionPool("db", bad_creator, min_size=0, max_size=5)
        with mock.patch.object(cp.logger, "error"):
            self.assertIsNone(pool.acquire(timeout=1))
        self.assertEqual(pool.stats["failed"], 1)

    def test_acquire_times_out_with_zero_timeout(self):
        pool = cp.ConnectionPool("db", _creator, min_size=0, max_size=5)
        with mock.patch.object(cp.logger, "warning") as warn:
            self.assertIsNone(pool.acquire(timeout=0))
        warn.assert_called_once()

    def test_acquire_waits_then_times_out_when_saturated(self):
        pool = cp.ConnectionPool("db", _creator, min_size=0, max_size=1)
        first = pool.acquire(timeout=1)
        self.assertIsNotNone(first)
        with mock.patch.object(cp.time, "time", side_effect=[0.0, 0.0, 10.0]):
            with mock.patch.object(cp.time, "sleep") as sleep:
                with mock.patch.object(cp.logger, "warning") as warn:
                    self.assertIsNone(pool.acquire(timeout=1))
        sleep.assert_called_once_with(0.1)
        warn.assert_called_once()

    def test_release_returns_valid_connection_to_pool(self):
        pool = cp.ConnectionPool("db", _creator, min_size=1, max_size=5)
        conn = pool.acquire(timeout=1)
        pool.release(conn)
        self.assertFalse(conn.in_use)
        self.assertNotIn(conn.conn_id, pool.in_use)
        self.assertEqual(len(pool.connections), 1)

    def test_release_closes_invalid_connection(self):
        pool = cp.ConnectionPool("db", _creator, min_size=1, max_size=5)
        conn = pool.acquire(timeout=1)
        with mock.patch.object(pool, "_is_connection_valid", return_value=False):
            pool.release(conn)
        self.assertEqual(list(pool.connections), [])
        self.assertIsNone(conn.conn)

    def test_release_unknown_connection_is_noop(self):
        pool = cp.ConnectionPool("db", _creator, min_size=0, max_size=5)
        stranger = cp.Connection("stranger", _creator)
        pool.release(stranger)
        self.assertEqual(len(pool.connections), 0)

    def test_connection_validity_rules(self):
        pool = cp.ConnectionPool("db", _creator, min_size=0, max_size=5, max_idle_time=60)
        never_connected = cp.Connection("x", _creator)
        self.assertFalse(pool._is_connection_valid(never_connected))

        fresh = cp.Connection("y", _creator)
        fresh.connect()
        self.assertTrue(pool._is_connection_valid(fresh))

        idle = cp.Connection("z", _creator)
        idle.connect()
        idle.last_used = datetime.now() - timedelta(seconds=120)
        self.assertFalse(pool._is_connection_valid(idle))

    def test_cleanup_idle_connections(self):
        pool = cp.ConnectionPool("db", _creator, min_size=2, max_size=5, max_idle_time=60)
        stale, fresh = pool.connections
        stale.last_used = datetime.now() - timedelta(seconds=120)
        pool.cleanup_idle_connections()
        self.assertEqual(list(pool.connections), [fresh])
        self.assertEqual(pool.stats["expired"], 1)
        self.assertTrue(stale.conn is None)

    def test_get_status(self):
        pool = cp.ConnectionPool("db", _creator, min_size=1, max_size=5)
        pool.acquire(timeout=1)
        status = pool.get_status()
        self.assertEqual(status["name"], "db")
        self.assertEqual(status["in_use"], 1)
        self.assertEqual(status["total"], 1)
        self.assertEqual(status["min_size"], 1)
        self.assertEqual(status["max_size"], 5)
        self.assertIn("created", status["stats"])

    def test_close_all(self):
        pool = cp.ConnectionPool("db", _creator, min_size=2, max_size=5)
        conn = pool.acquire(timeout=1)
        pool.close_all()
        self.assertEqual(list(pool.connections), [])
        self.assertEqual(pool.in_use, {})
        self.assertIsNone(conn.conn)


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.manager = cp.ConnectionPoolManager()

    def test_create_pool_is_idempotent(self):
        first = self.manager.create_pool("db", _creator, min_size=1, max_size=3)
        second = self.manager.create_pool("db", _creator, min_size=9, max_size=9)
        self.assertIs(first, second)
        self.assertEqual(first.max_size, 3)

    def test_get_pool(self):
        pool = self.manager.create_pool("db", _creator, min_size=0)
        self.assertIs(self.manager.get_pool("db"), pool)
        self.assertIsNone(self.manager.get_pool("missing"))

    def test_acquire_existing_and_missing_pool(self):
        pool = self.manager.create_pool("db", _creator, min_size=1)
        self.assertIsNotNone(self.manager.acquire("db", timeout=1))
        self.assertIsNone(self.manager.acquire("missing", timeout=1))
        self.assertEqual(len(pool.in_use), 1)

    def test_release_existing_and_missing_pool(self):
        pool = self.manager.create_pool("db", _creator, min_size=1)
        conn = pool.acquire(timeout=1)
        self.manager.release("db", conn)
        self.assertEqual(pool.in_use, {})
        self.manager.release("missing", conn)

    def test_get_all_status(self):
        self.manager.create_pool("a", _creator, min_size=0)
        self.manager.create_pool("b", _creator, min_size=0)
        self.assertEqual(set(self.manager.get_all_status()), {"a", "b"})

    def test_cleanup_all(self):
        pool = self.manager.create_pool("a", _creator, min_size=1)
        with mock.patch.object(pool, "cleanup_idle_connections") as cleanup:
            self.manager.cleanup_all()
        cleanup.assert_called_once()

    def test_close_all_clears_pools(self):
        pool = self.manager.create_pool("a", _creator, min_size=1)
        self.manager.close_all()
        self.assertEqual(self.manager.pools, {})
        self.assertEqual(len(pool.connections), 0)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = cp._pool_manager
        cp._pool_manager = None
        self.addCleanup(setattr, cp, "_pool_manager", self._saved)

    def test_get_pool_manager_singleton(self):
        first = cp.get_pool_manager()
        second = cp.get_pool_manager()
        self.assertIs(first, second)
        self.assertIsInstance(first, cp.ConnectionPoolManager)

    def test_module_wrappers(self):
        pool = cp.create_pool("wrap", _creator, min_size=1, max_size=3)
        self.assertIs(cp.get_pool_manager().get_pool("wrap"), pool)

        conn = cp.acquire("wrap", timeout=1)
        self.assertIsNotNone(conn)
        cp.release("wrap", conn)
        self.assertEqual(pool.in_use, {})

        self.assertIn("wrap", cp.get_all_status())


if __name__ == "__main__":
    unittest.main()
