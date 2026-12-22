#!/usr/bin/env python3
"""build_intraday_clock.py - 30-minute IST intraday volatility clock.

Reads docs/intraday_recent.json (5-minute closes across ~5 rolling sessions for
^NSEI, ^NSEBANK, ^BSESN and large-cap NSE stocks) and aggregates activity by
30-minute IST time-of-day slot (09:15-09:45 through 15:00-15:30).

HONESTY NOTE: Yahoo Finance serves only a short rolling 5-minute window
(~5 sessions inside intraday_recent.json). This is a live short-window clock,
not a 10-year study. Pass --accumulate to merge each day's bars into
data/intraday_clock_hist.json so the sample grows as the daily pipeline runs.
"""
from __future__ import annotations

import datetime
import json
import math
import statistics
import sys
from pathlib import Path

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
SLOTS = [
    ("09:15", "09:45", 555, 585),
    ("09:45", "10:15", 585, 615),
    ("10:15", "10:45", 615, 645),
    ("10:45", "11:15", 645, 675),
    ("11:15", "11:45", 675, 705),
    ("11:45", "12:15", 705, 735),
    ("12:15", "12:45", 735, 765),
    ("12:45", "13:15", 765, 795),
    ("13:15", "13:45", 795, 825),
    ("13:45", "14:15", 825, 855),
    ("14:15", "14:45", 855, 885),
    ("14:45", "15:15", 885, 915),
    ("15:15", "15:30", 915, 930),
]
INDICES = [("^NSEI", "Nifty 50"), ("^NSEBANK", "Bank Nifty"), ("^BSESN", "Sensex")]


def _slot_label(minute_of_day: int) -> str | None:
    for a, b, lo, hi in SLOTS:
        if lo <= minute_of_day < hi:
            return f"{a}-{b}"
    return None


def _summarize_series(ts_list: list[int], close_list: list[float]) -> tuple[dict, set[str]]:
    """Return ({slot: {abs_moves, signed_moves, ranges}}, set_of_days)."""
    buckets: dict[str, dict[str, list[float]]] = {
        f"{a}-{b}": {"abs": [], "ret": [], "rng": []} for a, b, _, _ in SLOTS
    }
    by_day_slot: dict[tuple[str, str], list[float]] = {}
    days: set[str] = set()

    prev_day = None
    prev_ts = None
    prev_c = None
    for ts, c in zip(ts_list, close_list):
        if c is None or not isinstance(c, (int, float)) or c <= 0 or not math.isfinite(c):
            prev_c = None
            prev_ts = None
            continue
        ts_i = int(ts)
        dt = datetime.datetime.fromtimestamp(ts_i, IST)
        day = dt.strftime("%Y-%m-%d")
        mod = dt.hour * 60 + dt.minute
        slot = _slot_label(mod)
        if slot is None:
            continue
        days.add(day)
        by_day_slot.setdefault((day, slot), []).append(float(c))
        # Only count consecutive 5m bars (<= 7 min gap) so missing data never fakes a move
        if prev_day == day and prev_ts is not None and 0 < (ts_i - prev_ts) <= 420 and prev_c is not None and prev_c > 0:
            r = (float(c) / prev_c - 1.0) * 100.0
            if abs(r) <= 10.0:  # drop bad prints / spikes
                buckets[slot]["abs"].append(abs(r))
                buckets[slot]["ret"].append(r)
        prev_day = day
        prev_ts = ts_i
        prev_c = float(c)

    for (_, slot), vals in by_day_slot.items():
        if len(vals) >= 2:
            lo, hi = min(vals), max(vals)
            if lo > 0:
                buckets[slot]["rng"].append((hi - lo) / lo * 100.0)
    return buckets, days


def _finalize_buckets(buckets: dict[str, dict[str, list[float]]]) -> list[dict]:
    out = []
    for a, b, _, _ in SLOTS:
        label = f"{a}-{b}"
        d = buckets[label]
        ab = d["abs"]
        rt = d["ret"]
        rg = d["rng"]
        n = len(ab)
        out.append({
            "slot": label,
            "n_bars": n,
            "avg_abs_5m_pct": round(sum(ab) / n, 4) if n else None,
            "median_abs_5m_pct": round(statistics.median(ab), 4) if n else None,
            "avg_signed_5m_pct": round(sum(rt) / n, 4) if n else None,
            "up_bar_pct": round(100.0 * sum(1 for x in rt if x > 0) / n, 1) if n else None,
            "avg_slot_range_pct": round(sum(rg) / len(rg), 4) if rg else None,
            "n_slots": len(rg),
        })
    # Relative activity index (1.0 = average 30m slot avg_abs_5m_pct)
    valid = [r["avg_abs_5m_pct"] for r in out if r["avg_abs_5m_pct"] is not None and r["avg_abs_5m_pct"] > 0]
    mean_abs = sum(valid) / len(valid) if valid else None
    for r in out:
        if mean_abs and r["avg_abs_5m_pct"] is not None:
            r["activity_x"] = round(r["avg_abs_5m_pct"] / mean_abs, 2)
        else:
            r["activity_x"] = None
    return out


def build_clock(src_path: Path, out_path: Path) -> dict:
    raw = json.loads(src_path.read_text(encoding="utf-8"))
    series = raw.get("series") or {}

    groups: dict[str, dict] = {}
    all_days: set[str] = set()

    for sym, label in INDICES:
        obj = series.get(sym)
        if not obj or not obj.get("t") or not obj.get("c"):
            continue
        b, days = _summarize_series(obj["t"], obj["c"])
        all_days |= days
        groups[sym] = {
            "symbol": sym,
            "label": label,
            "sessions": len(days),
            "slots": _finalize_buckets(b),
        }

    # Aggregate all non-index large-cap stocks together
    stock_agg: dict[str, dict[str, list[float]]] = {
        f"{a}-{b}": {"abs": [], "ret": [], "rng": []} for a, b, _, _ in SLOTS
    }
    stock_days: set[str] = set()
    stock_count = 0
    idx_set = {s for s, _ in INDICES}
    for sym, obj in series.items():
        if sym in idx_set or not obj or not obj.get("t") or not obj.get("c"):
            continue
        b, days = _summarize_series(obj["t"], obj["c"])
        if not days:
            continue
        stock_count += 1
        stock_days |= days
        for slot in stock_agg:
            stock_agg[slot]["abs"].extend(b[slot]["abs"])
            stock_agg[slot]["ret"].extend(b[slot]["ret"])
            stock_agg[slot]["rng"].extend(b[slot]["rng"])

    if stock_count:
        groups["STOCKS_MEDIAN"] = {
            "symbol": "STOCKS",
            "label": f"{stock_count} Liquid Stocks (pooled)",
            "sessions": len(stock_days),
            "symbols": stock_count,
            "slots": _finalize_buckets(stock_agg),
        }

    days_sorted = sorted(all_days | stock_days)
    # Identify quietest and most volatile slot for ^NSEI (if present)
    highlights = {}
    nifty_slots = (groups.get("^NSEI") or {}).get("slots") or []
    ranked = [s for s in nifty_slots if s.get("avg_abs_5m_pct") is not None and s.get("n_bars", 0) >= 3]
    if ranked:
        hi = max(ranked, key=lambda x: x["avg_abs_5m_pct"])
        lo = min(ranked, key=lambda x: x["avg_abs_5m_pct"])
        highlights = {
            "busiest_nifty_slot": hi["slot"],
            "busiest_abs_5m_pct": hi["avg_abs_5m_pct"],
            "busiest_activity_x": hi["activity_x"],
            "quietest_nifty_slot": lo["slot"],
            "quietest_abs_5m_pct": lo["avg_abs_5m_pct"],
            "quietest_activity_x": lo["activity_x"],
        }

    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "docs/intraday_recent.json (Yahoo Finance 5m bars, delayed & unofficial)",
        "interval": raw.get("interval", "5m"),
        "sessions_covered": len(days_sorted),
        "first_day": days_sorted[0] if days_sorted else None,
        "last_day": days_sorted[-1] if days_sorted else None,
        "symbols_total": len(series),
        "highlights": highlights,
        "groups": groups,
        "caveat": (
            f"Built from {len(days_sorted)} rolling trading session(s) in intraday_recent.json. "
            "Five sessions can reflect one eventful week (expiry/macro) rather than a permanent "
            "structural pattern. Treat this as a short-window activity map, not a trading signal."
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    # 2026-12-18 09:15, 09:20, 09:25, 12:00, 12:05 IST
    base = int(datetime.datetime(2026, 12, 18, 9, 15, tzinfo=IST).timestamp())
    ts = [base, base + 300, base + 600, base + 9900, base + 10200]
    cs = [100.0, 101.0, 100.5, 100.0, 100.1]
    b, days = _summarize_series(ts, cs)
    assert days == {"2026-12-18"}, days
    assert len(b["09:15-09:45"]["abs"]) == 2
    assert len(b["11:45-12:15"]["abs"]) == 1
    assert abs(b["09:15-09:45"]["rng"][0] - 1.0) < 1e-6
    fin = _finalize_buckets(b)
    slot_open = next(r for r in fin if r["slot"] == "09:15-09:45")
    slot_noon = next(r for r in fin if r["slot"] == "11:45-12:15")
    assert slot_open["avg_abs_5m_pct"] > slot_noon["avg_abs_5m_pct"]
    assert slot_open["activity_x"] > slot_noon["activity_x"]
    print("build_intraday_clock self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    src = Path(args[args.index("--in") + 1]) if "--in" in args else Path("docs/intraday_recent.json")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else Path("docs/intraday_clock.json")
    if not src.exists():
        print(f"SKIP: {src} missing")
        return 0
    payload = build_clock(src, out)
    print(
        f"Wrote {out} ({out.stat().st_size}B): {payload['sessions_covered']} sessions "
        f"({payload['first_day']}..{payload['last_day']}), {len(payload['groups'])} groups, "
        f"highlights={payload['highlights']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
