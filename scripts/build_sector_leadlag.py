#!/usr/bin/env python3
"""
build_sector_leadlag.py - does a big move in one stock drag its sector in the next sessions?

THE CLAIM. "NATIONALUM +6% -> HINDZINC +3% ... the power of the pair method." That is a
statement about lead-lag: one stock's session says what another stock does after it.

THE TEST. For every sector, take every session where a stock moved at least 5% up (and,
separately, 5% down). Look at what the OTHER stocks of the same sector did over the next
1, 2 and 5 sessions. Average it across the events and put it beside the same average over
every ordinary session - the baseline. A leader that carries information moves the average
away from the baseline by more than noise would (|t| >= 2).

WHAT IT IS NOT. No signal, no suggestion, no pair to trade. A t-stat of 3 says the past had a
pattern; it says nothing about tomorrow, and with ~700k pairs tested some will clear 2 by
chance alone - the file reports how many were tested so that can be read honestly.

Output: docs/sector_leadlag.json
"""
from __future__ import annotations

import heapq
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

OUT = "docs/sector_leadlag.json"
STOCKS = "docs/stocks.json"
HIST = "data/stock_history"
THRESH = 5.0          # a "big move" is 5% or more in one session
MIN_EVENTS = 20       # below this an average is noise and is not published
MIN_SECTOR = 5        # a sector needs this many names to have "peers"
MAX_PAIRS = 60        # kept per horizon
HORIZONS = (1, 2, 5)  # sessions after the event
NAMED = (("NATIONALUM", "HINDZINC"), ("HINDZINC", "NATIONALUM"))


def load_symbol(f, T, didx):
    """Close series on the calendar, float32, NaN where the name did not trade."""
    try:
        t = pd.read_parquet(f, columns=["date", "close"]).dropna()
    except Exception:
        return None
    if len(t) < 250:
        return None
    v = np.full(T, np.nan, dtype="float32")
    dd = pd.to_datetime(t["date"], errors="coerce").to_numpy().astype("datetime64[D]")
    for d, c in zip(dd, t["close"].to_numpy(dtype="float32")):
        i = didx.get(d)
        if i is not None:
            v[i] = c
    return v


def forward(px, h):
    """Return over the next h sessions, NaN where there is not enough data."""
    f = np.full_like(px, np.nan)
    f[:-h] = px[h:] / px[:-h] - 1.0
    return f


def main() -> int:
    try:
        meta = json.loads(Path(STOCKS).read_text(encoding="utf-8"))
    except Exception as e:
        print("no stocks.json:", e)
        return 1
    sector_of = {s["symbol"].upper(): (s.get("sector") or "Other")
                 for s in (meta.get("stocks") or {}).values() if s.get("symbol")}

    try:
        cal = pd.read_parquet("data/macro/nifty_index.parquet", columns=["date"])
        cal = pd.to_datetime(cal["date"]).sort_values().unique()
    except Exception as e:
        print("no trading calendar (data/macro/nifty_index.parquet):", e)
        return 1
    cal = cal[cal >= (cal.max() - np.timedelta64(365 * 5, "D"))]
    T = len(cal)
    didx = {d: i for i, d in enumerate(cal)}
    dates = [str(d)[:10] for d in cal]

    by_sector = {}
    for f in sorted(Path(HIST).glob("*.parquet")):
        sym = f.stem.replace("_NS", "").replace("_BO", "").upper()
        sec = sector_of.get(sym)
        if sec:
            by_sector.setdefault(sec, []).append((sym, f))

    thr = THRESH / 100.0
    sectors_out = []
    n_symbols = 0
    last_rows = []
    tested = {h: 0 for h in HORIZONS}
    strong = {h: 0 for h in HORIZONS}   # |t| >= 2 across EVERY tested pair, not just the kept 60
    keep = MAX_PAIRS * 3
    best = {h: [] for h in HORIZONS}
    seq = 0

    for sector, items in by_sector.items():
        if len(items) < MIN_SECTOR:
            continue
        cols, blocks = [], []
        for sym, f in items:
            v = load_symbol(f, T, didx)
            if v is None:
                continue
            cols.append(sym)
            blocks.append(v)
        if len(cols) < MIN_SECTOR:
            continue
        n_symbols += len(cols)
        px = np.stack(blocks, axis=1)          # T x n_sector, float32
        del blocks

        with np.errstate(invalid="ignore", divide="ignore"):
            # R[i] is the move INTO day i (px[i]/px[i-1]-1), so that a forward window that starts
            # at day i - forward(px, h)[i] = px[i+h]/px[i]-1 - begins the session AFTER the event.
            # Built the other way round (R[:-1] = px[1:]/px[:-1]-1) the "next day" window still
            # contained the event day itself and every lift came out near +1 pp with a t of 60.
            R = np.full_like(px, np.nan)
            R[1:] = px[1:] / px[:-1] - 1.0
        R[~np.isfinite(R)] = np.nan
        R[np.abs(R) > 0.60] = np.nan           # split / bonus the archive never adjusted
        E_up = np.where(np.nan_to_num(R, nan=-9) >= thr, 1.0, 0.0).astype("float32")
        E_dn = np.where(np.nan_to_num(R, nan=9) <= -thr, 1.0, 0.0).astype("float32")
        n_ev = int(E_up.sum())

        sec_row = {"sector": sector, "stocks": len(cols), "events": n_ev, "h": {}}

        for h in HORIZONS:
            F = forward(px, h)
            F[~np.isfinite(F)] = np.nan
            M = np.nan_to_num(F, nan=0.0).astype("float32")
            K = np.isfinite(F).astype("float32")
            base_n = K.sum(axis=0)
            base = np.divide(M.sum(axis=0), base_n, out=np.zeros(len(cols), dtype="float32"),
                             where=base_n > 0)
            std = np.nanstd(F, axis=0)

            def table(E):
                cnt = E.T @ K
                sm = E.T @ M
                mean = np.divide(sm, cnt, out=np.zeros_like(sm), where=cnt > 0)
                with np.errstate(divide="ignore", invalid="ignore"):
                    tt = (mean - base[None, :]) / (std[None, :] / np.sqrt(np.maximum(cnt, 1)))
                return cnt, mean, tt

            for direction, E in (("up", E_up), ("down", E_dn)):
                cnt, mean, tt = table(E)
                np.fill_diagonal(cnt, 0)
                ii, jj = np.where(cnt >= MIN_EVENTS)
                for i, j in zip(ii, jj):
                    if i == j:
                        continue
                    tested[h] += 1
                    tv = float(tt[i, j])
                    if not np.isfinite(tv):
                        continue
                    if abs(tv) >= 2.0:
                        strong[h] += 1
                    seq += 1
                    rec = {
                        "leader": cols[i], "follower": cols[j], "sector": sector,
                        "dir": direction, "n": int(cnt[i, j]),
                        "fwd_pct": round(float(mean[i, j]) * 100, 2),
                        "baseline_pct": round(float(base[j]) * 100, 2),
                        "lift_pp": round((float(mean[i, j]) - float(base[j])) * 100, 2),
                        "t": round(tv, 2),
                    }
                    if len(best[h]) < keep:
                        heapq.heappush(best[h], (abs(tv), seq, rec))
                    elif abs(tv) > best[h][0][0]:
                        heapq.heapreplace(best[h], (abs(tv), seq, rec))

            if n_ev >= MIN_EVENTS:
                num = den = 0.0
                for i in range(len(cols)):
                    idx = np.where(E_up[:, i] > 0)[0]
                    if not len(idx):
                        continue
                    num += float(M[idx].sum() - M[idx, i].sum())
                    den += float(K[idx].sum() - K[idx, i].sum())
                if den > 0:
                    mean_next = num / den
                    base_mean = float(np.nanmean(F))
                    sec_row["h"][str(h)] = {
                        "fwd_pct": round(mean_next * 100, 2),
                        "baseline_pct": round(base_mean * 100, 2),
                        "lift_pp": round((mean_next - base_mean) * 100, 2),
                    }
            del F, M, K

        for i, sym in enumerate(cols):
            col = R[:, i]
            ok = np.where(np.isfinite(col))[0]
            if len(ok):
                last_rows.append((sym, float(col[ok[-1]]), dates[ok[-1]]))
        sectors_out.append(sec_row)
        del px, R, E_up, E_dn

    pairs_out = {}
    for h in HORIZONS:
        arr = [r for _, _, r in best[h]]
        arr.sort(key=lambda p: -abs(p["t"]))
        pairs_out[str(h)] = arr[:MAX_PAIRS]

    # THE PAIR THE POST NAMES, worked out on its own for each horizon
    named = {str(h): [] for h in HORIZONS}
    for a, b in NAMED:
        fa, fb = Path(HIST) / f"{a}_NS.parquet", Path(HIST) / f"{b}_NS.parquet"
        if not (fa.exists() and fb.exists()):
            continue
        va, vb = load_symbol(fa, T, didx), load_symbol(fb, T, didx)
        if va is None or vb is None:
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            ra = np.full_like(va, np.nan); ra[1:] = va[1:] / va[:-1] - 1.0
        ra[np.abs(ra) > 0.6] = np.nan
        ev = np.where(ra >= thr)[0]
        for h in HORIZONS:
            fb_h = forward(vb, h)
            nxt = fb_h[ev]
            nxt = nxt[np.isfinite(nxt)]
            base_b = float(np.nanmean(fb_h))
            if len(nxt) >= 5:
                named[str(h)].append({
                    "leader": a, "follower": b, "sector": sector_of.get(a, ""),
                    "n": int(len(nxt)),
                    "fwd_pct": round(float(np.mean(nxt)) * 100, 2),
                    "baseline_pct": round(base_b * 100, 2),
                    "lift_pp": round((float(np.mean(nxt)) - base_b) * 100, 2),
                    "hit_pct": round(float(np.mean(nxt > 0)) * 100, 1),
                    "baseline_hit_pct": round(float(np.nanmean(fb_h > 0)) * 100, 1),
                })
            del fb_h

    # The session most symbols last traded on - not the newest date, because a handful of names
    # can carry a day ahead of the rest.
    from collections import Counter
    _c = Counter(d for _, _, d in last_rows)
    last_day = _c.most_common(1)[0][0] if _c else dates[-1]
    today = [{"symbol": sym, "sector": sector_of.get(sym, "Other"),
              "chg_pct": round(v * 100, 2)}
             for sym, v, d in last_rows if d == last_day]
    today.sort(key=lambda x: -abs(x["chg_pct"]))
    today = today[:20]

    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "threshold_pct": THRESH,
        "min_events": MIN_EVENTS,
        "horizons": list(HORIZONS),
        "window": {"from": dates[0], "to": dates[-1], "sessions": T},
        "symbols": int(n_symbols),
        "sectors_tested": len(sectors_out),
        "pairs_tested": {str(h): tested[h] for h in HORIZONS},
        "pairs_abs_t_ge_2": {str(h): strong[h] for h in HORIZONS},
        "chance_expected": {str(h): round(0.05 * tested[h]) for h in HORIZONS},
        "sectors": sectors_out,
        "pairs": pairs_out,
        "named_pair": named,
        "today": today,
        "today_date": last_day,
        "note": (
            "For every session where one stock moved 5% or more, this is what the OTHER stocks "
            "of the same sector did over the next 1, 2 and 5 sessions, against the same average "
            "over every ordinary session. A leader that carries information lifts the average "
            "clear of the baseline by more than noise would (|t| >= 2). It is a description of "
            "the past, not a signal, and it names no trade."
        ),
        "cautions": [
            "More pairs clear |t| = 2 than chance alone would give (see the count under each "
            "table), but the excess is not evidence of an edge: events overlap, so a t-statistic "
            "treats far fewer independent trials than it assumes. The list is the top of a pile, "
            "not a shortlist.",
            "Events overlap: a whole sector can have a 5% day at once, so the sector-level average "
            "is not a set of independent trials and its lift is the softer of the two numbers.",
            "Longer horizons overlap each other (a 5-session window contains the 1-session one), "
            "so the three columns are not three independent tests.",
            "Prices come from the archive as traded; a split or bonus that was not adjusted can "
            "create a false move (moves over 60% are dropped for that reason).",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")),
                         encoding="utf-8")
    print("sector_leadlag.json:", n_symbols, "symbols,", T, "sessions;",
          {h: tested[h] for h in HORIZONS}, "pairs tested;",
          {h: strong[h] for h in HORIZONS}, "with |t|>=2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
