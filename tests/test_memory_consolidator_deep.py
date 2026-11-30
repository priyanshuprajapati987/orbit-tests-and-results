"""Deep tests for orbit/orbit/core/memory_consolidator.py (Loop 30/1)."""
import unittest
from orbit.orbit.core import memory_consolidator as mc

class Tests(unittest.TestCase):
    def test_imports(self):
        self.assertTrue(hasattr(mc, "MemoryConsolidation"))
        self.assertTrue(hasattr(mc, "MemoryConsolidator"))
        self.assertIs(mc.MemoryConsolidator, mc.MemoryConsolidation)
        self.assertTrue(hasattr(mc, "get_consolidator"))
        self.assertTrue(hasattr(mc, "get_memory_consolidation"))
        self.assertTrue(hasattr(mc, "consolidate_memories"))
        self.assertTrue(hasattr(mc, "search_facts"))
        self.assertTrue(hasattr(mc, "get_consolidation_stats"))
    def test_consolidator_callable(self):
        self.assertTrue(callable(mc.get_consolidator))

if __name__ == "__main__":
    unittest.main()
