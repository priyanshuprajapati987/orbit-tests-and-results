"""Deep tests for orbit/orbit/core/self_extend.py (Loop 37/2)."""
import os, tempfile, unittest
from unittest import mock
from orbit.orbit.core import self_extend as se

class Tests(unittest.TestCase):
    def test_empty_description(self):
        self.assertEqual(se.propose(""), {"ok": False, "error": "empty description"})
        self.assertEqual(se.propose("   "), {"ok": False, "error": "empty description"})

    def test_draft_failed(self):
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=None):
            r = se.propose("do something")
        self.assertEqual(r, {"ok": False, "error": "draft failed"})

    def test_exception(self):
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", side_effect=RuntimeError("boom")), \
             mock.patch.object(se, "logger") as lg:
            r = se.propose("do something")
        self.assertEqual(r, {"ok": False, "error": "draft failed"})
        lg.debug.assert_called()

    def test_strip_fences(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "```python\nprint('hi')\n```"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=tempfile.mkdtemp()):
            r = se.propose("do something")
        self.assertTrue(r["ok"])
        self.assertEqual(r["compiles"], True)
        self.assertIn("print", r["code"])

    def test_valid_code(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "def run(**kwargs):\n    return {'ok': True}\n"
        router = mock.MagicMock()
        d = tempfile.mkdtemp()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=d):
            r = se.propose("do something", name="my-tool")
        self.assertTrue(r["ok"])
        self.assertEqual(r["name"], "my_tool")
        self.assertTrue(r["compiles"])
        self.assertEqual(r["compile_error"], "")
        self.assertTrue(os.path.exists(r["staged_path"]))

    def test_invalid_code(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "def run(:\n    pass\n"
        router = mock.MagicMock()
        d = tempfile.mkdtemp()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=d):
            r = se.propose("do something")
        self.assertTrue(r["ok"])
        self.assertFalse(r["compiles"])
        self.assertTrue(r["compile_error"])

    def test_write_validation_fail(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "code"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=resp), \
             mock.patch("tempfile.mkdtemp", return_value="/nonexistent/path"), \
             mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=tempfile.mkdtemp()):
            r = se.propose("do something")
        # validation write failed -> returns error
        self.assertFalse(r["ok"])
        self.assertIn("validation write failed", r["error"])

    def test_proposed_dir(self):
        d = tempfile.mkdtemp()
        with mock.patch("orbit.orbit.core.runtime_paths.orbit_data_dir", return_value=d):
            pd = se._proposed_dir()
        self.assertTrue(os.path.isdir(pd))

    def test_list_proposed(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "a.py"), "w") as f:
            f.write("x")
        with mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=d):
            r = se.list_proposed()
        self.assertEqual(r, ["a.py"])

    def test_list_proposed_error(self):
        with mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value="/nonexistent"):
            r = se.list_proposed()
        self.assertEqual(r, [])

    def test_name_sanitization(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "def run(): pass"
        router = mock.MagicMock()
        d = tempfile.mkdtemp()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=d):
            r = se.propose("x", name="  my-cool tool 99!  ")
        self.assertTrue(r["ok"])
        self.assertEqual(r["name"], "my_cool_tool_99")

    def test_name_empty_fallback(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "def run(): pass"
        router = mock.MagicMock()
        d = tempfile.mkdtemp()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.self_extend.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.self_extend._proposed_dir", return_value=d):
            r = se.propose("x", name="!!!")
        self.assertTrue(r["ok"])
        self.assertEqual(r["name"], "tool")

if __name__ == "__main__":
    unittest.main()
