#!/usr/bin/env python3
import math, unittest
from bot import bs_price, bs_delta, strike_for_delta, nyse_open
from analyze import mppm_gamma10
from datetime import datetime, timezone

class TestDesk(unittest.TestCase):
    def test_put_call_parity(self):
        c = bs_price(100, 100, 0.25, 0.2, "call")
        p = bs_price(100, 100, 0.25, 0.2, "put")
        self.assertAlmostEqual(c - p, 0.0, places=6)

    def test_delta_strikes_ordered(self):
        ks = strike_for_delta(100, 14 / 365, 0.2, "put", 0.12)
        kw = strike_for_delta(100, 14 / 365, 0.2, "put", 0.04)
        self.assertLess(kw, ks)
        self.assertLess(ks, 100)
        kc = strike_for_delta(100, 14 / 365, 0.2, "call", 0.12)
        self.assertGreater(kc, 100)

    def test_delta_magnitude(self):
        k = strike_for_delta(690, 14 / 365, 0.15, "put", 0.12)
        self.assertAlmostEqual(abs(bs_delta(690, k, 14 / 365, 0.15, "put")), 0.12, delta=0.02)

    def test_credit_positive_and_capped(self):
        ks = strike_for_delta(690, 14 / 365, 0.15, "put", 0.12)
        kw = strike_for_delta(690, 14 / 365, 0.15, "put", 0.04)
        credit = bs_price(690, ks, 14 / 365, 0.15, "put") - bs_price(690, kw, 14 / 365, 0.15, "put")
        self.assertGreater(credit, 0)
        self.assertLess(credit, ks - kw)

    def test_mppm_par_and_variance_penalty(self):
        self.assertAlmostEqual(mppm_gamma10([0.0] * 5), 0.0, places=9)
        smooth = mppm_gamma10([0.002] * 5)
        choppy = mppm_gamma10([0.012, -0.008, 0.012, -0.008, 0.002])
        self.assertGreater(smooth, choppy)

    def test_nyse_hours(self):
        self.assertTrue(nyse_open(datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)))
        self.assertFalse(nyse_open(datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)))
        self.assertFalse(nyse_open(datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc)))

if __name__ == "__main__":
    unittest.main()
