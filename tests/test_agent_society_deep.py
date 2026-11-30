"""Deep tests for orbit/orbit/core/agent_society.py (Loop 34/3)."""
import unittest
from unittest import mock
from orbit.orbit.core import agent_society as ag

class Tests(unittest.TestCase):
    def test_empty_question(self):
        self.assertEqual(ag.debate(""), {"ok": False, "error": "empty question", "votes": [], "synthesis": ""})
        self.assertEqual(ag.debate("   "), {"ok": False, "error": "empty question", "votes": [], "synthesis": ""})

    def test_all_agents_fail(self):
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", return_value=None):
            r = ag.debate("q")
        self.assertEqual(r["ok"], False)
        self.assertEqual(r["error"], "all agents failed")
        self.assertEqual(len(r["votes"]), 4)

    def test_success(self):
        resp = mock.MagicMock(success=True, content="answer")
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", return_value=resp):
            r = ag.debate("q")
        self.assertEqual(r["ok"], True)
        self.assertEqual(r["question"], "q")
        self.assertEqual(r["synthesis"], "answer")
        self.assertTrue(r["agreement"])
        self.assertEqual(len(r["votes"]), 4)
        for v in r["votes"]:
            self.assertTrue(v["confident"])

    def test_synthesis_fallback(self):
        resp = mock.MagicMock(success=True, content="agent answer")
        sresp = None
        router = mock.MagicMock()
        # first calls (4 agents) return resp, synthesis call returns None
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", side_effect=[resp, resp, resp, resp, None]):
            r = ag.debate("q")
        self.assertEqual(r["ok"], True)
        self.assertEqual(r["synthesis"], "")

    def test_synthesis_exception(self):
        resp = mock.MagicMock(success=True, content="agent answer")
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", side_effect=[resp, resp, resp, resp, RuntimeError("boom")]), \
             mock.patch.object(ag, "logger") as lg:
            r = ag.debate("q")
        self.assertEqual(r["ok"], True)
        self.assertEqual(r["synthesis"], "agent answer")
        lg.debug.assert_called()

    def test_agent_exception(self):
        router = mock.MagicMock()
        resp = mock.MagicMock(success=True, content="ok")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", side_effect=[RuntimeError("boom"), resp, resp, resp, resp]), \
             mock.patch.object(ag, "logger") as lg:
            r = ag.debate("q")
        self.assertEqual(r["ok"], True)
        self.assertFalse(r["votes"][0]["confident"])
        lg.debug.assert_called()

    def test_custom_personas(self):
        router = mock.MagicMock()
        resp = mock.MagicMock(success=True, content="x")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", return_value=resp):
            r = ag.debate("q", personas=[("p1", "persona1")])
        self.assertEqual(len(r["votes"]), 1)
        self.assertEqual(r["votes"][0]["persona"], "p1")

    def test_agreement_false(self):
        # one agent fails -> agreement False
        router = mock.MagicMock()
        resp = mock.MagicMock(success=True, content="ok")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.agent_society.run_llm_sync", side_effect=[None, resp, resp, resp, resp]):
            r = ag.debate("q")
        self.assertFalse(r["agreement"])

if __name__ == "__main__":
    unittest.main()
