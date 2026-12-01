import unittest

from paperwork.valueparse import parse


class ValueParseTests(unittest.TestCase):
    def test_loose_scientific_notation(self):
        parsed = parse("9.13 x 10-4")
        self.assertAlmostEqual(parsed["value"], 9.13e-4)
        self.assertIn("loose_sci_notation", parsed["flags"])

    def test_decimal_comma(self):
        parsed = parse("0,24")
        self.assertAlmostEqual(parsed["value"], 0.24)
        self.assertIn("decimal_comma", parsed["flags"])

    def test_bounds_and_approximation(self):
        self.assertEqual(parse("<5")["kind"], "bound")
        self.assertIn("upper_bound", parse("<5")["flags"])
        self.assertEqual(parse("~40")["kind"], "approx")
        self.assertIn("approximate", parse("~40")["flags"])

    def test_uncertainty_and_range(self):
        uncertain = parse("12.7 ± 3.3")
        self.assertEqual(uncertain["value"], 12.7)
        self.assertEqual(uncertain["uncertainty"], 3.3)
        interval = parse("10–20")
        self.assertEqual(interval["value"], 15)
        self.assertEqual((interval["low"], interval["high"]), (10, 20))


if __name__ == "__main__":
    unittest.main()
