#!/usr/bin/env python3
"""Monte Carlo check of the credit-spread book before it trades.

Simulates 5 NYSE sessions of GBM underlyings, marks every spread with
Black-Scholes each day (IV held, plus a vol-crush/expansion variant),
charges venue fees, and reports the MPPM gamma=10 distribution for
short-leg deltas 0.08 / 0.12 / 0.16. The desk trades the delta with
the best median MPPM whose 5th percentile stays above the cash par
floor of 0 by the widest margin. Deterministic seed.
"""
import math, random, statistics
from bot import bs_price, strike_for_delta

BOOK = [  # name, spot, vol, qty, multiplier, fee per contract
    ("BTC", 50149.0, 0.75, 0.2, 1, 0.0),
    ("ETH", 2900.0, 0.80, 2.0, 1, 0.0),
    ("SPY", 690.0, 0.15, 1.0, 100, 0.65),
    ("QQQ", 615.0, 0.19, 1.0, 100, 0.65),
]
DAYS, EXPIRY_DAYS, PATHS = 5, 14, 4000

def mppm_gamma10(daily_returns):
    g = 10.0
    vals = [(1.0 + r) ** (1.0 - g) for r in daily_returns]
    return (252.0 / (1.0 - g)) * math.log(sum(vals) / len(vals))

def run(short_delta, wing_delta=0.04, vol_shift=0.0, seed=7):
    rng = random.Random(seed)
    spreads = []
    for name, spot, vol, qty, mult, fee in BOOK:
        years = EXPIRY_DAYS / 365.0
        for kind in ("put", "call"):
            ks = strike_for_delta(spot, years, vol, kind, short_delta)
            kw = strike_for_delta(spot, years, vol, kind, wing_delta)
            credit = (bs_price(spot, ks, years, vol, kind)
                      - bs_price(spot, kw, years, vol, kind)) * qty * mult
            spreads.append((name, spot, vol, qty, mult, fee, kind, ks, kw, credit))
    fees = sum(2 * fee * qty for _, _, _, qty, _, fee, *_ in
               [(s[0], s[1], s[2], s[3], s[4], s[5]) for s in spreads]) * 2
    scores, pnls = [], []
    for _ in range(PATHS):
        equity, prev = 100_000.0 - fees, 100_000.0
        spots = {name: spot for name, spot, *_ in BOOK}
        daily = []
        for day in range(1, DAYS + 1):
            for name, spot0, vol, *_ in BOOK:
                # correlated-ish: shared market shock + idiosyncratic
                shock = 0.7 * rng.gauss(0, 1) + 0.7 * rng.gauss(0, 1)
                spots[name] *= math.exp(-0.5 * vol * vol / 252
                                        + vol / math.sqrt(252) * shock / math.sqrt(0.98))
            years = max(EXPIRY_DAYS - day, 1) / 365.0
            value = 100_000.0 - fees
            for name, spot0, vol, qty, mult, fee, kind, ks, kw, credit in spreads:
                mark = (bs_price(spots[name], ks, years, vol + vol_shift, kind)
                        - bs_price(spots[name], kw, years, vol + vol_shift, kind))
                value += credit - mark * qty * mult
            daily.append(value / prev - 1.0)
            prev = value
        scores.append(mppm_gamma10(daily))
        pnls.append(prev - 100_000.0)
    scores.sort(); pnls.sort()
    return {"delta": short_delta, "median_mppm": round(statistics.median(scores), 4),
            "p5_mppm": round(scores[len(scores) // 20], 4),
            "median_pnl_usd": round(statistics.median(pnls), 2),
            "p5_pnl_usd": round(pnls[len(pnls) // 20], 2),
            "credit_usd": round(sum(s[-1] for s in spreads), 2)}

if __name__ == "__main__":
    for d in (0.08, 0.12, 0.16):
        print(run(d))
    print("vol +10pts:", run(0.12, vol_shift=0.10))
    print("vol -5pts:", run(0.12, vol_shift=-0.05))
