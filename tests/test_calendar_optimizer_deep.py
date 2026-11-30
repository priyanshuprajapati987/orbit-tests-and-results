"""Deep tests for orbit/orbit/core/calendar_optimizer.py (Loop 30/3)."""
import unittest
from datetime import datetime, timedelta
from orbit.orbit.core import calendar_optimizer as co

class Tests(unittest.TestCase):
    def setUp(self): self.o = co.CalendarOptimizer()
    def test_empty_busy(self):
        slots = self.o.suggest_slots([])
        self.assertEqual(len(slots), 10)
    def test_with_busy(self):
        now = datetime.now()
        busy = [{"start": (now + timedelta(days=0, hours=9)).isoformat(),
                 "end": (now + timedelta(days=0, hours=10)).isoformat()}]
        slots = self.o.suggest_slots(busy, duration_min=30, days=1)
        self.assertTrue(isinstance(slots, list))
        self.assertLessEqual(len(slots), 10)
    def test_overlap_true(self):
        now = datetime.now()
        start = now.replace(hour=9, minute=0, second=0, microsecond=0)
        end = start + timedelta(minutes=30)
        busy = [{"start": start.isoformat(), "end": end.isoformat()}]
        self.assertTrue(self.o._overlaps(start, end, busy))
    def test_overlap_false(self):
        now = datetime.now()
        start = now.replace(hour=9, minute=0, second=0, microsecond=0)
        end = start + timedelta(minutes=30)
        busy = [{"start": (start + timedelta(hours=2)).isoformat(),
                 "end": (start + timedelta(hours=3)).isoformat()}]
        self.assertFalse(self.o._overlaps(start, end, busy))
    def test_singleton(self):
        co._optimizer = None
        a = co.get_calendar_optimizer(); b = co.get_calendar_optimizer()
        self.assertIs(a, b)
        co._optimizer = None

if __name__ == "__main__":
    unittest.main()
