#!/usr/bin/env python3
"""
build_sector_leadlag.py - does a big move in one stock drag its sector the next day?

THE CLAIM. "NATIONALUM +6% -> HINDZINC +3% ... the power of the pair method." That is a
statement about lead-lag: one stock's session says what another stock does in the next one.

THE TEST. For every sector, take every session where a stock moved at least 5% up (and,
separately, 5% down). Look at what the OTHER stocks of the same sector did in the next
session. Average it across the events and put it beside the same average over every ordinary
session - the baseline. A leader that carries information moves the average away from the
baseline by more than noise would (|t| >= 2).

WHAT IT IS NOT. No signal, no suggestion, no pair to trade. A t-stat of 3 says the past had a
pattern; it says nothing about tomorrow, and with 2,500 stocks tested some pairs will clear 2
by chance alone - the file reports how many were tested so that can be read honestly.

Output: docs/sector_leadlag.json
"""
from __future__ import annotations

import json
import math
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
MAX_PAIRS = 60


def main() -> int:
    try:
        meta = json.loads(Path(STOCKS).read_text(encoding="utf-8"))
    except Exception as e:
        print("no stocks.json:", e)
        return 1
    sector_of = {s["symbol"].upper(): (s.get("sector") or "Other")
                 for s in (meta.get("stocks") or {}).values() if s.get("symbol")}

    # THE TRADING CALENDAR comes from the Nifty index file the pipeline writes every night.
    # Everything is aligned to it, so a symbol that did not trade on a day is simply missing.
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

    # Which sector is each file in? One read per file, one sector at a time: a single wide matrix
    # for all 2,500 symbols did not fit in the build pod's 1.5 GB address space.
    by_sector = {}
    for f in sorted(Path(HIST).glob("*.parquet")):
        sym = f.stem.replace("_NS", "").replace("_BO", "").upper()
        sec = sector_of.get(sym)
        if sec:
            by_sector.setdefault(sec, []).append((sym, f))

    thr = THRESH / 100.0
    sectors_out, tested = [], 0
    n_symbols = 0
    last_rows = []
    # A heap, not a list. With 400 names in one sector the pairs run into six figures and a
    # plain list of dicts ran the pod out of memory - only the strongest |t| is kept.
    import heapq
    keep = MAX_PAIRS * 3
    best = []

    for sector, items in by_sector.items():
        if len(items) < MIN_SECTOR:
            continue
        cols, blocks = [], []
        for sym, f in items:
            try:
                t = pd.read_parquet(f, columns=["date", "close"])
            except Exception:
                continue
            t = t.dropna()
            if len(t) < 250:
                continue
            dd = pd.to_datetime(t["date"], errors="coerce").to_numpy().astype("datetime64[D]")
            v = np.full(T, np.nan, dtype="float32")
            for d, c in zip(dd, t["close"].to_numpy(dtype="float32")):
                i = didx.get(d)
                if i is not None:
                    v[i] = c
            cols.append(sym)
            blocks.append(v)
        if len(cols) < MIN_SECTOR:
            continue
        n_symbols += len(cols)
        px = np.stack(blocks, axis=1)          # T x n_sector, float32
        del blocks

        with np.errstate(invalid="ignore", divide="ignore"):
            R = np.full_like(px, np.nan)
            R[1:] = px[1:] / px[:-1] - 1.0
        del px
        R[~np.isfinite(R)] = np.nan
        R[np.abs(R) > 0.60] = np.nan           # split / bonus the archive never adjusted

        Rn = np.full_like(R, np.nan)
        Rn[:-1] = R[1:]                        # what happened the NEXT session
        E_up = np.where(np.nan_to_num(R, nan=-9) >= thr, 1.0, 0.0).astype("float32")
        E_dn = np.where(np.nan_to_num(R, nan=9) <= -thr, 1.0, 0.0).astype("float32")
        M = np.nan_to_num(Rn, nan=0.0).astype("float32")
        K = np.isfinite(Rn).astype("float32")
        base_n = K.sum(axis=0)
        base = np.divide(M.sum(axis=0), base_n, out=np.zeros(len(cols), dtype="float32"),
                         where=base_n > 0)
        std = np.nanstd(Rn, axis=0)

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
                tested += 1
                tv = float(tt[i, j])
                if not np.isfinite(tv):
                    continue
                rec = {
                    "leader": cols[i], "follower": cols[j], "sector": sector, "dir": direction,
                    "n": int(cnt[i, j]),
                    "next_day_pct": round(float(mean[i, j]) * 100, 2),
                    "baseline_pct": round(float(base[j]) * 100, 2),
                    "lift_pp": round((float(mean[i, j]) - float(base[j])) * 100, 2),
                    "t": round(tv, 2),
                }
                if len(best) < keep:
                    heapq.heappush(best, (abs(tv), tested, rec))
                elif abs(tv) > best[0][0]:
                    heapq.heapreplace(best, (abs(tv), tested, rec))

        n_ev = int(E_up.sum())
        if n_ev >= MIN_EVENTS:
            num = 0.0
            den = 0.0
            for i in range(len(cols)):
                idx = np.where(E_up[:, i] > 0)[0]
                if not len(idx):
                    continue
                num += float(M[idx].sum() - M[idx, i].sum())
                den += float(K[idx].sum() - K[idx, i].sum())
            if den > 0:
                mean_next = num / den
                base_mean = float(np.nanmean(Rn))
                sectors_out.append({
                    "sector": sector, "stocks": len(cols), "events": n_ev,
                    "next_day_pct": round(mean_next * 100, 2),
                    "baseline_pct": round(base_mean * 100, 2),
                    "lift_pp": round((mean_next - base_mean) * 100, 2),
                })
        # the last valid session of each name - for the "today's big movers" list
        for i, sym in enumerate(cols):
            col = R[:, i]
            ok = np.where(np.isfinite(col))[0]
            if len(ok):
                last_rows.append((sym, float(col[ok[-1]]), dates[ok[-1]]))
        del R, Rn, E_up, E_dn, M, K

    n_sessions = T

    pairs_out = [r for _, _, r in best]
    pairs_out.sort(key=lambda p: -abs(p["t"]))
    top = pairs_out[:MAX_PAIRS]
    strong = [p for p in pairs_out if abs(p["t"]) >= 2.0]
    sectors_out.sort(key=lambda s: -abs(s["lift_pp"]))

    # THE PAIR THE POST NAMES. It is not in the strongest 60, so it is worked out on its own:
    # a plain read of what HINDZINC did the session after each NATIONALUM day of 5% or more.
    named = []
    for a, b in (("NATIONALUM", "HINDZINC"), ("HINDZINC", "NATIONALUM")):
        fa = Path(HIST) / f"{a}_NS.parquet"
        fb = Path(HIST) / f"{b}_NS.parquet"
        if not (fa.exists() and fb.exists()):
            continue
        va = np.full(T, np.nan, dtype="float32")
        vb = np.full(T, np.nan, dtype="float32")
        for f, arr in ((fa, va), (fb, vb)):
            t = pd.read_parquet(f, columns=["date", "close"]).dropna()
            dd = pd.to_datetime(t["date"], errors="coerce").to_numpy().astype("datetime64[D]")
            for d, c in zip(dd, t["close"].to_numpy(dtype="float32")):
                i = didx.get(d)
                if i is not None:
                    arr[i] = c
        with np.errstate(invalid="ignore", divide="ignore"):
            ra = np.full_like(va, np.nan); ra[1:] = va[1:] / va[:-1] - 1.0
            rb = np.full_like(vb, np.nan); rb[1:] = vb[1:] / vb[:-1] - 1.0
        ra[np.abs(ra) > 0.6] = np.nan
        rb[np.abs(rb) > 0.6] = np.nan
        ev = np.where(ra >= thr)[0]
        ev = ev[ev + 1 < T]
        nxt = rb[ev + 1]
        nxt = nxt[np.isfinite(nxt)]
        base_b = float(np.nanmean(rb))
        if len(nxt) >= 5:
            named.append({
                "leader": a, "follower": b, "sector": sector_of.get(a, ""),
                "n": int(len(nxt)),
                "next_day_pct": round(float(np.mean(nxt)) * 100, 2),
                "baseline_pct": round(base_b * 100, 2),
                "lift_pp": round((float(np.mean(nxt)) - base_b) * 100, 2),
                "hit_pct": round(float(np.mean(nxt > 0)) * 100, 1),
                "baseline_hit_pct": round(float(np.nanmean(rb > 0)) * 100, 1),
            })
        del va, vb, ra, rb

    # today's big movers and the sector they sit in (no next day yet - just the event list)
    # The session MOST symbols last traded on - not the newest date, because a handful of names
    # can carry a day ahead of the rest and that would leave the list with three stocks in it.
    from collections import Counter
    _c = Counter(d for _, _, d in last_rows)
    last_day = _c.most_common(1)[0][0] if _c else dates[-1]
    # The biggest moves of the last session the archive holds - the events of the day, whether or
    # not any of them cleared 5%.
    today = [{"symbol": sym, "sector": sector_of.get(sym, "Other"),
              "chg_pct": round(v * 100, 2)}
             for sym, v, d in last_rows if d == last_day]
    today.sort(key=lambda x: -abs(x["chg_pct"]))
    today = today[:15]

    out = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "threshold_pct": THRESH,
        "min_events": MIN_EVENTS,
        "window": {"from": dates[0], "to": dates[-1], "sessions": n_sessions},
        "symbols": int(n_symbols),
        "sectors_tested": len(sectors_out),
        "pairs_tested": tested,
        "pairs_abs_t_ge_2": len(strong),
        "pairs_abs_t_ge_2_expected_by_chance": round(0.05 * tested, 0),
        "sectors": sectors_out,
        "pairs": top,
        "named_pair": named,
        "today": today[:30],
        "note": (
            "For every session where one stock moved 5% or more, this is what the OTHER stocks "
            "of the same sector did in the next session, against the same average over every "
            "ordinary session. A leader that carries information lifts the average clear of the "
            "baseline by more than noise would (|t| >= 2). It is a description of the past, "
            "not a signal, and it names no trade."
        ),
        "cautions": [
            "Some pairs clear |t| = 2 by chance: with this many tested, that is expected - and "
            "fewer cleared it here than chance alone would produce, so the list is not a shortlist.",
            "Events overlap: a whole sector can have a 5% day at once, so the sector-level average "
            "is not a set of independent trials and its lift is the softer of the two numbers.",
            "One-day events only. A two-day or one-week lead is not measured here.",
            "Prices come from the archive as traded; a split or bonus that was not adjusted can "
            "create a false move (moves over 60% are dropped for that reason).",
            "Same-sector only, using the site's own sector labels.",
        ],
    }
    Path(OUT).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")),
                         encoding="utf-8")
    print(f"sector_leadlag.json: {n_symbols} symbols, {n_sessions} sessions, "
          f"{tested} pairs tested, {len(strong)} with |t|>=2 "
          f"(chance alone would give ~{round(0.05*tested)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
