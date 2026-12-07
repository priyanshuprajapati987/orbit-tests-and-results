"""Deep tests for orbit/orbit/core/stress_monitor.py (Loop 69)."""

import unittest
from unittest import mock

from orbit.orbit.core import stress_monitor as sm


def _proc():
    proc = mock.Mock()
    proc.memory_info.return_value = mock.Mock(rss=100 * 1024 * 1024)
    proc.memory_percent.return_value = 12.34
    proc.cpu_percent.return_value = 5.6
    proc.num_fds.return_value = 42
    proc.num_threads.return_value = 7
    return proc


class DataclassTests(unittest.TestCase):
    def test_threshold_defaults(self):
        t = sm.StressThresholds()
        self.assertEqual(t.memory_warning_mb, 1024)
        self.assertEqual(t.memory_critical_mb, 2048)
        self.assertEqual(t.cpu_warning, 80.0)
        self.assertEqual(t.cpu_critical, 95.0)
        self.assertEqual(t.disk_warning_percent, 85.0)
        self.assertEqual(t.disk_critical_percent, 95.0)

    def test_snapshot_defaults(self):
        snap = sm.StressSnapshot()
        self.assertEqual(snap.memory_mb, 0.0)
        self.assertEqual(snap.timestamp, 0.0)

    def test_stress_levels(self):
        self.assertEqual(sm.StressLevel.NORMAL, "normal")
        self.assertEqual(sm.StressLevel.WARNING, "warning")
        self.assertEqual(sm.StressLevel.CRITICAL, "critical")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.mon = sm.StressMonitor()

    def test_snapshot_success(self):
        with mock.patch("psutil.Process", return_value=_proc()):
            with mock.patch("psutil.disk_usage", return_value=mock.Mock(percent=33.0)):
                with mock.patch("gc.get_objects", return_value=[1, 2, 3]):
                    snap = self.mon.snapshot()
        self.assertEqual(snap.memory_mb, 100.0)
        self.assertEqual(snap.memory_percent, 12.3)
        self.assertEqual(snap.cpu_percent, 5.6)
        self.assertEqual(snap.open_fds, 42)
        self.assertEqual(snap.threads, 7)
        self.assertEqual(snap.disk_percent, 33.0)
        self.assertEqual(snap.gc_objects, 3)
        self.assertEqual(len(self.mon._history), 1)

    def test_history_trimmed(self):
        self.mon._max_history = 1
        with mock.patch("psutil.Process", return_value=_proc()):
            with mock.patch("psutil.disk_usage", return_value=mock.Mock(percent=1.0)):
                with mock.patch("gc.get_objects", return_value=[]):
                    self.mon.snapshot()
                    self.mon.snapshot()
        self.assertEqual(len(self.mon._history), 1)

    def test_disk_error_swallowed(self):
        with mock.patch("psutil.Process", return_value=_proc()):
            with mock.patch("psutil.disk_usage", side_effect=RuntimeError("no disk")):
                with mock.patch("gc.get_objects", return_value=[]):
                    snap = self.mon.snapshot()
        self.assertEqual(snap.disk_percent, 0.0)

    def test_app_root_error_falls_back(self):
        with mock.patch("psutil.Process", return_value=_proc()):
            with mock.patch("orbit.orbit.core.runtime_paths.app_root", side_effect=RuntimeError("x")):
                with mock.patch("psutil.disk_usage", return_value=mock.Mock(percent=2.0)):
                    with mock.patch("gc.get_objects", return_value=[]):
                        snap = self.mon.snapshot()
        self.assertEqual(snap.disk_percent, 2.0)

    def test_snapshot_failure_returns_defaults(self):
        with mock.patch("psutil.Process", side_effect=RuntimeError("boom")):
            with mock.patch.object(sm.logger, "exception") as exc:
                snap = self.mon.snapshot()
        exc.assert_called_once()
        self.assertEqual(snap.gc_objects, 0)
        self.assertEqual(self.mon._history, [])


class ThresholdTests(unittest.TestCase):
    def setUp(self):
        self.mon = sm.StressMonitor()

    def test_critical_alerts_trigger_cleanup(self):
        snap = sm.StressSnapshot(memory_mb=3000, cpu_percent=99, disk_percent=99)
        with mock.patch.object(self.mon, "auto_cleanup") as cleanup:
            self.mon._check_thresholds(snap)
        self.assertEqual(len(self.mon._alerts), 3)
        cleanup.assert_called_once()

    def test_warning_alerts_do_not_trigger_cleanup(self):
        snap = sm.StressSnapshot(memory_mb=1500, cpu_percent=85, disk_percent=90)
        with mock.patch.object(self.mon, "auto_cleanup") as cleanup:
            self.mon._check_thresholds(snap)
        self.assertEqual(len(self.mon._alerts), 3)
        cleanup.assert_not_called()

    def test_zero_snapshot_no_alerts(self):
        self.mon._check_thresholds(sm.StressSnapshot())
        self.assertEqual(self.mon._alerts, [])

    def test_cleanup_respects_cooldown(self):
        self.mon._last_cleanup_time = sm.time.time()
        snap = sm.StressSnapshot(memory_mb=3000, cpu_percent=85)
        with mock.patch.object(self.mon, "auto_cleanup") as cleanup:
            self.mon._check_thresholds(snap)
        cleanup.assert_not_called()

    def test_alert_history_trimmed(self):
        self.mon._alerts = [{"type": "x"}] * 200
        snap = sm.StressSnapshot(memory_mb=3000)
        with mock.patch.object(self.mon, "auto_cleanup"):
            self.mon._check_thresholds(snap)
        self.assertEqual(len(self.mon._alerts), 200)

    def test_auto_cleanup_disabled(self):
        self.mon._auto_cleanup_enabled = False
        snap = sm.StressSnapshot(memory_mb=3000)
        with mock.patch.object(self.mon, "auto_cleanup") as cleanup:
            self.mon._check_thresholds(snap)
        cleanup.assert_not_called()


class AutoCleanupTests(unittest.TestCase):
    def test_auto_cleanup_collects(self):
        mon = sm.StressMonitor()
        with mock.patch("gc.collect", return_value=7):
            mon.auto_cleanup()
        self.assertGreater(mon._last_cleanup_time, 0)


class StressLevelTests(unittest.TestCase):
    def setUp(self):
        self.mon = sm.StressMonitor()

    def _level(self, snap):
        with mock.patch.object(self.mon, "snapshot", return_value=snap):
            return self.mon.get_stress_level()

    def test_memory_critical(self):
        self.assertEqual(self._level(sm.StressSnapshot(memory_mb=3000)), sm.StressLevel.CRITICAL)

    def test_cpu_critical(self):
        self.assertEqual(self._level(sm.StressSnapshot(cpu_percent=99)), sm.StressLevel.CRITICAL)

    def test_memory_warning(self):
        self.assertEqual(self._level(sm.StressSnapshot(memory_mb=1500)), sm.StressLevel.WARNING)

    def test_cpu_warning(self):
        self.assertEqual(self._level(sm.StressSnapshot(cpu_percent=85)), sm.StressLevel.WARNING)

    def test_disk_critical(self):
        self.assertEqual(self._level(sm.StressSnapshot(disk_percent=99)), sm.StressLevel.CRITICAL)

    def test_disk_warning(self):
        self.assertEqual(self._level(sm.StressSnapshot(disk_percent=90)), sm.StressLevel.WARNING)

    def test_normal(self):
        self.assertEqual(self._level(sm.StressSnapshot()), sm.StressLevel.NORMAL)


class StatusAndAlertsTests(unittest.TestCase):
    def setUp(self):
        self.mon = sm.StressMonitor()

    def test_get_status(self):
        snap = sm.StressSnapshot(memory_mb=10, cpu_percent=1)
        with mock.patch.object(self.mon, "snapshot", return_value=snap):
            with mock.patch.object(self.mon, "get_stress_level", return_value=sm.StressLevel.NORMAL):
                status = self.mon.get_status()
        self.assertEqual(status["stress_level"], "normal")
        self.assertEqual(status["snapshot"]["memory_mb"], 10)
        self.assertIn("memory_critical_mb", status["thresholds"])
        self.assertTrue(status["auto_cleanup_enabled"])

    def test_get_alerts_limit(self):
        self.mon._alerts = [{"i": i} for i in range(5)]
        self.assertEqual(len(self.mon.get_alerts(limit=2)), 2)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._orig = sm._monitor
        sm._monitor = None
        self.addCleanup(setattr, sm, "_monitor", self._orig)

    def test_get_stress_monitor(self):
        first = sm.get_stress_monitor()
        second = sm.get_stress_monitor()
        self.assertIs(first, second)
        self.assertIsInstance(first, sm.StressMonitor)


if __name__ == "__main__":
    unittest.main()
