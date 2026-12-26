#!/usr/bin/env python3
"""
Tests for time_machine.py.

I have been verifying that script by running it and reading the output, which catches a crash and
misses a wrong answer. These assert the properties that make the answer trustworthy, on synthetic
data where the right answer is known in advance.

Run: python tests/test_time_machine.py
"""

import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import time_machine as tm  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  -> " + detail) if detail and not cond else ""))


# ---------------------------------------------------------------------------------------------
def make_bars(returns, start=100.0, vol=0.0):
    """Synthetic daily bars from a list of daily returns, with a fixed intraday shape."""
    bars, price = [], start
    for i, r in enumerate(returns):
        o = price
        c = price * (1 + r)
        hi = max(o, c) * (1 + vol)
        lo = min(o, c) * (1 - vol)
        bars.append({"date": f"2020-01-{i + 1:02d}", "open": o, "high": hi, "low": lo,
                     "close": c, "volume": 1000})
        price = c
    return bars


def test_pool_matches_prices():
    bars = make_bars([0.01, -0.02, 0.03, 0.0, 0.015])
    pool = tm.build_pool(bars)
    check("pool has one fewer entry than bars", len(pool) == len(bars) - 1)
    # pool entry i is bar i+1 as a ratio to bar i's close
    o_r, h_r, l_r, c_r = pool[0]
    exp = bars[1]["close"] / bars[0]["close"]
    check("close ratio matches the prices", abs(c_r - exp) < 1e-12,
          f"got {c_r}, expected {exp}")


def test_zero_drift_is_a_coin_flip():
    """A symmetric, driftless series must come out near 50/50 when levels are symmetric.

    This is the test that matters most: if a tool reports an edge on data with no edge, every other
    number it prints is suspect.
    """
    rng = random.Random(7)
    rets = [rng.choice([-0.01, 0.01]) for _ in range(2000)]
    bars = make_bars(rets)
    pool = tm.block_pool(tm.build_pool(bars), 1)
    r = random.Random(11)
    outs = [tm.replay(pool, 100.0, 99.0, 101.0, 10, r)[0] for _ in range(4000)]
    tgt, stp = outs.count("target"), outs.count("stop")
    share = tgt / (tgt + stp) * 100 if (tgt + stp) else 0
    check("symmetric case is near a coin flip", 45 <= share <= 55, f"target share {share:.1f}%")


def test_counts_add_up():
    rng = random.Random(3)
    rets = [rng.gauss(0, 0.012) for _ in range(500)]
    bars = make_bars(rets, vol=0.004)
    pool = tm.block_pool(tm.build_pool(bars), 3)
    r = random.Random(5)
    outs = [tm.replay(pool, 100.0, 95.0, 110.0, 10, r)[0] for _ in range(2000)]
    total = outs.count("target") + outs.count("stop") + outs.count("neither")
    check("every replay lands in exactly one bucket", total == len(outs), f"{total} vs {len(outs)}")


def test_drift_favours_the_upper_level():
    rng = random.Random(9)
    rets = [rng.gauss(0.004, 0.008) for _ in range(2000)]   # clear upward drift
    bars = make_bars(rets, vol=0.003)
    pool = tm.block_pool(tm.build_pool(bars), 1)
    r = random.Random(13)
    outs = [tm.replay(pool, 100.0, 95.0, 110.0, 20, r)[0] for _ in range(3000)]
    tgt, stp = outs.count("target"), outs.count("stop")
    check("upward drift reaches the upper level more often", tgt > stp, f"target {tgt} vs stop {stp}")


def test_far_levels_time_out():
    rng = random.Random(4)
    rets = [rng.gauss(0, 0.01) for _ in range(800)]
    bars = make_bars(rets, vol=0.003)
    pool = tm.block_pool(tm.build_pool(bars), 1)
    r = random.Random(6)
    outs = [tm.replay(pool, 100.0, 50.0, 200.0, 5, r)[0] for _ in range(2000)]
    share = outs.count("neither") / len(outs) * 100
    check("levels far away mostly time out", share > 90, f"neither {share:.1f}%")


def test_stop_wins_when_a_bar_touches_both():
    """A bar touching both levels must count as the stop. Assuming the target is how a backtest
    lies to itself."""
    pool = [(1.0, 1.10, 0.90, 1.0)]      # one bar, +10% high and -10% low
    r = random.Random(1)
    out, r_mult = tm.replay(pool, 100.0, 95.0, 105.0, 1, r)
    check("a bar touching both counts as the stop", out == "stop" and r_mult == -1.0,
          f"got {out} {r_mult}")


def test_gap_through_stop_is_a_stop():
    pool = [(0.90, 0.91, 0.89, 0.90)]     # opens 10% below, straight through the stop
    r = random.Random(2)
    out, _ = tm.replay(pool, 100.0, 95.0, 110.0, 1, r)
    check("a gap through the stop is a stop", out == "stop", f"got {out}")


def test_wilson_contains_the_proportion():
    lo, hi = tm.wilson(5, 100)
    check("wilson interval contains the point estimate", lo <= 5.0 <= hi, f"{lo:.1f} to {hi:.1f}")
    check("wilson never goes below zero", tm.wilson(0, 100)[0] >= 0.0)
    check("wilson never goes above 100", tm.wilson(100, 100)[1] <= 100.0)
    lo2, hi2 = tm.wilson(5, 100)
    lo3, hi3 = tm.wilson(50, 1000)
    check("a larger sample gives a narrower interval", (hi3 - lo3) < (hi2 - lo2),
          f"{hi3 - lo3:.2f} vs {hi2 - lo2:.2f}")


def test_block_pool_shape():
    pool = [(1.0, 1.0, 1.0, 1.0)] * 10
    check("block 1 returns single bars", all(len(c) == 1 for c in tm.block_pool(pool, 1)))
    b3 = tm.block_pool(pool, 3)
    check("block 3 returns runs of three", all(len(c) == 3 for c in b3))
    check("blocking shortens the pool", len(b3) == 8, f"got {len(b3)}")


def test_bad_input_rejected():
    # a stop equal to the entry leaves no risk per share, so an R multiple is meaningless
    out, r_mult = tm.replay([(1.0, 1.0, 1.0, 1.0)], 100.0, 100.0, 110.0, 5, random.Random(1))
    check("a zero-risk plan is refused rather than divided by zero", out == "bad",
          f"got {out} {r_mult}")


def test_no_recommendation_wording():
    src = Path(tm.__file__).read_text(encoding="utf-8").lower()
    bad = ["you should buy", "you should sell", "buy this", "sell this", "target price is",
           "we recommend", "guaranteed"]
    found = [b for b in bad if b in src]
    check("the source carries no recommendation wording", not found, str(found))


def test_real_data_if_present():
    """The synthetic tests prove the logic. This proves it runs on the actual file shape."""
    d = Path("data/stock_history")
    files = sorted(d.glob("*_NS.parquet")) if d.exists() else []
    if not files:
        print("  skip  real-data check (no data/stock_history here)")
        return
    bars = tm.load_bars(files[0].stem.replace("_NS", ""), d)
    check("a real parquet loads with OHLC", len(bars) > 100 and "close" in bars[0],
          f"{len(bars)} bars")
    pool = tm.build_pool(bars)
    check("a real pool is built", len(pool) == len(bars) - 1, f"{len(pool)} vs {len(bars) - 1}")
    r = random.Random(1)
    outs = [tm.replay(tm.block_pool(pool, 3), float(bars[-1]["close"]), 0, 0, 5, r)[0]
            for _ in range(10)]
    check("real data replays without error", len(outs) == 10)


if __name__ == "__main__":
    print("time_machine tests\n")
    for fn in [test_pool_matches_prices, test_zero_drift_is_a_coin_flip, test_counts_add_up,
               test_drift_favours_the_upper_level, test_far_levels_time_out,
               test_stop_wins_when_a_bar_touches_both, test_gap_through_stop_is_a_stop,
               test_wilson_contains_the_proportion, test_block_pool_shape,
               test_bad_input_rejected, test_no_recommendation_wording,
               test_real_data_if_present]:
        try:
            fn()
        except Exception as e:
            check(fn.__name__, False, f"{type(e).__name__}: {e}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
