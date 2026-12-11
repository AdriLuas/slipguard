"""Offline unit tests for the SlipGuard math (no network, no server).

Run:  python3 tests/test_math.py     (or: python3 -m unittest discover tests)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from slipguard import exit_quote, max_size_for_slippage  # noqa: E402


class TestExitQuote(unittest.TestCase):
    def test_hand_computed_case(self):
        # Reserve $200k -> quote side Y=$100k. Sell $10k spot value:
        # proceeds = 10000*100000/110000 = 9090.909..., slippage = 9.0909...%
        q = exit_quote(10_000, 200_000, spot_price_usd=2.0)
        self.assertAlmostEqual(q["proceeds_usd"], 9090.9090909, places=4)
        self.assertAlmostEqual(q["slippage_pct"], 9.09090909, places=6)
        self.assertAlmostEqual(q["cost_usd"], 909.0909091, places=4)
        self.assertAlmostEqual(q["tokens"], 5000.0)
        self.assertAlmostEqual(q["effective_price_usd"], 2.0 * (1 - 0.0909090909), places=9)

    def test_price_impact_formula(self):
        # S/Y = 0.1 -> impact = 1 - 1/1.1^2 = 17.355...%
        q = exit_quote(10_000, 200_000)
        self.assertAlmostEqual(q["price_impact_pct"], (1 - 1 / 1.21) * 100, places=9)

    def test_tiny_exit_near_zero_slippage(self):
        q = exit_quote(100, 10_000_000)
        self.assertLess(q["slippage_pct"], 0.01)
        self.assertGreater(q["proceeds_usd"], 99.99)

    def test_huge_exit_approaches_quote_side(self):
        # Selling far more than the pool can pay: proceeds -> Y = $50k, never above.
        q = exit_quote(10_000_000, 100_000)
        self.assertLess(q["proceeds_usd"], 50_000)
        self.assertGreater(q["proceeds_usd"], 49_000)
        self.assertGreater(q["slippage_pct"], 99)

    def test_slippage_monotonic_in_size(self):
        slips = [exit_quote(s, 500_000)["slippage_pct"] for s in (100, 1_000, 10_000, 100_000)]
        self.assertEqual(slips, sorted(slips))

    def test_deeper_pool_less_slippage(self):
        self.assertLess(exit_quote(10_000, 2_000_000)["slippage_pct"],
                        exit_quote(10_000, 200_000)["slippage_pct"])

    def test_invalid_inputs(self):
        self.assertIsNone(exit_quote(0, 100_000))
        self.assertIsNone(exit_quote(1_000, 0))
        self.assertIsNone(exit_quote(-5, 100_000))
        self.assertIsNone(exit_quote(1_000, None))


class TestMaxSize(unittest.TestCase):
    def test_hand_computed_case(self):
        # Budget 2%, reserve $200k -> Y=$100k -> S_max = .02*100000/.98 = 2040.816...
        m = max_size_for_slippage(2, 200_000, spot_price_usd=0.5)
        self.assertAlmostEqual(m["max_size_usd"], 2040.8163265, places=4)
        self.assertAlmostEqual(m["max_tokens"], 4081.632653, places=4)
        self.assertAlmostEqual(m["proceeds_at_max_usd"], m["max_size_usd"] * 0.98, places=6)

    def test_inverse_of_exit_quote(self):
        # The max size for a budget must produce exactly that slippage.
        for budget in (0.5, 1, 2, 5, 10):
            for reserve in (50_000, 1_000_000, 250_000_000):
                m = max_size_for_slippage(budget, reserve)
                q = exit_quote(m["max_size_usd"], reserve)
                self.assertAlmostEqual(q["slippage_pct"], budget, places=7)

    def test_bigger_budget_bigger_size(self):
        sizes = [max_size_for_slippage(b, 1_000_000)["max_size_usd"] for b in (1, 2, 5)]
        self.assertEqual(sizes, sorted(sizes))

    def test_invalid_inputs(self):
        self.assertIsNone(max_size_for_slippage(0, 100_000))
        self.assertIsNone(max_size_for_slippage(100, 100_000))
        self.assertIsNone(max_size_for_slippage(2, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
