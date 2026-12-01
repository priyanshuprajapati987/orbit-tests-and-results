"""Deep tests for orbit/orbit/text_utils.py (Loop 45/1)."""
import base64, hashlib, unittest
from orbit.orbit import text_utils as tu

class WordCountTests(unittest.TestCase):
    def test(self):
        r = tu.word_count("Hello world.\nSecond line.")
        self.assertEqual(r["words"], 4)
        self.assertEqual(r["characters"], 25)
        self.assertEqual(r["lines"], 2)
        self.assertEqual(r["sentences"], 2)
    def test_empty(self):
        r = tu.word_count("")
        self.assertEqual(r["words"], 0)
        self.assertEqual(r["characters"], 0)
        self.assertEqual(r["lines"], 1)
        self.assertEqual(r["sentences"], 0)

class CountFormatTests(unittest.TestCase):
    def test(self):
        r = tu.count_format({"words": 2, "characters": 5, "characters_no_space": 4, "lines": 1, "sentences": 1})
        self.assertIn("Words: 2", r)

class Base64Tests(unittest.TestCase):
    def test_encode(self):
        self.assertEqual(tu.base64_encode("hello"), base64.b64encode(b"hello").decode())
    def test_decode(self):
        self.assertEqual(tu.base64_decode(base64.b64encode(b"hello").decode()), "hello")
    def test_decode_invalid(self):
        self.assertEqual(tu.base64_decode("!!!"), "")

class HashTests(unittest.TestCase):
    def test_sha256(self):
        r = tu.hash_text("abc", "sha256")
        self.assertEqual(r["algorithm"], "sha256")
        self.assertEqual(r["hash"], hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(r["hex_length"], 64)
    def test_unknown_algo_defaults_sha256(self):
        r = tu.hash_text("abc", "nope")
        self.assertEqual(r["algorithm"], "nope")
        self.assertEqual(r["hash"], hashlib.sha256(b"abc").hexdigest())
    def test_md5(self):
        r = tu.hash_text("abc", "md5")
        self.assertEqual(r["hash"], hashlib.md5(b"abc").hexdigest())

class CaseConvertTests(unittest.TestCase):
    def test(self):
        self.assertEqual(tu.case_convert("hello world", "upper"), "HELLO WORLD")
        self.assertEqual(tu.case_convert("hello world", "lower"), "hello world")
        self.assertEqual(tu.case_convert("hello world", "title"), "Hello World")
        self.assertEqual(tu.case_convert("hello world", "capitalize"), "Hello world")
        self.assertEqual(tu.case_convert("Hello World", "swap"), "hELLO wORLD")
        self.assertEqual(tu.case_convert("hello", "foo"), "hello")

class ExtractTests(unittest.TestCase):
    def test_urls(self):
        self.assertEqual(tu.extract_urls("visit https://example.com/path and http://x.com"), ["https://example.com/path", "http://x.com"])
    def test_emails(self):
        self.assertEqual(tu.extract_emails("a@b.com c@d.org"), ["a@b.com", "c@d.org"])

class RemoveExtraSpacesTests(unittest.TestCase):
    def test(self):
        self.assertEqual(tu.remove_extra_spaces("  a   b  \n c  "), "a b c")

class SlugifyTests(unittest.TestCase):
    def test(self):
        self.assertEqual(tu.slugify("My Cool Post!"), "my-cool-post")
        self.assertEqual(tu.slugify("  hello world  "), "hello-world")

class ParseAndHandleTests(unittest.TestCase):
    def test_word_count(self):
        r = tu.parse_and_handle("word count hello world")
        self.assertEqual(r["type"], "wordcount")
    def test_base64_encode(self):
        r = tu.parse_and_handle("base64 encode hello")
        self.assertEqual(r["type"], "base64")
        self.assertIn("Base64", r["result"])
    def test_base64_decode(self):
        r = tu.parse_and_handle("base64 decode aGVsbG8=")
        self.assertEqual(r["type"], "base64")
        self.assertIn("Decoded", r["result"])
    def test_hash(self):
        r = tu.parse_and_handle("md5 hash test")
        self.assertEqual(r["type"], "hash")
    def test_case(self):
        r = tu.parse_and_handle("uppercase hello world")
        self.assertEqual(r["type"], "case")
    def test_slug(self):
        r = tu.parse_and_handle("slugify My Cool Post")
        self.assertEqual(r["type"], "slug")
    def test_urls(self):
        r = tu.parse_and_handle("extract urls https://x.com")
        self.assertEqual(r["type"], "urls")
    def test_urls_none(self):
        r = tu.parse_and_handle("extract urls hello")
        self.assertEqual(r["type"], "info")
    def test_unknown(self):
        r = tu.parse_and_handle("blah blah")
        self.assertEqual(r["type"], "unknown")

if __name__ == "__main__":
    unittest.main()
