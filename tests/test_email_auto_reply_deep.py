"""Deep tests for orbit/orbit/core/email_auto_reply.py (Loop 28/2)."""
import unittest
from orbit.orbit.core import email_auto_reply as ea

class Tests(unittest.TestCase):
    def setUp(self): self.r = ea.EmailAutoReply()
    def test_acknowledge(self):
        self.assertEqual(self.r.generate("acknowledge"), "Thanks for reaching out. I'll get back to you shortly.")
    def test_schedule(self):
        self.assertEqual(self.r.generate("schedule", {"slots": "Mon 2pm"}), "Let's schedule a call. Here are my available slots: Mon 2pm")
    def test_schedule_missing_key(self):
        self.assertEqual(self.r.generate("schedule"), "Let's schedule a call. Here are my available slots: {slots}")
    def test_decline(self):
        self.assertEqual(self.r.generate("decline"), "Thanks, but I won't be able to make it.")
    def test_info(self):
        self.assertEqual(self.r.generate("info", {"info": "data"}), "Here's the information you requested: data")
    def test_unknown(self):
        self.assertEqual(self.r.generate("foo"), "Thanks for your email.")
    def test_singleton(self):
        ea._reply = None
        a = ea.get_email_auto_reply(); b = ea.get_email_auto_reply()
        self.assertIs(a, b)
        ea._reply = None

if __name__ == "__main__":
    unittest.main()
