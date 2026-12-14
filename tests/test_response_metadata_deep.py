"""Deep tests for orbit/orbit/core/response_metadata.py.

The module is the transparency envelope for chat responses and must be
fail-open: every helper is exercised against junk input and forced failures.
"""

import unittest
from unittest import mock

from orbit.core import response_metadata as rm


class _BadStr:
    def __str__(self):
        raise RuntimeError("no str")


class _BadGet(dict):
    def get(self, key, default=None):
        if key == "boom":
            raise RuntimeError("get boom")
        return super().get(key, default)


class _BadList(list):
    def __iter__(self):
        raise RuntimeError("iter boom")


class _BadBool:
    def __bool__(self):
        raise RuntimeError("bool boom")


class _BadIter:
    def __bool__(self):
        return True

    def __iter__(self):
        raise RuntimeError("iter boom")


class _BadStripStr(str):
    def strip(self):
        raise RuntimeError("strip boom")


class _BadDict(dict):
    def __setitem__(self, key, value):
        raise RuntimeError("setitem boom")


class ClipTests(unittest.TestCase):
    def test_clip_none_and_passthrough(self):
        self.assertEqual(rm._clip(None), "")
        self.assertEqual(rm._clip(123), "123")
        self.assertEqual(rm._clip("  padded  "), "padded")

    def test_clip_enforces_limit(self):
        self.assertEqual(len(rm._clip("x" * 500)), 200)
        self.assertEqual(rm._clip("abcdef", limit=3), "abc")

    def test_clip_never_raises(self):
        self.assertEqual(rm._clip(_BadStr()), "")


class FirstStrTests(unittest.TestCase):
    def test_first_non_empty_wins(self):
        self.assertEqual(rm._first_str({"title": "  T  ", "name": "N"}, ("title", "name")), "T")
        self.assertEqual(rm._first_str({"name": "N"}, ("title", "name")), "N")

    def test_missing_keys_yield_empty(self):
        self.assertEqual(rm._first_str({}, ("title", "name")), "")

    def test_bad_get_is_skipped(self):
        self.assertEqual(rm._first_str(_BadGet({"name": "N"}), ("boom", "name")), "N")

    def test_outer_exception_returns_empty(self):
        self.assertEqual(rm._first_str({}, None), "")


class FlattenTests(unittest.TestCase):
    def test_flattens_one_level(self):
        self.assertEqual(rm._flatten((["a"], "b", ("c",))), ["a", "b", "c"])

    def test_bad_iterable_is_skipped(self):
        self.assertEqual(rm._flatten((_BadList([1]),)), [])


class CollectSourcesTests(unittest.TestCase):
    def test_limit_zero_returns_empty(self):
        self.assertEqual(rm.collect_sources(["a", "b"], limit=0), [])

    def test_invalid_limit_falls_back_to_default(self):
        self.assertEqual(len(rm.collect_sources(["a"], limit=True)), 1)
        self.assertEqual(len(rm.collect_sources(["a"], limit=-3)), 1)
        self.assertEqual(len(rm.collect_sources(["a"], limit="x")), 1)

    def test_string_source_normalized(self):
        out = rm.collect_sources("  Example  ")
        self.assertEqual(out, [{"title": "Example", "url": "", "source": "unknown"}])

    def test_empty_strings_skipped(self):
        self.assertEqual(rm.collect_sources("   ", "", None), [])

    def test_dict_source_normalized(self):
        out = rm.collect_sources({"name": "N", "href": "http://x", "provider": "P"})
        self.assertEqual(out, [{"title": "N", "url": "http://x", "source": "P"}])

    def test_nested_list_is_flattened_one_level_only(self):
        # One level is flattened; a still-nested list is junk and skipped.
        out = rm.collect_sources(["a", ["b"]])
        self.assertEqual([s["title"] for s in out], ["a"])

    def test_junk_skipped(self):
        self.assertEqual(rm.collect_sources(None, 42, True, object()), [])

    def test_dedupe_by_title_and_url(self):
        out = rm.collect_sources([{"title": "T", "url": "U"}, {"title": "T", "url": "U"}])
        self.assertEqual(len(out), 1)

    def test_limit_caps_output(self):
        out = rm.collect_sources([f"s{i}" for i in range(20)], limit=3)
        self.assertEqual(len(out), 3)

    def test_per_item_failure_is_skipped(self):
        with mock.patch.object(rm, "_clip", side_effect=RuntimeError("clip broke")):
            self.assertEqual(rm.collect_sources(["a", "b"]), [])

    def test_outer_failure_returns_empty(self):
        with mock.patch.object(rm, "_flatten", side_effect=RuntimeError("flatten broke")):
            self.assertEqual(rm.collect_sources(["a"]), [])


class BuildMetadataTests(unittest.TestCase):
    def test_agents_deduped_in_order(self):
        meta = rm.build_metadata(
            {"agent": "A", "auto_agent": "B"},
            agents=["A", "C", "", None, 7],
        )
        self.assertEqual(meta["agents"], ["A", "B", "C"])

    def test_agents_bool_failure_falls_back(self):
        meta = rm.build_metadata({"agent": "A"}, agents=_BadBool())
        self.assertEqual(meta["agents"], ["A"])

    def test_agents_bad_label_skipped(self):
        meta = rm.build_metadata({"agent": "A"}, agents=[_BadStripStr("B")])
        self.assertEqual(meta["agents"], ["A"])

    def test_tools_string_passthrough(self):
        self.assertEqual(rm.build_metadata({"tools_used": "  shell  "})["tools"], ["shell"])
        self.assertEqual(rm.build_metadata({"tools_used": "   "})["tools"], [])
        self.assertEqual(rm.build_metadata({"tools_used": ["a", 1]})["tools"], ["a", "1"])
        self.assertEqual(rm.build_metadata({"tools_used": []})["tools"], [])

    def test_tools_iterable_failure_is_caught(self):
        self.assertEqual(rm.build_metadata({"tools_used": _BadIter()})["tools"], [])

    def test_sources_explicit_kwarg_wins(self):
        meta = rm.build_metadata(
            {"sources": [{"title": "from-result"}]}, sources=[{"title": "explicit"}]
        )
        self.assertEqual(meta["sources"][0]["title"], "explicit")

    def test_sources_fallbacks(self):
        self.assertEqual(rm.build_metadata({"citations": ["c"]})["sources"][0]["title"], "c")
        self.assertEqual(
            rm.build_metadata({"search_results": ["s"]})["sources"][0]["title"], "s"
        )
        self.assertEqual(rm.build_metadata({})["sources"], [])

    def test_scalars_passthrough(self):
        meta = rm.build_metadata(
            {
                "latency_ms": 12,
                "confidence": 0.8,
                "model": "m",
                "provider": "p",
                "engine": "e",
                "query_type": "q",
            }
        )
        self.assertEqual(meta["time_ms"], 12)
        self.assertEqual(meta["confidence"], 0.8)
        self.assertEqual(meta["model"], "m")
        self.assertEqual(meta["provider"], "p")
        self.assertEqual(meta["engine"], "e")
        self.assertEqual(meta["query_type"], "q")

    def test_trace_id_prefers_underscore_key(self):
        self.assertEqual(
            rm.build_metadata({"_trace_id": "a", "trace_id": "b"})["trace_id"], "a"
        )
        self.assertEqual(rm.build_metadata({"trace_id": "b"})["trace_id"], "b")

    def test_existing_metadata_key_is_dropped(self):
        meta = rm.build_metadata({"metadata": {"nested": True}, "agent": "A"})
        self.assertNotEqual(meta, {"nested": True})
        self.assertNotIn("nested", meta)

    def test_non_dict_result_is_tolerated(self):
        meta = rm.build_metadata("not a dict")
        self.assertEqual(meta["agents"], [])

    def test_failure_returns_fresh_minimal_envelope(self):
        with mock.patch.object(rm, "collect_sources", side_effect=RuntimeError("boom")):
            first = rm.build_metadata({"agent": "A"})
            second = rm.build_metadata({"agent": "A"})
        self.assertEqual(set(first), set(rm._MINIMAL_ENVELOPE))
        self.assertEqual(first["agents"], [])
        self.assertIsNot(first["agents"], second["agents"])
        self.assertIsNot(first["sources"], second["sources"])


class AttachTests(unittest.TestCase):
    def test_non_dict_passthrough(self):
        self.assertEqual(rm.attach("nope"), "nope")
        self.assertIsNone(rm.attach(None))

    def test_attach_sets_envelope(self):
        result = rm.attach({"agent": "A", "result": "r"})
        self.assertEqual(result["metadata"]["agents"], ["A"])
        self.assertEqual(result["result"], "r")

    def test_attach_is_idempotent(self):
        result = {"agent": "A"}
        rm.attach(result)
        rm.attach(result)
        self.assertNotIn("metadata", result["metadata"])
        self.assertEqual(result["metadata"]["agents"], ["A"])

    def test_attach_unexpected_kwarg_keeps_shape(self):
        result = rm.attach({"agent": "A"}, bogus=1)
        self.assertEqual(set(result["metadata"]), set(rm._MINIMAL_ENVELOPE))
        self.assertEqual(result["metadata"]["agents"], [])

    def test_attach_setitem_failure_is_swallowed(self):
        result = _BadDict({"agent": "A"})
        with mock.patch.object(rm, "build_metadata", side_effect=RuntimeError("boom")):
            out = rm.attach(result)
        self.assertIs(out, result)


if __name__ == "__main__":
    unittest.main()
