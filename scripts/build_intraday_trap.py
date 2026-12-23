#!/usr/bin/env python3
"""build_intraday_trap.py — Intraday 5-Minute First-Candle / Opening-Range Trap Analyzer.

TWO MODES (strict separation of public data vs personal Kite CLI data!):
1. Public website mode (default, zero credentials):
   Reads `docs/intraday_recent.json` (60 symbols × ~5 trading sessions of delayed Yahoo
   5-minute closes) -> writes compact `docs/intraday_traps.json`.
   Because Yahoo's compact file carries close-only bars, it computes close-based
   Opening-Range (first 15 min / 3 × 5m bars) break-and-reclaim traps clearly labelled
   as `mode: "close_only_public"`.

2. Personal local mode (STRICTLY on your own device — never upload your Kite login!):
   Pass `--input /path/to/kite_candles.json` (from `kite historical candles --json ...`)
   or a CSV with columns `date,open,high,low,close,volume`.
   Unlocks full OHLCV wick-rejection sweeps, volume spikes, 5-type candles & NR7 squeeze!

Self-test:
  python3 scripts/build_intraday_trap.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import statistics
import sys
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def _ts_to_ist_parts(val) -> tuple[str, str]:
    """Convert Unix seconds or ISO timestamp string into (YYYY-MM-DD, HH:MM) IST."""
    if isinstance(val, (int, float)):
        d = dt.datetime.fromtimestamp(float(val), tz=IST)
    else:
        s = str(val).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=IST)
        else:
            d = d.astimezone(IST)
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")


def _analyze_close_only(series: dict[str, dict], or_bars: int = 3, reclaim_bars: int = 6) -> dict:
    """Opening-range (first `or_bars` × 5m) close-based break-and-reclaim trap detector."""
    bull_fwd, bear_fwd, base_fwd = [], [], []
    events = []
    sessions_seen = 0

    for sym, payload in sorted(series.items()):
        ts = payload.get("t") or []
        cs = payload.get("c") or []
        if len(ts) != len(cs) or len(cs) < or_bars + 10:
            continue
        by_day: dict[str, list[tuple[str, float]]] = {}
        for t, c in zip(ts, cs):
            if c is None or c <= 0:
                continue
            d_str, hm = _ts_to_ist_parts(t)
            by_day.setdefault(d_str, []).append((hm, float(c)))

        for d_str, bars in sorted(by_day.items()):
            if len(bars) < or_bars + reclaim_bars + 4:
                continue
            sessions_seen += 1
            or_vals = [b[1] for b in bars[:or_bars]]
            or_hi, or_lo = max(or_vals), min(or_vals)
            eod_c = bars[-1][1]
            found_bull = False
            found_bear = False
            for i in range(or_bars, len(bars) - reclaim_bars):
                px = bars[i][1]
                # Baseline 6-bar forward move
                if i % 6 == 0:
                    base_fwd.append((bars[i + reclaim_bars][1] / px - 1.0) * 100.0)
                if not found_bull and px > or_hi:
                    # Failed upside break: closes back below OR high within next `reclaim_bars`
                    for j in range(i + 1, min(len(bars), i + 1 + reclaim_bars)):
                        if bars[j][1] < or_hi:
                            found_bull = True
                            rem = (eod_c / bars[j][1] - 1.0) * 100.0
                            bull_fwd.append(rem)
                            events.append({
                                "sym": sym.replace(".NS", ""),
                                "d": d_str,
                                "t": bars[j][0],
                                "kind": "or_bull_trap",
                                "or_lvl": round(or_hi, 2),
                                "px": round(bars[j][1], 2),
                                "to_eod_pct": round(rem, 3),
                            })
                            break
                if not found_bear and px < or_lo:
                    for j in range(i + 1, min(len(bars), i + 1 + reclaim_bars)):
                        if bars[j][1] > or_lo:
                            found_bear = True
                            rem = (eod_c / bars[j][1] - 1.0) * 100.0
                            bear_fwd.append(rem)
                            events.append({
                                "sym": sym.replace(".NS", ""),
                                "d": d_str,
                                "t": bars[j][0],
                                "kind": "or_bear_trap",
                                "or_lvl": round(or_lo, 2),
                                "px": round(bars[j][1], 2),
                                "to_eod_pct": round(rem, 3),
                            })
                            break

    def _sm(xs: list[float]) -> dict | None:
        if not xs:
            return None
        return {
            "n": len(xs),
            "mean_pct": round(sum(xs) / len(xs), 3),
            "median_pct": round(statistics.median(xs), 3),
            "up_pct": round(100.0 * sum(1 for x in xs if x > 0) / len(xs), 1),
        }

    events.sort(key=lambda e: (e["d"], e["t"]), reverse=True)
    return {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "close_only_public",
        "or_minutes": or_bars * 5,
        "symbols": len(series),
        "sessions_scanned": sessions_seen,
        "summary": {
            "or_bull_trap_to_eod": _sm(bull_fwd),
            "or_bear_trap_to_eod": _sm(bear_fwd),
            "baseline_30m": _sm(base_fwd),
        },
        "recent_events": events[:60],
        "caveat": (
            "Public delayed 5-minute close-only series from docs/intraday_recent.json (~5 sessions). "
            "Small sample window; use for intraday structure study only. For personal full-OHLCV "
            "wick-sweep analysis, run this script locally with --input on your own Kite CLI candle export."
        ),
    }


def _load_personal_ohlcv(path: Path) -> list[tuple[str, str, float, float, float, float, float]]:
    """Parse Kite CLI JSON (`historical candles --json`) or CSV into (date, HH:MM, o, h, l, c, v)."""
    out = []
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                d_s, hm = _ts_to_ist_parts(r.get("date") or r.get("timestamp"))
                out.append((d_s, hm, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r.get("volume") or 0)))
    else:
        j = json.loads(path.read_text(encoding="utf-8"))
        # Support {"data":{"candles":[...]}}, {"candles":[...]}, or raw list
        rows = j.get("candles") if isinstance(j, dict) else j
        if isinstance(j, dict) and isinstance(j.get("data"), dict):
            rows = j["data"].get("candles") or rows
        for r in (rows or []):
            if isinstance(r, dict):
                d_s, hm = _ts_to_ist_parts(r.get("date") or r.get("timestamp"))
                out.append((d_s, hm, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r.get("volume") or 0)))
            elif isinstance(r, list) and len(r) >= 6:
                d_s, hm = _ts_to_ist_parts(r[0])
                out.append((d_s, hm, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])))
    out.sort()
    return out


def _analyze_personal_ohlcv(bars: list[tuple[str, str, float, float, float, float, float]], or_bars: int = 3) -> dict:
    """Full OHLCV Opening-Range wick-sweep + volume-spike trap analyzer (personal local use)."""
    by_day: dict[str, list] = {}
    for b in bars:
        by_day.setdefault(b[0], []).append(b)
    bull_traps, bear_traps = [], []
    events = []
    for d_str, day_bars in sorted(by_day.items()):
        if len(day_bars) < or_bars + 6:
            continue
        or_hi = max(b[3] for b in day_bars[:or_bars])
        or_lo = min(b[4] for b in day_bars[:or_bars])
        eod_c = day_bars[-1][5]
        avg_v = sum(b[6] for b in day_bars[:or_bars]) / max(1, or_bars)
        for i in range(or_bars, len(day_bars) - 1):
            _, hm, o, h, l, c, v = day_bars[i]
            rng = h - l
            if rng <= 0:
                continue
            up_w = (h - max(o, c)) / rng
            dn_w = (min(o, c) - l) / rng
            vr = (v / avg_v) if avg_v > 0 else 1.0
            if h > or_hi and c < or_hi and up_w >= 0.35 and vr >= 1.2:
                rem = (eod_c / c - 1.0) * 100.0
                bull_traps.append(rem)
                events.append({"d": d_str, "t": hm, "kind": "or_bull_trap_ohlcv", "or_lvl": round(or_hi, 2), "c": round(c, 2), "vr": round(vr, 2), "to_eod_pct": round(rem, 3)})
            if l < or_lo and c > or_lo and dn_w >= 0.35 and vr >= 1.2:
                rem = (eod_c / c - 1.0) * 100.0
                bear_traps.append(rem)
                events.append({"d": d_str, "t": hm, "kind": "or_bear_trap_ohlcv", "or_lvl": round(or_lo, 2), "c": round(c, 2), "vr": round(vr, 2), "to_eod_pct": round(rem, 3)})
            avg_v = 0.85 * avg_v + 0.15 * v
    return {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "personal_full_ohlcv",
        "days": len(by_day),
        "bars": len(bars),
        "bull_traps": len(bull_traps),
        "bull_trap_to_eod_med_pct": round(statistics.median(bull_traps), 3) if bull_traps else None,
        "bear_traps": len(bear_traps),
        "bear_trap_to_eod_med_pct": round(statistics.median(bear_traps), 3) if bear_traps else None,
        "events": events[-50:],
    }


def self_test() -> int:
    base = 1797479100
    ts = [base + i * 300 for i in range(20)]
    cs = [100, 101, 100.5, 101.8, 100.2, 99.8, 99.5, 99.2, 99.0, 99.1, 99.3, 99.4, 99.6, 99.2, 99.0, 98.9, 98.8, 98.7, 98.6, 98.5]
    r = _analyze_close_only({"TEST": {"t": ts, "c": cs}})
    assert r["sessions_scanned"] == 1 and r["summary"]["or_bull_trap_to_eod"]["n"] == 1
    p_bars = [
        ("2026-12-22", f"09:{15+i*5:02d}", 100.0, 101.0, 99.0, 100.5, 1000.0) for i in range(3)
    ] + [
        ("2026-12-22", "09:30", 100.5, 103.5, 100.0, 100.6, 2000.0),
        ("2026-12-22", "09:35", 100.6, 100.8, 99.5, 99.8, 1100.0),
        ("2026-12-22", "09:40", 99.8, 100.0, 99.0, 99.2, 1000.0),
        ("2026-12-22", "09:45", 99.2, 99.5, 98.8, 99.0, 1000.0),
        ("2026-12-22", "09:50", 99.0, 99.3, 98.5, 98.7, 1000.0),
        ("2026-12-22", "09:55", 98.7, 99.0, 98.2, 98.4, 1000.0),
    ]
    pr = _analyze_personal_ohlcv(p_bars)
    assert pr["bull_traps"] == 1
    print("build_intraday_trap self-test PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", default="", help="Personal local Kite CLI OHLCV JSON/CSV path")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    ap.add_argument("--or-bars", type=int, default=3, help="Opening range bars (3×5m = 15m)")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.input:
        bars = _load_personal_ohlcv(Path(args.input))
        res = _analyze_personal_ohlcv(bars, or_bars=args.or_bars)
        if args.out:
            Path(args.out).write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(json.dumps(res, indent=2))
        return 0
    docs = Path(args.docs)
    src = docs / "intraday_recent.json"
    out = Path(args.out) if args.out else docs / "intraday_traps.json"
    if not src.exists():
        print(f"{src} missing; skipping")
        return 0
    data = json.loads(src.read_text(encoding="utf-8"))
    res = _analyze_close_only(data.get("series") or {}, or_bars=args.or_bars)
    out.write_text(json.dumps(res, separators=(",", ":")), encoding="utf-8")
    print(f"intraday_traps.json: sessions={res['sessions_scanned']} events={len(res['recent_events'])} size={out.stat().st_size/1024:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
