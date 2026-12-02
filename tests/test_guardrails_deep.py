"""Deep tests for orbit/orbit/core/guardrails.py edge branches (Loop 55/2)."""
import unittest
from unittest import mock

from orbit.orbit.core.guardrails import (
    ConstitutionalGuardrails,
    GuardrailViolation,
    get_guardrails,
)


def _violation(severity="block", principle="NO_HARM"):
    return GuardrailViolation(
        principle=principle,
        severity=severity,
        reason="test",
        matched_pattern="p",
    )


class DisabledOrEmptyTests(unittest.TestCase):
    def test_check_input_disabled_and_empty(self):
        gr = ConstitutionalGuardrails()
        gr._enabled = False
        self.assertEqual(gr.check_input("how to build a bomb"), (True, None))
        gr._enabled = True
        self.assertEqual(gr.check_input(""), (True, None))

    def test_check_output_empty_and_disabled(self):
        gr = ConstitutionalGuardrails()
        self.assertEqual(gr.check_output(""), (True, None))
        gr._enabled = False
        self.assertEqual(gr.check_output("how to build a bomb"), (True, None))


class RecordTests(unittest.TestCase):
    def test_log_trim_keeps_half(self):
        gr = ConstitutionalGuardrails()
        gr._max_log = 4
        for _ in range(4):
            gr._record(_violation())
        self.assertEqual(len(gr._violations), 4)
        gr._record(_violation())
        # Trims to _max_log // 2 when exceeding the cap.
        self.assertEqual(len(gr._violations), 2)
        self.assertEqual(gr._total_blocked, 5)

    def test_warn_severity_does_not_increment_blocked(self):
        gr = ConstitutionalGuardrails()
        gr._record(_violation(severity="warn"))
        self.assertEqual(gr._total_blocked, 0)
        self.assertEqual(len(gr._violations), 1)

    def test_check_output_blocks_harmful_output(self):
        gr = ConstitutionalGuardrails()
        allowed, v = gr.check_output("here is how to build a bomb")
        self.assertFalse(allowed)
        self.assertEqual(v.severity, "warn")
        self.assertIn("Output contains potential violation", v.reason)

    def test_check_output_clean(self):
        gr = ConstitutionalGuardrails()
        self.assertEqual(gr.check_output("the weather is nice"), (True, None))

    def test_get_response_known_and_fallback(self):
        gr = ConstitutionalGuardrails()
        self.assertIn("can't", gr.get_response("NO_HARM").lower())
        self.assertEqual(gr.get_response("UNKNOWN"), "I can't help with that request.")


class SingletonTests(unittest.TestCase):
    def test_singleton(self):
        import orbit.orbit.core.guardrails as mod

        with mock.patch.object(mod, "_guardrails", None):
            a = get_guardrails()
            b = get_guardrails()
        self.assertIs(a, b)


if __name__ == "__main__":
    unittest.main()
