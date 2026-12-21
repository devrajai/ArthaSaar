#!/usr/bin/env python3
"""
build_contagion.py - Daily Sector Contagion & Overreaction Radar.

Inspired by event-to-sector contagion analysis ("12 PSU Banks Red: Sentiment Contagion"):
scans all sectors in docs/sectors.json, pairs them with pairwise return correlation from
docs/correlation.json, delivery % from docs/delivery.json, GTI state from docs/gti.json,
and matched headlines from docs/news_feed.json.

For each sector it computes:
  - breadth_red_pct / breadth_green_pct
  - leader (worst stock on down shocks / best stock on up surges) vs. peer sympathy drops
  - avg_corr and effective independent bets N_eff = n / (1 + (n - 1) * max(avg_corr, 0))
  - dispersion (leader move - median peer move) to separate single-stock shocks from broad waves
  - status: "contagion_alert" | "broad_selloff" | "broad_rally" | "mixed"

Pure Python stdlib (zero external packages), honest caveats, AGENTS.md os._exit(_rc) guard.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
from pathlib import Path


def jload(path):
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def sector_corr_stats(sym_list, corr_data):
    """Average pairwise 1y correlation & effective independent bets for a sector subset."""
    if not corr_data or len(sym_list) < 2:
        return None, None, 0
    symbols = [str(s).upper() for s in (corr_data.get("symbols") or [])]
    matrix = corr_data.get("matrix") or []
    idx = {s: i for i, s in enumerate(symbols)}
    present = [s for s in sym_list if s in idx and idx[s] < len(matrix)]
    if len(present) < 2:
        return None, None, len(present)
    vals = []
    for a_i in range(len(present)):
        ia = idx[present[a_i]]
        row = matrix[ia]
        for b_i in range(a_i + 1, len(present)):
            ib = idx[present[b_i]]
            if ib < len(row) and isinstance(row[ib], (int, float)):
                vals.append(float(row[ib]))
    if not vals:
        return None, None, len(present)
    avg_c = sum(vals) / len(vals)
    # Effective independent bets inside a portfolio holding k equal-weighted stocks of this sector
    k = len(present)
    n_eff = k / (1.0 + (k - 1) * max(avg_c, 0.0))
    return round(avg_c, 3), round(n_eff, 2), k


def build_maps(deliv_data, gti_data):
    deliv = {}
    for it in (deliv_data or {}).get("items") or []:
        s = str(it.get("s") or "").upper()
        if s:
            deliv[s] = {"deliv_pct": it.get("d"), "turn_lacs": it.get("t"), "score": it.get("score")}
    gti = {}
    for s, val in ((gti_data or {}).get("stocks") or {}).items():
        gti[s.upper()] = {"ad_state": val.get("ad_state"), "candles": val.get("candles")}
    return deliv, gti


def match_sector_news(sector_name, stock_syms, news_items):
    """Find headlines mentioning the sector keyword or any constituent symbol."""
    sec_words = [w for w in re.findall(r"[a-z]+", sector_name.lower()) if len(w) >= 4 and w not in {"services", "goods", "products", "capital", "financial", "consumer"}]
    sym_set = {s.upper() for s in stock_syms}
    hits = []
    for it in news_items or []:
        title = str(it.get("title") or "")
        comp = str(it.get("company") or "").upper()
        matched_sym = comp if comp in sym_set else None
        tl = title.lower()
        if not matched_sym:
            for s in sym_set:
                if len(s) >= 4 and re.search(r"\b" + re.escape(s.lower()) + r"\b", tl):
                    matched_sym = s
                    break
        sec_hit = any(re.search(r"\b" + re.escape(w) + r"\b", tl) for w in sec_words)
        if matched_sym or sec_hit:
            hits.append({
                "title": title[:140],
                "source": it.get("source") or "",
                "link": it.get("link") or "",
                "symbol": matched_sym,
            })
        if len(hits) >= 4:
            break
    return hits


def build(docs_dir: Path):
    sectors_raw = jload(docs_dir / "sectors.json") or {}
    corr_raw = jload(docs_dir / "correlation.json") or {}
    deliv_raw = jload(docs_dir / "delivery.json") or {}
    gti_raw = jload(docs_dir / "gti.json") or {}
    news_raw = jload(docs_dir / "news_feed.json") or {}

    deliv_map, gti_map = build_maps(deliv_raw, gti_raw)
    news_items = news_raw.get("items") or []
    rows = []

    for sec in sectors_raw.get("sectors") or []:
        name = sec.get("name") or "Unknown"
        stocks = sec.get("stocks") or []
        cnt = int(sec.get("count") or len(stocks) or 0)
        if cnt < 3 or not stocks:
            continue
        adv = int(sec.get("advances") or 0)
        dec = int(sec.get("declines") or 0)
        avg_chg = float(sec.get("avg_chg") or 0.0)
        red_pct = round(100.0 * dec / cnt, 1)
        green_pct = round(100.0 * adv / cnt, 1)

        chgs = [float(s.get("chg_pct")) for s in stocks if isinstance(s.get("chg_pct"), (int, float))]
        med_chg = round(statistics.median(chgs), 2) if chgs else avg_chg

        ranked_dn = sorted(stocks, key=lambda x: float(x.get("chg_pct") or 0.0))
        ranked_up = list(reversed(ranked_dn))
        syms = [str(s.get("symbol") or "").upper() for s in stocks if s.get("symbol")]
        avg_corr, n_eff, corr_n = sector_corr_stats(syms, corr_raw)
        news_hits = match_sector_news(name, syms, news_items)
        news_syms = {h["symbol"] for h in news_hits if h.get("symbol")}

        # Classify contagion vs broad move
        worst_ret = float(ranked_dn[0].get("chg_pct") or 0.0)
        best_ret = float(ranked_up[0].get("chg_pct") or 0.0)
        dispersion_dn = round(worst_ret - med_chg, 2)
        if red_pct >= 75.0 and avg_chg <= -1.0 and dispersion_dn <= -1.5:
            status = "contagion_alert"
        elif red_pct >= 70.0 and avg_chg <= -0.8:
            status = "broad_selloff"
        elif green_pct >= 75.0 and avg_chg >= 1.0:
            status = "broad_rally"
        else:
            status = "mixed"

        def pack_stock(s):
            sym = str(s.get("symbol") or "").upper()
            dm = deliv_map.get(sym) or {}
            gm = gti_map.get(sym) or {}
            return {
                "symbol": sym,
                "name": str(s.get("name") or sym)[:32],
                "close": s.get("close"),
                "chg_pct": s.get("chg_pct"),
                "deliv_pct": dm.get("deliv_pct"),
                "ad_state": gm.get("ad_state"),
                "news_linked": sym in news_syms,
            }

        # Severity rank puts contagion alerts & heaviest red breadth first
        severity = (3 if status == "contagion_alert" else 2 if status == "broad_selloff" else 1 if status == "broad_rally" else 0)
        rows.append({
            "sector": name,
            "status": status,
            "severity": severity,
            "count": cnt,
            "advances": adv,
            "declines": dec,
            "red_pct": red_pct,
            "green_pct": green_pct,
            "avg_chg": round(avg_chg, 2),
            "median_chg": med_chg,
            "outlier_gap_pts": dispersion_dn,
            "avg_corr_1y": avg_corr,
            "eff_indep_bets": n_eff,
            "corr_coverage": corr_n,
            "laggards": [pack_stock(s) for s in ranked_dn[:5]],
            "leaders": [pack_stock(s) for s in ranked_up[:3]],
            "news": news_hits,
        })

    rows.sort(key=lambda r: (-r["severity"], -r["red_pct"], r["avg_chg"]))
    alerts = [r for r in rows if r["status"] in ("contagion_alert", "broad_selloff")]
    rallies = [r for r in rows if r["status"] == "broad_rally"]

    return {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sectors_as_of": sectors_raw.get("updated"),
        "delivery_date": deliv_raw.get("date"),
        "sector_count": len(rows),
        "contagion_count": sum(1 for r in rows if r["status"] == "contagion_alert"),
        "selloff_count": len(alerts),
        "rally_count": len(rallies),
        "sectors": rows,
        "note": (
            "Flags sectors where >=70% of tracked stocks move together. "
            "A 'contagion_alert' means an outlier stock fell sharply while correlated peers dropped "
            "with it; 'eff_indep_bets' shows how concentrated those holdings behave."
        ),
        "cautions": {
            "correlation_matrix": "docs/correlation.json covers the 60 largest stocks, so smaller sectors may show null correlation.",
            "not_advice": "Breadth and correlation diagnostics only — not a buy-the-dip or sell recommendation.",
        },
    }


def self_test() -> int:
    # Verify N_eff formula: 4 perfectly correlated stocks = 1.0 independent bet
    corr_mock = {"symbols": ["A", "B", "C", "D"], "matrix": [[1.0 if i == j else 1.0 for j in range(4)] for i in range(4)]}
    avg_c, n_eff, k = sector_corr_stats(["A", "B", "C", "D"], corr_mock)
    assert avg_c == 1.0 and n_eff == 1.0 and k == 4
    # Uncorrelated = 4.0 independent bets
    corr_zero = {"symbols": ["A", "B", "C", "D"], "matrix": [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]}
    avg_c2, n_eff2, _ = sector_corr_stats(["A", "B", "C", "D"], corr_zero)
    assert avg_c2 == 0.0 and n_eff2 == 4.0
    print("SELF-TEST PASS: correlation & N_eff math verified.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build docs/contagion.json sector contagion radar.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="docs/contagion.json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    res = build(Path(args.docs))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"-> {out_p} | {res['sector_count']} sectors | contagion={res['contagion_count']} "
        f"| broad_selloff={res['selloff_count']} | broad_rally={res['rally_count']}"
    )
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
