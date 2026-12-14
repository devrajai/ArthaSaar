#!/usr/bin/env python3
"""
daily_brief.py - ek page ka roz ka summary, jo site ke apne files se banta hai.

KYA HAI ISME. Aaj ke headlines, jo numbers pipeline ne likhe, kaunse signals on hain, aur kaunse
claims aaj trigger hue. Sab kuch un files se aata hai jo site pehle se publish karti hai, isliye brief
kabhi aisa number nahi dikha sakta jo site pe nahi hai.

KYA NAHI HAI ISME, AUR YEH JAAN-BOOJH KAR HAI. Koi buy/sell call nahi, koi "kal upar jayega" nahi.
Audit ka poora nichod yahi hai: 33 claims test hue, 9 tikte hain, aur unme se 8 "kitna" batate hain
"kis taraf" nahi. Brief wahi dikhata hai jo measure hua, aur jahan kuch measure nahi hua wahan khaali
chhod deta hai.

Usage
-----
  python daily_brief.py --docs docs --out docs/daily_brief.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def J(p: Path):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Ek page ka roz ka summary.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    d = Path(args.docs)
    news = J(d / "news_feed.json")
    board = J(d / "strategy_board.json")
    cons = J(d / "consensus.json")
    astro = J(d / "astro_predictions.json")
    ledger = J(d / "audit_ledger.json")
    asof = J(d / "data_asof.json")

    L = []
    L.append("# Aaj ka brief")
    L.append("")
    if asof:
        u = asof.get("updated") or asof.get("as_of") or ""
        if u:
            L.append(f"Data: {str(u)[:10]}")
            L.append("")

    # 1. market ke numbers
    if board:
        L.append("## Market")
        L.append("")
        L.append(f"- **{board.get('symbols', 0):,}** stocks scan hue")
        L.append(f"- **{board.get('above_200dma', 0):,}** 200-day average ke upar "
                 f"({board.get('above_200dma_pct', 0)}%)")
        L.append(f"- **{board.get('both_signals', 0)}** mein dono signals on")
        L.append(f"- 20-day volatility ka average **{board.get('mean_vol_20d', 0)}%**")
        L.append("")
        top = (board.get("rows") or [])[:5]
        if top:
            L.append("### Sabse saaf signals")
            L.append("")
            L.append("| Symbol | Close | Day | Score | vs 200-DMA | Worst fall |")
            L.append("|---|---|---|---|---|---|")
            for r in top:
                wf = f"-{r['worst_fall_pct']:.0f}%" if r.get("worst_fall_pct") is not None else "-"
                L.append(f"| {r['symbol']} | {r['close']:,} | {r['day_pct']:+.1f}% | {r['score']} | "
                         f"{r['pct_vs_200dma']:+.1f}% | {wf} |")
            L.append("")
            L.append("_Worst fall us stock ka apna sabse bada historical girawat hai, "
                     "behaviour.json se._")
            L.append("")

    # 2. consensus
    if cons:
        ang = cons.get("angles") or []
        if ang:
            L.append("## Kya measure ho raha hai")
            L.append("")
            L.append("| Angle | Type | Reading |")
            L.append("|---|---|---|")
            for a in ang[:8]:
                L.append(f"| {a.get('name','')} | {a.get('type','')} | {str(a.get('reading',''))[:60]} |")
            L.append("")
            L.append(f"**{len(ang)} angles hain, aur sirf {sum(1 for a in ang if a.get('type')=='DIRECTION')} "
                     f"direction dete hain.** Yeh gap nahi hai, yahi finding hai.")
            L.append("")

    # 3. news
    if news:
        items = news.get("items") or []
        if items:
            L.append("## Aaj ki khabrein")
            L.append("")
            for it in items[:8]:
                t = str(it.get("title", ""))[:110]
                s = it.get("source", "")
                L.append(f"- {t}" + (f" _({s})_" if s else ""))
            L.append("")

    # 4. astrology record
    if astro:
        preds = astro.get("predictions") or []
        if preds:
            dated = [p for p in preds if p.get("predicted_for")]
            L.append("## Astrology ka record")
            L.append("")
            L.append(f"- {len(preds)} predictions jama, {len(dated)} date ke saath")
            for p in sorted(dated, key=lambda x: x["predicted_for"])[-3:]:
                v = p.get("verdict") or p.get("outcome") or "pending"
                L.append(f"- {p['predicted_for']}: {str(p.get('claim',''))[:70]} → **{v}**")
            L.append("")
            L.append("_Yeh record hai, rate nahi. 6 calls se koi hit rate nahi banta._")
            L.append("")

    # 5. audit ledger
    if ledger:
        c = ledger.get("counts") or {}
        L.append("## Audit ka score")
        L.append("")
        L.append(f"**{c.get('tested',0)} claims test hue · {c.get('holds',0)} tikte hain · "
                 f"{c.get('fails',0)} fail · {c.get('untestable',0)} test nahi ho sakte.**")
        L.append("")
        holds = [x for x in (ledger.get("claims") or []) if x.get("verdict") == "holds"]
        if holds:
            L.append("### Jo tikte hain")
            L.append("")
            for x in holds[:8]:
                L.append(f"- **{x['claim']}** — {str(x.get('measured',''))[:90]}")
            L.append("")

    L.append("---")
    L.append("")
    L.append("_Yeh brief analysis hai, salah nahi. Koi buy/sell call nahi hai. "
             "Past performance future ki guarantee nahi. Financial advisor se poochho._")
    L.append("")

    md = "\n".join(L)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"wrote {args.out} ({len(md):,} chars)")
    print(f"{len(L)} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
