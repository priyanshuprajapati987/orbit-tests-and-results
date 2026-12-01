"""Deep tests for orbit/orbit/core/dead_hand_policy.py (Loop 38/3)."""
import time, unittest
from orbit.orbit.core import dead_hand_policy as dp

class LoadProfileTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(dp.load_profile(), "audit")
    def test_env(self):
        with __import__("unittest.mock", fromlist=["patch"]).patch.dict("os.environ", {"ORBIT_DEADHAND_RESPONSE": "lockout"}):
            self.assertEqual(dp.load_profile(), "lockout")
    def test_explicit(self):
        self.assertEqual(dp.load_profile("restricted"), "restricted")
    def test_invalid(self):
        self.assertEqual(dp.load_profile("foo"), "audit")
    def test_env_invalid(self):
        with __import__("unittest.mock", fromlist=["patch"]).patch.dict("os.environ", {"ORBIT_DEADHAND_RESPONSE": "foo"}):
            self.assertEqual(dp.load_profile(), "audit")

class SeverityTests(unittest.TestCase):
    def test_known(self):
        self.assertEqual(dp.severity("debugger"), 1)
        self.assertEqual(dp.severity("integrity"), 3)
    def test_unknown(self):
        self.assertEqual(dp.severity("foo"), 1)

class RiskFromAttemptsTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(dp.risk_from_attempts([]), 0)
        self.assertEqual(dp.risk_from_attempts(None), 0)
    def test_within_window(self):
        now = time.time()
        attempts = [{"ts": now - 10, "kind": "integrity"}]
        self.assertEqual(dp.risk_from_attempts(attempts, now=now), 3)
    def test_outside_window(self):
        now = time.time()
        attempts = [{"ts": now - 1000, "kind": "integrity"}]
        self.assertEqual(dp.risk_from_attempts(attempts, now=now, window_sec=600), 0)
    def test_severity_field(self):
        now = time.time()
        attempts = [{"ts": now - 10, "severity": 5}]
        self.assertEqual(dp.risk_from_attempts(attempts, now=now), 5)
    def test_missing_ts(self):
        attempts = [{"kind": "integrity"}]
        self.assertEqual(dp.risk_from_attempts(attempts), 0)
    def test_bad_ts(self):
        attempts = [{"ts": "bad", "kind": "integrity"}]
        self.assertEqual(dp.risk_from_attempts(attempts), 0)
    def test_bad_severity(self):
        now = time.time()
        attempts = [{"ts": now - 10, "severity": "bad", "kind": "integrity"}]
        # int("bad") fails -> falls back to severity(kind) = 3
        with self.assertRaises(ValueError):
            dp.risk_from_attempts(attempts, now=now)

class ResponseForTests(unittest.TestCase):
    def test_none(self):
        self.assertEqual(dp.response_for(0, "audit"), "none")
        self.assertEqual(dp.response_for(-1, "audit"), "none")
    def test_audit(self):
        self.assertEqual(dp.response_for(1, "audit"), "audit")
        self.assertEqual(dp.response_for(2, "audit"), "audit")
    def test_restricted(self):
        self.assertEqual(dp.response_for(3, "restricted"), "restricted")
        self.assertEqual(dp.response_for(5, "restricted"), "restricted")
    def test_lockout(self):
        self.assertEqual(dp.response_for(6, "lockout"), "lockout")
    def test_ceiling_audit(self):
        # risk 6 would be lockout, but audit profile ceiling -> audit
        self.assertEqual(dp.response_for(6, "audit"), "audit")
    def test_ceiling_restricted(self):
        self.assertEqual(dp.response_for(6, "restricted"), "restricted")
    def test_shutdown(self):
        self.assertEqual(dp.response_for(6, "shutdown"), "shutdown")
    def test_invalid_profile(self):
        self.assertEqual(dp.response_for(3, "foo"), "audit")

class SummarizeTests(unittest.TestCase):
    def test(self):
        r = dp.summarize(3, "audit")
        self.assertEqual(r["risk"], 3)
        self.assertEqual(r["profile"], "audit")
        self.assertEqual(r["response"], "audit")
        self.assertEqual(r["restricted_at"], 3)
        self.assertEqual(r["lockout_at"], 6)
        self.assertEqual(r["window_sec"], 600)

if __name__ == "__main__":
    unittest.main()
