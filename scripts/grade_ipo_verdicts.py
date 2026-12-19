#!/usr/bin/env python3
"""
grade_ipo_verdicts.py - IPO channel ke verdict ko actual listing outcome se milao.

KYUN YEH ALAG HAI. Site par pehle se "telegram_accuracy" hai - channel ne kya kaha aur kya hua. Par
IPO par woh test nahi tha, kyunki IPO ka verdict ek shabd mein hota hai (lagao / mat lagao) aur uska
outcome ek number (listing gain, 30-day, 250-day).

AB DONO HAIN. 462 transcripts, 2021 se 2026, har ek mein title aur date. Aur 2,666 IPO ka
listing_date, first_close, d30_pct, d250_pct.

SAFAI PEHLE, SCORE BAAD MEIN. Hindi ASR transcript se verdict nikaalna galat ho sakta hai - "लगाऊं?"
ek sawaal hai, "लगाऊं" verdict nahi. Isliye script sirf woh cases leti hai jahan shabd saaf ho, aur
jitne cases chhoot rahe hain woh alag ginti mein batati hai. Jo score sirf aadhe data par based ho,
usko poore data ka score kehna jhooth hai.

Usage
-----
  python grade_ipo_verdicts.py --transcripts <dir> --out docs/ipo_verdicts.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# HIGH-CONFIDENCE ONLY. Each pattern is a phrase that cannot mean the opposite.
AVOID_PAT = [
    r"नहीं\s*लगाना", r"मत\s*लगाना", r"नहीं\s*लगाऊं", r"मत\s*लगाओ",
    r"\bavoid\b", r"\bskip\b", r"स्किप", r"अवॉइड", r"नहीं\s*लगानी",
    r"रहने\s*दो", r"छोड़\s*दो",
]
APPLY_PAT = [
    r"लगा\s*दो", r"लगा\s*देना", r"लगाना\s*चाहिए", r"ज़रूर\s*लगाना", r"जरूर\s*लगाना",
    r"\bapply\s*kar", r"लगा\s*सकते", r"अप्लाई\s*कर",
]

# words that appear in the title and are not the company
STOP = {
    "ipo", "review", "latest", "gmp", "apply", "avoid", "analysis", "complete", "guide",
    "strategy", "listing", "day", "verdict", "final", "comparison", "vs", "upcoming",
    "allotment", "hold", "book", "invest", "risky", "gamble", "opportunity", "big",
    "returns", "detailed", "inside", "next", "thing", "will", "deliver", "is", "the",
    "a", "an", "and", "or", "of", "for", "to", "in", "on", "with", "share", "market",
}


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def company_from_title(title):
    """The first capitalised token run that is not a stop word."""
    t = re.sub(r"#\w+", " ", title)
    t = re.sub(r"\b(IPO|ipo)\b.*$", "", t)
    words = [w for w in re.split(r"[^A-Za-z]+", t) if len(w) > 2]
    keep = []
    for w in words:
        if w.lower() in STOP:
            if keep:
                break
            continue
        keep.append(w)
        if len(keep) >= 3:
            break
    return " ".join(keep).strip()


def verdict_from_text(text):
    """Returns 'avoid', 'apply', or None. None means the words were not clear enough."""
    low = text.lower()
    a = any(re.search(p, low) for p in AVOID_PAT)
    b = any(re.search(p, low) for p in APPLY_PAT)
    if a and not b:
        return "avoid"
    if b and not a:
        return "apply"
    return None      # both or neither - do not guess


def main() -> int:
    ap = argparse.ArgumentParser(description="Grade IPO channel verdicts against listing outcomes.")
    ap.add_argument("--transcripts", required=True)
    ap.add_argument("--ipo-history", default="docs/ipo_history.json")
    ap.add_argument("--universe", default="docs/universe.json",
                    help="symbol to company name, for matching a title to a ticker")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    hist = json.loads(Path(args.ipo_history).read_text(encoding="utf-8"))
    rows = hist.get("rows") or []
    if not rows:
        print("no ipo history rows")
        return 1

    # SYMBOLS ARE ABBREVIATED AND CANNOT BE MATCHED AGAINST A TITLE. "Veritas Finance" resolves to
    # nothing when the only key is VERITASFIN or whatever NSE chose. The first version matched on the
    # symbol alone and found 30 of 477 - six per cent - which is not a sample, it is an accident.
    #
    # universe.json carries the full company name beside the symbol, so the match runs on names.
    by_sym = {}
    for r in rows:
        s = norm(str(r.get("symbol", "")))
        if s:
            by_sym[s.replace(" ", "")] = r

    name_to_sym = {}
    try:
        uni = json.loads(Path(args.universe).read_text(encoding="utf-8"))
        for u in (uni.get("rows") or uni.get("symbols") or []):
            if not isinstance(u, dict):
                continue
            nm, sy = u.get("name"), u.get("symbol")
            if not nm or not sy:
                continue
            key = norm(str(nm))
            # strip the corporate suffix so "Veritas Finance Limited" and "Veritas finance" agree
            for suf in (" limited", " ltd", " private", " pvt", " industries", " india"):
                key = key.replace(suf, "")
            name_to_sym[key] = str(sy)
    except Exception:
        pass

    tr_dir = Path(args.transcripts)
    files = sorted(tr_dir.glob("*.txt"))
    if not files:
        print(f"no transcripts in {tr_dir}")
        return 1

    matched, unmatched, unclear = [], 0, 0
    for f in files:
        name = f.stem
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", name)
        if not m:
            unmatched += 1
            continue
        date, title = m.group(2), m.group(3)
        comp = company_from_title(title)
        if not comp:
            unmatched += 1
            continue
        ck = norm(comp)
        sym = name_to_sym.get(ck)
        if sym is None:
            # try the longest prefix of the title's company phrase
            parts = ck.split()
            for n in range(len(parts), 0, -1):
                cand = " ".join(parts[:n])
                if cand in name_to_sym:
                    sym = name_to_sym[cand]
                    break
        # TWO ROUTES, BECAUSE EACH FINDS CASES THE OTHER MISSES. A name match resolves VERITASFIN,
        # which is not in the price archive because it listed too recently - so the name route alone
        # returns zero. A symbol match on the squashed title finds SHIPROCKET, which is in both. The
        # first attempt used the symbol route and found 30; the second used names only and found 0.
        # Try the name, then fall back to the squashed company phrase.
        key = (sym or "").replace(" ", "")
        if not key or key not in by_sym:
            key = norm(comp).replace(" ", "")
        if not key or key not in by_sym:
            unmatched += 1
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")[:20000]
        except Exception:
            unmatched += 1
            continue
        v = verdict_from_text(text)
        if v is None:
            unclear += 1
            continue
        h = by_sym[key]
        matched.append({
            "date": date, "company": comp, "symbol": h.get("symbol"),
            "verdict": v,
            "listing_date": h.get("listing_date"),
            "d30_pct": h.get("d30_pct"),
            "d250_pct": h.get("d250_pct"),
            "max_dd_pct": h.get("max_dd_pct"),
        })

    def score(field):
        a = [x for x in matched if x["verdict"] == "apply" and x.get(field) is not None]
        b = [x for x in matched if x["verdict"] == "avoid" and x.get(field) is not None]
        # TWENTY ON EACH SIDE, NOT FIVE. This site already hides any result built on fewer than about
        # twenty matches; a gap of +4.49 points computed from seven cases is a coincidence dressed as
        # a finding, and publishing it would break the rule the rest of the site follows.
        if len(a) < 20 or len(b) < 20:
            return None
        return {
            "apply_n": len(a),
            "apply_mean_pct": round(sum(x[field] for x in a) / len(a), 2),
            "avoid_n": len(b),
            "avoid_mean_pct": round(sum(x[field] for x in b) / len(b), 2),
            "gap_pts": round(sum(x[field] for x in a) / len(a)
                             - sum(x[field] for x in b) / len(b), 2),
        }

    d30 = score("d30_pct")
    d250 = score("d250_pct")

    out = {
        "transcripts": len(files),
        "matched": len(matched),
        "unmatched": unmatched,
        "unclear_verdict": unclear,
        "by_30d": d30,
        "by_250d": d250,
        "rows": matched[:400],
        "what": ("The IPO channel's apply-or-avoid calls, matched to what the stock actually did after "
                 "listing. Thirty-day and two-hundred-and-fifty-day returns, split by the call."),
        "note": ("Only transcripts whose words are unambiguous are scored. 'Lagau?' is a question, not "
                 "a verdict, and it is counted as unclear rather than guessed. The unmatched count is "
                 "the honest measure of what this cannot see: a title that does not resolve to a "
                 "listed symbol is not evidence of anything."),
    }

    print(f"{len(files)} transcripts | {len(matched)} matched and clear | "
          f"{unclear} unclear verdict | {unmatched} no symbol match")
    for label, s in (("30-day", d30), ("250-day", d250)):
        if s:
            print(f"\n{label}:")
            print(f"  apply ({s['apply_n']:>3})  mean {s['apply_mean_pct']:>+7.2f}%")
            print(f"  avoid ({s['avoid_n']:>3})  mean {s['avoid_mean_pct']:>+7.2f}%")
            print(f"  gap          {s['gap_pts']:>+7.2f} pts")
        else:
            print(f"\n{label}: not enough on both sides (need 20 each) - not published")

    if args.out:
        Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
