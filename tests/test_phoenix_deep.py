"""Deep tests for orbit/orbit/core/phoenix.py (Loop 78/4)."""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from orbit.orbit.core import phoenix


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.data = self.root / "nest" / "data"
        self.backups = self.data / "phoenix_backups"
        self.checkpoints = self.data / "phoenix_checkpoints"
        self.env_file = self.root / ".env"
        for patcher in (
            mock.patch.object(phoenix, "DATA_DIR", self.data),
            mock.patch.object(phoenix, "BACKUP_DIR", self.backups),
            mock.patch.object(phoenix, "CHECKPOINT_DIR", self.checkpoints),
            mock.patch.object(phoenix, "env_path", return_value=self.env_file),
            mock.patch.dict(phoenix._HEALTH_CHECKS, {}, clear=True),
            mock.patch.object(phoenix, "_engine", None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(mock.patch.stopall)

    def engine(self):
        return phoenix.PhoenixEngine()


class CheckpointTests(Base):
    def test_save_writes_json(self):
        cp = phoenix.Checkpoint("manual", {"a": 1})
        path = cp.save()
        self.assertTrue(Path(path).exists())
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        self.assertEqual(payload["label"], "manual")
        self.assertEqual(payload["data"], {"a": 1})

    def test_save_failure_returns_false(self):
        cp = phoenix.Checkpoint("manual", {})
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk")), \
                mock.patch.object(phoenix.logger, "error") as log:
            self.assertFalse(cp.save())
        log.assert_called_once()

    def test_latest_without_dir(self):
        self.assertIsNone(phoenix.Checkpoint.latest())

    def test_latest_without_files(self):
        self.checkpoints.mkdir(parents=True)
        self.assertIsNone(phoenix.Checkpoint.latest())

    def test_latest_picks_newest_matching_label(self):
        self.checkpoints.mkdir(parents=True)
        (self.checkpoints / "cp_20260101_alpha.json").write_text(json.dumps({"label": "alpha"}), encoding="utf-8")
        (self.checkpoints / "cp_20260202_alpha.json").write_text(json.dumps({"label": "alpha2"}), encoding="utf-8")
        self.assertEqual(phoenix.Checkpoint.latest("alpha")["label"], "alpha2")
        self.assertEqual(phoenix.Checkpoint.latest()["label"], "alpha2")

    def test_latest_corrupt_returns_none(self):
        self.checkpoints.mkdir(parents=True)
        (self.checkpoints / "cp_bad.json").write_text("{oops", encoding="utf-8")
        self.assertIsNone(phoenix.Checkpoint.latest())


class HistoryTests(Base):
    def test_missing_history_file(self):
        self.assertEqual(self.engine()._history, [])

    def test_valid_history_loaded(self):
        self.data.mkdir(parents=True)
        (self.data / "phoenix_history.json").write_text(json.dumps([{"event": "x"}]), encoding="utf-8")
        self.assertEqual(self.engine()._history, [{"event": "x"}])

    def test_corrupt_history_reset(self):
        self.data.mkdir(parents=True)
        (self.data / "phoenix_history.json").write_text("nope", encoding="utf-8")
        self.assertEqual(self.engine()._history, [])

    def test_save_history_failure_logged(self):
        engine = self.engine()
        with mock.patch.object(Path, "write_text", side_effect=OSError("ro")), \
                mock.patch.object(phoenix.logger, "error") as log:
            self.assertFalse(engine._save_history())
        log.assert_called_once()


class CallbackTests(Base):
    def test_on_registers_only_known_events(self):
        engine = self.engine()
        cb = mock.Mock()
        engine.on("backup", cb)
        engine.on("nope", cb)
        self.assertEqual(engine._callbacks["backup"], [cb])
        self.assertNotIn("nope", engine._callbacks)

    def test_notify_calls_all(self):
        engine = self.engine()
        a, b = mock.Mock(), mock.Mock()
        engine.on("restore", a)
        engine.on("restore", b)
        engine._notify("restore", {"x": 1})
        a.assert_called_once_with({"x": 1})
        b.assert_called_once_with({"x": 1})

    def test_notify_swallows_errors(self):
        engine = self.engine()
        engine.on("backup", mock.Mock(side_effect=RuntimeError("boom")))
        with mock.patch.object(phoenix.logger, "error") as log:
            engine._notify("backup")
        log.assert_called_once()

    def test_notify_unknown_event_is_noop(self):
        self.engine()._notify("unknown")


class TakeCheckpointTests(Base):
    def test_snapshot_contains_subsystems(self):
        engine = self.engine()
        self.data.mkdir(parents=True)
        entry = engine.take_checkpoint("manual")
        self.assertEqual(entry["label"], "manual")
        self.assertEqual(len(engine._history), 1)
        saved = json.loads(Path(entry["path"]).read_text(encoding="utf-8"))
        self.assertIn("config", saved["data"])
        self.assertIn("system", saved["data"])

    def test_subsystems_unavailable_replaced_with_empty(self):
        engine = self.engine()
        with mock.patch.dict(
            sys.modules,
            {
                "orbit.orbit.config": None,
                "orbit.orbit.agents": None,
                "psutil": None,
            },
        ), mock.patch(
            "orbit.orbit.core.self_improvement.get_self_improvement", side_effect=RuntimeError("x")
        ), mock.patch(
            "orbit.orbit.core.rag_engine.get_rag_stats", create=True, side_effect=RuntimeError("x")
        ), mock.patch(
            "orbit.orbit.core.honest_metrics.get_honest_metrics", side_effect=RuntimeError("x")
        ), mock.patch(
            "orbit.orbit.core.agent_awareness.get_awareness_manager", side_effect=RuntimeError("x")
        ), mock.patch(
            "orbit.orbit.core.agent_learning.get_pattern_indexer", side_effect=RuntimeError("x")
        ):
            entry = engine.take_checkpoint("degraded")
        saved = json.loads(Path(entry["path"]).read_text(encoding="utf-8"))
        data = saved["data"]
        self.assertEqual(data["config"], {})
        self.assertEqual(data["agents"], [])
        self.assertEqual(data["self_improvement"], {})
        self.assertEqual(data["rag"], {})
        self.assertEqual(data["honest_metrics"], {})
        self.assertEqual(data["agent_awareness"], {})
        self.assertEqual(data["agent_learning"], {})
        self.assertEqual(data["system"], {})

    def test_save_failure_still_records_entry(self):
        engine = self.engine()
        with mock.patch.object(phoenix.Checkpoint, "save", return_value=False):
            entry = engine.take_checkpoint()
        self.assertEqual(entry["path"], "False")


class HealthTests(Base):
    def test_healthy_when_no_checks(self):
        result = self.engine().check_health()
        self.assertEqual(result["overall"], "healthy")
        self.assertEqual(result["checks"], {})

    def test_ok_checks_stay_healthy(self):
        phoenix.register_health_check("disk", lambda: {"status": "ok"})
        phoenix.register_health_check("queue", lambda: {"status": "warning"})
        self.assertEqual(self.engine().check_health()["overall"], "healthy")

    def test_critical_wins(self):
        phoenix.register_health_check("disk", lambda: {"status": "ok"})
        phoenix.register_health_check("db", lambda: {"status": "critical"})
        engine = self.engine()
        seen = []
        engine.on("health_drop", seen.append)
        result = engine.check_health()
        self.assertEqual(result["overall"], "critical")
        self.assertEqual(len(seen), 1)

    def test_error_degrades(self):
        phoenix.register_health_check("api", lambda: {"status": "error"})
        self.assertEqual(self.engine().check_health()["overall"], "degraded")

    def test_raising_check_recorded_as_error(self):
        phoenix.register_health_check("boom", mock.Mock(side_effect=RuntimeError("kaput")))
        result = self.engine().check_health()
        self.assertEqual(result["checks"]["boom"]["status"], "error")
        self.assertEqual(result["checks"]["boom"]["error"], "kaput")

    def test_non_dict_result_ignored_for_overall(self):
        phoenix.register_health_check("weird", lambda: "text")
        self.assertEqual(self.engine().check_health()["overall"], "healthy")


class BackupTests(Base):
    def test_create_backup_archive(self):
        metrics = self.data / "metrics"
        metrics.mkdir(parents=True)
        (metrics / "m.json").write_text("{}", encoding="utf-8")
        (metrics / "skip.pyc").write_text("x", encoding="utf-8")
        (metrics / "skip.tmp").write_text("x", encoding="utf-8")
        self.checkpoints.mkdir(parents=True)
        (self.checkpoints / "cp_1.json").write_text("{}", encoding="utf-8")
        self.env_file.write_text("SECRET=1", encoding="utf-8")

        engine = self.engine()
        notified = []
        engine.on("backup", notified.append)
        entry = engine.create_backup_archive("nightly")
        self.assertEqual(entry["event"], "backup")
        self.assertEqual(entry["label"], "nightly")
        self.assertGreaterEqual(entry["size_mb"], 0)
        self.assertEqual(len(notified), 1)

        with zipfile.ZipFile(entry["path"]) as zf:
            names = zf.namelist()
        self.assertIn("data/metrics/m.json", names)
        self.assertIn("checkpoints/cp_1.json", names)
        self.assertIn("env_backup.txt", names)
        self.assertNotIn("data/metrics/skip.pyc", names)
        self.assertNotIn("data/metrics/skip.tmp", names)

    def test_create_backup_failure_returns_error(self):
        engine = self.engine()
        with mock.patch.object(engine, "take_checkpoint", side_effect=RuntimeError("no space")):
            entry = engine.create_backup_archive()
        self.assertEqual(entry["event"], "backup_error")
        self.assertIn("no space", entry["error"])

    def test_list_backups(self):
        self.backups.mkdir(parents=True)
        (self.backups / "phoenix_20260101_000000.zip").write_bytes(b"data")
        listed = self.engine().list_backups()
        self.assertEqual(listed[0]["id"], "phoenix_20260101_000000")
        self.assertIn("modified", listed[0])

    def test_list_backups_empty(self):
        self.assertEqual(self.engine().list_backups(), [])


class RestoreTests(Base):
    def snapshot(self, with_env=True):
        self.backups.mkdir(parents=True)
        path = self.backups / "phoenix_20260101_000000.zip"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("data/metrics/m.json", "{}")
            if with_env:
                zf.writestr("env_backup.txt", "SECRET=1")
        return path

    def test_invalid_backup_id(self):
        result = self.engine().restore_from_backup("../etc/passwd")
        self.assertIn("Invalid backup id", result["error"])

    def test_no_backups_found(self):
        self.assertEqual(self.engine().restore_from_backup(), {"error": "No backups found"})

    def test_missing_backup(self):
        self.backups.mkdir(parents=True)
        self.assertIn("Backup not found", self.engine().restore_from_backup("phoenix_2030")["error"])

    def test_restore_latest_with_env(self):
        self.snapshot()
        engine = self.engine()
        notified = []
        engine.on("restore", notified.append)
        result = engine.restore_from_backup()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["backup_id"], "phoenix_20260101_000000")
        self.assertTrue((self.root / ".env.restored").exists())
        self.assertEqual(len(notified), 1)

    def test_restore_named_without_env(self):
        self.snapshot(with_env=False)
        result = self.engine().restore_from_backup("phoenix_20260101_000000")
        self.assertEqual(result["status"], "ok")
        self.assertFalse((self.root / ".env.restored").exists())

    def test_restore_failure_reported(self):
        self.snapshot()
        with mock.patch("orbit.orbit.core.safe_archive.safe_extract_zip", side_effect=RuntimeError("bad zip")):
            result = self.engine().restore_from_backup()
        self.assertEqual(result["error"], "bad zip")


class ListingTests(Base):
    def test_list_checkpoints_valid_and_corrupt(self):
        self.checkpoints.mkdir(parents=True)
        (self.checkpoints / "cp_a.json").write_text(json.dumps({"id": "cp_a", "label": "L", "time": "T"}), encoding="utf-8")
        (self.checkpoints / "cp_b.json").write_text("broken", encoding="utf-8")
        points = self.engine().list_checkpoints()
        self.assertEqual(points[0]["id"], "cp_b")
        self.assertEqual(points[0]["label"], "")
        self.assertIn({"id": "cp_a", "label": "L", "time": "T"}, points)

    def test_list_checkpoints_limit(self):
        self.checkpoints.mkdir(parents=True)
        for i in range(5):
            (self.checkpoints / f"cp_{i}.json").write_text("{}", encoding="utf-8")
        self.assertEqual(len(self.engine().list_checkpoints(limit=2)), 2)

    def test_get_history_limit(self):
        engine = self.engine()
        engine._history = [{"event": str(i)} for i in range(5)]
        self.assertEqual(len(engine.get_history(2)), 2)

    def test_get_stats(self):
        self.backups.mkdir(parents=True)
        (self.backups / "phoenix_20260101_000000.zip").write_bytes(b"x")
        engine = self.engine()
        from datetime import datetime

        engine._history = [
            {"event": "checkpoint", "time": datetime.now().isoformat()},
            {"event": "backup", "time": "not-today"},
        ]
        phoenix.register_health_check("disk", lambda: {"status": "ok"})
        stats = engine.get_stats()
        self.assertEqual(stats["total_events"], 2)
        self.assertEqual(stats["today_events"], 1)
        self.assertEqual(stats["total_backups"], 1)
        self.assertGreaterEqual(stats["total_checkpoints"], 0)
        self.assertEqual(stats["registered_health_checks"], 1)
        self.assertEqual(stats["backup_dir"], str(self.backups))


class ModuleApiTests(Base):
    def test_get_phoenix_singleton(self):
        first = phoenix.get_phoenix()
        second = phoenix.get_phoenix()
        self.assertIs(first, second)

    def test_module_level_wrappers_delegate(self):
        fake = mock.Mock()
        fake.take_checkpoint.return_value = {"event": "checkpoint"}
        fake.check_health.return_value = {"overall": "healthy"}
        fake.create_backup_archive.return_value = {"event": "backup"}
        fake.restore_from_backup.return_value = {"status": "ok"}
        fake.get_history.return_value = [1]
        fake.get_stats.return_value = {"total_events": 1}
        with mock.patch.object(phoenix, "get_phoenix", return_value=fake):
            self.assertEqual(phoenix.take_checkpoint("x"), {"event": "checkpoint"})
            self.assertEqual(phoenix.check_health(), {"overall": "healthy"})
            self.assertEqual(phoenix.create_backup("lbl"), {"event": "backup"})
            self.assertEqual(phoenix.restore_backup("id"), {"status": "ok"})
            self.assertEqual(phoenix.get_phoenix_history(5), [1])
            self.assertEqual(phoenix.get_phoenix_stats(), {"total_events": 1})
        fake.take_checkpoint.assert_called_once_with("x")
        fake.get_history.assert_called_once_with(5)


if __name__ == "__main__":
    unittest.main()
