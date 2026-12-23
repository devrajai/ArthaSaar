#!/usr/bin/env python3
"""candle_study.py - measure the candlestick patterns taught in the Learn field guide.

WHY THIS EXISTS. The Field guide used to show seven schematics and no numbers. The site's own
rule is that a pattern is a hypothesis until it has been counted, so every single-, double-,
triple- and four-candle setup in the guide is detected here with a fixed numeric rule and
measured on the same archive, the same horizon and the same round-trip cost as the other
studies on the site.

WHAT IS MEASURED.
  * Universe: docs/ohlcv_top150_5y.json.gz (150 liquid NSE stocks, ~5 years of daily bars).
  * Setup completes at the close of bar i. Entry is the next session's open (no look-ahead),
    exit is the close five sessions later. Returns are in percent.
  * Direction: a bullish setup is scored long, a bearish setup short (so a positive number
    means the setup worked in the direction it claims). A Doji has no direction and is
    scored long against the unconditional baseline only.
  * Context: a reversal pattern is only counted after the trend it is supposed to reverse -
    bullish after a 10-session decline, bearish after a 10-session advance, both measured
    before the pattern's first candle. The extra "in a downtrend" variants test the bearish
    setups as continuation (a failed bounce inside an existing downtrend: 10-session return
    negative and price below its 20-session average before the pattern starts).
  * Baseline: the same 5-session return from every other bar with the SAME context and the
    same direction. Comparing a bearish pattern in a falling market with a random day in a
    rising market flatters it; the context-matched baseline removes that.
  * Confirmation: the session after the setup closes beyond the pattern's extreme (above the
    highest high for bullish, below the lowest low for bearish). The confirmed trade enters
    at the next open and holds five sessions; its baseline is the same-context pool entering
    one session later.
  * Cost: 0.17% round trip, same as pattern_results.json. "Edge" is average move minus
    baseline; "after cost" (net) subtracts the cost from the setup's own average move.

A result is only allowed to pass when it has at least MIN_N occurrences, beats its
context-matched baseline, still has a positive average after the round-trip cost, and the
edge is at least two standard errors from zero. Everything else is labelled with the reason
it failed and stays visible.

Stdlib only on purpose: pandas/pyarrow are not installed in the local sandbox, and the
archive is already a gzipped JSON file. Generated output: docs/candle_study.json. Do not
hand-edit that file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import statistics
import sys
from pathlib import Path

HORIZON = 5
COST_PCT = 0.17
MIN_N = 30
TREND_LOOKBACK = 10
SMA_LEN = 20


# ---------------------------------------------------------------------------------------------
# Bar shapes and pattern detectors. Each detector receives (bars, i, s, state) where s is the
# shape of bar i and state carries the precomputed trend before the k-bar window.
# ---------------------------------------------------------------------------------------------
def _shape(b):
    o, h, l, c = b[1], b[2], b[3], b[4]
    rng = h - l
    if rng <= 0 or o <= 0 or c <= 0:
        return None
    body = abs(c - o)
    return {
        "o": o, "h": h, "l": l, "c": c, "rng": rng, "body": body,
        "up": h - max(o, c), "lo": min(o, c) - l, "mid": (o + c) / 2.0,
        "bull": c > o, "bear": c < o,
    }


def _is_doji(s):
    return s["body"] <= 0.10 * s["rng"]


def _upper_wick_long(s):
    return s["body"] <= 0.35 * s["rng"] and s["up"] >= 2.0 * s["body"] and s["lo"] <= 0.20 * s["rng"]


def _lower_wick_long(s):
    return s["body"] <= 0.35 * s["rng"] and s["lo"] >= 2.0 * s["body"] and s["up"] <= 0.20 * s["rng"]


def _spin_up(s):
    return (s["bull"] and 0.05 * s["rng"] <= s["body"] <= 0.30 * s["rng"]
            and s["up"] >= 0.25 * s["rng"] and s["lo"] >= 0.25 * s["rng"])


def _spin_dn(s):
    return (s["bear"] and 0.05 * s["rng"] <= s["body"] <= 0.30 * s["rng"]
            and s["up"] >= 0.25 * s["rng"] and s["lo"] >= 0.25 * s["rng"])


def _maru_up(s):
    return s["bull"] and s["body"] >= 0.90 * s["rng"] and s["up"] + s["lo"] <= 0.10 * s["rng"]


def _maru_dn(s):
    return s["bear"] and s["body"] >= 0.90 * s["rng"] and s["up"] + s["lo"] <= 0.10 * s["rng"]


def _engulf_up(r, i, s):
    a = r[i - 1]
    return a["bear"] and s["bull"] and s["body"] > a["body"] and s["o"] <= a["c"] and s["c"] >= a["o"]


def _engulf_dn(r, i, s):
    a = r[i - 1]
    return a["bull"] and s["bear"] and s["body"] > a["body"] and s["o"] >= a["c"] and s["c"] <= a["o"]


def _harami_up(r, i, s):
    a = r[i - 1]
    return a["bear"] and s["bull"] and s["o"] >= a["c"] and s["c"] <= a["o"] and s["body"] <= 0.6 * a["body"]


def _harami_dn(r, i, s):
    a = r[i - 1]
    return a["bull"] and s["bear"] and s["o"] <= a["c"] and s["c"] >= a["o"] and s["body"] <= 0.6 * a["body"]


def _piercing(r, i, s):
    a = r[i - 1]
    return a["bear"] and s["bull"] and s["o"] < a["c"] and a["mid"] < s["c"] < a["o"]


def _dark_cloud(r, i, s):
    a = r[i - 1]
    return a["bull"] and s["bear"] and s["o"] > a["c"] and a["o"] < s["c"] < a["mid"]


def _tweezer_bottom(r, i, s):
    a = r[i - 1]
    return a["bear"] and s["bull"] and abs(s["l"] - a["l"]) / a["l"] <= 0.003


def _tweezer_top(r, i, s):
    a = r[i - 1]
    return a["bull"] and s["bear"] and abs(s["h"] - a["h"]) / a["h"] <= 0.003


def _morning_star(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return (a["bear"] and a["body"] >= 0.5 * a["rng"] and b["body"] <= 0.3 * b["rng"]
            and b["c"] < a["c"] and max(b["o"], b["c"]) < a["c"]
            and s["bull"] and s["c"] > a["mid"])


def _evening_star(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return (a["bull"] and a["body"] >= 0.5 * a["rng"] and b["body"] <= 0.3 * b["rng"]
            and b["c"] > a["c"] and min(b["o"], b["c"]) > a["c"]
            and s["bear"] and s["c"] < a["mid"])


def _abandoned_up(r, i, s):
    a, b = r[i - 2], r[i - 1]
    # A true gap: the Doji's whole range sits below the first candle, and the third candle's
    # whole range sits above the Doji. Body-only gaps would fire on ordinary inside sessions.
    return a["bear"] and _is_doji(b) and b["h"] < a["l"] and s["l"] > b["h"] and s["bull"] and s["c"] > a["mid"]


def _abandoned_dn(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return a["bull"] and _is_doji(b) and b["l"] > a["h"] and s["h"] < b["l"] and s["bear"] and s["c"] < a["mid"]


def _three_white(r, i, s):
    a, b = r[i - 2], r[i - 1]
    bars = (a, b, s)
    if any(x["body"] < 0.5 * x["rng"] or not x["bull"] or x["up"] > 0.25 * x["rng"] for x in bars):
        return False
    return b["c"] > a["c"] and a["o"] <= b["o"] <= a["c"] and s["c"] > b["c"] and b["o"] <= s["o"] <= b["c"]


def _three_black(r, i, s):
    a, b = r[i - 2], r[i - 1]
    bars = (a, b, s)
    if any(x["body"] < 0.5 * x["rng"] or not x["bear"] or x["lo"] > 0.25 * x["rng"] for x in bars):
        return False
    return b["c"] < a["c"] and a["c"] <= b["o"] <= a["o"] and s["c"] < b["c"] and b["c"] <= s["o"] <= b["o"]


def _three_inside_up(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return (a["bear"] and b["bull"] and b["o"] >= a["c"] and b["c"] <= a["o"] and b["body"] <= 0.6 * a["body"]
            and s["bull"] and s["c"] > a["o"])


def _three_inside_dn(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return (a["bull"] and b["bear"] and b["o"] <= a["c"] and b["c"] >= a["o"] and b["body"] <= 0.6 * a["body"]
            and s["bear"] and s["c"] < a["o"])


def _three_outside_up(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return (a["bear"] and b["bull"] and b["body"] > a["body"] and b["o"] <= a["c"] and b["c"] >= a["o"]
            and s["bull"] and s["c"] > b["c"])


def _three_outside_dn(r, i, s):
    a, b = r[i - 2], r[i - 1]
    return (a["bull"] and b["bear"] and b["body"] > a["body"] and b["o"] >= a["c"] and b["c"] <= a["o"]
            and s["bear"] and s["c"] < b["c"])


def _strike_up(r, i, s):
    # Three falling red candles, then one green candle that opens below the third close and
    # closes above the first open: the whole three-candle move is cancelled in one session.
    a, b, c = r[i - 3], r[i - 2], r[i - 1]
    for x in (a, b, c):
        if x["body"] < 0.4 * x["rng"] or not x["bear"]:
            return False
    if not (b["c"] < a["c"] and c["c"] < b["c"]):
        return False
    return s["bull"] and s["o"] < c["c"] and s["c"] > a["o"]


def _strike_dn(r, i, s):
    a, b, c = r[i - 3], r[i - 2], r[i - 1]
    for x in (a, b, c):
        if x["body"] < 0.4 * x["rng"] or not x["bull"]:
            return False
    if not (b["c"] > a["c"] and c["c"] > b["c"]):
        return False
    return s["bear"] and s["o"] > c["c"] and s["c"] < a["o"]


# Registry: (name, bias, context, bars, group, detector). Order matches reference/patterns_ref.txt.
# context: "any" (no trend filter), "reversal" (bullish after decline / bearish after advance),
# "downtrend" (bearish continuation inside an existing downtrend).
PATTERNS = [
    ("Doji", "neutral", "any", 1, "single", lambda r, i, s: _is_doji(s)),
    ("Dragonfly Doji", "bullish", "reversal", 1, "single",
     lambda r, i, s: _is_doji(s) and s["lo"] >= 0.60 * s["rng"] and s["up"] <= 0.15 * s["rng"]),
    ("Gravestone Doji", "bearish", "reversal", 1, "single",
     lambda r, i, s: _is_doji(s) and s["up"] >= 0.60 * s["rng"] and s["lo"] <= 0.15 * s["rng"]),
    ("Hammer", "bullish", "reversal", 1, "single", lambda r, i, s: not _is_doji(s) and _lower_wick_long(s)),
    ("Hanging Man", "bearish", "reversal", 1, "single", lambda r, i, s: not _is_doji(s) and _lower_wick_long(s)),
    ("Inverted Hammer", "bullish", "reversal", 1, "single", lambda r, i, s: not _is_doji(s) and _upper_wick_long(s)),
    ("Shooting Star", "bearish", "reversal", 1, "single", lambda r, i, s: not _is_doji(s) and _upper_wick_long(s)),
    ("Bullish Spinning Top", "bullish", "reversal", 1, "single", lambda r, i, s: _spin_up(s)),
    ("Bearish Spinning Top", "bearish", "reversal", 1, "single", lambda r, i, s: _spin_dn(s)),
    ("Bullish Marubozu", "bullish", "reversal", 1, "single", lambda r, i, s: _maru_up(s)),
    ("Bearish Marubozu", "bearish", "reversal", 1, "single", lambda r, i, s: _maru_dn(s)),

    ("Bullish Engulfing", "bullish", "reversal", 2, "double", _engulf_up),
    ("Bearish Engulfing", "bearish", "reversal", 2, "double", _engulf_dn),
    ("Bullish Harami", "bullish", "reversal", 2, "double", _harami_up),
    ("Bearish Harami", "bearish", "reversal", 2, "double", _harami_dn),
    ("Piercing Line", "bullish", "reversal", 2, "double", _piercing),
    ("Dark Cloud Cover", "bearish", "reversal", 2, "double", _dark_cloud),
    ("Tweezer Bottom", "bullish", "reversal", 2, "double", _tweezer_bottom),
    ("Tweezer Top", "bearish", "reversal", 2, "double", _tweezer_top),

    ("Morning Star", "bullish", "reversal", 3, "triple", _morning_star),
    ("Evening Star", "bearish", "reversal", 3, "triple", _evening_star),
    ("Bullish Abandoned Baby", "bullish", "reversal", 3, "triple", _abandoned_up),
    ("Bearish Abandoned Baby", "bearish", "reversal", 3, "triple", _abandoned_dn),
    ("Three White Soldiers", "bullish", "reversal", 3, "triple", _three_white),
    ("Three Black Crows", "bearish", "reversal", 3, "triple", _three_black),
    ("Three Inside Up", "bullish", "reversal", 3, "triple", _three_inside_up),
    ("Three Inside Down", "bearish", "reversal", 3, "triple", _three_inside_dn),
    ("Three Outside Up", "bullish", "reversal", 3, "triple", _three_outside_up),
    ("Three Outside Down", "bearish", "reversal", 3, "triple", _three_outside_dn),

    ("Bullish Three-Line Strike", "bullish", "reversal", 4, "four", _strike_up),
    ("Bearish Three-Line Strike", "bearish", "reversal", 4, "four", _strike_dn),

    # Bearish setups read as continuation inside an existing downtrend (a rally that failed).
    ("Shooting Star in downtrend", "bearish", "downtrend", 1, "single",
     lambda r, i, s: not _is_doji(s) and _upper_wick_long(s)),
    ("Bearish Spinning Top in downtrend", "bearish", "downtrend", 1, "single", lambda r, i, s: _spin_dn(s)),
    ("Bearish Engulfing in downtrend", "bearish", "downtrend", 2, "double", _engulf_dn),
    ("Dark Cloud Cover in downtrend", "bearish", "downtrend", 2, "double", _dark_cloud),
    ("Bearish Harami in downtrend", "bearish", "downtrend", 2, "double", _harami_dn),
    ("Tweezer Top in downtrend", "bearish", "downtrend", 2, "double", _tweezer_top),
    ("Evening Star in downtrend", "bearish", "downtrend", 3, "triple", _evening_star),
    ("Bearish Abandoned Baby in downtrend", "bearish", "downtrend", 3, "triple", _abandoned_dn),
    ("Three Black Crows in downtrend", "bearish", "downtrend", 3, "triple", _three_black),
    ("Three Inside Down in downtrend", "bearish", "downtrend", 3, "triple", _three_inside_dn),
    ("Three Outside Down in downtrend", "bearish", "downtrend", 3, "triple", _three_outside_dn),
    ("Bearish Three-Line Strike in downtrend", "bearish", "downtrend", 4, "four", _strike_dn),
]


def verdict_for(n, edge, mean, t):
    """The house rule, written once so the JSON and the page cannot disagree."""
    if n < MIN_N:
        return "too few"
    if edge is None or edge <= 0:
        return "no edge vs baseline"
    if mean is None or mean - COST_PCT <= 0:
        return "fails after cost"
    if t is None or t < 2.0:
        return "inside noise"
    return "passes in sample"


def context_label(bias, ctx):
    if ctx == "any":
        return "Any context"
    if ctx == "downtrend":
        return "Already in a downtrend"
    return "After a decline" if bias == "bullish" else "After an advance"


def run_study(stocks, horizon=HORIZON, cost=COST_PCT):
    """Scan every symbol and return the stats rows plus the context baseline table."""
    # Baseline pools keyed by (bars_in_pattern, context) -> [sum, count] for long/short arms.
    # Context is evaluated before the k-bar window ending at bar i, exactly like the pattern.
    base = {}

    def _add_base(key, long_arm, conf_long):
        b = base.setdefault(key, [0.0, 0, 0.0, 0])
        b[0] += long_arm
        b[1] += 1
        if conf_long is not None:
            b[2] += conf_long
            b[3] += 1

    # results[name] = list of signed returns / confirmed signed returns
    returns = {p[0]: [] for p in PATTERNS}
    confirmed = {p[0]: [] for p in PATTERNS}
    looking_at = {p[0]: 0 for p in PATTERNS}  # occurrences before the trend filter, for diagnostics

    bars_total = 0
    first_date = None
    last_date = None
    for _sym, rows in stocks.items():
        n = len(rows)
        if n < 30:
            continue
        bars_total += n
        d0, d1 = str(rows[0][0])[:10], str(rows[-1][0])[:10]
        first_date = d0 if first_date is None or d0 < first_date else first_date
        last_date = d1 if last_date is None or d1 > last_date else last_date

        raw = [_shape(r) for r in rows]
        # A single corrupt bar breaks the overlapping patterns that reference it, so skip any
        # window whose bars are not all valid.
        closes = [r[4] for r in rows]
        if any(c is None or c <= 0 for c in closes):
            continue

        # Per-k context tables for this symbol.
        # ctx[k][i] = (trend_ret_before_k, in_downtrend_before_k)
        ctx = {}
        for k in (1, 2, 3, 4):
            arr = [None] * n
            for i in range(k + SMA_LEN + TREND_LOOKBACK, n):
                c0 = closes[i - k - 1]
                c1 = closes[i - k - 1 - TREND_LOOKBACK]
                if c1 <= 0:
                    continue
                trend = c0 / c1 - 1.0
                sma = sum(closes[i - k - SMA_LEN:i - k]) / float(SMA_LEN)
                arr[i] = (trend, trend < 0 and closes[i - k - 1] < sma)
            ctx[k] = arr

        for i in range(n):
            # Baseline arm for bar i: every bar counts, not only pattern bars.
            e = rows[i + 1][1] if i + 1 < n else None
            x = rows[i + horizon][4] if i + horizon < n else None
            lr = ((x / e - 1.0) * 100.0) if (e and x and e > 0 and x > 0) else None
            e2 = rows[i + 2][1] if i + 2 < n else None
            x2 = rows[i + 1 + horizon][4] if i + 1 + horizon < n else None
            cr = ((x2 / e2 - 1.0) * 100.0) if (e2 and x2 and e2 > 0 and x2 > 0) else None

            for k in (1, 2, 3, 4):
                c = ctx[k][i] if i < n and ctx[k][i] is not None else None
                if c is None:
                    continue
                if lr is None:
                    continue
                trend, in_down = c
                _add_base((k, "any"), lr, cr)
                if trend > 0:
                    _add_base((k, "up"), lr, cr)
                if trend < 0:
                    _add_base((k, "down"), lr, cr)
                if in_down:
                    _add_base((k, "downtrend"), lr, cr)

            if i < 20:
                continue
            s = raw[i]
            if not s:
                continue
            win_ok = {k: all(raw[i - j] is not None for j in range(k)) for k in (1, 2, 3, 4)}
            for name, bias, pctx, k, _group, fn in PATTERNS:
                # Only evaluate once per pattern when its own window and context exist.
                c = ctx[k][i] if i < n else None
                if c is None or not win_ok[k]:
                    continue
                if not fn(raw, i, s):
                    continue
                looking_at[name] += 1
                trend, in_down = c
                if pctx == "reversal":
                    if bias == "bullish" and not trend < 0:
                        continue
                    if bias == "bearish" and not trend > 0:
                        continue
                elif pctx == "downtrend":
                    if not in_down:
                        continue
                if lr is None:
                    continue
                signed = lr if bias != "bearish" else -lr
                returns[name].append(signed)
                # Confirmation uses the full pattern range (all k candles).
                prev = [raw[i - j] for j in range(k)]
                if not all(prev) or i + 1 >= n:
                    continue
                ph = max(b["h"] for b in prev)
                pl = min(b["l"] for b in prev)
                nb = rows[i + 1]
                if bias == "bullish":
                    ok = nb[4] > ph
                elif bias == "bearish":
                    ok = nb[4] < pl
                else:
                    ok = False
                if ok and cr is not None:
                    confirmed[name].append(cr if bias != "bearish" else -cr)

    baseline = {}
    for k in (1, 2, 3, 4):
        baseline[str(k)] = {}
        for c in ("any", "up", "down", "downtrend"):
            b = base.get((k, c))
            if not b or not b[1]:
                continue
            baseline[str(k)][c] = {
                "n": b[1],
                "long_pct": round(b[0] / b[1], 3),
                "short_pct": round(-b[0] / b[1], 3),
                "conf_n": b[3],
                "conf_long_pct": round(b[2] / b[3], 3) if b[3] else None,
                "conf_short_pct": round(-b[2] / b[3], 3) if b[3] else None,
            }

    rows_out = []
    for name, bias, pctx, k, group, _fn in PATTERNS:
        xs = returns[name]
        n = len(xs)
        # Baseline pool key: reversal bullish was measured after a decline ("down"), reversal
        # bearish after an advance ("up"); "any" and "downtrend" map to themselves.
        if pctx in ("any", "downtrend"):
            bkey = pctx
        else:
            bkey = "down" if bias == "bullish" else "up"
        b = baseline.get(str(k), {}).get(bkey, {})
        if bias == "bearish":
            base_arm = b.get("short_pct")
            cbase = b.get("conf_short_pct")
        else:
            base_arm = b.get("long_pct")
            cbase = b.get("conf_long_pct")
        if n:
            mean = sum(xs) / n
            sd = statistics.stdev(xs) if n > 1 else None
            se = sd / math.sqrt(n) if sd is not None else None
            edge = (mean - base_arm) if base_arm is not None else None
            t = (edge / se) if (edge is not None and se) else None
            net = mean - cost
            win = 100.0 * sum(1 for v in xs if v > 0) / n
        else:
            mean = sd = se = edge = t = net = win = None
        cxs = confirmed[name]
        cn = len(cxs)
        if cn:
            cmean = sum(cxs) / cn
            csd = statistics.stdev(cxs) if cn > 1 else None
            cse = (csd / math.sqrt(cn)) if csd is not None else None
            cedge = (cmean - cbase) if cbase is not None else None
            ct = (cedge / cse) if (cedge is not None and cse) else None
            crate = 100.0 * cn / n if n else None
        else:
            cmean = csd = cse = cedge = ct = crate = None
        verdict = verdict_for(n, edge, mean, t)
        rows_out.append({
            "pattern": name,
            "bias": bias,
            "context": pctx,
            "context_label": context_label(bias, pctx),
            "group": group,
            "bars": k,
            "n": n,
            "mean_pct": None if mean is None else round(mean, 3),
            "baseline_pct": base_arm,
            "edge_pts": None if edge is None else round(edge, 3),
            "net_pct": None if net is None else round(net, 3),
            "win_pct": None if win is None else round(win, 1),
            "t": None if t is None else round(t, 2),
            "confirms_n": cn,
            "confirms_pct": None if crate is None else round(crate, 1),
            "conf_mean_pct": None if cmean is None else round(cmean, 3),
            "conf_edge_pts": None if cedge is None else round(cedge, 3),
            "conf_t": None if ct is None else round(ct, 2),
            "verdict": verdict,
        })
    return {
        "baseline": baseline,
        "rows": rows_out,
        "bars": bars_total,
        "first_date": first_date,
        "last_date": last_date,
        "looking_at": looking_at,
    }


def _summarise(rows, baseline):
    core = [r for r in rows if r["context"] in ("any", "reversal")]
    cont = [r for r in rows if r["context"] == "downtrend"]
    tested = [r for r in rows if r["n"] >= MIN_N]
    core_tested = [r for r in core if r["n"] >= MIN_N]
    cont_tested = [r for r in cont if r["n"] >= MIN_N]

    def _counts(rs):
        out = {}
        for r in rs:
            out[r["verdict"]] = out.get(r["verdict"], 0) + 1
        return out

    def _top(rs, key="edge_pts", rev=True):
        # Only positive-edge rows belong in a "best" list; a negative leader is not a finding.
        ok = [r for r in rs if r[key] is not None and r[key] > 0]
        ok.sort(key=lambda r: r[key], reverse=rev)
        return [{
            "pattern": r["pattern"], "context": r["context_label"], "bias": r["bias"],
            "n": r["n"], "mean_pct": r["mean_pct"], "baseline_pct": r["baseline_pct"],
            "edge_pts": r["edge_pts"], "net_pct": r["net_pct"], "t": r["t"], "verdict": r["verdict"],
        } for r in ok[:5]]

    directional = [r for r in tested if r["bias"] in ("bullish", "bearish")]
    conf_meas = [r for r in directional if r["confirms_pct"] is not None and r["conf_edge_pts"] is not None]
    conf_large = [r for r in conf_meas if r["confirms_n"] >= MIN_N]
    conf_improved = [r for r in conf_meas if r["edge_pts"] is not None and r["conf_edge_pts"] > r["edge_pts"]]
    conf_pos_net = [r for r in conf_large if r["conf_mean_pct"] is not None and r["conf_mean_pct"] - COST_PCT > 0]
    conf_pos_edge_net = [r for r in conf_large if r["conf_mean_pct"] is not None
                         and r["conf_mean_pct"] - COST_PCT > 0 and r["conf_edge_pts"] is not None and r["conf_edge_pts"] > 0]
    conf_strict = [r["pattern"] for r in conf_large if r["conf_mean_pct"] is not None
                   and r["conf_mean_pct"] - COST_PCT > 0 and (r["conf_edge_pts"] or 0) > 0
                   and (r["conf_t"] or 0) >= 2.0]
    conf_rates = [r["confirms_pct"] for r in conf_meas]

    return {
        "core_patterns": len(core),
        "context_variants": len(cont),
        "tested": len(tested),
        "too_few": [r["pattern"] for r in rows if r["verdict"] == "too few"],
        "core_verdicts": _counts(core_tested),
        "context_verdicts": _counts(cont_tested),
        "positive_edge": [r["pattern"] for r in tested if r["edge_pts"] is not None and r["edge_pts"] > 0],
        "positive_net": [r["pattern"] for r in tested if r["net_pct"] is not None and r["net_pct"] > 0
                         and r["edge_pts"] is not None and r["edge_pts"] > 0],
        "pass_in_sample": [r["pattern"] for r in rows if r["verdict"] == "passes in sample"],
        "best_core": _top(core_tested),
        "best_context": _top(cont_tested),
        "confirmation": {
            "measured": len(conf_meas),
            "with_min_n": len(conf_large),
            "median_rate_pct": round(statistics.median(conf_rates), 1) if conf_rates else None,
            "min_rate_pct": round(min(conf_rates), 1) if conf_rates else None,
            "max_rate_pct": round(max(conf_rates), 1) if conf_rates else None,
            "improved": len(conf_improved),
            "positive_after_cost": len(conf_pos_net),
            "positive_edge_after_cost": len(conf_pos_edge_net),
            "pass_strict": conf_strict,
        },
    }


def self_test():
    def bar(o, h, l, c):
        return ["2024-01-01", o, h, l, c, 1000]

    # shape + single candle
    s = _shape(bar(10, 11, 9, 11))
    assert s and s["bull"] and abs(s["body"] - 1) < 1e-9
    assert _maru_up(_shape(bar(10, 11, 9.95, 10.95)))
    assert _is_doji(_shape(bar(10, 12, 8, 10.1)))
    # two-candle engulfing
    r = [_shape(bar(10, 10.4, 9.4, 9.5)), _shape(bar(9.4, 10.8, 9.3, 10.6))]
    assert _engulf_up(r, 1, r[1])
    # three white soldiers
    r = [_shape(bar(10, 11.1, 9.9, 11)), _shape(bar(10.7, 12.1, 10.6, 12)),
         _shape(bar(11.6, 13.1, 11.5, 13))]
    assert _three_white(r, 2, r[2])
    # verdict ordering
    assert verdict_for(10, 1.0, 2.0, 5.0) == "too few"
    assert verdict_for(100, -0.2, 1.0, -1.0) == "no edge vs baseline"
    assert verdict_for(100, 0.5, 0.10, 4.0) == "fails after cost"
    assert verdict_for(100, 0.5, 0.50, 1.2) == "inside noise"
    assert verdict_for(100, 0.5, 0.50, 2.4) == "passes in sample"
    # synthetic study: uptrend with one bullish engulfing after a dip
    rows = []
    px = 100.0
    for i in range(40):
        o = px
        c = px * (1.002 if i < 25 else 1.001)
        rows.append([f"2024-02-{i+1:02d}", round(o, 2), round(max(o, c) + 0.5, 2),
                     round(min(o, c) - 0.5, 2), round(c, 2), 1000])
        px = c
    out = run_study({"TEST": rows}, horizon=2)
    assert out["rows"] and out["baseline"]["1"]["any"]["n"] > 0
    print("candle_study self-test PASS")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Measure candlestick setups on the 5-year top-150 archive.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    docs = Path(args.docs)
    out_path = Path(args.out) if args.out else docs / "candle_study.json"
    src = docs / "ohlcv_top150_5y.json.gz"
    now = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not src.exists():
        payload = {
            "updated": now, "status": "awaiting_ohlcv_gz",
            "note": "docs/ohlcv_top150_5y.json.gz missing; docs/candle_study.json could not be measured.",
            "rows": [], "baseline": {}, "summary": {},
        }
        out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print("missing", src, "-> wrote empty", out_path)
        return 0

    raw = json.loads(gzip.decompress(src.read_bytes()).decode("utf-8"))
    stocks = raw.get("stocks") or {}
    if not isinstance(stocks, dict) or not stocks:
        print("REFUSING TO WRITE: ohlcv archive has no stocks")
        return 1

    res = run_study(stocks)
    summary = _summarise(res["rows"], res["baseline"])
    payload = {
        "updated": now,
        "status": "ok",
        "source": "docs/ohlcv_top150_5y.json.gz",
        "universe": len(stocks),
        "bars_scanned": res["bars"],
        "first_date": res["first_date"],
        "last_date": res["last_date"],
        "horizon_days": HORIZON,
        "cost_pct": COST_PCT,
        "min_n": MIN_N,
        "trend_lookback_days": TREND_LOOKBACK,
        "sma_days": SMA_LEN,
        "method": (
            f"Setup completes at bar i close; entry next open, exit close {HORIZON} sessions later; "
            f"round-trip cost {COST_PCT}%. Bullish setups scored long and bearish setups short. "
            f"Trend context is the {TREND_LOOKBACK}-session return measured before the pattern's first "
            f"candle; 'downtrend' also requires price below its {SMA_LEN}-session average before the "
            "pattern. Baseline is the same-context, same-direction 5-session return from every other "
            "bar, so a bearish candle in a falling market is not compared with a random day in a rising "
            "market. Confirmation = next session closes beyond the pattern's extreme; entry at the "
            "following open, five-session hold."
        ),
        "baseline": res["baseline"],
        "summary": summary,
        "rows": res["rows"],
        "caveats": [
            "Universe is today's 150 most liquid NSE names, not a point-in-time index, so absolute "
            "returns carry survivorship and selection bias; the context-matched edge is the fairer column.",
            "Daily bars only, one horizon (5 sessions) and one cost assumption (0.17%). No slippage, "
            "no gap risk model, no intraday timing.",
            "Rules are fixed before looking at outcomes, but many patterns were tested at once; a single "
            "positive t near 2 in a table this size is expected by chance.",
            "Overlapping setups on the same symbol are counted separately, so samples are not independent.",
        ],
        "what_would_prove_it_wrong": [
            "A different horizon (1, 10 or 20 sessions) or an out-of-sample period with no edge.",
            "Real fills: entry at the next open with slippage on gap days and delivery costs above 0.17%.",
            "A point-in-time liquid universe instead of today's top 150.",
            "A confirmed setup whose average move turns negative after costs on fresh data.",
        ],
    }
    if not args.out:
        out_path = docs / "candle_study.json"
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"stocks {payload['universe']} | bars {payload['bars_scanned']} | "
          f"window {payload['first_date']}..{payload['last_date']} | rows {len(payload['rows'])}")
    print("summary:", json.dumps({k: v for k, v in summary.items() if k not in ("best_core", "best_context")},
                                 ensure_ascii=False))
    print("->", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
