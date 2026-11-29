"""Deep tests for orbit/orbit/random_utils.py (Loop 26/1)."""
import random, unittest
from unittest import mock
from orbit.orbit import random_utils as ru

class CoinFlipTests(unittest.TestCase):
    def test(self):
        with mock.patch("random.choice", return_value="Heads"):
            self.assertIn("Heads", ru.coin_flip())
        with mock.patch("random.choice", return_value="Tails"):
            self.assertIn("Tails", ru.coin_flip())

class DiceRollTests(unittest.TestCase):
    def test_single(self):
        with mock.patch("random.randint", return_value=4):
            self.assertEqual(ru.dice_roll(6, 1), "🎲 **4** (d6)")
    def test_multi(self):
        with mock.patch("random.randint", side_effect=[1,2,3]):
            r = ru.dice_roll(6, 3)
            self.assertIn("= **6**", r)
    def test_cap_count(self):
        with mock.patch("random.randint", return_value=1):
            r = ru.dice_roll(6, 20)
            self.assertIn("x10", r)

class RandomNumberTests(unittest.TestCase):
    def test(self):
        with mock.patch("random.randint", return_value=50):
            self.assertEqual(ru.random_number(1, 100), "🔢 **50** (1-100)")

class PickOptionTests(unittest.TestCase):
    def test_empty(self):
        self.assertIn("Koi options", ru.pick_option([]))
    def test_pick(self):
        with mock.patch("random.choice", return_value="pizza"):
            self.assertIn("pizza", ru.pick_option(["pizza","burger"]))

class YesNoTests(unittest.TestCase):
    def test_with_question(self):
        with mock.patch("random.choice", return_value=("✅ Haan","✅ Yes")):
            r = ru.yes_no("will it rain")
            self.assertIn("will it rain", r)
    def test_no_question(self):
        with mock.patch("random.choice", return_value=("✅ Haan","✅ Yes")):
            r = ru.yes_no()
            self.assertTrue(r.startswith("✅ Haan!"))

class LuckyNumberTests(unittest.TestCase):
    def test_with_name(self):
        with mock.patch("random.randint", return_value=7):
            self.assertIn("Vikas", ru.lucky_number("Vikas"))
    def test_without(self):
        with mock.patch("random.randint", return_value=7):
            self.assertIn("Aapka", ru.lucky_number())

class ParseTextTests(unittest.TestCase):
    def test_coin(self):
        r = ru.parse_text("flip a coin")
        self.assertEqual(r["type"], "coin")
    def test_dice(self):
        r = ru.parse_text("roll dice d6")
        self.assertEqual(r["type"], "dice")
    def test_dice_count(self):
        r = ru.parse_text("2 dice roll")
        self.assertEqual(r["type"], "dice")
    def test_pick(self):
        r = ru.parse_text("pick between pizza, burger, pasta")
        self.assertEqual(r["type"], "pick")
    def test_lucky(self):
        r = ru.parse_text("lucky number for Vikas")
        self.assertEqual(r["type"], "lucky")
    def test_number_range(self):
        r = ru.parse_text("random number 1 to 10")
        self.assertEqual(r["type"], "number")
    def test_number_default(self):
        r = ru.parse_text("random number")
        self.assertEqual(r["type"], "number")
    def test_yesno(self):
        r = ru.parse_text("yes or no decide")
        self.assertEqual(r["type"], "yesno")
    def test_unknown(self):
        r = ru.parse_text("blah blah")
        self.assertEqual(r["type"], "unknown")

class FormatResultTests(unittest.TestCase):
    def test_unknown(self):
        d = {"type":"unknown","result":"msg"}
        self.assertEqual(ru.format_result(d), "msg")
    def test_other(self):
        d = {"type":"coin","result":"flip"}
        self.assertEqual(ru.format_result(d), "flip")

if __name__ == "__main__":
    unittest.main()
