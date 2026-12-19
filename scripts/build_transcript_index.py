#!/usr/bin/env python3
"""
build_transcript_index.py - 623 transcripts ka search index, QA shards nahi.

KYUN INDEX AUR SHARDS ALAG HAIN. Ek QA shard poochhta hai "iska jawab kya hai" - aur usme answer woh
text ban jata hai. Ek search index poochhta hai "yeh kahan likha hai" - aur answer ek jagah ka pata
hota hai. Prediction channels ke liye sirf doosra theek hai, kyunki prediction knowledge nahi hoti.

YEH KYA KARTA HAI
  poora text index karta hai, pehle 2,400 characters nahi
  har entry ke saath: channel, date, title, video id, aur poora text
  search ke liye tokens: Devanagari shabd, English shabd, aur numbers
  har entry par "opinion, not verified fact" ka flag

KYA NAHI KARTA
  QA pair nahi banata - kyunki "question" jo user type nahi karega woh dead entry hai
  market prediction ko answer nahi banata - kyunki woh knowledge nahi hai
  text ko chhota nahi karta - kyunki levels transcript ke aakhri hisse mein hote hain, shuru mein nahi

Usage
-----
  python build_transcript_index.py --out docs/transcript_index.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SOURCES = [
    ("IPO Analysis by Vibhor Varshney", "data/transcripts_ipo", "ipo_review"),
    ("MARKET BHAVISHYA", "data/transcripts_bhavishya", "nifty_levels"),
    ("100 Days Challenge", "data/transcripts_100days", "teaching"),
    ("Podcasts", "data/transcripts_podcasts", "interview"),
    ("Moneytalks by Groww", "data/transcripts_moneytalks", "interview"),
    ("Walk The Talk", "data/transcripts_walkthetalk", "interview"),
]


def tokens(text):
    """Devanagari words, latin words, and numbers. Everything a reader might search for."""
    t = text.lower()
    dev = re.findall(r"[\u0900-\u097F]{2,}", t)
    lat = re.findall(r"[a-z]{3,}", t)
    num = re.findall(r"\b\d{3,6}\b", t)
    # dedupe, cap, and keep the most distinctive: rare-in-English words first is not available here,
    # so the cap keeps latin words and numbers and a sample of Devanagari
    seen, out = set(), []
    for w in lat + num + dev:
        if w in seen:
            continue
        seen.add(w)
        out.append(w)
        if len(out) >= 60:
            break
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="A search index over the transcript archives.")
    ap.add_argument("--out", default="docs/transcript_index.json")
    ap.add_argument("--max-chars", type=int, default=0, help="0 keeps the whole transcript")
    args = ap.parse_args()

    docs = []
    for channel, folder, kind in SOURCES:
        p = Path(folder)
        if not p.exists():
            print(f"  skip {folder} (not present)")
            continue
        files = sorted(p.glob("*.txt"))
        print(f"  {channel}: {len(files)} files")
        for f in files:
            m = re.match(r"(\d+)\s*-\s*(\d{4}-\d{2}-\d{2})\s*-\s*(.+)", f.stem)
            if not m:
                continue
            ep, date, title = m.group(1), m.group(2), m.group(3)
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            # strip the two header lines the collector writes
            body = re.sub(r"^#.*\n", "", text, count=2)
            body = re.sub(r"\s+", " ", body).strip()
            if len(body) < 200:
                continue
            if args.max_chars:
                body = body[: args.max_chars]
            docs.append({
                "channel": channel,
                "kind": kind,
                "date": date,
                "episode": ep,
                "title": title.replace("_", " ").strip()[:140],
                "chars": len(body),
                "tokens": tokens(body + " " + title),
                "text": body,
                "opinion": True,
            })

    if not docs:
        print("no transcripts found")
        return 1

    docs.sort(key=lambda d: (d["channel"], d["date"]))

    # a small keyword index: token -> document positions. This is what makes search fast without
    # loading every transcript.
    kw = {}
    for i, d in enumerate(docs):
        for t in d["tokens"]:
            kw.setdefault(t, []).append(i)

    # keep the index small enough to ship: only tokens that appear in a handful of documents
    kw = {k: v for k, v in kw.items() if 1 <= len(v) <= 120}

    # THE TEXT DOES NOT GO IN THE INDEX FILE. 623 transcripts are 33 MB, and a page that loads 33 MB
    # to search a date range is a page nobody waits for. The index carries metadata and keywords -
    # small enough to ship - and the text sits in shards that load only when a result is opened.
    shard_dir = Path(args.out).parent / "transcript_shards"
    shard_dir.mkdir(parents=True, exist_ok=True)
    shard_size = 60
    shard_files = []
    for i in range(0, len(docs), shard_size):
        chunk = docs[i:i + shard_size]
        name = f"s{i // shard_size:03d}.json"
        try:
            from _jsonio import write as _write
            _write(shard_dir / name, {"docs": [{"i": i + j, "text": d["text"]}
                                               for j, d in enumerate(chunk)]})
        except Exception:
            (shard_dir / name).write_text(
                json.dumps({"docs": [{"i": i + j, "text": d["text"]} for j, d in enumerate(chunk)]},
                           ensure_ascii=False), encoding="utf-8")
        shard_files.append({"file": name, "from": i, "to": i + len(chunk) - 1})

    # the index keeps everything except the text
    light = []
    for i, d in enumerate(docs):
        e = {k: v for k, v in d.items() if k != "text"}
        e["shard"] = f"s{i // shard_size:03d}.json"
        light.append(e)

    out = {
        "generated": __import__("datetime").datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "documents": len(docs),
        "channels": sorted({d["channel"] for d in docs}),
        "date_range": [min(d["date"] for d in docs), max(d["date"] for d in docs)],
        "keyword_count": len(kw),
        "docs": light,
        "shards": shard_files,
        "index": kw,
        "what": ("A search index over every transcript in both archives. It answers 'what did this "
                 "channel say on this date' - it does not answer 'what will the market do'."),
        "rules": [
            "Every entry is an opinion recorded on a date, not a verified fact.",
            "Vidhi may say what a channel said and when. It may not repeat a level or a target as its own answer.",
            "A prediction is retrievable as history, never as knowledge.",
        ],
        "note": ("Built as an index rather than question-answer shards on purpose. A shard needs a "
                 "question someone will actually type, and 'Title (date) - summary part 1' is not one, "
                 "so those entries would never be retrieved. It also needs an answer, and the answer "
                 "here would be a raw Hindi auto-caption - a prediction presented as a fact. An index "
                 "keeps the text, the date and the source, and leaves the judgement where it belongs."),
    }

    # the shared writer drops surrogates from filenames instead of failing the whole file
    try:
        from _jsonio import write as _write
        _write(args.out, out)
    except Exception:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    size = Path(args.out).stat().st_size / 1024 / 1024
    print(f"\n{len(docs)} documents | {len(kw):,} keywords | {size:.1f} MB")
    print(f"date range {out['date_range'][0]} to {out['date_range'][1]}")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
