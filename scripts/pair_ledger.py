#!/usr/bin/env python3
"""
pair_ledger.py - record every pair signal, then score it when it matures.

WHY THIS EXISTS. pairs.json is overwritten every run. It says where 21 spreads sit today and nothing
about whether last week's signal worked, so "how did my pairs do" has never had an answer. A ledger
turns a snapshot into a record.

THE DISTINCTION THAT MATTERS, AND THE REASON THIS IS NOT JUST A P&L COLUMN.
A z-score can return to zero two ways:

  1. THE SPREAD MOVED BACK. The ratio drifted toward its own average. The trade made money. This is
     what pairs trading claims to capture.

  2. THE AVERAGE MOVED TO THE RATIO. The 60-day mean slid toward the current price while the ratio
     barely moved - or moved further away. The z-score reads zero and the trade lost money.

The second case is the failure mode. A video in this series shows it plainly: the same signal that
profited in August lost 3,175 rupees in July because HDFC fell five per cent in a day and kept
falling, and the mean came down to meet it. A tracker that only reported the z-score would have
called that a success, because the z did return to zero.

So every scored signal records both: the ratio's move, the mean's move, and which one closed the gap.

WHAT IT DOES NOT DO. It does not test cointegration, does not rank pairs as tradeable, and does not
say a pair will revert. It records what happened after a z-score crossed a threshold, which is a
description and not a forecast.

Usage
-----
  python pair_ledger.py --pairs docs/pairs.json --series docs/series.json --append
  python pair_ledger.py --pairs docs/pairs.json --series docs/series.json --score
  python pair_ledger.py --report
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

LEDGER = Path("docs/pair_ledger.json")
DEFAULT_WINDOW = 20      # sessions a signal is given to resolve


def load(path: Path, what: str):
    if not path.exists():
        raise SystemExit(f"{what} not found: {path}")
    return json.loads(path.read_text())


MISSING = {}          # symbol -> why it could not be read, filled as lookups fail


def series_for(series: dict, sym: str):
    """Closes for one symbol, oldest first, or None when the symbol cannot be read.

    THE ORIGINAL BUG WAS NOT THE KEY FORMAT, IT WAS THE SILENCE. series.json keys its entries with a
    .NS suffix while pairs.json uses bare symbols, and the whole map sits under a "series" key. The
    lookup missed, returned an empty list, and every downstream check - "not enough closes" - quietly
    skipped the pair. A run that scored nothing looked exactly like a run with nothing to score.

    So a miss now returns None rather than an empty list, and the reason is recorded. The caller
    decides whether that is fatal; what it can no longer do is pass unnoticed. Several key spellings
    are still tried, because a working alias is better than a loud failure - but a total miss is loud.
    """
    if "series" in series and isinstance(series["series"], dict):
        series = series["series"]
    if not isinstance(series, dict):
        MISSING[sym] = "the series file has no map at its top level"
        return None

    tried = [sym, f"{sym}.NS", f"{sym}.ns", sym.replace(".NS", "")]
    s = None
    for cand in tried:
        if cand in series:
            s = series[cand]
            break
    if s is None:
        MISSING[sym] = f"no entry under any of {', '.join(dict.fromkeys(tried))}"
        return None

    if isinstance(s, list):
        out = [float(x) for x in s if isinstance(x, (int, float))]
    elif isinstance(s, dict):
        vals = s.get("c") or s.get("close") or s.get("values") or []
        out = [float(x) for x in vals if isinstance(x, (int, float))]
    else:
        MISSING[sym] = f"entry is a {type(s).__name__}, not a list of closes"
        return None

    if not out:
        MISSING[sym] = "entry exists but holds no numeric closes"
        return None
    return out


def report_missing(label: str) -> int:
    """Print whatever could not be read, so a run that scored nothing says why."""
    if not MISSING:
        return 0
    print(f"  {len(MISSING)} symbol(s) could not be read in the {label} pass:")
    for sym, why in sorted(MISSING.items())[:15]:
        print(f"    {sym:<14} {why}")
    if len(MISSING) > 15:
        print(f"    ... and {len(MISSING) - 15} more")
    return len(MISSING)


def zscore_now(a_closes, b_closes, window: int):
    """Current ratio, its mean and the z-score, computed the same way build_pairs does."""
    n = min(len(a_closes), len(b_closes))
    if n < window + 1:
        return None
    ratios = []
    for i in range(n - window, n):
        if b_closes[i] > 0:
            ratios.append(a_closes[i] / b_closes[i])
    if len(ratios) < 5:
        return None
    mean = statistics.mean(ratios)
    sd = statistics.pstdev(ratios)
    if sd == 0:
        return None
    cur = ratios[-1]
    return {"ratio": cur, "mean": mean, "sd": sd, "z": (cur - mean) / sd}


def cmd_append(args):
    pairs_doc = load(Path(args.pairs), "pairs file")
    series = load(Path(args.series), "series file")
    window = int(pairs_doc.get("window") or 60)
    entry = float(pairs_doc.get("entry") or 2.0)

    led = {"updated": None, "window": window, "entry": entry, "window_sessions": args.window,
           "signals": []}
    if LEDGER.exists():
        try:
            led = json.loads(LEDGER.read_text())
        except Exception:
            pass
    led.setdefault("signals", [])

    asof = str(pairs_doc.get("updated") or "")[:10]
    seen = {(s.get("date"), s.get("pair")) for s in led["signals"]}
    added = 0
    for p in pairs_doc.get("pairs") or []:
        z = p.get("z")
        if z is None or abs(float(z)) < entry:
            continue
        key = (asof, p.get("pair"))
        if key in seen:
            continue
        a, b = p.get("a"), p.get("b")
        ac, bc = series_for(series, a), series_for(series, b)
        if ac is None or bc is None:
            continue
        snap = zscore_now(ac, bc, window)
        led["signals"].append({
            "date": asof, "pair": p.get("pair"), "a": a, "b": b,
            "z": round(float(z), 3), "side": "BUY A / SELL B" if float(z) < 0 else "SELL A / BUY B",
            "ratio0": round(snap["ratio"], 6) if snap else None,
            "mean0": round(snap["mean"], 6) if snap else None,
            "sd0": round(snap["sd"], 6) if snap else None,
            "scored": False, "outcome": None,
        })
        added += 1

    led["updated"] = asof
    led["window_sessions"] = args.window
    LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=1))
    print(f"ledger: {added} new signals on {asof}, {len(led['signals'])} recorded in total")
    report_missing("append")
    return 0


def cmd_score(args):
    led = load(LEDGER, "ledger")
    series = load(Path(args.series), "series file")
    window = int(led.get("window") or 60)
    n_sessions = int(led.get("window_sessions") or DEFAULT_WINDOW)
    scored_now = 0

    for s in led.get("signals") or []:
        if s.get("scored"):
            continue
        ac, bc = series_for(series, s["a"]), series_for(series, s["b"])
        if ac is None or bc is None:
            continue
        n = min(len(ac), len(bc))
        if n < window + n_sessions + 1:
            continue
        # the ratio at the signal date and again n_sessions later, both as raw ratios
        def ratio_at(idx):
            i = n - 1 - idx
            return ac[i] / bc[i] if bc[i] > 0 else None
        now = ratio_at(0)
        later = ratio_at(n_sessions)
        mean_now = statistics.mean([ac[i] / bc[i] for i in range(n - window, n) if bc[i] > 0])
        if now is None or later is None:
            continue

        r0, m0 = s.get("ratio0"), s.get("mean0")
        if r0 is None or m0 is None:
            continue
        long_a = s["side"].startswith("BUY A")
        # the trade's return on the ratio: long A profits when the ratio rises
        ratio_move = (later - r0) / r0 * 100
        pnl_pct = ratio_move if long_a else -ratio_move

        # WHY DID THE Z RETURN? Compare how far the ratio moved against how far the mean moved.
        mean_move = (mean_now - m0) / m0 * 100 if m0 else 0.0
        gap0 = abs(r0 - m0)
        gap_now = abs(later - mean_now)
        if gap_now < gap0:
            if abs(ratio_move) >= abs(mean_move):
                why = "spread reverted"
            else:
                why = "the mean moved to the ratio"
        else:
            why = "neither - the gap widened"

        s["scored"] = True
        s["scored_on"] = n_sessions
        s["ratio_later"] = round(later, 6)
        s["mean_later"] = round(mean_now, 6)
        s["ratio_move_pct"] = round(ratio_move, 3)
        s["mean_move_pct"] = round(mean_move, 3)
        s["pnl_pct"] = round(pnl_pct, 3)
        s["why"] = why
        s["outcome"] = "win" if pnl_pct > 0 else "loss"
        scored_now += 1

    LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=1))
    print(f"scored {scored_now} signals")
    report_missing("score")
    return 0


def cmd_backfill(args):
    """Score the pairs against the history already held, instead of waiting for signals to mature.

    series.json carries 120 closes per symbol. Walking that history finds every z-crossing in it and
    scores each one, so the question "how did these pairs do" gets an answer today rather than in
    twenty sessions. It is the same arithmetic as the live ledger - only the dates come from the past
    instead of from today.

    The catch is stated in the output: 120 sessions of lookback with a 60-session window leaves about
    60 usable days, and overlapping signals on the same pair are not independent observations.
    """
    pairs_doc = load(Path(args.pairs), "pairs file")
    series = load(Path(args.series), "series file")
    window = int(pairs_doc.get("window") or 60)
    entry = float(pairs_doc.get("entry") or 2.0)
    n_sess = args.window

    rows = []
    for p in pairs_doc.get("pairs") or []:
        a, b = p.get("a"), p.get("b")
        ac, bc = series_for(series, a), series_for(series, b)
        if ac is None or bc is None:
            continue
        n = min(len(ac), len(bc))
        if n < window + n_sess + 2:
            continue
        for i in range(window, n - n_sess):
            ratios = [ac[j] / bc[j] for j in range(i - window, i) if bc[j] > 0]
            if len(ratios) < 5:
                continue
            mean = statistics.mean(ratios)
            sd = statistics.pstdev(ratios)
            if sd == 0:
                continue
            r0 = ratios[-1]
            z = (r0 - mean) / sd
            if abs(z) < entry:
                continue
            later = ac[i + n_sess] / bc[i + n_sess] if bc[i + n_sess] > 0 else None
            if later is None:
                continue
            mean_now = statistics.mean(
                [ac[j] / bc[j] for j in range(i + n_sess - window, i + n_sess) if bc[j] > 0])
            long_a = z < 0
            ratio_move = (later - r0) / r0 * 100
            pnl = ratio_move if long_a else -ratio_move
            mean_move = (mean_now - mean) / mean * 100 if mean else 0.0
            gap0, gap_now = abs(r0 - mean), abs(later - mean_now)
            if gap_now < gap0:
                why = "spread reverted" if abs(ratio_move) >= abs(mean_move) else "the mean moved to the ratio"
            else:
                why = "neither - the gap widened"
            rows.append({"pair": p.get("pair"), "z": round(z, 2), "pnl_pct": round(pnl, 3),
                         "ratio_move_pct": round(ratio_move, 3), "mean_move_pct": round(mean_move, 3),
                         "why": why, "outcome": "win" if pnl > 0 else "loss"})

    if not rows:
        report_missing("backfill")
        if MISSING:
            print("no z-crossings found, and the symbols above could not be read - that is why.")
        else:
            print("no z-crossings found in the history held - the series is too short for this window")
        return 0

    wins = sum(1 for r in rows if r["outcome"] == "win")
    print(f"{len(rows)} z-crossings in the history, {wins} won ({wins / len(rows) * 100:.0f}%), "
          f"median return {statistics.median([r['pnl_pct'] for r in rows]):+.2f}%")
    # n_sess is the resolution window; `window` is the lookback the z-score is computed over. The
    # first version printed the lookback and read as though a signal had 60 sessions to resolve.
    print(f"{n_sess} sessions to resolve, z-score over a {window}-session lookback, "
          f"entry at |z| >= {entry}\n")
    why = {}
    for r in rows:
        why[r["why"]] = why.get(r["why"], 0) + 1
    print("how the gap closed:")
    for k, v in sorted(why.items(), key=lambda x: -x[1]):
        print(f"  {k:<34}{v:>4}  ({v / len(rows) * 100:.0f}%)")
    print("\n'the mean moved to the ratio' is the failure mode: the z reads zero and the trade lost.")
    print("A tracker reporting only the z-score would count those as successes.\n")
    per = {}
    for r in rows:
        per.setdefault(r["pair"], []).append(r)
    print("by pair:")
    for pair, rs in sorted(per.items(), key=lambda x: -len(x[1]))[:10]:
        w = sum(1 for r in rs if r["outcome"] == "win")
        print(f"  {pair:<26}{w}/{len(rs)} won  median {statistics.median([r['pnl_pct'] for r in rs]):+.2f}%")
    print("\nOverlapping signals on one pair are not independent. This describes the history held,")
    print("it does not predict the next crossing.")
    report_missing("backfill")
    return 0


def cmd_report(args):
    led = load(LEDGER, "ledger")
    sig = led.get("signals") or []
    done = [s for s in sig if s.get("scored")]
    if not done:
        print(f"{len(sig)} signals recorded, none matured yet.")
        print(f"A signal is scored after {led.get('window_sessions', DEFAULT_WINDOW)} sessions.")
        print("Nothing here is a forecast; this is a record of what happened after a z-score crossed.")
        return 0

    wins = sum(1 for s in done if s["outcome"] == "win")
    print(f"{len(done)} scored of {len(sig)} recorded, {wins} won "
          f"({wins / len(done) * 100:.0f}%), median return {statistics.median([s['pnl_pct'] for s in done]):+.2f}%\n")

    why = {}
    for s in done:
        why[s["why"]] = why.get(s["why"], 0) + 1
    print("how the gap closed:")
    for k, v in sorted(why.items(), key=lambda x: -x[1]):
        print(f"  {k:<32}{v:>4}  ({v / len(done) * 100:.0f}%)")
    print()
    print("'the mean moved to the ratio' is the failure mode: the z-score reads zero and the trade")
    print("lost money. A tracker that reported only the z-score would call it a success.\n")

    per = {}
    for s in done:
        per.setdefault(s["pair"], []).append(s)
    print("by pair (three or more scored):")
    for pair, rows in sorted(per.items(), key=lambda x: -len(x[1])):
        if len(rows) < 3:
            continue
        w = sum(1 for r in rows if r["outcome"] == "win")
        print(f"  {pair:<28}{w}/{len(rows)} won  median {statistics.median([r['pnl_pct'] for r in rows]):+.2f}%")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Record pair signals and score them when they mature.")
    ap.add_argument("--pairs", default="docs/pairs.json")
    ap.add_argument("--series", default="docs/series.json")
    ap.add_argument("--window", type=int, default=DEFAULT_WINDOW,
                    help="Sessions a signal is given to resolve (default 20)")
    ap.add_argument("--append", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    if args.append:
        return cmd_append(args)
    if args.score:
        return cmd_score(args)
    if args.backfill:
        return cmd_backfill(args)
    if args.report:
        return cmd_report(args)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
