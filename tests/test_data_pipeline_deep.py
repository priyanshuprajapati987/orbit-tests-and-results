"""Deep tests for orbit/orbit/core/data_pipeline.py (Loop 64/1)."""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from orbit.orbit.core import data_pipeline as dp


class SafeUrlTests(unittest.TestCase):
    def test_rejects_bad_scheme(self):
        self.assertFalse(dp._is_safe_url("ftp://example.com/x"))

    def test_rejects_missing_host(self):
        self.assertFalse(dp._is_safe_url("http://"))

    def test_rejects_localhost_names(self):
        for url in (
            "http://localhost/x",
            "http://127.0.0.1/x",
            "http://[::1]/x",
            "http://0.0.0.0/x",
        ):
            with self.subTest(url=url):
                self.assertFalse(dp._is_safe_url(url))

    def test_rejects_private_loopback_linklocal_reserved(self):
        for url in (
            "http://192.168.1.10/x",
            "http://127.0.0.2/x",
            "http://169.254.1.1/x",
            "http://240.0.0.1/x",
        ):
            with self.subTest(url=url):
                self.assertFalse(dp._is_safe_url(url))

    def test_allows_public_ip_and_hostname(self):
        self.assertTrue(dp._is_safe_url("https://8.8.8.8/x"))
        self.assertTrue(dp._is_safe_url("https://example.com/api"))

    def test_malformed_url_returns_false(self):
        self.assertFalse(dp._is_safe_url(None))

    def test_urlparse_exception_returns_false(self):
        with mock.patch.object(dp.urllib.parse, "urlparse", side_effect=RuntimeError("x")):
            self.assertFalse(dp._is_safe_url("http://example.com"))


class SafePathTests(unittest.TestCase):
    def test_blocked_by_validator(self):
        with mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(False, "no")
        ):
            self.assertFalse(dp._is_safe_path("C:/Windows/system32/x"))

    def test_allows_regular_file(self):
        with mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(True, "")
        ):
            self.assertTrue(dp._is_safe_path("data.txt"))

    def test_blocks_sensitive_name(self):
        with mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(True, "")
        ):
            self.assertFalse(dp._is_safe_path(".env"))

    def test_blocks_sensitive_suffix(self):
        with mock.patch(
            "orbit.orbit.core._security_utils.validate_path", return_value=(True, "")
        ):
            self.assertFalse(dp._is_safe_path("cert.pem"))

    def test_validator_exception_blocks(self):
        with mock.patch(
            "orbit.orbit.core._security_utils.validate_path", side_effect=RuntimeError("x")
        ):
            self.assertFalse(dp._is_safe_path("data.txt"))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.storage = self.dir / "pipeline.json"
        self.pipe = dp.DataPipeline(storage_file=str(self.storage))

    def make_pipeline(self):
        return self.pipe.create_pipeline("test", "desc")


class InitTests(Base):
    def test_default_components(self):
        self.assertEqual(
            set(self.pipe.extractors), {"file", "json", "csv", "api"}
        )
        self.assertEqual(
            set(self.pipe.transformers), {"filter", "map", "aggregate", "normalize"}
        )
        self.assertEqual(set(self.pipe.loaders), {"file", "json", "console"})

    def test_pipeline_dataclass_defaults(self):
        p = dp.Pipeline("id", "n", "d")
        self.assertEqual(p.status, dp.PipelineStatus.IDLE)
        self.assertEqual(p.extractors, [])
        self.assertIsNone(p.last_run)
        self.assertEqual(p.run_count, 0)

    def test_load_history(self):
        self.storage.write_text(
            json.dumps({"run_history": [{"run_id": "r1"}]}), encoding="utf-8"
        )
        pipe = dp.DataPipeline(storage_file=str(self.storage))
        self.assertEqual(pipe.run_history, [{"run_id": "r1"}])

    def test_load_corrupt(self):
        self.storage.write_text("nope", encoding="utf-8")
        pipe = dp.DataPipeline(storage_file=str(self.storage))
        self.assertEqual(pipe.run_history, [])

    def test_save_failure_logged(self):
        self.pipe.run_history = [{"run_id": "r"}]
        with mock.patch.object(dp.os, "replace", side_effect=OSError("disk")):
            self.pipe._save_data()


class ExtractorTests(Base):
    def test_file_blocked(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=False):
            self.assertEqual(self.pipe._extract_from_file({"path": "x"}), [])

    def test_file_success_and_error(self):
        f = self.dir / "a.txt"
        f.write_text("hello", encoding="utf-8")
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertEqual(
                self.pipe._extract_from_file({"path": str(f)}),
                [{"content": "hello", "source": str(f)}],
            )
            self.assertEqual(self.pipe._extract_from_file({"path": str(self.dir / "no.txt")}), [])

    def test_json_blocked(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=False):
            self.assertEqual(self.pipe._extract_from_json({"path": "x"}), [])

    def test_json_list_and_dict(self):
        f = self.dir / "a.json"
        f.write_text(json.dumps([1, 2]), encoding="utf-8")
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertEqual(self.pipe._extract_from_json({"path": str(f)}), [1, 2])
        f.write_text(json.dumps({"a": 1}), encoding="utf-8")
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertEqual(self.pipe._extract_from_json({"path": str(f)}), [{"a": 1}])
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertEqual(self.pipe._extract_from_json({"path": str(self.dir / "no.json")}), [])

    def test_csv_blocked_and_rows(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=False):
            self.assertEqual(self.pipe._extract_from_csv({"path": "x"}), [])
        f = self.dir / "a.csv"
        f.write_text("a,b\n1,2\n", encoding="utf-8")
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertEqual(self.pipe._extract_from_csv({"path": str(f)}), [{"a": "1", "b": "2"}])
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertEqual(self.pipe._extract_from_csv({"path": str(self.dir / "no.csv")}), [])

    def _fake_requests(self, response):
        mod = types.ModuleType("requests")
        mod.request = mock.MagicMock(return_value=response)
        patcher = mock.patch.dict(sys.modules, {"requests": mod})
        patcher.start()
        self.addCleanup(patcher.stop)
        return mod

    def test_api_ssrf_blocked(self):
        with self.assertRaises(ValueError):
            self.pipe._extract_from_api({"url": "http://127.0.0.1/x"})

    def test_api_list_and_dict(self):
        resp = mock.MagicMock()
        resp.json.return_value = [{"a": 1}]
        self._fake_requests(resp)
        self.assertEqual(self.pipe._extract_from_api({"url": "https://example.com"}), [{"a": 1}])
        resp.json.return_value = {"a": 1}
        self.assertEqual(self.pipe._extract_from_api({"url": "https://example.com"}), [{"a": 1}])

    def test_api_error_returns_empty(self):
        resp = mock.MagicMock()
        resp.raise_for_status.side_effect = RuntimeError("bad")
        self._fake_requests(resp)
        self.assertEqual(self.pipe._extract_from_api({"url": "https://example.com"}), [])


class TransformerTests(Base):
    DATA = [
        {"n": 1, "s": "alpha", "g": "a", "t": "x"},
        {"n": 5, "s": "beta", "g": "a", "t": "y"},
        {"n": "bad", "s": "gamma", "g": "b", "t": "x"},
        "not-dict",
    ]

    def test_filter_equals(self):
        out = self.pipe._transform_filter(self.DATA, {"field": "g", "value": "a"})
        self.assertEqual(len(out), 2)

    def test_filter_contains(self):
        out = self.pipe._transform_filter(
            self.DATA, {"field": "s", "operation": "contains", "value": "amm"}
        )
        self.assertEqual(out[0]["s"], "gamma")

    def test_filter_gt_and_lt(self):
        self.assertEqual(
            len(self.pipe._transform_filter(self.DATA, {"field": "n", "operation": "gt", "value": 2})), 1
        )
        self.assertEqual(
            len(self.pipe._transform_filter(self.DATA, {"field": "n", "operation": "lt", "value": 2})), 1
        )

    def test_filter_invalid_numbers_ignored(self):
        out = self.pipe._transform_filter(
            self.DATA, {"field": "n", "operation": "gt", "value": "not-number"}
        )
        self.assertEqual(out, [])

    def test_map_skips_non_dict(self):
        out = self.pipe._transform_map(self.DATA, {"mappings": {"value": "n"}})
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0], {"value": 1})

    def test_aggregate_all_ops(self):
        data = [
            {"g": "a", "v": 1},
            {"g": "a", "v": 3},
            {"g": "b", "v": 2},
        ]
        for op, expected in (("sum", 4), ("avg", 2), ("count", 2), ("max", 3), ("min", 1)):
            with self.subTest(op=op):
                out = self.pipe._transform_aggregate(
                    data, {"group_by": "g", "aggregate_field": "v", "operation": op}
                )
                self.assertEqual(out[0]["g"], "a")
                self.assertEqual(out[0]["v_" + op], expected)
        out = self.pipe._transform_aggregate(
            data, {"group_by": "g", "aggregate_field": "v", "operation": "unknown"}
        )
        self.assertEqual(out[0]["v_unknown"], 0)

    def test_normalize(self):
        out = self.pipe._transform_normalize(
            [{"v": 0}, {"v": 10}, {"v": "x"}], {"field": "v"}
        )
        self.assertEqual(out[0]["v"], 0.0)
        self.assertEqual(out[1]["v"], 1.0)
        self.assertEqual(out[2]["v"], "x")

    def test_normalize_no_values_returns_data(self):
        data = [{"v": "x"}]
        self.assertEqual(self.pipe._transform_normalize(data, {"field": "v"}), data)

    def test_normalize_zero_range_returns_data(self):
        data = [{"v": 5}, {"v": 5}]
        self.assertEqual(self.pipe._transform_normalize(data, {"field": "v"}), data)


class LoaderTests(Base):
    def test_load_file_blocked_and_success(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=False):
            self.assertFalse(self.pipe._load_to_file([{"a": 1}], {"path": "x"}))
        f = self.dir / "out.txt"
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertTrue(self.pipe._load_to_file([{"a": 1}], {"path": str(f)}))
        self.assertIn("{'a': 1}", f.read_text(encoding="utf-8"))

    def test_load_file_error(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertFalse(
                self.pipe._load_to_file([{"a": 1}], {"path": str(self.dir / "no" / "dir" / "f.txt")})
            )

    def test_load_json_blocked_and_success(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=False):
            self.assertFalse(self.pipe._load_to_json([], {"path": "x"}))
        f = self.dir / "out.json"
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertTrue(self.pipe._load_to_json([{"a": 1}], {"path": str(f)}))
        self.assertEqual(json.loads(f.read_text(encoding="utf-8")), [{"a": 1}])

    def test_load_json_error(self):
        with mock.patch.object(dp, "_is_safe_path", return_value=True):
            self.assertFalse(
                self.pipe._load_to_json([{"a": 1}], {"path": str(self.dir / "no" / "dir" / "f.json")})
            )

    def test_load_console(self):
        self.assertTrue(self.pipe._load_to_console([{"a": 1}], {}))


class RegistrationTests(Base):
    def test_register_components(self):
        self.pipe.register_extractor("x", lambda c: [])
        self.pipe.register_transformer("x", lambda d, c: d)
        self.pipe.register_loader("x", lambda d, c: True)
        self.assertIn("x", self.pipe.extractors)
        self.assertIn("x", self.pipe.transformers)
        self.assertIn("x", self.pipe.loaders)

    def test_add_components(self):
        pid = self.make_pipeline()
        self.assertTrue(self.pipe.add_extractor(pid, "file", {"path": "x"}))
        self.assertTrue(self.pipe.add_transformer(pid, "map", {}))
        self.assertTrue(self.pipe.add_loader(pid, "console", {}))
        self.assertFalse(self.pipe.add_extractor("nope", "file", {}))
        self.assertFalse(self.pipe.add_transformer("nope", "map", {}))
        self.assertFalse(self.pipe.add_loader("nope", "console", {}))


class ExecuteTests(Base):
    def test_missing_pipeline(self):
        self.assertEqual(self.pipe.execute_pipeline("nope"), {"error": "Pipeline not found"})

    def test_success_with_components(self):
        pid = self.make_pipeline()
        self.pipe.register_extractor("src", lambda c: [{"n": 1}, {"n": 2}])
        self.pipe.register_transformer("keep", lambda d, c: [x for x in d if x["n"] > 1])
        self.pipe.register_loader("sink", lambda d, c: True)
        self.pipe.add_extractor(pid, "src", {})
        self.pipe.add_transformer(pid, "keep", {})
        self.pipe.add_loader(pid, "sink", {})
        out = self.pipe.execute_pipeline(pid)
        self.assertEqual(out["status"], dp.PipelineStatus.COMPLETED)
        self.assertEqual(out["records_processed"], 1)
        self.assertEqual(self.pipe.get_pipeline_status(pid)["run_count"], 1)

    def test_unknown_component_types_skipped(self):
        pid = self.make_pipeline()
        self.pipe.add_extractor(pid, "ghost", {})
        self.pipe.add_transformer(pid, "ghost", {})
        self.pipe.add_loader(pid, "ghost", {})
        out = self.pipe.execute_pipeline(pid)
        self.assertEqual(out["status"], dp.PipelineStatus.COMPLETED)

    def test_loader_false_marks_failed(self):
        pid = self.make_pipeline()
        self.pipe.register_loader("bad", lambda d, c: False)
        self.pipe.add_loader(pid, "bad", {})
        out = self.pipe.execute_pipeline(pid)
        self.assertEqual(out["status"], dp.PipelineStatus.FAILED)

    def test_exception_path(self):
        pid = self.make_pipeline()
        self.pipe.register_transformer("boom", lambda d, c: (_ for _ in ()).throw(RuntimeError("x")))
        self.pipe.add_transformer(pid, "boom", {})
        out = self.pipe.execute_pipeline(pid, initial_data=[{"a": 1}])
        self.assertEqual(out["status"], dp.PipelineStatus.FAILED)
        self.assertEqual(out["error"], "x")
        status = self.pipe.get_pipeline_status(pid)
        self.assertEqual(status["error_count"], 1)


class StatusTests(Base):
    def test_status_missing(self):
        self.assertIsNone(self.pipe.get_pipeline_status("nope"))

    def test_status_before_and_after_run(self):
        pid = self.make_pipeline()
        st = self.pipe.get_pipeline_status(pid)
        self.assertIsNone(st["last_run"])
        self.pipe.execute_pipeline(pid)
        self.assertIsNotNone(self.pipe.get_pipeline_status(pid)["last_run"])

    def test_list_pipelines(self):
        self.make_pipeline()
        rows = self.pipe.list_pipelines()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "test")

    def test_run_history_filter_and_limit(self):
        p1 = self.make_pipeline()
        p2 = self.make_pipeline()
        self.pipe.execute_pipeline(p1)
        self.pipe.execute_pipeline(p2)
        self.pipe.execute_pipeline(p1)
        self.assertEqual(len(self.pipe.get_run_history()), 3)
        self.assertEqual(len(self.pipe.get_run_history(p1)), 2)
        self.assertEqual(len(self.pipe.get_run_history(limit=1)), 1)

    def test_statistics_empty_and_full(self):
        self.assertEqual(self.pipe.get_statistics()["success_rate"], 0)
        pid = self.make_pipeline()
        self.pipe.execute_pipeline(pid)
        stats = self.pipe.get_statistics()
        self.assertEqual(stats["total_pipelines"], 1)
        self.assertEqual(stats["total_runs"], 1)
        self.assertEqual(stats["successful_runs"], 1)
        self.assertEqual(stats["failed_runs"], 0)
        self.assertEqual(stats["success_rate"], 1.0)


class SingletonTests(unittest.TestCase):
    def setUp(self):
        self._saved = dp._data_pipeline
        dp._data_pipeline = None
        self.addCleanup(setattr, dp, "_data_pipeline", self._saved)

    def test_creates_once(self):
        sentinel = mock.MagicMock()
        with mock.patch.object(dp, "DataPipeline", return_value=sentinel):
            self.assertIs(dp.get_data_pipeline(), sentinel)
            self.assertIs(dp.get_data_pipeline(), sentinel)

    def test_module_wrappers(self):
        m = mock.MagicMock()
        with mock.patch.object(dp, "get_data_pipeline", return_value=m):
            dp.create_pipeline("n", "d")
            dp.add_extractor("p", "file", {})
            dp.add_transformer("p", "map", {})
            dp.add_loader("p", "console", {})
            dp.execute_pipeline("p", [{"a": 1}])
            dp.get_statistics()
        m.create_pipeline.assert_called_once_with("n", "d")
        m.add_extractor.assert_called_once_with("p", "file", {})
        m.add_transformer.assert_called_once_with("p", "map", {})
        m.add_loader.assert_called_once_with("p", "console", {})
        m.execute_pipeline.assert_called_once_with("p", [{"a": 1}])
        m.get_statistics.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
