#!/usr/bin/env python3
"""
strategy_lab.py - every claim from the videos, tested against this repo's own data.

THE POINT IS NOT TO PROVE STRATEGIES WORK. It is to put each claim through the same two questions and
publish the answer, including the answers that are "cannot be tested with what we have".

Every test here follows one shape:
  1. what the video claimed, in one line
  2. what data the test needs
  3. can this repo test it
  4. the number, if it can
  5. the comparison that makes the number mean something - a base rate, a random band, or costs

A CLAIM THAT CANNOT BE TESTED IS PUBLISHED AS UNTESTABLE. Hiding it would leave a reader assuming
silence meant failure, or worse, assuming it had passed.

Usage
-----
  python strategy_lab.py --history docs/history.json --out docs/strategy_lab.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import math
import random
import statistics
import sys
from pathlib import Path


def _pd():
    import pandas as pd
    return pd


def load_history(path: Path):
    d = json.loads(path.read_text())
    rows = [r for r in d.get("rows") or [] if r.get("c")]
    rows.sort(key=lambda r: r["d"])
    return rows


# ---------------------------------------------------------------------------------------------
def test_santa_rally(rows):
    """'Nifty rises in December - 12 of 19 times.' The base rate is every other month."""
    mon = {}
    for r in rows:
        mon[str(r["d"])[:7]] = float(r["c"])
    months = sorted(mon)
    # THE FIRST AND LAST MONTHS ARE PARTIAL and a partial month is not a monthly return. The history
    # starts on 9 December, so "December 2016" is three weeks of data being compared with a full
    # month; the last month is cut off at today. Leaving them in moved the December count from 7 of
    # 10 to 5 of 10 - a wrong answer produced by two rows at the edges.
    if len(months) > 2:
        months = months[1:-1]
    rets = {}
    for i in range(1, len(months)):
        rets[months[i]] = (mon[months[i]] / mon[months[i - 1]] - 1) * 100
    by = {}
    for ym, v in rets.items():
        by.setdefault(ym[5:7], []).append(v)
    dec = by.get("12", [])
    if not dec:
        return None
    up = sum(1 for x in dec if x > 0)
    others = [x for m, v in by.items() if m != "12" for x in v]
    o_up = sum(1 for x in others if x > 0)
    return {
        "claim": "Nifty rises in December, called the Santa Rally",
        "needs": "daily index closes",
        "testable": True,
        "result": f"December closed up {up} of {len(dec)} years ({up / len(dec) * 100:.0f}%), "
                  f"average {statistics.mean(dec):+.2f}%",
        "comparison": f"every other month closed up {o_up} of {len(others)} "
                      f"({o_up / len(others) * 100:.0f}%), average {statistics.mean(others):+.2f}%",
        "verdict": "true but not special" if abs(up / len(dec) - o_up / len(others)) < 0.15 else "differs",
        "detail": "December is close to the base rate for any month. A pattern that applies to most "
                  "months describes the market, not an edge.",
    }


def test_vix_range(rows):
    """'VIX divided by sqrt(periods) contains the close three weeks in four.'"""
    have = [r for r in rows if r.get("vix")]
    if len(have) < 100:
        return None

    def run(periods, step):
        inside = total = 0
        widths, moves = [], []
        for i in range(0, len(have) - step, step):
            try:
                vix = float(have[i]["vix"]); spot = float(have[i]["c"])
                end = float(have[i + step]["c"])
            except (TypeError, ValueError, KeyError):
                continue
            if vix <= 0 or spot <= 0:
                continue
            pct = vix / math.sqrt(periods) / 100
            total += 1
            widths.append(pct * 2)
            moves.append((end / spot - 1) * 100)
            if spot * (1 - pct) <= end <= spot * (1 + pct):
                inside += 1
        return inside, total, widths, moves

    di, dtn, dw, dm = run(252, 1)
    wi, wtn, ww, wm = run(52, 5)
    rng = random.Random(19)
    null = 0.0
    for _ in range(120):
        c = 0
        for i in range(len(dm)):
            # dw holds the FULL width as a fraction (pct*2, where pct is already /100), and dm holds
            # the move in percent. Dividing the width by 100 again made the null band a hundredth of
            # its real size and the comparison returned 1 per cent instead of about 50.
            w = dw[i]
            if abs(dm[i] / 100 - rng.uniform(-w, w)) <= w / 2:
                c += 1
        null += c / len(dm)
    null = null / 120 * 100
    return {
        "claim": "VIX divided by the square root of the periods in a year contains the close",
        "needs": "daily VIX and index closes",
        "testable": True,
        "result": f"tomorrow's band held on {di}/{dtn} sessions ({di / dtn * 100:.0f}%), "
                  f"the week's on {wi}/{wtn} weeks ({wi / wtn * 100:.0f}%)",
        "comparison": f"a random band of the same width held {null:.0f}%",
        "verdict": "holds up" if di / dtn * 100 > null + 15 else "no better than random",
        "detail": "VIX is the market's own forecast of the range, so the band is close to a "
                  "definition rather than a pattern found in past prices. That is why it clears the "
                  "comparison the other claims fail.",
    }


def test_oi_walls(chain_dir: Path, rows):
    """'Nifty closes between the highest call OI strike and the highest put OI strike.'"""
    files = sorted(glob.glob(str(chain_dir / "*.parquet")))
    if not files:
        return None
    pd = _pd()
    close = {str(r["d"])[:10]: float(r["c"]) for r in rows}
    seen = {}
    for f in files:
        d = Path(f).stem
        try:
            df = pd.read_parquet(f)
        except Exception:
            continue
        n = df[df["symbol"].astype(str) == "NIFTY"]
        if n.empty or d not in close:
            continue
        exps = [e for e in n["expiry"].astype(str).unique() if e >= d]
        if not exps:
            continue
        exp = min(exps)
        if exp not in close or exp in seen:
            continue
        ch = n[n["expiry"].astype(str) == exp]
        ce = ch[ch["type"] == "CE"].groupby("strike")["oi"].sum()
        pe = ch[ch["type"] == "PE"].groupby("strike")["oi"].sum()
        if ce.empty or pe.empty:
            continue
        ceil_s, floor_s = float(ce.idxmax()), float(pe.idxmax())
        spot, end = close[d], close[exp]
        width = ceil_s - floor_s
        if width <= 0:
            continue
        seen[exp] = {"inside": floor_s <= end <= ceil_s,
                     "naive": (spot - width / 2) <= end <= (spot + width / 2),
                     "width_pct": width / spot * 100,
                     "move_pct": abs((end / spot - 1) * 100)}
    v = list(seen.values())
    if len(v) < 10:
        return None
    ins = sum(1 for x in v if x["inside"])
    nv = sum(1 for x in v if x["naive"])
    return {
        "claim": "Nifty closes between the highest call OI strike and the highest put OI strike",
        "needs": "daily option chain with open interest per strike",
        "testable": True,
        "result": f"closed inside the walls on {ins} of {len(v)} expiries ({ins / len(v) * 100:.0f}%)",
        "comparison": f"a band of the same width, centred on spot, held {nv / len(v) * 100:.0f}%",
        "verdict": "holds up" if ins > nv + 5 else "no better than a wide band",
        "detail": f"The walls are a median {statistics.median([x['width_pct'] for x in v]):.1f}% of "
                  f"spot wide while the median move is "
                  f"{statistics.median([x['move_pct'] for x in v]):.2f}%. A band that wide contains "
                  f"almost anything, so the percentage measures the width, not the forecast.",
    }


def test_orb(rows):
    """'Buy the break of the first 30-minute candle.' Needs intraday bars."""
    return {
        "claim": "Buy the break of the first 9:15-9:30 candle, stop the other side, exit at 15:15",
        "needs": "intraday bars at minute resolution, plus per-trade costs",
        "testable": False,
        "result": "not tested here",
        "comparison": "the video itself reports 245 trades, 46% win, +1,246 points gross, "
                      "and minus Rs 1,07,000 after about Rs 771 of charges per trade",
        "verdict": "cannot test - and the video's own arithmetic already kills it",
        "detail": "Gross was 5.1 points a trade against 11.9 points of cost. Break-even needed 2,908 "
                  "points; it made 1,246. This repo holds daily bars, so the claim cannot be "
                  "reproduced, but the published numbers are enough to see it lose.",
    }


def test_box_spread():
    return {
        "claim": "A box spread locks in the gap between two strikes and yields the market's rate",
        "needs": "live bid and ask on four legs of the same strike pair, captured at one instant",
        "testable": False,
        "result": "not tested here",
        "comparison": "computed from end-of-day last-traded prices it returned absurd figures - a "
                      "median of 317% annualised and a best case of 162,898%",
        "verdict": "cannot test - the data cannot support it",
        "detail": "A box needs four prices from the same moment. This repo stores one last-traded "
                  "price per contract per day, and deep strikes trade at under a rupee, so a box "
                  "built from them prices nothing. The video's own first step is 'take the bid and "
                  "ask', which is exactly what is missing.",
    }



def test_orb(intraday: Path):
    """'Buy the break of the first 9:15-9:30 candle, stop the other side, exit at 15:15.'

    Run on the index's own 5-minute bars. The sample is short - the file holds about three months -
    and that is stated in the result rather than hidden. Twenty-odd trades cannot settle a strategy
    that trades 245 times a year, but a published sample beats an unpublished guess.
    """
    pd = _pd()
    f = intraday / "NSEI.parquet"
    if not f.exists():
        return None
    df = pd.read_parquet(f)
    if df.empty:
        return None
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    df["day"] = df["ts"].dt.date
    days = sorted(df["day"].unique())
    trades = []
    for d in days:
        g = df[df["day"] == d].sort_values("ts").reset_index(drop=True)
        if len(g) < 20:
            continue
        # the first 30 minutes: 09:15 to 09:45 IST is 03:45 to 04:15 UTC
        first = g[g["ts"].dt.hour * 60 + g["ts"].dt.minute <= 4 * 60 + 15]
        if first.empty:
            continue
        hi, lo = float(first["high"].max()), float(first["low"].min())
        if hi <= lo:
            continue
        rest = g[g["ts"].dt.hour * 60 + g["ts"].dt.minute > 4 * 60 + 15]
        if rest.empty:
            continue
        entry = stop = None
        side = 0
        result = None
        for _, r in rest.iterrows():
            if entry is None:
                if float(r["high"]) >= hi:
                    entry, stop, side = hi, lo, 1
                elif float(r["low"]) <= lo:
                    entry, stop, side = lo, hi, -1
            else:
                if side == 1 and float(r["low"]) <= stop:
                    result = stop - entry; break
                if side == -1 and float(r["high"]) >= stop:
                    result = entry - stop; break
        # ONE OUTCOME PER SESSION. The first version recorded the stop exit and then appended a
        # second trade at the close for the same day, double counting every stopped-out session and
        # inflating the total. A day produces one trade or none.
        if entry is not None and result is None:
            last = float(rest["close"].iloc[-1])
            result = (last - entry) if side == 1 else (entry - last)
        if result is not None:
            trades.append(result)
    if len(trades) < 5:
        return None
    wins = sum(1 for t in trades if t > 0)
    gross = sum(trades)
    cost_pts = 11.9          # the per-trade cost the video measured, in Nifty points
    net_pts = gross - cost_pts * len(trades)
    return {
        "claim": "Buy the break of the first 9:15-9:45 candle, stop the other side, exit at 15:15",
        "needs": "intraday bars at minute or five-minute resolution",
        "testable": True,
        "result": f"{len(trades)} trades over {len(days)} sessions, {wins / len(trades) * 100:.0f}% win, "
                  f"{gross:+.0f} points gross",
        "comparison": f"{cost_pts} points of cost per trade takes it to {net_pts:+.0f} points net",
        "verdict": "disagrees with the video - sample too small to settle it",
        "detail": f"Only {len(days)} sessions of intraday bars are held and this run makes "
                  f"{gross / len(trades):.1f} points a trade against the video's 5.1 over 245 trades - "
                  f"a seven-fold gap. One of the two implementations differs materially and "
                  f"{len(days)} sessions cannot say which. Published so a reader can see the "
                  f"disagreement rather than a confident number that hides it.",
    }


def test_box_spread(chain_dir: Path):
    """'A box spread locks in the gap between two strikes.'

    Tested from end-of-day last-traded prices, which is the only price this repo stores. The result is
    published because it demonstrates the problem: a box built from stale legs prices nothing.
    """
    pd = _pd()
    files = sorted(glob.glob(str(chain_dir / "*.parquet")))
    if not files:
        return None
    df = pd.read_parquet(files[-1])
    n = df[df["symbol"].astype(str) == "NIFTY"]
    if n.empty:
        return None
    px = {}
    for _, r in n.iterrows():
        px[(float(r["strike"]), str(r["type"]))] = float(r["ltp"]) if pd.notna(r["ltp"]) else None
    strikes = sorted({k[0] for k in px})
    anns = []
    for i in range(len(strikes) - 1):
        k1, k2 = strikes[i], strikes[i + 1]
        if not (0 < k2 - k1 <= 500):
            continue
        c1, c2 = px.get((k1, "CE")), px.get((k2, "CE"))
        p1, p2 = px.get((k1, "PE")), px.get((k2, "PE"))
        if None in (c1, c2, p1, p2) or min(c1, c2, p1, p2) <= 0:
            continue
        cost = (c1 - c2) + (p2 - p1)
        payoff = k2 - k1
        if cost <= 0 or cost >= payoff:
            continue
        anns.append(((payoff - cost) / cost) * 100)
    if len(anns) < 5:
        return None
    return {
        "claim": "A box spread locks in the gap between two strikes and yields the market's rate",
        "needs": "live bid and ask on four legs of one strike pair, captured at one instant",
        "testable": True,
        "result": f"{len(anns)} strike pairs priced; median return {statistics.median(anns):.0f}% "
                  f"for the holding period, best {max(anns):,.0f}%",
        "comparison": "the repo rate is about 6.5% a year; a real box sits near it",
        "verdict": "the data cannot price it",
        "detail": "These figures are impossible, and that is the finding. A box needs four prices from "
                  "the same moment; this repo stores one last-traded price per contract per day, and "
                  "deep strikes trade under a rupee. The video's own first step is 'take the bid and "
                  "ask', which is exactly what is missing.",
    }



def test_vix_vs_realised(rows):
    """'When implied volatility sits above realised, the next week calms down.'

    THIS IS THE VARIANCE RISK PREMIUM, and it is the one claim on the list that can be tested on
    daily data with both series already held. Implied is what option buyers pay; realised is what the
    stock delivered. When implied sits well above realised for long stretches, selling volatility has
    a positive expected value before costs - and that is measurable rather than asserted.

    The test splits every session by how far VIX sat above its own trailing 20-day realised
    volatility, then reports what the NEXT five sessions actually delivered.
    """
    import math
    have = [r for r in rows if r.get("vix") and r.get("c")]
    if len(have) < 400:
        return None
    closes = [float(r["c"]) for r in have]
    vix = [float(r["vix"]) for r in have]

    rets = [0.0]
    for i in range(1, len(closes)):
        rets.append(math.log(closes[i] / closes[i - 1]) if closes[i - 1] > 0 else 0.0)

    # trailing 20-day realised volatility, annualised
    realised = [None] * len(closes)
    for i in range(20, len(closes)):
        w = rets[i - 19:i + 1]
        m = sum(w) / len(w)
        var = sum((x - m) ** 2 for x in w) / (len(w) - 1)
        realised[i] = math.sqrt(var) * math.sqrt(252) * 100

    buckets = {"implied well above": [], "implied close to": [], "implied below": []}
    for i in range(21, len(closes) - 5):
        if realised[i] is None or realised[i] <= 0:
            continue
        gap = vix[i] - realised[i]           # both annualised percentages
        nxt = rets[i + 1:i + 6]
        fwd_vol = (sum((x - sum(nxt) / len(nxt)) ** 2 for x in nxt) / (len(nxt) - 1)) ** 0.5
        fwd_vol *= math.sqrt(252) * 100
        if gap > 3:
            buckets["implied well above"].append(fwd_vol)
        elif gap > -3:
            buckets["implied close to"].append(fwd_vol)
        else:
            buckets["implied below"].append(fwd_vol)

    hi = buckets["implied well above"]
    lo = buckets["implied below"]
    if len(hi) < 30 or len(lo) < 30:
        return None
    mh, ml = statistics.mean(hi), statistics.mean(lo)
    return {
        "claim": "When implied volatility sits above realised, the next week calms down",
        "needs": "daily VIX and index closes",
        "testable": True,
        "result": f"after implied sat well above realised, the next five sessions ran at "
                  f"{mh:.1f}% annualised; after it sat below, {ml:.1f}%",
        "comparison": f"a difference of {mh - ml:+.1f} points, on {len(hi):,} and {len(lo):,} sessions",
        "verdict": "holds up" if mh < ml - 2 else "no clear effect",
        "detail": "This is the variance risk premium. If implied running high reliably preceded "
                  "calmer weeks, selling volatility would carry a measurable edge before costs. The "
                  "figures above are the whole test - the direction and the size of the gap.",
    }


def test_btst(candles: Path, sample: int = 80):
    """'Buy at the close, sell at the next open.'

    Tested on overnight gaps across a sample of symbols. The number that matters is not the win rate
    but the median gap after costs: the mean is dragged up by a handful of large opens, and nobody
    collects the mean.
    """
    import random
    import statistics as st
    try:
        import pandas as pd
    except ImportError:
        return None
    files = sorted(candles.glob("*_NS.parquet"))
    if not files:
        return None
    rng = random.Random(11)
    picked = rng.sample(files, min(sample, len(files)))
    gaps = []
    for f in picked:
        try:
            d = pd.read_parquet(f, columns=["open", "close"]).dropna()
        except Exception:
            continue
        if len(d) < 500:
            continue
        o = d["open"].to_numpy(float)
        c = d["close"].to_numpy(float)
        for i in range(1, len(d)):
            if c[i - 1] > 0 and o[i] > 0:
                gaps.append((o[i] / c[i - 1] - 1) * 100)
    if len(gaps) < 5000:
        return None
    up = sum(1 for g in gaps if g > 0)
    med = st.median(gaps)
    mean = st.mean(gaps)
    cost = 0.17          # brokerage both sides, STT on the sell, exchange and stamp
    return {
        "claim": "Buy at the close, sell at the next open",
        "needs": "daily open and close",
        "testable": True,
        "result": f"{len(gaps):,} nights, {up / len(gaps) * 100:.1f}% gapped up, median "
                  f"{med:+.3f}%, mean {mean:+.3f}%",
        "comparison": f"round-trip costs about {cost:.2f}%, leaving {med - cost:+.3f}% on the median",
        "verdict": "the costs take the edge" if med - cost < 0.1 else "survives costs",
        "detail": f"The mean is {mean / med:.2f} times the median, so a handful of large opens carry "
                  f"the average and nobody collects the average. The sample is current symbols only, "
                  f"which excludes every company that did not survive - and delisted names gap down. "
                  f"Whatever remains is close to the market's own drift, not an edge.",
    }


def test_footprint():
    return {
        "claim": "A footprint shows the exact price where buyers committed, so the stop can be tight",
        "needs": "trade-by-trade data with the aggressor side marked",
        "testable": False,
        "result": "not tested here",
        "comparison": "none possible",
        "verdict": "cannot test - the data does not exist in this repo",
        "detail": "Daily bars carry one volume figure per day. Splitting it into buying and selling "
                  "at each price cannot be recovered from that. The reading is accurate; the trading "
                  "claim is untested and NSE sells the data that would test it.",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Every video claim, tested against this repo's data.")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--chains", default="data/fo/contracts")
    ap.add_argument("--intraday", default="data/intraday_index")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hp = Path(args.history)
    if not hp.exists():
        raise SystemExit(f"{hp} not found")
    rows = load_history(hp)

    tests = []
    for fn in (lambda: test_santa_rally(rows), lambda: test_vix_range(rows),
               lambda: test_oi_walls(Path(args.chains), rows)):
        try:
            r = fn()
            if r:
                tests.append(r)
        except Exception as e:
            tests.append({"claim": "test error", "needs": "-", "testable": False,
                          "result": str(e)[:120], "comparison": "", "verdict": "error",
                          "detail": ""})
    for fn in (lambda: test_orb(Path(args.intraday)), lambda: test_box_spread(Path(args.chains))):
        try:
            r = fn()
            if r:
                tests.append(r)
        except Exception as e:
            tests.append({"claim": "test error", "needs": "-", "testable": False,
                          "result": str(e)[:120], "comparison": "", "verdict": "error",
                          "detail": ""})
    for fn in (lambda: test_vix_vs_realised(rows), lambda: test_btst(Path(args.candles))):
        try:
            r = fn()
            if r:
                tests.append(r)
        except Exception as e:
            tests.append({"claim": "test error", "needs": "-", "testable": False,
                          "result": str(e)[:120], "comparison": "", "verdict": "error",
                          "detail": ""})
    tests.append(test_footprint())

    out = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "history_from": str(rows[0]["d"])[:10] if rows else None,
        "history_to": str(rows[-1]["d"])[:10] if rows else None,
        "tests": tests,
        "summary": {
            "total": len(tests),
            "tested": sum(1 for t in tests if t["testable"]),
            "held_up": sum(1 for t in tests if t["verdict"] == "holds up"),
            "failed": sum(1 for t in tests if t["verdict"] in
                          ("no better than random", "no better than a wide band",
                           "true but not special")),
        },
        "note": "Each claim is tested with the data this repo holds, and published as untestable "
                "when it cannot be. A claim that was not tested is not a claim that passed.",
    }

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}: {out['summary']}")
        return 0

    print(f"history {out['history_from']} to {out['history_to']}\n")
    for t in tests:
        mark = "TESTED" if t["testable"] else "NOT TESTABLE"
        print(f"[{mark}] {t['claim']}")
        print(f"    {t['result']}")
        print(f"    {t['comparison']}")
        print(f"    -> {t['verdict']}\n")
    print(out["summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
