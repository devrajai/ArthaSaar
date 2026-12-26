#!/usr/bin/env python3
"""build_crypto_funding.py - publish Kraken Futures funding-rate summary from data/crypto/funding.json.

Pure stdlib. Never fabricates rows: if the source archive is missing, writes an empty honest stub
and exits 0 so the pipeline stays green.

relative_pct is the comparable field (fundingRate is in price units and cannot be compared across
symbols). Positive relative_pct means longs pay shorts (crowding on the long side).
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

SRC = Path("data/crypto/funding.json")
OUT = Path("docs/crypto_funding.json")


def pct_rank(sorted_vals: list[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    idx = (len(sorted_vals) - 1) * q
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] * (hi - idx) + sorted_vals[hi] * (idx - lo)


def main() -> int:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not SRC.exists():
        payload = {
            "updated": now,
            "source": "Kraken Futures historicalfundingrates",
            "available": False,
            "symbols": [],
            "monthly": [],
            "note": "data/crypto/funding.json not found; no figures fabricated.",
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print("crypto_funding: source missing, wrote empty stub")
        return 0

    raw = json.loads(SRC.read_text(encoding="utf-8"))
    records = raw.get("records") or []
    by_sym: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in records:
        sym = str(r.get("symbol") or "").strip()
        val = r.get("relative_pct")
        ts = str(r.get("ts") or "")
        if not sym or not ts or val is None:
            continue
        try:
            fv = float(val)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(fv):
            continue
        by_sym[sym].append((ts, fv))

    symbols_out = []
    monthly_out = []
    extremes_out = []
    for sym in sorted(by_sym):
        pts = sorted(by_sym[sym], key=lambda x: x[0])
        vals = [v for _, v in pts]
        svals = sorted(vals)
        # Kraken perpetual funding settles hourly -> annualised simple approx = mean * 24 * 365.
        # Estimate cadence from median gap between timestamps instead of assuming hourly blindly.
        gaps_h = []
        for i in range(1, min(len(pts), 200)):
            try:
                t0 = datetime.fromisoformat(pts[i - 1][0].replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(pts[i][0].replace("Z", "+00:00"))
                dh = (t1 - t0).total_seconds() / 3600.0
                if 0 < dh <= 24:
                    gaps_h.append(dh)
            except ValueError:
                pass
        step_h = statistics.median(gaps_h) if gaps_h else 1.0
        periods_per_year = 8760.0 / step_h if step_h > 0 else 8760.0

        mean_v = statistics.fmean(vals)
        med_v = statistics.median(vals)
        pos_pct = 100.0 * sum(1 for v in vals if v > 0) / len(vals)
        p05 = pct_rank(svals, 0.05)
        p95 = pct_rank(svals, 0.95)
        p99 = pct_rank(svals, 0.99)
        symbols_out.append({
            "symbol": sym,
            "count": len(pts),
            "from": pts[0][0][:10],
            "to": pts[-1][0][:10],
            "cadence_h": round(step_h, 2),
            "latest_ts": pts[-1][0],
            "latest_pct": round(pts[-1][1], 5),
            "mean_pct": round(mean_v, 5),
            "median_pct": round(med_v, 5),
            "annualised_mean_pct": round(mean_v * periods_per_year, 2),
            "annualised_latest_pct": round(pts[-1][1] * periods_per_year, 2),
            "positive_pct": round(pos_pct, 1),
            "p05_pct": round(p05, 5) if p05 is not None else None,
            "p95_pct": round(p95, 5) if p95 is not None else None,
            "min_pct": round(svals[0], 5),
            "max_pct": round(svals[-1], 5),
        })

        # Monthly breakdown for compact trend display
        buckets: dict[str, list[float]] = defaultdict(list)
        for ts, v in pts:
            buckets[ts[:7]].append(v)
        for ym in sorted(buckets):
            bv = buckets[ym]
            m_avg = statistics.fmean(bv)
            monthly_out.append({
                "symbol": sym,
                "month": ym,
                "n": len(bv),
                "mean_pct": round(m_avg, 5),
                "annualised_pct": round(m_avg * periods_per_year, 2),
                "positive_pct": round(100.0 * sum(1 for v in bv if v > 0) / len(bv), 1),
            })

        # Top extreme crowding spikes (deduped by calendar day, keeping largest |val|)
        if p99 is not None:
            by_day: dict[str, tuple[str, float]] = {}
            for ts, v in pts:
                d = ts[:10]
                if d not in by_day or abs(v) > abs(by_day[d][1]):
                    by_day[d] = (ts, v)
            top = sorted(by_day.values(), key=lambda x: abs(x[1]), reverse=True)[:10]
            for ts, v in sorted(top, key=lambda x: x[0], reverse=True):
                extremes_out.append({
                    "symbol": sym,
                    "ts": ts,
                    "relative_pct": round(v, 5),
                    "annualised_pct": round(v * periods_per_year, 2),
                    "side": "longs pay shorts" if v > 0 else "shorts pay longs",
                })

    payload = {
        "updated": now,
        "source": raw.get("source") or "Kraken Futures historicalfundingrates",
        "available": bool(symbols_out),
        "range": raw.get("range") or [],
        "rows": sum(s["count"] for s in symbols_out),
        "symbols": symbols_out,
        "monthly": monthly_out,
        "extremes": extremes_out,
        "note": (
            "Real perpetual futures funding history (relative_pct). Positive = longs pay shorts "
            "(crowded longs). Gross funding is NOT arbitrage profit: maker/taker fees, basis moves, "
            "and 20+ pt execution slippage erase naive market-order carry trades."
        ),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"crypto_funding: {len(symbols_out)} symbols, {payload['rows']} rows -> {OUT} ({OUT.stat().st_size} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
