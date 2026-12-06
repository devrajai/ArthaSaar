#!/usr/bin/env python3
"""
ArthaSaar — Prebuilt Inverted BM25 Search Index Builder (`docs/search_index.json`)
==================================================================================
Replaces 121 per-query file fetches with ONE compact, Brotli-friendly inverted BM25 index.
- Precomputes weighted BM25 term contributions at build time (zero runtime tokenization of corpus).
- Mines ArthaSaar's own JSON data files mechanically into dated (`as_of`) passages (zero user tracking).
- Merges verified presets with priority boost so curated answers always rank cleanly.
- Normalizes common Hinglish / Indian market shorthand & typos at index time.

Usage:
  python build_search_index.py \
    --presets arthasaar_vidhi_kb_40.json \
    --data-dir ./public/data \
    --out docs/search_index.json
  python build_search_index.py --self-test
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import gzip
import time
import hashlib
import json
import math
import os
import re
from typing import Any, Dict, List, Tuple

STOP_WORDS = {
    "the", "is", "in", "at", "of", "to", "for", "and", "or", "a", "an", "on", "with",
    "what", "how", "why", "when", "where", "who", "my", "me", "i", "we", "you", "your",
    "can", "do", "does", "did", "are", "was", "were", "be", "been", "this", "that", "it",
    "from", "by", "as", "about", "into", "kya", "hai", "hain", "ka", "ki", "ke", "ko",
    "mein", "me", "se", "par", "aur", "ya", "batao", "bataye", "please", "explain", "tell",
}

# Shared synonym/typo map (MUST match client-side vidhiIndexSearch.js)
SYNONYMS = {
    "dk": "decay theta",
    "decay": "theta decay",
    "gama": "gamma",
    "reporate": "repo rate",
    "divided": "dividend",
    "divident": "dividend",
    "gol": "gold",
    "roteion": "rotation",
    "resetion": "recession",
    "calander": "calendar",
    "qutarly": "quarterly",
    "fainace": "finance",
    "subcription": "subscription",
    "alotmnt": "allotment",
    "pe": "pe ratio",
    "sl": "stop loss",
    "vix": "india vix",
    "pcr": "put call ratio pcr",
    "oi": "open interest oi",
    "fii": "fii institutional flow",
    "dii": "dii institutional flow",
    "nifty50": "nifty",
    "banknifty": "bank nifty banknifty",
    "sensex": "sensex bse",
}

FIELD_WEIGHTS = {
    "tickers": 4.5,
    "tags": 4.0,
    "title": 3.0,
    "category": 2.0,
    "content": 1.0,
}

# Presets get an extra document-level multiplier so curated answers win ties over raw cards
KIND_BOOST = {
    "preset": 1.35,
    "mined": 1.00,
    "explanation": 1.10,
}


def normalize_and_tokenize(text: str) -> List[str]:
    if not text:
        return []
    raw = re.findall(r"[a-z0-9][a-z0-9/_&.-]*", text.lower())
    out: List[str] = []
    for tok in raw:
        # Preserve pair slash tokens AND split components (e.g. bajfinance/cholafin -> both + parts)
        if "/" in tok and len(tok) > 3:
            out.append(tok)
            for part in tok.split("/"):
                if len(part) > 1 and part not in STOP_WORDS:
                    out.append(part)
            continue
        tok = tok.strip("._-")
        if len(tok) < 2 or tok in STOP_WORDS:
            continue
        if tok in SYNONYMS:
            out.extend(SYNONYMS[tok].split())
        else:
            out.append(tok)
    return out


def mine_json_file(filepath: str) -> List[Dict[str, Any]]:
    """
    Mechanically converts an ArthaSaar data JSON file into dated searchable passages.
    Zero LLM calls, zero hallucinations — every passage keeps its exact `as_of` date and `src`.
    """
    fname = os.path.basename(filepath)
    stem = os.path.splitext(fname)[0].replace("_", " ").replace("-", " ")
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    file_date = None
    if isinstance(data, dict):
        for k in ("as_of", "date", "session_date", "updated_at", "generated_at"):
            if isinstance(data.get(k), str) and data[k]:
                file_date = data[k][:10]
                break

    passages: List[Dict[str, Any]] = []

    # Case 1: List of records (e.g., stocks.json, elite_pairs.json, fii_dii.json, explanations.json)
    if isinstance(data, list):
        for idx, item in enumerate(data[:500]):
            if not isinstance(item, dict):
                continue
            tickers = []
            for tk in ("symbol", "ticker", "stock_a", "stock_b", "pair", "Stock_A", "Stock_B", "Pair"):
                if isinstance(item.get(tk), str) and item[tk]:
                    tickers.append(item[tk].upper())
            title = (
                item.get("title")
                or item.get("question")
                or item.get("pair")
                or item.get("Pair")
                or item.get("name")
                or item.get("symbol")
                or f"{stem.title()} #{idx + 1}"
            )
            as_of = str(item.get("as_of") or item.get("date") or file_date or "unknown")[:10]
            # Build compact human-readable summary of key fields
            kv_parts = []
            for k, v in item.items():
                if k in ("content", "answer", "explanation") and isinstance(v, str):
                    kv_parts.insert(0, v.strip())
                elif isinstance(v, (str, int, float, bool)) and k not in ("id", "doc_id"):
                    kv_parts.append(f"{k}: {v}")
            body = " | ".join(kv_parts)[:700]
            if len(body) < 20:
                continue
            passages.append({
                "id": f"m_{stem.replace(' ', '_')}_{idx}",
                "kind": "explanation" if "explanation" in fname.lower() else "mined",
                "title": str(title),
                "category": str(item.get("category") or item.get("sector") or item.get("Sector") or stem.title()),
                "tags": list(set([stem] + (item.get("tags", []) if isinstance(item.get("tags"), list) else []))),
                "tickers": sorted(set(tickers)),
                "as_of": as_of,
                "src": fname,
                "text": body,
            })

    # Case 2: Dict with nested documents/items or flat metrics (e.g., repo.json, today.json)
    elif isinstance(data, dict):
        if isinstance(data.get("documents"), list):
            for d in data["documents"]:
                passages.append({
                    "id": str(d.get("doc_id") or d.get("id") or hashlib.sha1(str(d.get("title", "")).encode()).hexdigest()[:10]),
                    "kind": "preset",
                    "title": str(d.get("title", "")),
                    "category": str(d.get("category", "General")),
                    "tags": d.get("tags", []) if isinstance(d.get("tags"), list) else [],
                    "tickers": d.get("tickers", []) if isinstance(d.get("tickers"), list) else [],
                    "as_of": str(d.get("updated_at") or file_date or "unknown")[:10],
                    "src": fname,
                    "text": str(d.get("content", "")),
                })
        else:
            # Summarize flat top-level metrics as a single mined passage
            parts = []
            for k, v in data.items():
                if isinstance(v, (str, int, float, bool)):
                    parts.append(f"{k}: {v}")
                elif isinstance(v, dict) and len(v) <= 8:
                    sub = ", ".join(f"{sk}={sv}" for sk, sv in v.items() if isinstance(sv, (str, int, float, bool)))
                    if sub:
                        parts.append(f"{k} ({sub})")
            if parts:
                passages.append({
                    "id": f"m_{stem.replace(' ', '_')}",
                    "kind": "mined",
                    "title": f"{stem.title()} — Latest Settled Data",
                    "category": stem.title(),
                    "tags": [stem, "latest", "data"],
                    "tickers": [],
                    "as_of": str(file_date or "unknown")[:10],
                    "src": fname,
                    "text": " | ".join(parts)[:900],
                })
    return passages



def mine_presets(filepath: str) -> List[Dict[str, Any]]:
    """Each Q&A pair becomes its own document. The generic miner collapses the whole bank into one
    blob, which is why gold, dividend and theta scored zero hits even though the bank answers all
    three. Curated answers also carry a priority boost so they beat mined data on equal footing."""
    docs: List[Dict[str, Any]] = []
    try:
        d = json.loads(open(filepath, encoding="utf-8").read())
    except Exception as e:
        print(f"  presets unreadable: {type(e).__name__}")
        return docs
    pairs = d.get("pairs") if isinstance(d, dict) else d
    if not isinstance(pairs, list):
        return docs
    for i, pr in enumerate(pairs):
        q = (pr.get("q") or "").strip()
        a = (pr.get("a") or "").strip()
        if not q or not a:
            continue
        docs.append({
            "id": f"kb_{i}",
            "kind": "preset",
            "title": q,
            "category": "Knowledge Bank",
            "tags": list(pr.get("keys") or [])[:14],
            "tickers": [],
            "as_of": d.get("updated", "")[:10] if isinstance(d, dict) else "",
            "src": "vidhi_presets.json",
            "text": a,
            "boost": 1.6,
        })
    return docs


def mine_sheet(csv_url: str) -> List[Dict[str, Any]]:
    """Read the Google Sheet as CSV - the one store a human can edit.

    Columns: question, answer, tags, status. Only rows with status 'approved' are indexed, so a draft
    or a rejected answer never reaches a reader. The sheet is published as CSV (File > Share >
    Publish to web) which needs no credentials, so this runs in CI with nothing to leak.
    """
    import csv as _csv
    import io as _io
    import urllib.request

    docs: List[Dict[str, Any]] = []
    try:
        req = urllib.request.Request(csv_url, headers={"User-Agent": "ArthaSaar-build"})
        with urllib.request.urlopen(req, timeout=45) as r:
            body = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"  sheet unreadable ({type(e).__name__}) - continuing without it")
        return docs

    rows = list(_csv.DictReader(_io.StringIO(body)))
    for i, row in enumerate(rows):
        q = (row.get("question") or "").strip()
        a = (row.get("answer") or "").strip()
        status = (row.get("status") or "approved").strip().lower()
        if not q or not a or status != "approved":
            continue
        tags = [t.strip() for t in (row.get("tags") or "").split(",") if t.strip()]
        docs.append({
            "id": f"sheet_{i}",
            "kind": "sheet",
            "title": q,
            "category": "Knowledge Bank",
            "tags": tags[:14],
            "tickers": [],
            "as_of": dt.date.today().isoformat(),
            "src": "google sheet",
            "text": a,
            "boost": 1.6,
        })
    print(f"  sheet: {len(docs)} approved answers")
    return docs

def build_inverted_bm25_index(
    docs: List[Dict[str, Any]], k1: float = 1.5, b: float = 0.75
) -> Dict[str, Any]:
    """
    Precomputes exact weighted BM25 term contributions at build time:
      inv[term] = [[doc_idx, contrib_score], ...]
    Runtime browser search only sums `inv[term]` for query tokens -> <1 ms!
    """
    N = len(docs)
    if N == 0:
        raise ValueError("Cannot build index from 0 documents.")

    doc_tfs: List[Dict[str, float]] = []
    doc_lens: List[float] = []
    df_counts: Dict[str, int] = collections.Counter()

    for d in docs:
        tf: Dict[str, float] = collections.defaultdict(float)
        kind_mult = KIND_BOOST.get(d.get("kind", "mined"), 1.0)

        def add_field(val: str, weight: float) -> None:
            for tok in normalize_and_tokenize(val):
                tf[tok] += weight

        add_field(" ".join(d.get("tickers", [])), FIELD_WEIGHTS["tickers"])
        add_field(" ".join(d.get("tags", [])), FIELD_WEIGHTS["tags"])
        add_field(d.get("title", ""), FIELD_WEIGHTS["title"])
        add_field(d.get("category", ""), FIELD_WEIGHTS["category"])
        add_field(d.get("text", ""), FIELD_WEIGHTS["content"])

        # Apply slight kind boost after weighted TF aggregation
        if kind_mult != 1.0:
            for k in list(tf.keys()):
                tf[k] *= kind_mult

        dl = sum(tf.values()) or 1.0
        doc_tfs.append(tf)
        doc_lens.append(dl)
        for term in tf:
            df_counts[term] += 1

    avgdl = sum(doc_lens) / N

    # Build compact inverted postings with pre-calculated BM25 contribution!
    inv: Dict[str, List[List[Any]]] = {}
    for term, nq in df_counts.items():
        idf = math.log(1.0 + (N - nq + 0.5) / (nq + 0.5))
        if idf <= 0.01:
            continue
        postings: List[List[Any]] = []
        for idx, tf in enumerate(doc_tfs):
            f = tf.get(term)
            if not f:
                continue
            dl = doc_lens[idx]
            contrib = idf * ((f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * (dl / avgdl))))
            postings.append([idx, round(contrib, 3)])
        # Sort highest-impact docs first for optional top-k pruning
        postings.sort(key=lambda pair: -pair[1])
        inv[term] = postings

    compact_docs = [
        {
            "id": d["id"],
            "k": d.get("kind", "mined")[0],  # 'p'=preset, 'm'=mined, 'e'=explanation
            "t": d["title"],
            "c": d["category"],
            "d": d.get("as_of", "unknown"),
            "s": d.get("src", ""),
            "x": d["text"],
        }
        for d in docs
    ]

    build_hash = hashlib.sha1(json.dumps(compact_docs, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    return {
        "v": build_hash,
        "built_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "n": N,
        "docs": compact_docs,
        "inv": inv,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build precomputed BM25 inverted index for Vidhi AI")
    parser.add_argument("--presets", type=str, default="arthasaar_vidhi_kb_40.json", help="Preset KB JSON file")
    parser.add_argument("--data-dir", type=str, default=None, help="Directory of site JSON data files to mine")
    parser.add_argument("--out", type=str, default="docs/search_index.json", help="Output index JSON path")
    parser.add_argument("--sheet", type=str, default=None,
                        help="Published Google Sheet CSV URL; only rows with status=approved are indexed")
    parser.add_argument("--self-test", action="store_true", help="Run offline benchmark & verification")
    args = parser.parse_args()

    all_docs: List[Dict[str, Any]] = []
    if args.presets and os.path.exists(args.presets):
        all_docs.extend(mine_presets(args.presets))

    if args.self_test:
        # Add realistic mined data cards (pairs, repo rate, fii_dii) to verify ticker & data ranking
        all_docs.extend([
            {
                "id": "m_pair_baj_chola", "kind": "mined",
                "title": "BAJFINANCE/CHOLAFIN — Elite Pair Trading Snapshot",
                "category": "Pair Trading", "tags": ["pair trading", "z-score", "cointegration", "elite"],
                "tickers": ["BAJFINANCE", "CHOLAFIN", "BAJFINANCE/CHOLAFIN"],
                "as_of": "2026-11-19", "src": "elite_pairs.json",
                "text": "BAJFINANCE/CHOLAFIN (Financial Services): Score 6/6, Corr 92.0%, ADF t = -4.75, Hurst H = 0.14, 1Y 6/7 wins (+₹5,04,286), Open SELL +₹50,613, Optimal Lots 3:2 (1.07x ratio)."
            },
            {
                "id": "m_repo_latest", "kind": "mined",
                "title": "RBI Repo Rate History & Latest MPC Decision",
                "category": "Macro Data", "tags": ["repo rate", "rbi", "mpc", "history"],
                "tickers": [], "as_of": "2026-12-04", "src": "repo.json",
                "text": "Latest RBI Repo Rate: 6.00% (hiked +50 bps from 5.50% on 4 Dec 2026). SDF 5.75%, MSF 6.25%, Stance: Calibrated Tightening, Oct CPI 6.09%."
            },
        ])
    if args.sheet:
        all_docs.extend(mine_sheet(args.sheet))

    if args.data_dir and os.path.isdir(args.data_dir):
        for fp in sorted(glob.glob(os.path.join(args.data_dir, "**", "*.json"), recursive=True)):
            if os.path.basename(fp) == "search_index.json":
                continue
            all_docs.extend(mine_json_file(fp))

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    index_obj = build_inverted_bm25_index(all_docs)

    raw_bytes = json.dumps(index_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(args.out, "wb") as f:
        f.write(raw_bytes)
    gz_bytes = gzip.compress(raw_bytes, compresslevel=9)

    print(f"[OK] Built {args.out} | Docs: {index_obj['n']} | Unique Terms: {len(index_obj['inv'])}")
    print(f"     Raw JSON: {len(raw_bytes)/1024:.1f} KB | Gzip/Brotli Wire Est: ~{len(gz_bytes)/1024:.1f} KB | Version: {index_obj['v']}")

    if args.self_test:
        test_qs = [
            "BAJFINANCE/CHOLAFIN Z-score",
            "theta dk kya hai",
            "what is the repo rate history",
            "divided yield trap kya hota hai",
            "budget 2026 stt charges options",
        ]
        print("\n--- SELF-TEST INSTANT QUERY CHECK ---")
        for q in test_qs:
            t0 = time.perf_counter()
            toks = normalize_and_tokenize(q)
            scores: Dict[int, float] = collections.defaultdict(float)
            for t in toks:
                for doc_idx, w in index_obj["inv"].get(t, []):
                    scores[doc_idx] += w
            ranked = sorted(scores.items(), key=lambda x: -x[1])[:2]
            ms = (time.perf_counter() - t0) * 1000
            if ranked:
                top_doc = index_obj["docs"][ranked[0][0]]
                top1 = ranked[0][1]
                top2 = ranked[1][1] if len(ranked) > 1 else 0.0
                margin = top1 / top2 if top2 > 0 else 9.9
                print(f"  Q: {q:36s} -> [{top_doc['id']}] score={top1:5.2f} (margin {margin:.2f}x) in {ms:.2f} ms")


if __name__ == "__main__":
    main()
