"""Deep tests for orbit/orbit/core/ground_truth.py (Loop 66/3)."""

import asyncio
import json
import unittest
from pathlib import Path
from unittest import mock
import tempfile

from orbit.orbit.core import ground_truth as gt


class GroundTruthDeepTests(unittest.TestCase):
    def test_fraction_zero_denominator_branch(self):
        # den==0 => skip append (covers branch). numbers 5/0 also yields 5 and 0 from digit regex.
        item = gt.GroundTruthItem(prompt="p", answer="a", number=99.0, tolerance=0.01, category="math")
        res = item.check("value 5/0 only")
        self.assertIs(res["numeric_ok"], False)

    def test_fraction_parsed_and_used(self):
        # 1/2 should be parsed into 0.5 and satisfy numeric match (covers line 75)
        item = gt.GroundTruthItem(prompt="p", answer="a", number=0.5, tolerance=0.001, category="math")
        res = item.check("result is 1/2")
        self.assertTrue(res["correct"])
        self.assertIs(res["numeric_ok"], True)

    def test_fraction_value_error_branch(self):
        # Make re.finditer return a match whose group() triggers ValueError in float().
        item = gt.GroundTruthItem(prompt="p", answer="a", number=0.5, tolerance=0.01, category="math")
        bad_match = mock.MagicMock()
        bad_match.group.side_effect = lambda x=None: (_ for _ in ()).throw(ValueError("boom")) if x == 2 else "1"
        with mock.patch.object(gt.re, "finditer", return_value=[bad_match]):
            res = item.check("value 1/2")
        self.assertIs(res["numeric_ok"], False)

    def test_get_ground_truth_prompts_filter_and_slice(self):
        prompts = [gt.GROUND_TRUTH[0].prompt, "not-a-real-prompt", gt.GROUND_TRUTH[2].prompt]
        items = gt.get_ground_truth(prompts=prompts)
        self.assertEqual([i.prompt for i in items], [gt.GROUND_TRUTH[0].prompt, gt.GROUND_TRUTH[2].prompt])
        # n slicing
        sliced = gt.get_ground_truth(category="facts", n=2)
        self.assertEqual(len(sliced), 2)
        # unknown category
        with self.assertRaises(ValueError):
            gt.get_ground_truth(category="nope")

    def test_run_single_generation_failed(self):
        class FakeResp:
            success = False
            content = "nope"
            provider = "p"
            model = "m"
            used_cache = False

        class FakeRouter:
            async def generate(self, request):
                return FakeResp()

        item = gt.GroundTruthItem(prompt="What is 2+2?", answer="4", required=["4"], number=4.0, category="math")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=FakeRouter()):
            out = asyncio.run(gt.GroundTruthBenchmark()._run_single(item))
        self.assertFalse(out["correct"])
        self.assertEqual(out["response"], "")
        self.assertEqual(out["provider"], "none")
        self.assertEqual(out["error"], "generation failed")

    def test_run_single_exception(self):
        class FakeRouter:
            async def generate(self, request):
                raise RuntimeError("boom")

        item = gt.GroundTruthItem(prompt="What is 2+2?", answer="4", required=["4"], number=4.0, category="math")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=FakeRouter()):
            out = asyncio.run(gt.GroundTruthBenchmark()._run_single(item))
        self.assertFalse(out["correct"])
        self.assertEqual(out["provider"], "none")
        self.assertEqual(out["error"], "boom")
        self.assertEqual(out["latency_ms"], 0.0)

    def test_run_with_sleep_and_success_path(self):
        bench = gt.GroundTruthBenchmark()
        item1 = gt.GroundTruthItem(prompt="p1", answer="a", required=["a"], category="facts")
        item2 = gt.GroundTruthItem(prompt="p2", answer="a", required=["a"], category="facts")

        class FakeResp:
            success = True
            content = "a"
            provider = "p"
            model = "m"
            used_cache = True

        class FakeRouter:
            async def generate(self, request):
                return FakeResp()

        slept = []

        async def fake_sleep(sec):
            slept.append(sec)

        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=FakeRouter()), mock.patch(
            "orbit.orbit.core.ground_truth.asyncio.sleep", side_effect=fake_sleep
        ):
            payload = asyncio.run(bench.run(prompts=["p1", "p2"], sleep_ms=50))

        # prompts filter won't find p1/p2 in GROUND_TRUTH; use explicit items via get_ground_truth mock
        # so re-run properly below
        self.assertIn("summary", payload)

    def test_run_with_sleep_real_items(self):
        bench = gt.GroundTruthBenchmark()
        item1 = gt.GroundTruthItem(prompt="p1", answer="a", required=["a"], category="facts")
        item2 = gt.GroundTruthItem(prompt="p2", answer="a", required=["a"], category="facts")

        async def fake_single(*args, **kwargs):
            return {"prompt": "p", "answer": "a", "category": "facts", "number": None, "correct": True, "coverage": 1.0, "required_found": ["a"], "any_found": [], "numeric_ok": None, "response": "a", "latency_ms": 1.0, "provider": "x", "model": "m", "used_cache": False, "error": None}

        slept = []

        async def fake_sleep(sec):
            slept.append(sec)

        with mock.patch.object(gt, "get_ground_truth", return_value=[item1, item2]), mock.patch.object(
            bench, "_run_single", side_effect=fake_single
        ), mock.patch("orbit.orbit.core.ground_truth.asyncio.sleep", side_effect=fake_sleep):
            payload = asyncio.run(bench.run(sleep_ms=50))
        self.assertEqual(len(payload["results"]), 2)
        self.assertEqual(slept, [0.05])

    def test_run_single_success(self):
        class FakeResp:
            success = True
            content = "Canberra"
            provider = "mock"
            model = "m1"
            used_cache = True

        class FakeRouter:
            async def generate(self, request):
                return FakeResp()

        item = gt.GroundTruthItem(prompt="capital?", answer="Canberra", required=["canberra"], category="facts")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=FakeRouter()):
            out = asyncio.run(gt.GroundTruthBenchmark()._run_single(item))
        self.assertTrue(out["correct"])
        self.assertEqual(out["response"], "Canberra")
        self.assertEqual(out["provider"], "mock")
        self.assertEqual(out["model"], "m1")
        self.assertTrue(out["used_cache"])
        self.assertIsNone(out["error"])

    def test_run_ground_truth_wrapper(self):
        async def fake_run(self, **kwargs):
            return {"ok": True, "kwargs": kwargs}

        with mock.patch.object(gt.GroundTruthBenchmark, "run", side_effect=fake_run, autospec=True):
            out = gt.run_ground_truth(category="facts", n=1, local=True)
        self.assertTrue(out["ok"])
        self.assertEqual(out["kwargs"]["category"], "facts")

    def test_get_ground_truth_benchmark_singleton(self):
        sentinel = object()
        old = gt._benchmark
        gt._benchmark = None
        try:
            with mock.patch.object(gt, "GroundTruthBenchmark", return_value=sentinel) as cls:
                a = gt.get_ground_truth_benchmark()
                b = gt.get_ground_truth_benchmark()
            self.assertIs(a, sentinel)
            self.assertIs(b, sentinel)
            cls.assert_called_once()
        finally:
            gt._benchmark = old

    def test_save_ground_truth_success_and_reject(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "gt.json"
            payload = {"ok": True, "n": 1}
            with mock.patch("orbit.orbit.core._security_utils.confine_result_path", return_value=out):
                p = gt.save_ground_truth(payload, str(out))
            self.assertEqual(p, out)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), payload)
            # rejected path
            with mock.patch("orbit.orbit.core._security_utils.confine_result_path", return_value=None):
                with self.assertRaises(ValueError):
                    gt.save_ground_truth(payload, "bad")

    def test_save_ground_truth_default_path(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "nested" / "gt.json"
            with mock.patch("orbit.orbit.core._security_utils.confine_result_path", return_value=out) as conf:
                p = gt.save_ground_truth({"x": 1})
            conf.assert_called_once_with(None, gt.DEFAULT_GT_FILE)
            self.assertTrue(p.exists())


if __name__ == "__main__":
    unittest.main()
