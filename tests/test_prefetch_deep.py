"""Deep tests for orbit/orbit/core/prefetch.py (Loop 38/2)."""
import json, os, tempfile, unittest
from unittest import mock
from orbit.orbit.core import prefetch as pf

class Tests(unittest.TestCase):
    def _tmp(self):
        return os.path.join(tempfile.mkdtemp(), "pf.json")

    def test_load_missing(self):
        p = pf.Prefetch(store_path=self._tmp())
        self.assertEqual(p.get("x"), None)

    def test_load_existing(self):
        p = self._tmp()
        import os as _os
        _os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump({"t": "brief"}, f)
        pf_ = pf.Prefetch(store_path=p)
        self.assertEqual(pf_.get("t"), "brief")

    def test_load_corrupt(self):
        p = self._tmp()
        import os as _os
        _os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("{bad")
        pf_ = pf.Prefetch(store_path=p)
        self.assertEqual(pf_.get("t"), None)

    def test_load_non_dict(self):
        p = self._tmp()
        import os as _os
        _os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump([1, 2], f)
        pf_ = pf.Prefetch(store_path=p)
        self.assertEqual(pf_.get("t"), None)

    def test_run_cached(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        pf_._cache["t"] = "cached brief"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.prefetch.run_llm_sync") as rls:
            r = pf_.run(["t"])
        self.assertEqual(r, {"t": "cached brief"})
        rls.assert_not_called()

    def test_run_generate(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "new brief"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.prefetch.run_llm_sync", return_value=resp):
            r = pf_.run(["t1"])
        self.assertEqual(r, {"t1": "new brief"})
        self.assertEqual(pf_.get("t1"), "new brief")

    def test_run_empty_brief(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        resp = mock.MagicMock()
        resp.success = False
        resp.content = ""
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.prefetch.run_llm_sync", return_value=resp):
            r = pf_.run(["t1"])
        self.assertEqual(r, {})
        self.assertIsNone(pf_.get("t1"))

    def test_run_exception(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.prefetch.run_llm_sync", side_effect=RuntimeError("boom")), \
             mock.patch.object(pf, "logger") as lg:
            r = pf_.run(["t1"])
        self.assertEqual(r, {})
        lg.debug.assert_called()

    def test_run_empty_topic(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router):
            r = pf_.run(["", "  ", None])
        self.assertEqual(r, {})

    def test_run_none_topics(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=mock.MagicMock()):
            r = pf_.run(None)
        self.assertEqual(r, {})

    def test_reset(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        pf_._cache["t"] = "b"
        pf_.reset()
        self.assertIsNone(pf_.get("t"))

    def test_save_failure(self):
        p = self._tmp()
        pf_ = pf.Prefetch(store_path=p)
        with mock.patch("builtins.open", side_effect=OSError("boom")):
            pf_._save()
        # no crash

    def test_singleton(self):
        pf._store = None
        a = pf.get_prefetch(); b = pf.get_prefetch()
        self.assertIs(a, b)
        pf._store = None

if __name__ == "__main__":
    unittest.main()
