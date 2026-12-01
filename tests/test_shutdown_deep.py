"""Deep tests for orbit/orbit/core/shutdown.py (Loop 37/5)."""
import threading, unittest
from unittest import mock
from orbit.orbit.core import shutdown as sh

class Tests(unittest.TestCase):
    def setUp(self): self.m = sh.ShutdownManager()
    def test_register_unregister(self):
        cb = mock.MagicMock()
        self.m.register("h1", cb, priority=5)
        self.m.register("h2", cb, priority=1)
        # sorted by priority
        with self.m._lock:
            names = [h[0] for h in self.m._handlers]
        self.assertEqual(names, ["h2", "h1"])
        self.m.unregister("h1")
        with self.m._lock:
            names = [h[0] for h in self.m._handlers]
        self.assertEqual(names, ["h2"])

    def test_shutdown_runs_handlers(self):
        cb = mock.MagicMock()
        self.m.register("h", cb)
        self.m.shutdown()
        cb.assert_called_once()
        self.assertTrue(self.m.is_shutting_down())

    def test_shutdown_idempotent(self):
        cb = mock.MagicMock()
        self.m.register("h", cb)
        self.m.shutdown()
        self.m.shutdown()  # second call no-op
        cb.assert_called_once()

    def test_handler_failure(self):
        def bad():
            raise RuntimeError("boom")
        self.m.register("bad", bad)
        with mock.patch.object(sh, "logger") as lg:
            self.m.shutdown()
        lg.exception.assert_called()
        lg.warning.assert_called()

    def test_all_success_log(self):
        cb = mock.MagicMock()
        self.m.register("h", cb)
        with mock.patch.object(sh, "logger") as lg:
            self.m.shutdown()
        lg.info.assert_called()

    def test_wait_for_shutdown(self):
        self.assertFalse(self.m.wait_for_shutdown(timeout=0.01))
        self.m.shutdown()
        self.assertTrue(self.m.wait_for_shutdown(timeout=0.01))

    def test_singleton(self):
        sh._shutdown_manager = None
        a = sh.get_shutdown_manager(); b = sh.get_shutdown_manager()
        self.assertIs(a, b)
        sh._shutdown_manager = None

    def test_safe_shutdown(self):
        mgr = mock.MagicMock()
        with mock.patch("orbit.orbit.core.shutdown.get_shutdown_manager", return_value=mgr):
            sh.safe_shutdown()
        mgr.shutdown.assert_called_once()

    def test_setup_shutdown_handlers_non_win(self):
        with mock.patch("sys.platform", "linux"), \
             mock.patch("atexit.register") as ar, \
             mock.patch("signal.signal") as ss:
            sh.setup_shutdown_handlers()
        ar.assert_called_once()
        self.assertEqual(ss.call_count, 2)

    def test_setup_shutdown_valueerror(self):
        with mock.patch("sys.platform", "linux"), \
             mock.patch("atexit.register"), \
             mock.patch("signal.signal", side_effect=ValueError("no")):
            sh.setup_shutdown_handlers()

    def test_setup_shutdown_handlers_win(self):
        with mock.patch("sys.platform", "win32"), \
             mock.patch("atexit.register") as ar:
            sh.setup_shutdown_handlers()
        ar.assert_called_once()

    def test_signal_handler(self):
        mgr = mock.MagicMock()
        with mock.patch("orbit.orbit.core.shutdown.get_shutdown_manager", return_value=mgr), \
             mock.patch("sys.exit") as ex:
            sh._signal_handler(15, None)
        mgr.shutdown.assert_called_once()
        ex.assert_called_once_with(0)

    def test_atexit_handler(self):
        mgr = mock.MagicMock()
        with mock.patch("orbit.orbit.core.shutdown.get_shutdown_manager", return_value=mgr):
            sh._atexit_handler()
        mgr.shutdown.assert_called_once()

    def test_atexit_handler_exception(self):
        with mock.patch("orbit.orbit.core.shutdown.get_shutdown_manager", side_effect=RuntimeError("boom")):
            sh._atexit_handler()  # no crash

if __name__ == "__main__":
    unittest.main()
