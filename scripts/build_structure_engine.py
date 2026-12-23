#!/usr/bin/env python3
"""build_structure_engine.py — Honest Market Structure, Trap & Compression Engine.

Reverse-engineers common "trap trading", "double compression", "5-type candle",
"gap magnet", "money-flow proxy" and "confluence cluster" concepts into strict,
zero-look-ahead OHLCV arithmetic — and tests EVERY signal against a random-day
baseline across the 5Y top-150 NSE liquid universe (docs/ohlcv_top150_5y.json.gz).

Honesty notes:
- True tick-level Volume Delta / order-book imbalance requires live L1/L2 feeds.
  This script computes an EOD Close-Location-Value Money Flow proxy (CMF10) and
  labels it explicitly as a proxy.
- NSE publishes 4 participant categories (FII, DII, Pro, Client); no speculative
  "5th hidden player" is modelled.
- Every signal reports sample count (n), forward 1d/5d/20d mean & median return,
  positive %, baseline positive %, lift (pp), and holds (bool).
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math
import statistics
import sys
from pathlib import Path


def _pct(a: float, b: float) -> float:
    return (a / b - 1.0) * 100.0 if b and b > 0 else 0.0


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 3) if xs else None


def _med(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 3) if xs else None


def _up_pct(xs: list[float]) -> float | None:
    return round(100.0 * sum(1 for x in xs if x > 0) / len(xs), 1) if xs else None


def _classify_candle(o: float, h: float, l: float, c: float,
                     po: float, ph: float, pl: float, pc: float,
                     vol: float, avg_vol20: float, avg_rng20: float) -> str:
    """Pure OHLC 5-type candle classifier (zero look-ahead)."""
    rng = h - l
    if rng <= 0:
        return "inside"
    body = abs(c - o)
    body_pct = body / rng
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l
    max_wick_pct = max(upper_wick, lower_wick) / rng

    # 1. Inside / Compression bar
    if h <= ph and l >= pl:
        return "inside"
    # 2. Reversal / Engulfing with volume confirmation
    prev_body = abs(pc - po)
    bull_engulf = (c > o and pc < po and o <= pc and c >= po and body > prev_body)
    bear_engulf = (c < o and pc > po and o >= pc and c <= po and body > prev_body)
    if (bull_engulf or bear_engulf) and avg_vol20 > 0 and vol >= 1.2 * avg_vol20:
        return "reversal"
    # 3. Absorption / Pin bar
    if max_wick_pct >= 0.60 and body_pct <= 0.30 and avg_vol20 > 0 and vol >= 1.2 * avg_vol20:
        return "absorption"
    # 4. Expansion / Momentum bar
    if body_pct >= 0.65 and avg_rng20 > 0 and rng >= 1.3 * avg_rng20:
        return "expansion"
    # 5. Indecision / Doji
    if body_pct <= 0.15:
        return "indecision"
    return "normal"


def _analyze_stock(rows: list[list], deliv_flag: str = "", gti_state: str = "") -> tuple[dict | None, dict]:
    """Process one stock's OHLCV bars ([date, o, h, l, c, v]) with zero look-ahead."""
    clean = []
    for r in rows:
        if len(r) < 6:
            continue
        d, o, h, l, c, v = str(r[0])[:10], r[1], r[2], r[3], r[4], r[5]
        if None in (o, h, l, c, v) or o <= 0 or h <= 0 or l <= 0 or c <= 0 or h < l:
            continue
        clean.append((d, float(o), float(h), float(l), float(c), max(0.0, float(v))))
    clean.sort(key=lambda x: x[0])
    n = len(clean)
    if n < 150:
        return None, {}

    buckets: dict[str, dict[str, list[float]]] = {}
    gap_stats: dict[str, dict[str, int]] = {
        "1-2%": {"total": 0, "filled": 0},
        "2-4%": {"total": 0, "filled": 0},
        "4%+": {"total": 0, "filled": 0},
    }
    ov_rets: list[float] = []
    in_rets: list[float] = []

    def add(sig: str, r1: float, r5: float, r20: float) -> None:
        b = buckets.setdefault(sig, {"r1": [], "r5": [], "r20": []})
        b["r1"].append(r1)
        b["r5"].append(r5)
        b["r20"].append(r20)

    # Precompute rolling helpers cleanly using trailing slices <= i
    closes = [x[4] for x in clean]
    highs = [x[2] for x in clean]
    lows = [x[3] for x in clean]
    vols = [x[5] for x in clean]
    rngs = [x[2] - x[3] for x in clean]

    bb_widths: list[float | None] = [None] * n
    cmf10_arr: list[float | None] = [None] * n
    mfv_arr: list[float] = [0.0] * n
    for i in range(n):
        d, o, h, l, c, v = clean[i]
        rng = h - l
        clv = (((c - l) - (h - c)) / rng) if rng > 0 else 0.0
        mfv_arr[i] = clv * v
        if i >= 19:
            sl = closes[i - 19:i + 1]
            mu = sum(sl) / 20.0
            var = sum((x - mu) ** 2 for x in sl) / 20.0
            sd = math.sqrt(var)
            bb_widths[i] = (4.0 * sd / mu * 100.0) if mu > 0 else 0.0
        if i >= 9:
            dv = sum(vols[i - 9:i + 1])
            cmf10_arr[i] = (sum(mfv_arr[i - 9:i + 1]) / dv) if dv > 0 else 0.0

    # Track recent unfilled gaps (last 250 bars)
    open_gaps_up: list[tuple[str, float, float]] = []   # (date, gap_low=prev_h, gap_pct)
    open_gaps_dn: list[tuple[str, float, float]] = []   # (date, gap_high=prev_l, gap_pct)
    start_gap = max(1, n - 250)
    for i in range(1, n):
        d, o, h, l, c, v = clean[i]
        _, po, ph, pl, pc, pv = clean[i - 1]
        # Skip extreme split/error jumps (> 35% overnight)
        ov = _pct(o, pc)
        intr = _pct(c, o)
        if abs(ov) <= 35.0 and abs(intr) <= 35.0:
            ov_rets.append(ov)
            in_rets.append(intr)
            if i >= start_gap:
                # Update existing open gaps for fills
                open_gaps_up = [g for g in open_gaps_up if l > g[1]]
                open_gaps_dn = [g for g in open_gaps_dn if h < g[1]]
                # Detect new opening gap >= 1%
                if abs(ov) >= 1.0:
                    gmag = abs(ov)
                    gb = "1-2%" if gmag < 2.0 else ("2-4%" if gmag < 4.0 else "4%+")
                    if i + 20 < n:
                        gap_stats[gb]["total"] += 1
                        if ov > 0:
                            filled = any(clean[k][3] <= pc for k in range(i, i + 21))
                        else:
                            filled = any(clean[k][2] >= pc for k in range(i, i + 21))
                        if filled:
                            gap_stats[gb]["filled"] += 1
                    if ov > 0 and l > ph:
                        open_gaps_up.append((d, ph, round(ov, 2)))
                    elif ov < 0 and h < pl:
                        open_gaps_dn.append((d, pl, round(ov, 2)))

    # Audit every bar from index 140..n-21 (strictly trailing features, forward 1/5/20 returns)
    latest_info: dict = {}
    recent_traps: list[list] = []     # [date, kind] for last 120 bars
    recent_squeeze: list[str] = []     # [date] for last 120 bars

    for i in range(140, n):
        d, o, h, l, c, v = clean[i]
        _, po, ph, pl, pc, pv = clean[i - 1]
        avg_v20 = sum(vols[i - 20:i]) / 20.0
        avg_r20 = sum(rngs[i - 20:i]) / 20.0
        prev_h20 = max(highs[i - 20:i])
        prev_l20 = min(lows[i - 20:i])
        rng = h - l
        up_wick = (h - max(o, c)) / rng if rng > 0 else 0.0
        dn_wick = (min(o, c) - l) / rng if rng > 0 else 0.0
        vol_ratio = (v / avg_v20) if avg_v20 > 0 else 1.0

        ctype = _classify_candle(o, h, l, c, po, ph, pl, pc, v, avg_v20, avg_r20)
        bull_trap = (h > prev_h20 and c < prev_h20 and up_wick >= 0.35 and vol_ratio >= 1.2)
        bear_trap = (l < prev_l20 and c > prev_l20 and dn_wick >= 0.35 and vol_ratio >= 1.2)
        nr7 = rng <= min(rngs[i - 6:i + 1]) and rng > 0
        bbw = bb_widths[i]
        bbw_hist = [x for x in bb_widths[i - 119:i + 1] if x is not None]
        bb_low = False
        if bbw is not None and len(bbw_hist) >= 60:
            s_hist = sorted(bbw_hist)
            p20 = s_hist[int(0.20 * (len(s_hist) - 1))]
            bb_low = bbw <= p20
        squeeze = nr7 and bb_low
        cmf10 = cmf10_arr[i] if cmf10_arr[i] is not None else 0.0

        # Independent confluence count (0..4 intraday/bar factors; +1 delivery/GTI on latest bar)
        conf = (
            (1 if bear_trap else 0)
            + (1 if squeeze else 0)
            + (1 if cmf10 >= 0.25 else 0)
            + (1 if (ctype in ("absorption", "reversal") and c >= o) else 0)
        )

        if i >= n - 120:
            if bull_trap:
                recent_traps.append([d, "bull_trap"])
            elif bear_trap:
                recent_traps.append([d, "bear_trap"])
            if squeeze:
                recent_squeeze.append(d)

        if i == n - 1:
            extra_conf = 1 if (deliv_flag in ("accumulation", "flat + delivery") or gti_state.lower().startswith("accum")) else 0
            # Nearest unfilled gap above/below current close
            g_up = min((g for g in open_gaps_up if g[1] < c), key=lambda g: c - g[1], default=None)
            g_dn = min((g for g in open_gaps_dn if g[1] > c), key=lambda g: g[1] - c, default=None)
            latest_info = {
                "d": d,
                "c": round(c, 2),
                "chg1d": round(_pct(c, pc), 2),
                "vr": round(vol_ratio, 2),
                "candle": ctype,
                "trap": "bull_trap" if bull_trap else ("bear_trap" if bear_trap else ""),
                "sqz": bool(squeeze),
                "cmf": round(cmf10, 3),
                "conf": conf + extra_conf,
                "gap_below": [g_up[0], round(g_up[1], 2), round(_pct(g_up[1], c), 2)] if g_up else None,
                "gap_above": [g_dn[0], round(g_dn[1], 2), round(_pct(g_dn[1], c), 2)] if g_dn else None,
                "traps": recent_traps[-18:],
                "sqz_dates": recent_squeeze[-18:],
            }

        if i + 20 >= n:
            continue
        r1 = _pct(closes[i + 1], c)
        r5 = _pct(closes[i + 5], c)
        r20 = _pct(closes[i + 20], c)
        # Skip corporate-action/corrupt spikes in forward returns
        if abs(r1) > 35.0 or abs(r5) > 60.0 or abs(r20) > 120.0:
            continue

        add("baseline", r1, r5, r20)
        add(f"candle:{ctype}", r1, r5, r20)
        if bull_trap:
            add("trap:bull_trap", r1, r5, r20)
        if bear_trap:
            add("trap:bear_trap", r1, r5, r20)
        if squeeze:
            add("compression:double_squeeze", r1, r5, r20)
        if cmf10 >= 0.25:
            add("flow:cmf10_strong_pos", r1, r5, r20)
        elif cmf10 <= -0.25:
            add("flow:cmf10_strong_neg", r1, r5, r20)
        if conf >= 2:
            add("confluence:score_2_plus", r1, r5, r20)
        if conf >= 3:
            add("confluence:score_3_plus", r1, r5, r20)

    return latest_info, {
        "buckets": buckets,
        "gap_stats": gap_stats,
        "ov_rets": ov_rets,
        "in_rets": in_rets,
    }


def _merge_and_build(stocks: dict[str, list[list]], deliv_map: dict[str, str], gti_map: dict[str, str]) -> dict:
    agg: dict[str, dict[str, list[float]]] = {}
    gap_agg = {k: {"total": 0, "filled": 0} for k in ("1-2%", "2-4%", "4%+")}
    all_ov: list[float] = []
    all_in: list[float] = []
    symbols_out: dict[str, dict] = {}

    for sym, rows in sorted(stocks.items()):
        su = sym.upper()
        info, st = _analyze_stock(rows, deliv_map.get(su, ""), gti_map.get(su, ""))
        if not info:
            continue
        symbols_out[su] = info
        for k, d in st["buckets"].items():
            t = agg.setdefault(k, {"r1": [], "r5": [], "r20": []})
            t["r1"].extend(d["r1"])
            t["r5"].extend(d["r5"])
            t["r20"].extend(d["r20"])
        for gb, gd in st["gap_stats"].items():
            gap_agg[gb]["total"] += gd["total"]
            gap_agg[gb]["filled"] += gd["filled"]
        all_ov.extend(st["ov_rets"])
        all_in.extend(st["in_rets"])

    base = agg.get("baseline", {"r1": [], "r5": [], "r20": []})
    base_up5 = _up_pct(base["r5"]) or 50.0
    base_up20 = _up_pct(base["r20"]) or 50.0
    base_m5 = _med(base["r5"]) or 0.0
    base_m20 = _med(base["r20"]) or 0.0

    audit_rows = []
    for sig, d in sorted(agg.items()):
        cnt = len(d["r5"])
        if cnt < 20:
            continue
        up5 = _up_pct(d["r5"]) or 0.0
        up20 = _up_pct(d["r20"]) or 0.0
        lift5 = round(up5 - base_up5, 1)
        lift20 = round(up20 - base_up20, 1)
        holds = (sig != "baseline") and cnt >= 200 and (abs(lift5) >= 2.0 or abs(lift20) >= 2.0)
        audit_rows.append({
            "signal": sig,
            "n": cnt,
            "med_1d": _med(d["r1"]),
            "med_5d": _med(d["r5"]),
            "med_20d": _med(d["r20"]),
            "up_5d_pct": up5,
            "up_20d_pct": up20,
            "lift_5d_pp": lift5,
            "lift_20d_pp": lift20,
            "holds": bool(holds),
        })
    audit_rows.sort(key=lambda r: (0 if r["signal"] == "baseline" else 1, -abs(r["lift_20d_pp"])))

    gap_summary = {}
    for gb, gd in gap_agg.items():
        tot = gd["total"]
        gap_summary[gb] = {
            "total": tot,
            "filled_20d": gd["filled"],
            "fill_rate_pct": round(100.0 * gd["filled"] / tot, 1) if tot else None,
        }

    # Count current live flags across universe
    live_counts = {
        "bull_trap": sum(1 for v in symbols_out.values() if v["trap"] == "bull_trap"),
        "bear_trap": sum(1 for v in symbols_out.values() if v["trap"] == "bear_trap"),
        "double_squeeze": sum(1 for v in symbols_out.values() if v["sqz"]),
        "confluence_2_plus": sum(1 for v in symbols_out.values() if v["conf"] >= 2),
        "confluence_3_plus": sum(1 for v in symbols_out.values() if v["conf"] >= 3),
    }

    return {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "universe": len(symbols_out),
        "bars_tested": len(base["r5"]),
        "baseline": {
            "n": len(base["r5"]),
            "med_5d": base_m5,
            "med_20d": base_m20,
            "up_5d_pct": base_up5,
            "up_20d_pct": base_up20,
        },
        "overnight_vs_intraday": {
            "bars": len(all_ov),
            "overnight_mean_pct": _mean(all_ov),
            "overnight_up_pct": _up_pct(all_ov),
            "intraday_mean_pct": _mean(all_in),
            "intraday_up_pct": _up_pct(all_in),
        },
        "gap_fill_20d": gap_summary,
        "live_counts": live_counts,
        "audit": audit_rows,
        "symbols": symbols_out,
        "caveat": (
            "Zero-look-ahead EOD study across liquid NSE equities. CMF10 is an EOD Close-Location-Value "
            "money-flow proxy, NOT tick-level Volume Delta. NSE discloses 4 participant types (FII, DII, Pro, Client). "
            "A signal is marked holds=true only with n>=200 and |lift|>=2.0 pp vs random-day baseline; "
            "transaction costs/STT are excluded from raw event medians. Educational research, not advice."
        ),
    }


def _load_optional_maps(docs: Path) -> tuple[dict[str, str], dict[str, str]]:
    deliv_map: dict[str, str] = {}
    gti_map: dict[str, str] = {}
    dp = docs / "delivery_scan.json"
    if dp.exists():
        try:
            d = json.loads(dp.read_text(encoding="utf-8"))
            for r in d.get("rows") or []:
                s = str(r.get("symbol") or "").upper()
                if s and r.get("flag"):
                    deliv_map[s] = str(r["flag"]).lower()
        except Exception:
            pass
    gp = docs / "gti.json"
    if gp.exists():
        try:
            g = json.loads(gp.read_text(encoding="utf-8"))
            for r in g.get("rows") or g.get("items") or []:
                s = str(r.get("symbol") or r.get("s") or "").upper()
                st = str(r.get("state") or r.get("ad_state") or "")
                if s and st:
                    gti_map[s] = st
        except Exception:
            pass
    return deliv_map, gti_map


def build(docs: Path, out_path: Path) -> dict:
    src = docs / "ohlcv_top150_5y.json.gz"
    if not src.exists():
        payload = {
            "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "awaiting_ohlcv_gz",
            "universe": 0,
            "bars_tested": 0,
            "audit": [],
            "symbols": {},
            "caveat": "docs/ohlcv_top150_5y.json.gz missing.",
        }
        out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        return payload
    raw = json.loads(gzip.decompress(src.read_bytes()).decode("utf-8"))
    stocks = raw.get("stocks") or {}
    deliv_map, gti_map = _load_optional_maps(docs)
    payload = _merge_and_build(stocks, deliv_map, gti_map)
    payload["status"] = "ok"
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    # Build synthetic deterministic OHLCV series
    rows = []
    px = 100.0
    base = dt.date(2024, 1, 1)
    for i in range(220):
        d = (base + dt.timedelta(days=i)).isoformat()
        drift = 0.2 if (i % 7) else -0.4
        o = px
        c = px + drift
        h = max(o, c) + (3.0 if i == 180 else 0.8)
        l = min(o, c) - 0.6
        v = 5000.0 if i == 180 else 1000.0
        rows.append([d, round(o, 2), round(h, 2), round(l, 2), round(c, 2), v])
        px = max(20.0, c)
    assert _classify_candle(100, 105, 100, 100.5, 99, 102, 98, 101, 2000, 1000, 2.0) == "absorption"
    assert _classify_candle(100, 101, 99, 100.1, 99, 103, 98, 101, 1000, 1000, 2.0) == "inside"
    res = _merge_and_build({"TEST": rows}, {"TEST": "accumulation"}, {})
    assert res["universe"] == 1 and res["bars_tested"] > 40
    assert "TEST" in res["symbols"]
    print("build_structure_engine self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    docs = Path(args[args.index("--docs") + 1]) if "--docs" in args else Path("docs")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else docs / "structure_engine.json"
    p = build(docs, out)
    kb = out.stat().st_size / 1024.0 if out.exists() else 0.0
    print(f"structure_engine.json: status={p['status']} universe={p['universe']} bars={p['bars_tested']} size={kb:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
