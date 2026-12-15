#!/usr/bin/env python3
"""
telegram_daily.py - ek sender jo un files se padhta hai jo sach mein hain.

KYA GALAT THA PEHLE. morning_unified.py `data/*.json` padhta hai - mood.json, smart-brain.json,
radar.json, gti.json, indices-all.json, breadth.json - aur inme se zyadatar files repo mein kahin
nahi hain. Jo hain woh `docs/` mein hain. Isliye woh script chal hi nahi sakti thi, aur pipeline
mein Telegram "PARKED" pada tha. Yeh file unhi files se padhti hai jo sach mein publish hoti hain,
aur jo nahi milti unhe chup-chaap chhod deti hai - crash nahi karti.

DO MESSAGES:
  morning  8:00 IST - aaj kya dekhna hai: levels, kaunse signals on hain, astrology ka record
  evening  23:15 IST - aaj kya hua: index move, breadth, audit ka score

ASTROLOGY KA COMPARISON. Tumhari shikayat thi ki astrology message chhota hai aur comparison nahi
aata. Yahan astrology ka poora record aata hai: har dated claim, woh kya bola, market ne kya kiya,
aur random baseline se comparison - taaki pata rahe ki hit rate chance se behtar hai ya nahi.

Usage
-----
  python telegram_daily.py --slot morning
  python telegram_daily.py --slot evening
  python telegram_daily.py --slot morning --dry     # bina bheje, sirf print
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(".")
DOCS = ROOT / "docs"
DATA = ROOT / "data"


def J(name, default=None):
    """
    Ek JSON file dhundo - pehle docs/ mein, phir data/ mein, phir naam ke variants.

    YAHI FUNCTION PEHLI SCRIPT KI ASLI PROBLEM THI: woh sirf ek path dekhti thi aur chup-chaap
    khaali dict return kar deti thi, isliye message bina content ke banta tha aur kisi ko pata
    nahi chalta tha ki kya missing hai.
    """
    variants = [name]
    if "-" in name:
        variants.append(name.replace("-", "_"))
    if "_" in name:
        variants.append(name.replace("_", "-"))
    for base in (DOCS, DATA):
        for v in variants:
            p = base / v
            if p.exists():
                try:
                    return json.loads(p.read_text())
                except Exception:
                    continue
    return default if default is not None else {}


def send(msg, dry=False):
    """Telegram par bhejo, ya dry mode mein print karo."""
    if dry:
        print("=" * 60)
        print(msg)
        print("=" * 60)
        return True
    sys.path.insert(0, "scripts")
    try:
        from tghelp import send as tg_send
        return tg_send(msg)
    except Exception as e:
        print(f"tghelp import fail: {e}")
        return False


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def astrology_block():
    """
    Astrology ka poora record, comparison ke saath.

    YEH WOH HISA HAI JO PEHLE CHHOTA THA. Yahan har dated claim aata hai, woh kya bola, market ne
    kya kiya, aur random baseline se comparison - kyunki 4 of 6 sahi 67% lagta hai jab tak pata
    na chale ki random 24% baar wahan pahunchta hai.
    """
    a = J("astro_predictions.json")
    vr = J("astro_vs_random.json")
    preds = a.get("predictions") or []
    if not preds:
        return ""

    lines = ["<b>Astrology ka record</b>"]
    dated = [p for p in preds if p.get("predicted_for")]
    scored = [p for p in dated if p.get("verdict") or p.get("outcome")]
    lines.append(f"{len(preds)} predictions jama · {len(dated)} date ke saath · {len(scored)} scored")

    # last 5 dated claims, saaf-saaf
    # PEHLE VERSION MEIN "said ?" AUR KHAALI CLAIM AA RAHA THA. Wajah: field ke naam har prediction
    # mein alag hain - kuch mein stated_direction hai, kuch mein sirf verdict, aur claim kabhi
    # sector_call mein hota hai. Ab har field ke saare naam try hote hain, aur jo nahi milta woh
    # chhupaya jaata hai (placeholder nahi dikhaya jaata).
    for p in sorted(dated, key=lambda x: str(x.get("predicted_for")))[-5:]:
        d = p.get("predicted_for")
        said = (p.get("stated_direction") or p.get("direction") or "").upper()
        claim = (p.get("claim") or p.get("sector_call") or p.get("summary")
                 or p.get("text") or "")
        claim = str(claim)[:70]
        outcome = str(p.get("outcome") or p.get("result") or p.get("verdict") or "").lower()
        if outcome in ("right", "correct", "hit", "up", "down"):
            mark = " [sahi]"
        elif outcome in ("wrong", "incorrect", "miss"):
            mark = " [galat]"
        else:
            mark = ""
        bits = [d]
        if said:
            bits.append(f"said <b>{esc(said)}</b>")
        if claim:
            bits.append(esc(claim))
        lines.append(" · ".join(bits) + mark)

    # comparison - yeh sabse zaroori hai
    if vr:
        hit = vr.get("hit_pct")
        reach = vr.get("random_reaches_this_pct")
        base = vr.get("market_base_up_pct")
        n = vr.get("dated_directional_claims")
        if hit is not None:
            lines.append("")
            lines.append(f"<b>Comparison:</b> {vr.get('hits')}/{n} sahi = {hit}%")
            if base is not None:
                lines.append(f"Market apne aap {base}% din upar jaata hai")
            if reach is not None:
                lines.append(f"Random dates isse <b>{reach}%</b> baar pahunchte hain")
                if reach > 5:
                    lines.append("Matlab chance se alag nahi hai")
                else:
                    lines.append("Chance se alag dikh raha hai, par sample chhota")
    return "\n".join(lines)


def morning_message():
    """8:00 IST - aaj kya dekhna hai."""
    L = ["<b>ArthaSaar · subah</b>"]

    # conditional levels - dono taraf
    cl = J("conditional_levels.json")
    if cl and cl.get("levels"):
        lv = cl["levels"]
        L.append("")
        L.append("<b>Levels</b> (dono taraf)")
        L.append(f"Abhi <b>{lv.get('now'):,.0f}</b> · peak se {cl.get('current_drawdown_pct')}% neeche")
        up = lv.get("if_it_rises") or []
        dn = lv.get("if_it_falls") or []
        if up:
            L.append(f"Agar upar: {up[0]['price']:,.0f} ({up[0]['distance_pct']:+.1f}%)")
        if dn:
            L.append(f"Agar neeche: {dn[0]['price']:,.0f} ({dn[0]['distance_pct']:+.1f}%)")
        ma = lv.get("two_hundred_dma") or {}
        if ma:
            L.append(f"200-DMA: {ma.get('price'):,.0f} · price {ma.get('position')}")

    # agar-toh: girne ke baad kya hua
    if cl and cl.get("where_we_are_now"):
        w = cl["where_we_are_now"]
        L.append("")
        L.append(f"<b>Is bucket mein</b> ({w['fell_between_pct']}% gira): historically agle 30 din "
                 f"{w['next_30_mean_pct']:+.2f}% · {w['next_30_up_pct']:.0f}% baar upar")

    # daily board
    b = J("strategy_board.json")
    if b and b.get("rows"):
        L.append("")
        L.append(f"<b>Board</b> · {b.get('symbols', 0):,} stocks")
        L.append(f"200-DMA ke upar: {b.get('above_200dma_pct')}% · dono signals: {b.get('both_signals')}")
        top = (b.get("rows") or [])[:3]
        for r in top:
            L.append(f"{esc(r['symbol'])} {r['close']:,.1f} ({r['day_pct']:+.1f}%) score {r['score']}")

    # astro
    ast = astrology_block()
    if ast:
        L.append("")
        L.append(ast)

    L.append("")
    L.append("<i>Analysis, salah nahi. Koi buy/sell call nahi.</i>")
    return "\n".join(L)


def evening_message():
    """23:15 IST - aaj kya hua."""
    L = ["<b>ArthaSaar · raat</b>"]

    b = J("strategy_board.json")
    if b:
        L.append("")
        L.append(f"<b>Aaj</b> · {b.get('symbols', 0):,} stocks scan")
        L.append(f"200-DMA ke upar {b.get('above_200dma_pct')}% · dono signals {b.get('both_signals')}")
        L.append(f"20-day vol average {b.get('mean_vol_20d')}%")

    # vwap / delivery
    v = J("vwap_delivery.json")
    if v and v.get("as_of"):
        L.append("")
        L.append(f"<b>Closing auction</b> ({v.get('as_of')})")
        L.append(f"Genuine accumulation: {v.get('genuine_accumulation_count')} stocks")
        L.append(f"Average auction pressure {v.get('mean_auction_pct'):+.3f}%")

    # audit score
    a = J("audit_ledger.json")
    if a:
        c = a.get("counts") or {}
        L.append("")
        L.append(f"<b>Audit</b> · {c.get('tested',0)} claims · {c.get('holds',0)} tikte · "
                 f"{c.get('fails',0)} fail")

    # astro - shaam ko bhi, comparison ke saath
    ast = astrology_block()
    if ast:
        L.append("")
        L.append(ast)

    L.append("")
    L.append("<i>Analysis, salah nahi. Koi buy/sell call nahi.</i>")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="ArthaSaar Telegram sender.")
    ap.add_argument("--slot", choices=["morning", "evening"], required=True)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    msg = morning_message() if args.slot == "morning" else evening_message()
    if not msg.strip():
        print("message khaali hai - kuch bhi nahi bheja")
        return 1

    # Telegram ka limit 4096 chars hai
    if len(msg) > 4000:
        msg = msg[:3950] + "\n<i>...</i>"
    print(f"{args.slot}: {len(msg)} chars")
    ok = send(msg, dry=args.dry)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
