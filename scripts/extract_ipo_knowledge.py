#!/usr/bin/env python3
"""
extract_ipo_knowledge.py - 462 IPO transcripts se Dev AI ke liye QA pairs.

KYUN. Dev AI ke paas 302 bank files hain, par IPO par kuch nahi tha - aur IPO woh cheez hai jisme
log sabse zyada poochhte hain aur sabse zyada galat samajhte hain. Yeh 462 transcripts 2021 se 2026
tak ka asli record hain: kaun sa IPO aaya, kya GMP tha, kya verdict tha, aur kya hua.

KYA NIKALTA HAI, AUR KYA NAHI. Sirf woh cheezein jo transcript mein saaf likhi hain:
  company ka naam        title se
  tareekh                filename se
  verdict                saaf shabdon se (lagao / mat lagao)
  GMP                    number ke saath, jahan mila
  actual outcome         ipo_history se, jahan symbol match hua

JO NAHI NIKALTA. Main transcript se "issue size" ya "price band" nahi nikal raha, kyunki ASR unhe
galat sun sakta hai aur ek galat number ek galat jawab se bura hai. Jo mila woh likha hai, jo nahi mila
woh nahi likha.

HAR JAWAB MEIN APNA SOURCE. Tareekh, video id, aur "what the channel said" - taaki reader khud jaanch
sake. Ek jawab jiska source nahi, woh yaad hai; jiska source hai, woh evidence hai.

Usage
-----
  python extract_ipo_knowledge.py --transcripts data/transcripts_ipo --out docs/devai_bank/bipo.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

AVOID = [r"नहीं\s*लगाना", r"मत\s*लगाना", r"नहीं\s*लगाऊं", r"\bavoid\b", r"\bskip\b", r"स्किप", r"अवॉइड"]
APPLY = [r"लगा\s*दो", r"लगाना\s*चाहिए", r"ज़रूर\s*लगाना", r"जरूर\s*लगाना", r"लगा\s*सकते"]

STOP = {"ipo","review","latest","gmp","apply","avoid","analysis","complete","guide","strategy",
        "listing","day","verdict","final","comparison","vs","upcoming","allotment","hold","book",
        "invest","risky","gamble","opportunity","big","returns","detailed","inside","next","thing",
        "will","deliver","is","the","a","an","and","or","of","for","to","in","on","with","share","market"}


def company(title):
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


def verdict(text):
    low = text.lower()
    a = any(re.search(p, low) for p in AVOID)
    b = any(re.search(p, low) for p in APPLY)
    if a and not b:
        return "avoid"
    if b and not a:
        return "apply"
    return None


def gmp(text):
    """A grey-market premium near the word GMP. Rupees, and only when the number is plausible."""
    for m in re.finditer(r"(?:gmp|जीएमपी)[^0-9]{0,40}([0-9]{1,4})", text.lower()):
        v = int(m.group(1))
        if 1 <= v <= 900:
            return v
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Turn IPO transcripts into Dev AI QA pairs.")
    ap.add_argument("--transcripts", default="data/transcripts_ipo")
    ap.add_argument("--ipo-history", default="docs/ipo_history.json")
    ap.add_argument("--universe", default="docs/universe.json")
    ap.add_argument("--out", default="docs/devai_bank/bipo.json")
    args = ap.parse_args()

    tr = Path(args.transcripts)
    files = sorted(tr.glob("*.txt"))
    if not files:
        print(f"no transcripts in {tr}")
        return 1

    hist = {}
    try:
        d = json.loads(Path(args.ipo_history).read_text(encoding="utf-8"))
        for r in (d.get("rows") or []):
            hist[str(r.get("symbol", "")).upper()] = r
    except Exception:
        pass

    name2sym = {}
    try:
        u = json.loads(Path(args.universe).read_text(encoding="utf-8"))
        for row in (u.get("rows") or u.get("symbols") or []):
            if isinstance(row, dict) and row.get("name") and row.get("symbol"):
                k = re.sub(r"[^a-z0-9 ]+", " ", str(row["name"]).lower()).strip()
                for suf in (" limited", " ltd", " private", " pvt", " industries", " india"):
                    k = k.replace(suf, "")
                name2sym[k] = str(row["symbol"]).upper()
    except Exception:
        pass

    pairs = []
    for f in files:
        m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", f.stem)
        if not m:
            continue
        date, title = m.group(2), m.group(3)
        comp = company(title)
        if not comp:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")[:20000]
        except Exception:
            continue

        v = verdict(text)
        g = gmp(text)
        ck = re.sub(r"[^a-z0-9 ]+", " ", comp.lower()).strip()
        sym = name2sym.get(ck) or name2sym.get(" ".join(ck.split()[:2]))
        h = hist.get(sym or "")

        # a pair only when there is something to say
        facts = []
        if v:
            facts.append("the channel said " + ("apply" if v == "apply" else "avoid"))
        if g:
            facts.append(f"grey market premium about Rs {g}")
        if h and h.get("d30_pct") is not None:
            facts.append(f"the stock was {h['d30_pct']:+.1f}% after thirty sessions")
        if h and h.get("d250_pct") is not None:
            facts.append(f"and {h['d250_pct']:+.1f}% after two hundred and fifty")
        if not facts:
            continue

        q = f"What happened with the {comp} IPO?"
        a = (f"{comp} was reviewed on {date}. "
             + "At the time, " + "; ".join(facts[:2]) + ". "
             # "HAS NOT LISTED YET" WAS WRONG. LIC listed in May 2022 and the answer said it had not,
             # because its title says LIC and its symbol is LICI and the two did not meet. The honest
             # statement is about this archive, not about the company: no outcome is held here. Saying
             # a company has not listed when it listed four years ago is a factual error, and it is
             # the kind that damages trust in every other answer on the page.
             + (("After listing, " + "; ".join(facts[2:]) + ". ") if len(facts) > 2 else
                "This archive holds no price outcome for it, which can mean it has not listed yet or "
                "that its name did not resolve to a ticker here. ")
             + f"Source: the channel's video of {date}, saved in this repo as a transcript.")
        keys = sorted({w for w in re.findall(r"[a-z]{3,}", comp.lower())} | {"ipo", "listing", "gmp"})
        pairs.append({"q": q, "a": a, "k": keys[:12], "check": True,
                      "src": {"date": date, "video": m.group(1), "file": f.name}})

    # dedupe on the question, keeping the newest review of each company
    seen = {}
    for p in sorted(pairs, key=lambda x: x["src"]["date"]):
        seen[p["q"]] = p
    final = list(seen.values())

    out = {"section": "bipo", "kind": "ipo", "count": len(final), "pairs": final,
           "what": ("IPO outcomes built from 462 dated transcripts and the listing archive. Every "
                    "answer names the date and the video it came from."),
           "note": ("Only what the transcript states and the archive confirms is written here. Issue "
                    "size and price band are left out because automatic speech recognition mangles "
                    "numbers, and a wrong figure is worse than a missing one.")}
    # SOME FILENAMES CARRY BROKEN BYTES. A handful of the transcripts have names where the original
    # emoji or Devanagari came through as a surrogate pair, and json.dumps refuses them. They are
    # dropped rather than repaired, because a filename is not content and the text inside is fine.
    def clean(o):
        if isinstance(o, str):
            return o.encode("utf-8", "ignore").decode("utf-8", "ignore")
        if isinstance(o, dict):
            return {clean(k): clean(v) for k, v in o.items()}
        if isinstance(o, list):
            return [clean(x) for x in o]
        return o

    out = clean(out)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"{len(files)} transcripts -> {len(final)} QA pairs")
    with_outcome = sum(1 for p in final if "after thirty sessions" in p["a"])
    with_verdict = sum(1 for p in final if "the channel said" in p["a"])
    with_gmp = sum(1 for p in final if "grey market premium" in p["a"])
    print(f"  with a verdict:   {with_verdict}")
    print(f"  with a GMP:       {with_gmp}")
    print(f"  with an outcome:  {with_outcome}")
    for p in final[:3]:
        print(f"\n  Q: {p['q']}\n  A: {p['a'][:150]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
