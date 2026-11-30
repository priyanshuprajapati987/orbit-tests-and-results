"""Deep tests for orbit/orbit/core/doc_summarizer.py (Loop 29/1)."""
import unittest
from orbit.orbit.core import doc_summarizer as ds

class Tests(unittest.TestCase):
    def setUp(self): self.s = ds.DocumentSummarizer()
    def test_short_text(self):
        text = "Hello world. How are you."
        self.assertEqual(self.s.summarize(text, 3), text)
    def test_summarize(self):
        text = "The cat sat on the mat. The dog ran fast. Birds flew high. Fish swam deep. Sun shone bright."
        r = self.s.summarize(text, 2)
        self.assertTrue(isinstance(r, str))
        self.assertLessEqual(len(r.split(".")), 4)
    def test_num_sentences(self):
        text = "A. B. C. D. E."
        r = self.s.summarize(text, 1)
        self.assertTrue(isinstance(r, str))
    def test_singleton(self):
        ds._summarizer = None
        a = ds.get_document_summarizer(); b = ds.get_document_summarizer()
        self.assertIs(a, b)
        ds._summarizer = None

if __name__ == "__main__":
    unittest.main()
