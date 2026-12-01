"""Deep tests for orbit/orbit/core/dream_synthesis.py (Loop 43/4)."""
import json, os, tempfile, unittest
from unittest import mock
from orbit.orbit.core import dream_synthesis as ds

class ParseIdeasTests(unittest.TestCase):
    def test_json_list(self):
        r = ds._parse_ideas('Here: ["a", "b", "c"]')
        self.assertEqual(r, ["a", "b", "c"])
    def test_bullets(self):
        text = "1. idea one\n2. idea two\n- idea three"
        r = ds._parse_ideas(text)
        self.assertEqual(r, ["idea one", "idea two", "idea three"])
    def test_empty(self):
        self.assertEqual(ds._parse_ideas(""), [])
    def test_cap_6(self):
        text = "\n".join(f"{i}. idea {i}" for i in range(10))
        r = ds._parse_ideas(text)
        self.assertEqual(len(r), 6)
    def test_json_cap_6(self):
        r = ds._parse_ideas(str(list(range(10))))
        self.assertEqual(len(r), 6)
    def test_bad_json(self):
        r = ds._parse_ideas("not json [bad")
        self.assertEqual(r, [])

class GatherFragmentsTests(unittest.TestCase):
    def test_empty_dir(self):
        d = tempfile.mkdtemp()
        frags = ds._gather_fragments(d)
        self.assertEqual(frags, [])
    def test_with_files(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "n1.txt"), "w") as f:
            f.write("fragment one")
        frags = ds._gather_fragments(d)
        self.assertIn("fragment one", frags)
    def test_max_fragments(self):
        d = tempfile.mkdtemp()
        for i in range(20):
            with open(os.path.join(d, f"n{i}.txt"), "w") as f:
                f.write(f"frag {i}")
        frags = ds._gather_fragments(d)
        self.assertLessEqual(len(frags), 12)
    def test_file_read_error(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "bad.txt")
        with open(p, "w") as f:
            f.write("x")
        with mock.patch("builtins.open", side_effect=OSError("boom")):
            frags = ds._gather_fragments(d)
        self.assertEqual(frags, [])

class SynthesizerTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.store = os.path.join(self.d, "dreams.json")
        self.notes = os.path.join(self.d, "notes")
        os.makedirs(self.notes, exist_ok=True)

    def test_no_fragments(self):
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        r = syn.synthesize()
        self.assertEqual(r["ideas"], [])
        self.assertEqual(r["fragments_used"], 0)
        self.assertIn("note", r)
        self.assertTrue(os.path.exists(self.store))

    def test_with_fragments(self):
        with open(os.path.join(self.notes, "n1.txt"), "w") as f:
            f.write("fragment one")
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        resp = mock.MagicMock()
        resp.success = True
        resp.content = '["idea 1", "idea 2"]'
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.LLMRequest"), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.dream_synthesis.run_llm_sync", return_value=resp):
            r = syn.synthesize()
        self.assertEqual(r["ideas"], ["idea 1", "idea 2"])
        self.assertEqual(r["fragments_used"], 1)
        self.assertIsNotNone(syn.latest())

    def test_llm_fail(self):
        with open(os.path.join(self.notes, "n1.txt"), "w") as f:
            f.write("fragment one")
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.LLMRequest"), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.dream_synthesis.run_llm_sync", side_effect=RuntimeError("boom")), \
             mock.patch.object(ds, "logger") as lg:
            r = syn.synthesize()
        self.assertEqual(r["ideas"], [])
        lg.warning.assert_called()

    def test_resp_no_success(self):
        with open(os.path.join(self.notes, "n1.txt"), "w") as f:
            f.write("fragment one")
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        resp = mock.MagicMock()
        resp.success = False
        resp.content = ""
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.LLMRequest"), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.dream_synthesis.run_llm_sync", return_value=resp):
            r = syn.synthesize()
        self.assertEqual(r["ideas"], [])

    def test_load_corrupt(self):
        with open(self.store, "w") as f:
            f.write("{bad")
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        self.assertIsNone(syn.latest())

    def test_load_valid(self):
        with open(self.store, "w") as f:
            json.dump({"ideas": ["x"]}, f)
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        self.assertEqual(syn.latest(), {"ideas": ["x"]})

    def test_save_failure(self):
        syn = ds.DreamSynthesizer(store_path=self.store, notes_dir=self.notes)
        with mock.patch("builtins.open", side_effect=OSError("boom")):
            syn._save({"ideas": []})
        # no crash
        self.assertIsNone(syn.latest())  # _last not updated on failure

    def test_gather_goal_drift(self):
        import sys, types
        gd = types.ModuleType("orbit.orbit.core.goal_drift")
        gd.get_goal_drift = lambda: types.SimpleNamespace(report=lambda: {"goals": [{"goal": "g1"}]})
        sys.modules["orbit.orbit.core.goal_drift"] = gd
        sys.modules["orbit.orbit.core"].goal_drift = gd
        try:
            frags = ds._gather_fragments(self.notes)
            self.assertTrue(any("Goal: g1" in f for f in frags))
        finally:
            del sys.modules["orbit.orbit.core.goal_drift"]
            del sys.modules["orbit.orbit.core"].goal_drift

    def test_gather_smart_memory(self):
        import sys, types
        sm = types.ModuleType("orbit.orbit.core.smart_memory")
        sm.get_smart_memory = lambda: types.SimpleNamespace(get_stats=lambda: {"topics": ["t1", "t2"]})
        sys.modules["orbit.orbit.core.smart_memory"] = sm
        sys.modules["orbit.orbit.core"].smart_memory = sm
        try:
            frags = ds._gather_fragments(self.notes)
            self.assertTrue(any("Topic: t1" in f for f in frags))
        finally:
            del sys.modules["orbit.orbit.core.smart_memory"]
            del sys.modules["orbit.orbit.core"].smart_memory

    def test_parse_bad_json(self):
        # JSON list parse fails -> falls back to bullets
        r = ds._parse_ideas("1. idea a\n[bad json")
        self.assertIn("idea a", r)

    def test_singleton(self):
        ds._synth = None
        a = ds.get_dream_synthesizer(); b = ds.get_dream_synthesizer()
        self.assertIs(a, b)
        ds._synth = None

if __name__ == "__main__":
    unittest.main()
