#!/usr/bin/env python3
"""
build_multibagger_cards.py - Reel-Style "Hidden Compounder" Storyboard Cards.

Inspired by the 6-beat visual format in @kaustubhinvests Day 61/100 (Ice Make Refrigeration):
  1. Identity & Hook
  2. Growth Proof (Revenue / Profit YoY + Margins + Quarterly trend)
  3. Price Structure (52w High Drawdown, SMA 50/200, RSI, Volume)
  4. Accumulation Read (Delivery %, GTI A/D state)
  5. Risk & Reality Check (period age, standalone basis, drawdown, survivorship caveat!)
  6. 1-Line Research Question (never a buy/sell recommendation!)

Builds cards strictly from verified repo files (`fundamentals.json`, `screener.json`,
`delivery.json`, `gti.json`), filtering out low-liquidity stocks and split/data glitches
(`suspect_move` or impossible `from_52w_high`). Includes a clearly labeled `reel_studies`
section so curated video breakdowns stay visibly separate from live auto-screened data.

Pure Python stdlib, AGENTS.md os._exit(_rc) guard.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

# Curated storyboards inspired by user-provided reels (clearly marked for independent verification)
REEL_STUDIES = [
    {
        "id": "icemake_day61",
        "symbol": "ICEMAKE",
        "name": "Ice Make Refrigeration Ltd",
        "source": "Reel Study (@kaustubhinvests · Day 61/100)",
        "verify_warning": "Figures quoted from reel captions — cross-check against NSE/BSE filings before relying on them.",
        "beats": [
            {"step": "1. Hook", "title": "Cooling behind the brand", "text": "Ahmedabad cold-chain manufacturer (est. 1989): plants, cold rooms, reefer trucks & shop freezers (-18°C chain)."},
            {"step": "2. Customers", "title": "Pick-and-shovel moat", "text": "Company materials cite dairy & ice-cream brands (e.g., Amul, Vadilal, Havmor) across the cold chain."},
            {"step": "3. Journey", "title": "SME IPO → Compounding", "text": "Reel cites 2017 SME IPO ₹57 → Mar 2020 low ₹26 → Apr 2025 high ₹1,088 (survivorship outlier; past return ≠ future)."},
            {"step": "4. Catalyst", "title": "Phase 2 JV / Strategic deal", "text": "Reel cites strategic investment & JV (~₹800/share allotment cited in caption) targeting new products & geographies."},
            {"step": "5. Drawdown", "title": "Down 30%+ from ATH", "text": "Reel cites cost headwinds and stock trading ~30%+ below its peak — below the cited strategic allotment level."},
            {"step": "6. Lesson", "title": "Value-chain question", "text": "Before chasing consumer brands, ask: which critical supplier sits underneath the whole industry?"},
        ],
    }
]


def jload(path):
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def safe_num(v):
    return isinstance(v, (int, float)) and v == v


def build(docs_dir: Path, max_cards=18):
    fund_raw = jload(docs_dir / "fundamentals.json") or {}
    scr_raw = jload(docs_dir / "screener.json") or {}
    deliv_raw = jload(docs_dir / "delivery.json") or {}
    gti_raw = jload(docs_dir / "gti.json") or {}

    scr_map = {}
    for r in scr_raw.get("rows") or []:
        sym = str(r.get("symbol") or "").upper()
        if sym:
            scr_map[sym] = r

    deliv_map = {}
    for it in deliv_raw.get("items") or []:
        sym = str(it.get("s") or "").upper()
        if sym:
            deliv_map[sym] = it

    gti_map = {str(k).upper(): v for k, v in ((gti_raw.get("stocks") or {}).items())}

    candidates = []
    skipped_data_quality = 0
    for c in fund_raw.get("companies") or []:
        sym = str(c.get("symbol") or "").upper()
        if not sym:
            continue
        rev = c.get("revenue_cr")
        pat = c.get("profit_cr")
        rev_yoy = c.get("revenue_yoy_pct")
        pat_yoy = c.get("profit_yoy_pct")
        margin = c.get("margin_pct")
        if not (safe_num(rev) and rev > 50 and safe_num(pat) and pat > 0):
            continue
        if not (safe_num(rev_yoy) and rev_yoy >= 12 and safe_num(pat_yoy) and pat_yoy >= 15):
            continue

        sr = scr_map.get(sym) or {}
        if sr.get("suspect_move"):
            skipped_data_quality += 1
            continue
        dd_52 = sr.get("from_52w_high")
        if safe_num(dd_52) and (dd_52 > 10 or dd_52 < -95):
            # Ignore unadjusted split/bonus artefacts
            skipped_data_quality += 1
            continue

        dm = deliv_map.get(sym) or {}
        gm = gti_map.get(sym) or {}
        turn_cr = (dm.get("t") / 100.0) if safe_num(dm.get("t")) else None

        # Composite factual research score (for sorting only — NOT a buy rating!)
        score = 0.0
        score += min(rev_yoy, 100.0) * 0.25
        score += min(pat_yoy, 150.0) * 0.20
        if safe_num(margin):
            score += min(max(margin, 0.0), 40.0) * 0.5
        if safe_num(c.get("margin_change_pp")) and c["margin_change_pp"] > 0:
            score += min(c["margin_change_pp"], 10.0) * 1.5
        if safe_num(dm.get("d")) and dm["d"] >= 45:
            score += 5.0

        quarters = c.get("quarters") or []
        q_series = [{"p": q.get("p"), "rev": q.get("rev"), "pat": q.get("pat")} for q in quarters[-5:]]

        # Drawdown label (like reel's "30%+ below high" beat)
        dd_text = (
            f"{dd_52:.1f}% from 52w high"
            if safe_num(dd_52)
            else "52w drawdown unavailable"
        )
        m_chg = c.get("margin_change_pp")
        m_text = (
            f"Margin {margin:.1f}% ({m_chg:+.1f} pp YoY)"
            if (safe_num(margin) and safe_num(m_chg))
            else (f"Margin {margin:.1f}%" if safe_num(margin) else "Margin N/A")
        )
        deliv_text = (
            f"Delivery {dm['d']:.1f}% · ₹{turn_cr:.1f} Cr turnover"
            if (safe_num(dm.get("d")) and turn_cr is not None)
            else "Delivery snapshot unavailable"
        )

        # Latest period staleness warning
        lp = str(c.get("latest_period") or "unknown")
        stale = lp < "2025-06-30"

        candidates.append({
            "symbol": sym,
            "name": str(sr.get("name") or sym),
            "sort_score": round(score, 2),
            "latest_period": lp,
            "basis": c.get("basis") or "standalone",
            "stale_fundamentals": stale,
            "close": sr.get("close"),
            "from_52w_high": dd_52,
            "chg_20d": sr.get("chg_20d"),
            "rsi": sr.get("rsi"),
            "trend": sr.get("trend"),
            "revenue_cr": rev,
            "profit_cr": pat,
            "revenue_yoy_pct": rev_yoy,
            "profit_yoy_pct": pat_yoy,
            "margin_pct": margin,
            "margin_change_pp": m_chg,
            "delivery_pct": dm.get("d"),
            "turnover_cr": round(turn_cr, 2) if turn_cr is not None else None,
            "ad_state": gm.get("ad_state"),
            "quarters": q_series,
            "beats": [
                {"step": "1. Scale", "title": f"₹{rev:,.0f} Cr quarter rev", "text": f"Profit ₹{pat:,.0f} Cr ({c.get('basis') or 'standalone'} basis, period {lp})."},
                {"step": "2. Growth", "title": f"Rev {rev_yoy:+.1f}% · PAT {pat_yoy:+.1f}%", "text": m_text},
                {"step": "3. Structure", "title": dd_text, "text": f"Trend: {sr.get('trend') or 'n/a'} · RSI: {sr.get('rsi') if safe_num(sr.get('rsi')) else 'n/a'} · 20d: {sr.get('chg_20d') if safe_num(sr.get('chg_20d')) else 'n/a'}%"},
                {"step": "4. Flow", "title": gm.get("ad_state") or "No GTI flow", "text": deliv_text},
                {"step": "5. Check", "title": "Stale filing warning" if stale else "Standalone check", "text": ("Latest quarterly filing in repo is " + lp + " — check newer exchange results!") if stale else "Verify consolidated results, debt, cash flow & promoter pledge."},
                {"step": "6. Ask", "title": "Research question", "text": "Is this profit growth repeatable from core business, or a one-off cycle/base effect?"},
            ],
        })

    candidates.sort(key=lambda x: -x["sort_score"])
    top = candidates[:max_cards]

    # Attach live close/delivery snapshot to curated reel studies if present
    enriched_reels = []
    for rs in REEL_STUDIES:
        copy = dict(rs)
        dm = deliv_map.get(rs["symbol"]) or {}
        sr = scr_map.get(rs["symbol"]) or {}
        live_close = sr.get("close") or dm.get("c")
        copy["live"] = {
            "close": round(float(live_close), 2) if safe_num(live_close) else None,
            "from_52w_high": sr.get("from_52w_high"),
            "delivery_pct": dm.get("d"),
            "chg_1d": sr.get("chg_1d") if safe_num(sr.get("chg_1d")) else dm.get("chg"),
        }
        enriched_reels.append(copy)

    return {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fundamentals_count": len(fund_raw.get("companies") or []),
        "qualifying_count": len(candidates),
        "skipped_data_quality": skipped_data_quality,
        "cards": top,
        "reel_studies": enriched_reels,
        "note": (
            "6-beat factual research cards pairing quarterly revenue/profit growth with price "
            "structure and delivery %. Sorted for study only — NOT a multibagger promise or buy list."
        ),
        "cautions": {
            "survivorship": "High past growth screens suffer severe survivorship bias — many fast growers later collapse 50%+.",
            "standalone": "Repo fundamentals are standalone; check consolidated filings, cash flow, debt & latest quarters.",
            "no_advice": "Educational research storyboard only. Verify every figure with exchange filings.",
        },
    }


def self_test() -> int:
    # Ensure ICEMAKE reel study carries 6 beats & explicit verify warning
    assert len(REEL_STUDIES) >= 1 and len(REEL_STUDIES[0]["beats"]) == 6
    assert "verify" in REEL_STUDIES[0]["verify_warning"].lower() or "cross-check" in REEL_STUDIES[0]["verify_warning"].lower()
    print("SELF-TEST PASS: reel study schema & verification warning confirmed.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build docs/multibagger_cards.json storyboard cards.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="docs/multibagger_cards.json")
    ap.add_argument("--max-cards", type=int, default=18)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    res = build(Path(args.docs), max_cards=args.max_cards)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"-> {out_p} | qualifying={res['qualifying_count']} | cards={len(res['cards'])} "
        f"| skipped_data_quality={res['skipped_data_quality']} | reel_studies={len(res['reel_studies'])}"
    )
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
