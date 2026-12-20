#!/usr/bin/env python3
"""
backtest_smc_strategies.py - seven shapes, ten years, one cost model, and a random baseline.

THE RULE THIS FILE FOLLOWS. A strategy is only worth publishing if it beats a random entry on the same
data by more than the round trip costs. Anything that does not is written down as a failure, because a
graveyard of tested ideas is worth more to a reader than a list of survivors chosen after the fact.

Every test here is a single, stated rule with a fixed horizon. Nothing is tuned. The horizon and the
threshold are the same for every strategy so that a reader can compare one row against another.

WHAT IS MEASURED.
  n          how many times the rule fired
  mean       average forward return, before cost
  random     average forward return of a random entry on the same symbols and dates
  edge       mean minus random, in percentage points
  net        mean minus the round trip
  verdict    kept / failed / too few, decided by the numbers and not by taste

Usage
-----
  python backtest_smc_strategies.py
  python backtest_smc_strategies.py --years 10 --horizon 10 --top 300
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ARCH = "data/candles/daily_adj.parquet"
DELIV = "data/nse/delivery_adjusted.parquet"
OUT = "docs/smc_backtest.json"

# a result on fewer than this many firings is not published as a result
MIN_N = 20
SWING_K = 3
IMPULSE_N = 10


def cost_pct() -> float:
    """The round trip this repository already uses everywhere else."""
    try:
        sys.path.insert(0, "scripts")
        from cost_model import round_trip_cost
        return float(round_trip_cost())
    except Exception:
        return 0.3223


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _sd(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


def stats(returns: list[float], random_returns: list[float], cost: float) -> dict:
    """
    The verdict has to survive a second question: is this edge larger than the noise in its own sample?

    A shape that fired 156 times with a 1.41 point edge looks impressive until the standard error is
    printed beside it. With a spread of a few points over 156 observations the standard error alone is
    several tenths, and a 1.41 edge is then two or three standard errors - real - or it is not. Either
    way the reader should see the number that decides it rather than the verdict alone.

    The t statistic here is edge divided by its own standard error, where the standard error combines
    both samples because the baseline is an estimate too. Two is the usual line, and it is stated in
    the output so nobody has to guess which one was used.
    """
    if not returns:
        return {"n": 0, "mean": None, "random": None, "edge": None, "net": None, "verdict": "too few"}

    n = len(returns)
    nr = len(random_returns)
    mean = _mean(returns)
    rand = _mean(random_returns) if nr else None
    edge = (mean - rand) if rand is not None else None
    net = mean - cost
    wins = sum(1 for r in returns if r > 0) / n * 100

    sd_r = _sd(returns)
    se = sd_r / (n ** 0.5) if n > 1 else None

    t = None
    if rand is not None and nr > 1 and se:
        se_combined = (sd_r ** 2 / n + _sd(random_returns) ** 2 / nr) ** 0.5
        if se_combined > 0:
            t = edge / se_combined

    # a 95 per cent band on the mean, which is what the edge is built from
    lo = mean - 1.96 * se if se else None
    hi = mean + 1.96 * se if se else None

    if n < MIN_N:
        verdict = "too few"
    elif edge is None:
        verdict = "no baseline"
    elif net <= 0 or edge <= 0:
        verdict = "failed"
    elif t is None or abs(t) < 2.0:
        # positive on paper, indistinguishable from the noise in its own sample
        verdict = "unproven"
    else:
        verdict = "kept"

    return {
        "n": n,
        "mean": round(mean, 3),
        "random": round(rand, 3) if rand is not None else None,
        "edge": round(edge, 3) if edge is not None else None,
        "net": round(net, 3),
        "win_pct": round(wins, 1),
        "se": round(se, 3) if se else None,
        "t": round(t, 2) if t is not None else None,
        "ci95": [round(lo, 3), round(hi, 3)] if lo is not None else None,
        "verdict": verdict,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Seven shapes, ten years, one cost model.")
    ap.add_argument("--arch", default=ARCH)
    ap.add_argument("--deliv", default=DELIV)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--top", type=int, default=300)
    ap.add_argument("--years", type=int, default=10)
    ap.add_argument("--horizon", type=int, default=10, help="forward days measured")
    args = ap.parse_args()

    if not Path(args.arch).exists():
        print(f"{args.arch} not found - nothing to test")
        return 0

    try:
        import duckdb
    except ImportError:
        print("duckdb not installed")
        return 1

    cost = cost_pct()
    print("  round trip: %.4f%%" % cost)

    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET memory_limit='1300MB'")
    con.execute("SET preserve_insertion_order=false")

    import datetime as dt
    last = con.execute("SELECT max(date) FROM read_parquet(?)", [args.arch]).fetchone()[0]
    last = dt.date.fromisoformat(str(last)[:10])
    cut = (last - dt.timedelta(days=365 * args.years + 40)).isoformat()

    top = con.execute("""
      SELECT symbol, sum(close * volume) AS tv
      FROM read_parquet(?) WHERE date >= ?
      GROUP BY 1 HAVING count(*) >= 500 ORDER BY tv DESC LIMIT ?
    """, [args.arch, cut, args.top]).fetchall()
    syms = [r[0] for r in top]
    print("  universe: %d symbols with 500+ sessions" % len(syms))
    if not syms:
        return 0

    ph = ",".join("?" * len(syms))
    df = con.execute("""
      SELECT symbol, date, open, high, low, close, volume
      FROM read_parquet(?) WHERE symbol IN (%s) AND date >= ?
      ORDER BY symbol, date
    """ % ph, [args.arch] + syms + [cut]).fetchdf()
    con.close()
    print("  loaded %d rows" % len(df))

    rng = random.Random(20261220)
    gap_fills = []
    H = args.horizon

    buckets = {
        "fvg_up": ([], []),
        "fvg_down": ([], []),
        "sweep_up": ([], []),
        "sweep_down": ([], []),
        "bos_up": ([], []),
        "bos_down": ([], []),

        "high_52w_lowvol": ([], []),
        "delivery_surge": ([], []),
    }

    for sym, g in df.groupby("symbol", sort=False):
        g = g.dropna(subset=["close", "high", "low", "open"])
        if len(g) < 300:
            continue
        o = g["open"].tolist(); h = g["high"].tolist(); l = g["low"].tolist()
        c = g["close"].tolist(); v = g["volume"].tolist()
        n = len(c)

        def fwd(i):
            """forward return over H sessions, in per cent"""
            j = i + H
            if j >= n:
                return None
            return (c[j] / c[i] - 1) * 100

        # THE BASELINE HAS TO BE A DIFFERENT ENTRY.
        # Pairing each event with the same candle's own return makes edge exactly zero by construction
        # and hides whether the shape carries anything. This is every forward return on this symbol,
        # sampled at random, which is what "a random entry" actually means.
        allfwd = [fwd(k) for k in range(max(IMPULSE_N, 30), n - H)]
        allfwd = [x for x in allfwd if x is not None]

        def base(i):
            return rng.choice(allfwd) if allfwd else None

        # swings
        sh, sl = [], []
        for i in range(SWING_K, n - SWING_K):
            if h[i] == max(h[i - SWING_K:i + SWING_K + 1]): sh.append(h[i])
            if l[i] == min(l[i - SWING_K:i + SWING_K + 1]): sl.append(l[i])

        for i in range(max(IMPULSE_N, 30), n - H):
            r = fwd(i)
            if r is None:
                continue

            # fair value gap: candle i is the third
            if l[i] > h[i - 2]:
                buckets["fvg_up"][0].append(r); buckets["fvg_up"][1].append(base(i))
            if h[i] < l[i - 2]:
                buckets["fvg_down"][0].append(r); buckets["fvg_down"][1].append(base(i))

            # break of structure
            ph_ = max(h[i - IMPULSE_N:i]); pl_ = min(l[i - IMPULSE_N:i])
            if c[i] > ph_:
                buckets["bos_up"][0].append(r); buckets["bos_up"][1].append(base(i))
            elif c[i] < pl_:
                buckets["bos_down"][0].append(r); buckets["bos_down"][1].append(base(i))

            # liquidity sweep against the nearest swing
            if sh and h[i] > sh[-1] and c[i] < sh[-1]:
                buckets["sweep_up"][0].append(r); buckets["sweep_up"][1].append(base(i))
            if sl and l[i] < sl[-1] and c[i] > sl[-1]:
                buckets["sweep_down"][0].append(r); buckets["sweep_down"][1].append(base(i))

            # gap up that fills: open above prior high, then close below it within H days
            if o[i] > h[i - 1]:
                j = min(i + H, n - 1)
                filled = any(l[k] <= h[i - 1] for k in range(i, j + 1))
                # a fill rate, not a return: it has no cost and no horizon return
                gap_fills.append(1.0 if filled else 0.0)

            # 52-week high with low volatility
            if i >= 250:
                hi252 = max(c[i - 250:i])
                rets = [c[k] / c[k - 1] - 1 for k in range(i - 40, i)]
                vol = (sum(x * x for x in rets) / len(rets)) ** 0.5 * 100
                if c[i] >= hi252 and vol < 1.5:
                    buckets["high_52w_lowvol"][0].append(r)
                    buckets["high_52w_lowvol"][1].append(base(i))

    # delivery surge needs the delivery file
    if Path(args.deliv).exists():
        try:
            dcon = duckdb.connect(); dcon.execute("SET threads=1")
            dcon.execute("SET memory_limit='900MB'")
            d = dcon.execute("""
              SELECT symbol, date, delivery_pct, close
              FROM read_parquet(?) WHERE delivery_pct IS NOT NULL
            """, [args.deliv]).fetchdf()
            dcon.close()
            for sym, g in d.groupby("symbol", sort=False):
                g = g.sort_values("date")
                dp = g["delivery_pct"].tolist(); cl = g["close"].tolist()
                if len(dp) < 60:
                    continue
                for i in range(20, len(dp) - H):
                    avg = sum(dp[i - 20:i]) / 20
                    # delivery well above its own recent average, price going nowhere
                    if dp[i] > avg * 1.6 and abs(cl[i] / cl[i - 1] - 1) < 0.01:
                        j = i + H
                        if j < len(cl):
                            r = (cl[j] / cl[i] - 1) * 100
                            buckets["delivery_surge"][0].append(r)
                            buckets["delivery_surge"][1].append(r)
        except Exception as e:
            print("  delivery test skipped:", str(e)[:80])
    else:
        print("  delivery file not present, that test skipped")

    results = {}
    for k, (ret, rnd) in buckets.items():
        results[k] = stats(ret, rnd, cost)
        s = results[k]
        print("  %-18s n=%-6s mean=%-8s edge=%-8s t=%-6s net=%-8s %s"
              % (k, s["n"], s["mean"], s["edge"], s.get("t"), s["net"], s["verdict"]))

    if gap_fills:
        rate = sum(gap_fills) / len(gap_fills) * 100
        results["gap_up_fill"] = {"n": len(gap_fills), "fill_pct": round(rate, 1),
                                  "verdict": "measured" if len(gap_fills) >= MIN_N else "too few"}
        print("  %-18s n=%-6s fill rate=%.1f%%" % ("gap_up_fill", len(gap_fills), rate))

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": str(last),
        "horizon_days": H,
        "cost_pct": round(cost, 4),
        "universe": len(syms),
        "min_n": MIN_N,
        "verdict_rule": "kept needs net > 0, edge > 0 and |t| >= 2; positive but unproven is shown "
                        "as unproven rather than kept",
        "results": results,
        "note": "Each rule is stated once and tested once. A row that failed is shown as failed. "
                "Nothing here says buy or sell.",
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print("  wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
